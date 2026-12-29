"""Fetch, verify and merge this host's configured runtime sysext layers.

Each layer is an independent release stream: its own asset, digest, extension
release metadata and ``.prev`` rollback copy. The timer path compares every
layer's published digest, stages and validates only the changed layers, runs
``systemd-sysext refresh`` and probes each changed layer. If a layer fails
the probe only that layer's previous copy is restored and the plane is refreshed
and probed again. The ``--boot`` path refreshes what is already on disk; the
``--first-boot`` path fetches required layers before the login and fails closed
when a required capability is still missing. Both boot paths merge with
``--no-reload`` and reload the manager and D-Bus policy themselves, because
systemd-sysext would otherwise wait during early boot for an extension unit
ordered after ``multi-user.target``. A host with no layers is a no-op.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ._common import env_default, run

PROG = "sysext-update"
SHA_RE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")
METADATA_KEYS = (
    "EXTENSION_RELOAD_MANAGER",
    "EXTENSION_RESTART_UNITS",
    "EXTENSION_RELOAD_OR_RESTART_UNITS",
)
# Base tmpfiles ships root.conf's `z / 555`; composefs / is read-only and the
# chmod fails the whole pass. Apply only prefixes the layer payloads own.
TMPFILES_PREFIXES = ("/etc", "/run", "/var", "/tmp", "/opt")


@dataclass(frozen=True)
class Layer:
    name: str
    asset: str
    release: str
    extension_release: str
    required: bool = False
    capability: str = ""
    enable_units: tuple[str, ...] = ()
    enable_user_units: tuple[str, ...] = ()
    sysusers: bool = False
    tmpfiles: bool = False
    udev_reload: bool = False
    restart_units: tuple[str, ...] = ()
    reload_or_restart_units: tuple[str, ...] = ()
    reload_manager: bool = False
    requires: tuple[str, ...] = ()


@dataclass
class Candidate:
    layer: Layer
    source: Path
    digest: str
    version: str
    metadata: dict[str, str] = field(default_factory=dict)


def _warn(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def _say(message: str) -> None:
    print(f"{PROG}: {message}")


def _host_release() -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in {"ID", "VERSION_ID"}:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _config_bool(entry: dict[str, object], name: str, key: str) -> bool:
    value = entry.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"layer {name}: {key} must be a boolean")
    return value


def _config_layer(entry: dict[str, object], host: str) -> Layer:
    name = entry.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("layer entry needs a name")
    asset = entry.get("asset", f"{name}.sysext.raw")
    release = entry.get("release", f"sysext-{name}-latest")
    extension_release = entry.get("extension_release", f"extension-release.{name}")
    if (
        not isinstance(asset, str)
        or not isinstance(release, str)
        or not isinstance(extension_release, str)
    ):
        raise ValueError(f"layer {name}: asset/release fields must be strings")
    required = _config_bool(entry, name, "required")
    reload_manager = _config_bool(entry, name, "reload_manager")
    sysusers = _config_bool(entry, name, "sysusers")
    tmpfiles = _config_bool(entry, name, "tmpfiles")
    udev_reload = _config_bool(entry, name, "udev_reload")
    capability = entry.get("capability", "")
    if not isinstance(capability, str):
        raise ValueError(f"layer {name}: capability must be a string")
    lists: dict[str, tuple[str, ...]] = {}
    for key in (
        "enable_units",
        "enable_user_units",
        "restart_units",
        "reload_or_restart_units",
        "requires",
    ):
        raw = entry.get(key, [])
        if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
            raise ValueError(f"layer {name}: {key} must be a list of strings")
        lists[key] = tuple(raw)
    del host
    return Layer(
        name=name,
        asset=asset,
        release=release,
        extension_release=extension_release,
        required=required,
        capability=capability,
        enable_units=lists["enable_units"],
        enable_user_units=lists["enable_user_units"],
        sysusers=sysusers,
        tmpfiles=tmpfiles,
        udev_reload=udev_reload,
        restart_units=lists["restart_units"],
        reload_or_restart_units=lists["reload_or_restart_units"],
        reload_manager=reload_manager,
        requires=lists["requires"],
    )


def _load_config() -> tuple[str, str, list[Layer]]:
    """Read the image-owned stack config or the legacy single-layer env."""

    config_path = Path(env_default("SYSEXT_CONFIG", "/usr/share/homelab/sysext/layers.toml"))
    repo = os.environ.get("SYSEXT_REPO", "")
    if config_path.is_file():
        try:
            data = tomllib.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ValueError(f"cannot read layer configuration {config_path}: {exc}") from exc
        host = data.get("host", "")
        if not isinstance(host, str):
            raise ValueError(f"{config_path}: host must be a string")
        raw_layers = data.get("layers", [])
        if not isinstance(raw_layers, list):
            raise ValueError(f"{config_path}: layers must be a list")
        layers = [_config_layer(entry, host) for entry in raw_layers if isinstance(entry, dict)]
        if not repo:
            repo = os.environ.get("SYSEXT_REPO", "")
        if not layers:
            return host, repo, []
        if not repo:
            raise ValueError("SYSEXT_REPO is unset")
        return host, repo, layers
    if not repo:
        raise ValueError("SYSEXT_REPO is unset")
    raw_layers_env = os.environ.get("SYSEXT_LAYERS", "").replace(",", " ").split()
    if raw_layers_env:
        host = os.environ.get("SYSEXT_HOST", "")
        layers = [
            Layer(
                name=name,
                asset=f"{name}.sysext.raw",
                release=f"sysext-{name}-latest",
                extension_release=f"extension-release.{name}",
            )
            for name in raw_layers_env
        ]
        return host, repo, layers
    legacy = os.environ.get("SYSEXT_NAME", "")
    if legacy:
        return (
            "",
            repo,
            [
                Layer(
                    name=legacy,
                    asset=f"{legacy}.sysext.raw",
                    release=f"sysext-{legacy}-latest",
                    extension_release=f"extension-release.{legacy}",
                )
            ],
        )
    return "", repo, []


def _parse_checksum(work: Path, asset_name: str) -> tuple[bool, str]:
    checksum_file = work / f"{asset_name}.sha256"
    try:
        lines = [line for line in checksum_file.read_text(encoding="utf-8").splitlines() if line]
    except OSError:
        return False, ""
    if not lines:
        return False, ""
    want = ""
    for line in lines:
        match = SHA_RE.match(line)
        if match is None:
            return False, want
        digest, filename = match.groups()
        if want and digest.lower() != want:
            return False, want
        if want and filename != asset_name:
            return False, want
        want = digest.lower()
        if filename != asset_name:
            return False, want
    return True, want


def _check_asset_checksum(work: Path, asset_name: str) -> bool:
    checksum_file = work / f"{asset_name}.sha256"
    try:
        lines = [line for line in checksum_file.read_text(encoding="utf-8").splitlines() if line]
    except OSError:
        return False
    if not lines:
        return False
    for line in lines:
        match = SHA_RE.match(line)
        if match is None:
            return False
        digest, filename = match.groups()
        if filename != asset_name:
            return False
        candidate = work / asset_name
        if not candidate.is_file() or _sha256(candidate) != digest.lower():
            return False
    return True


def _release_metadata(content: str) -> tuple[str, str, dict[str, str]]:
    values: dict[str, str] = {}
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    target_id = values.get("ID", "")
    target_version = values.get("VERSION_ID", "")
    metadata = {key: values[key] for key in METADATA_KEYS if key in values}
    return target_id, target_version, metadata


def _read_release(
    image: Path,
    *,
    work: Path,
    layer: Layer,
    host_id: str,
    host_version: str,
) -> tuple[bool, str, dict[str, str]]:
    try:
        mount_dir = Path(tempfile.mkdtemp(prefix="root.", dir=work))
    except OSError:
        return False, "", {}
    mounted = run(
        ["systemd-dissect", "--mount", "--read-only", "--", str(image), str(mount_dir)],
        capture=True,
    )
    if mounted.returncode != 0:
        _warn(f"cannot read the release's extension-release: refusing {image}")
        try:
            mount_dir.rmdir()
        except OSError:
            pass
        return False, "", {}
    release = mount_dir / "usr/lib/extension-release.d" / layer.extension_release
    try:
        content = release.read_text(encoding="utf-8")
    except OSError:
        content = ""
    run(["umount", str(mount_dir)], capture=True)
    try:
        mount_dir.rmdir()
    except OSError:
        pass
    target_id, target_version, metadata = _release_metadata(content)
    if not target_id or not target_version:
        _warn(f"the release carries no ID/VERSION_ID for {layer.name}: refusing {image}")
        return False, "", {}
    if target_id != host_id or target_version != host_version:
        _warn(
            f"release-moved: the release targets {target_id} {target_version} "
            f"and this host runs {host_id} {host_version}; refusing {image}"
        )
        return False, "", {}
    return True, target_version, metadata


def _plane_release_path(plane_root: str, layer: Layer) -> Path:
    return Path(f"{plane_root}/usr/lib/extension-release.d/{layer.extension_release}")


def _probe_layer(
    plane_root: str,
    layer: Layer,
    release_version: str,
    metadata: dict[str, str] | None = None,
) -> bool:
    release = _plane_release_path(plane_root, layer)
    if not release.is_file() or not os.access(release, os.R_OK):
        _warn(f"the merge did not land {release}")
        return False
    try:
        content = release.read_text(encoding="utf-8")
    except OSError:
        _warn(f"the merge did not land {release}")
        return False
    _target_id, merged, merged_meta = _release_metadata(content)
    expected = release_version or merged
    if not merged or merged != expected:
        _warn(f"the merged plane is version '{merged}', not '{expected}' ({layer.name})")
        return False
    if metadata is not None:
        for key in METADATA_KEYS:
            if key in metadata and merged_meta.get(key) != metadata[key]:
                _warn(
                    f"the merged plane {layer.name} carries {key}='{merged_meta.get(key, '')}', "
                    f"not '{metadata[key]}'"
                )
                return False
    return True


def _probe_absent(plane_root: str, layer: Layer) -> bool:
    release = _plane_release_path(plane_root, layer)
    if release.exists():
        _warn(f"the rolled-back plane still carries {release}")
        return False
    return True


def _systemd_running() -> bool:
    return Path(env_default("SYSEXT_SYSTEMD_RUN", "/run/systemd/system")).is_dir()


def _merge_now(*, reload: bool = True) -> bool:
    argv = ["systemd-sysext", "refresh"]
    if not reload:
        argv.insert(1, "--no-reload")
    proc = run(argv, capture=False)
    return proc.returncode == 0


def _reload_boot_host() -> bool:
    """Reload the manager and D-Bus policy after a boot-time merge.

    Boot merges run with ``--no-reload`` so systemd-sysext never waits for
    EXTENSION_RELOAD_OR_RESTART_UNITS before multi-user.target: a listed unit
    ordered After=multi-user.target would block the boot merge indefinitely.
    Reload the manager for the merged unit files and dbus-broker for the merged
    policy files so the enabled daemons can acquire their bus names.
    """

    if not _systemd_running():
        return True
    if run(["systemctl", "daemon-reload"], capture=True).returncode != 0:
        _warn("boot merge: systemctl daemon-reload failed")
        return False
    active = run(["systemctl", "is-active", "--quiet", "dbus-broker.service"], capture=True)
    if active.returncode == 0:
        if run(["systemctl", "reload", "dbus-broker.service"], capture=True).returncode != 0:
            _warn("boot merge: systemctl reload dbus-broker.service failed")
            return False
    return True


def _merge_boot() -> bool:
    return _merge_now(reload=False) and _reload_boot_host()


def _merge_for_update(*, first_boot: bool) -> bool:
    return _merge_boot() if first_boot else _merge_now()


def _legacy_asset(host: str, layers: list[Layer]) -> str:
    legacy = f"{host}.sysext.raw" if host else ""
    if legacy and legacy not in {layer.asset for layer in layers}:
        return legacy
    return ""


def _retire_legacy(host: str, layers: list[Layer], directory: Path) -> list[str]:
    """Remove the unconfigured host-prefixed legacy extension and its rollback copy."""
    legacy = _legacy_asset(host, layers)
    if not legacy:
        return []
    retired: list[str] = []
    for name in (legacy, f"{legacy}.prev"):
        path = directory / name
        if path.is_file():
            path.unlink()
            retired.append(name)
    return retired


def _capability_path(plane_root: str, capability: str) -> Path:
    return Path(f"{plane_root}{capability}")


def _capability_present(plane_root: str, layer: Layer) -> bool:
    return not layer.capability or _capability_path(plane_root, layer.capability).exists()


def _etc_root() -> Path:
    return Path(env_default("SYSEXT_ETC_ROOT", "/etc"))


def _enable_specs(layer: Layer) -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    for spec in layer.enable_units:
        if ":" in spec:
            target, unit = spec.split(":", 1)
        else:
            target, unit = "multi-user.target", spec
        specs.append((target, unit))
    for spec in layer.enable_user_units:
        if ":" in spec:
            target, unit = spec.split(":", 1)
        else:
            target, unit = "default.target", spec
        specs.append((f"user/{target}", unit))
    return specs


def _enable_paths(layer: Layer) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    for target, unit in _enable_specs(layer):
        if target.startswith("user/"):
            wants = target.removeprefix("user/")
            link = _etc_root() / "systemd/user" / f"{wants}.wants" / unit
            target_path = Path(f"/usr/lib/systemd/user/{unit}")
        else:
            link = _etc_root() / "systemd/system" / f"{target}.wants" / unit
            target_path = Path(f"/usr/lib/systemd/system/{unit}")
        pairs.append((link, target_path))
    return pairs


def _apply_enable_units(layer: Layer) -> None:
    for link, target in _enable_paths(layer):
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(target)


def _remove_enable_units(layer: Layer) -> None:
    for link, _target in _enable_paths(layer):
        if link.is_symlink() or link.exists():
            link.unlink()


def _units_to_activate(layers: list[Layer]) -> list[str]:
    units: list[str] = []
    for layer in layers:
        for target, unit in _enable_specs(layer):
            if not target.startswith("user/") and unit not in units:
                units.append(unit)
    return units


def _apply_layer_scriptlets(layers: list[Layer]) -> bool:
    """Apply the package scriptlet effects a sysext build never runs.

    sysusers/tmpfiles read the merged /usr trees after the refresh; udev rules
    are reloaded and block devices retriggered so existing loop/dm-verity nodes
    disappear from the devices view. Preset enablement is the manifest's
    enable_units/enable_user_units links applied by the caller.
    """

    if any(layer.sysusers for layer in layers):
        proc = run(["systemd-sysusers"], capture=True)
        if proc.returncode != 0:
            _warn("sysext scriptlet: systemd-sysusers failed")
            return False
    if any(layer.tmpfiles for layer in layers):
        cmd = ["systemd-tmpfiles", "--create"]
        cmd.extend(f"--prefix={prefix}" for prefix in TMPFILES_PREFIXES)
        proc = run(cmd, capture=True)
        if proc.returncode != 0:
            _warn("sysext scriptlet: systemd-tmpfiles --create failed")
            return False
    if any(layer.udev_reload for layer in layers):
        proc = run(["udevadm", "control", "--reload"], capture=True)
        if proc.returncode != 0:
            _warn("sysext scriptlet: udevadm control --reload failed")
            return False
        proc = run(
            ["udevadm", "trigger", "--action=change", "--subsystem-match=block"],
            capture=True,
        )
        if proc.returncode != 0:
            _warn("sysext scriptlet: udevadm trigger failed")
            return False
    return True


def _activate_enabled_units(layers: list[Layer]) -> None:
    """Start units whose enable links this run just created.

    A first boot runs before multi-user/graphical targets have consumed the new
    /etc wants links, so daemon units such as tailscaled would otherwise wait
    for the next boot. Best-effort: the links are the persistence, and a host
    without a running systemd (tests, chroot) skips activation.
    """

    units = _units_to_activate(layers)
    if not units:
        return
    if not _systemd_running():
        return
    proc = run(["systemctl", "daemon-reload"], capture=True)
    if proc.returncode != 0:
        _warn("sysext scriptlet: systemctl daemon-reload failed")
        return
    for unit in units:
        proc = run(["systemctl", "start", "--no-block", unit], capture=True)
        if proc.returncode != 0:
            _warn(f"sysext scriptlet: systemctl start {unit} failed")


def _shadow_check(layers: list[Layer]) -> bool:
    shadow_dirs = env_default(
        "SYSEXT_SHADOW_DIRS",
        "/etc/extensions /run/extensions /usr/local/lib/extensions /usr/lib/extensions",
    ).split()
    for layer in layers:
        for shadow in shadow_dirs:
            if (Path(shadow) / layer.asset).is_file():
                _warn(
                    f"{shadow}/{layer.asset} shadows {layer.asset}; remove it and re-run: "
                    "systemd-sysext merges the earlier directory first"
                )
                return False
    return True


def _fetch(
    repo: str,
    layer: Layer,
    *,
    work: Path,
    directory: Path,
) -> tuple[str, str, str, dict[str, str], Path | None]:
    """Fetch one layer's digest and, only when changed, its asset.

    Returns ``(status, digest, version, metadata, asset)`` where status is
    ``unchanged``, ``changed`` or ``error``. Nothing on disk is modified here.
    """

    asset_name = layer.asset
    base = f"https://github.com/{repo}/releases/download/{layer.release}"
    fetched = run(
        [
            "curl",
            "-fsSL",
            "--retry",
            "3",
            "--connect-timeout",
            "10",
            "--max-time",
            "60",
            "-o",
            str(work / f"{asset_name}.sha256"),
            f"{base}/{asset_name}.sha256",
        ],
        capture=False,
    )
    if fetched.returncode != 0:
        return "error", "", "", {}, None
    checksum_ok, want = _parse_checksum(work, asset_name)
    if not checksum_ok or not want:
        return "error", "", "", {}, None
    installed = directory / asset_name
    if installed.is_file() and _sha256(installed) == want:
        return "unchanged", want, "", {}, None
    destination = work / asset_name
    fetched = run(
        [
            "curl",
            "-fsSL",
            "--retry",
            "3",
            "--connect-timeout",
            "10",
            "--max-time",
            "600",
            "-o",
            str(destination),
            f"{base}/{asset_name}",
        ],
        capture=False,
    )
    if fetched.returncode != 0:
        return "error", "", "", {}, None
    if not _check_asset_checksum(work, asset_name):
        return "error", want, "", {}, None
    host = _host_release()
    ok, version, metadata = _read_release(
        destination,
        work=work,
        layer=layer,
        host_id=host.get("ID", ""),
        host_version=host.get("VERSION_ID", ""),
    )
    if not ok:
        return "error", want, "", {}, None
    return "changed", want, version, metadata, destination


def _update(
    *,
    repo: str,
    host: str,
    layers: list[Layer],
    directory: Path,
    plane_root: str,
    first_boot: bool,
) -> int:
    tmp_parent = env_default("TMPDIR", "/var/tmp")
    try:
        work = Path(tempfile.mkdtemp(prefix="sysext.", dir=tmp_parent))
    except OSError as error:
        print(f"{PROG}: {error}", file=sys.stderr)
        return 1
    try:
        candidates: list[Candidate] = []
        unchanged = 0
        for layer in layers:
            layer_work = work / layer.name
            layer_work.mkdir(parents=True, exist_ok=True)
            status, digest, version, metadata, source = _fetch(
                repo,
                layer,
                work=layer_work,
                directory=directory,
            )
            if status == "error":
                return 1
            if status == "unchanged":
                unchanged += 1
                _say(f"already at {digest} ({layer.name})")
                continue
            assert source is not None
            candidates.append(
                Candidate(
                    layer=layer,
                    source=source,
                    digest=digest,
                    version=version,
                    metadata=metadata,
                )
            )

        if not candidates:
            try:
                retired = _retire_legacy(host, layers, directory)
                if retired and not _merge_for_update(first_boot=first_boot):
                    return 1
            except OSError as error:
                print(f"{PROG}: {error}", file=sys.stderr)
                return 1
            for name in retired:
                _say(f"retired legacy {name}")
            if first_boot:
                required = [layer for layer in layers if layer.required]
                if any(not _capability_present(plane_root, layer) for layer in required):
                    if not retired and not _merge_for_update(first_boot=first_boot):
                        return 1
                    for layer in required:
                        if not _capability_present(plane_root, layer):
                            _warn(
                                f"required capability is still missing after boot merge: "
                                f"{layer.capability}"
                            )
                            return 1
                    for layer in layers:
                        installed = directory / layer.asset
                        if installed.is_file() and layer.required:
                            if not _probe_layer(plane_root, layer, ""):
                                return 1
                    installed_layers = [
                        layer for layer in layers if (directory / layer.asset).is_file()
                    ]
                    if not _apply_layer_scriptlets(installed_layers):
                        return 1
            return 0

        try:
            directory.mkdir(parents=True, exist_ok=True)
            os.chmod(directory, 0o755)
        except OSError as error:
            print(f"{PROG}: {error}", file=sys.stderr)
            return 1

        # All candidates are validated and staged in the work tree; only now do
        # the live images and their per-layer .prev copies move.
        for candidate in candidates:
            layer = candidate.layer
            installed = directory / layer.asset
            prev = directory / f"{layer.asset}.prev"
            try:
                if installed.is_file():
                    shutil.copy2(installed, prev)
                elif prev.exists():
                    prev.unlink()
                new_path = directory / f"{layer.asset}.new"
                shutil.copyfile(candidate.source, new_path)
                os.chmod(new_path, 0o644)
                os.replace(new_path, installed)
            except OSError as error:
                print(f"{PROG}: {error}", file=sys.stderr)
                return 1

        for candidate in candidates:
            try:
                _apply_enable_units(candidate.layer)
            except OSError as error:
                print(f"{PROG}: {error}", file=sys.stderr)
                return 1

        # A single-layer host migrating to named layers may still carry the old
        # host-prefixed asset. systemd-sysext would merge both, so retire a live
        # legacy copy that is no longer a configured layer before refreshing.
        try:
            retired = _retire_legacy(host, layers, directory)
        except OSError as error:
            print(f"{PROG}: {error}", file=sys.stderr)
            return 1
        for name in retired:
            _say(f"retired legacy {name}")

        if not _merge_for_update(first_boot=first_boot):
            return 1

        failing = [
            candidate
            for candidate in candidates
            if not _probe_layer(
                plane_root,
                candidate.layer,
                candidate.version,
                candidate.metadata,
            )
        ]
        if failing:
            restored: list[Layer] = []
            removed: list[Layer] = []
            for candidate in failing:
                layer = candidate.layer
                installed = directory / layer.asset
                prev = directory / f"{layer.asset}.prev"
                try:
                    if prev.is_file():
                        restore_path = directory / f"{layer.asset}.restore"
                        shutil.copy2(prev, restore_path)
                        os.chmod(restore_path, 0o644)
                        os.replace(restore_path, installed)
                        restored.append(layer)
                    else:
                        if installed.exists():
                            installed.unlink()
                        removed.append(layer)
                        _remove_enable_units(layer)
                except OSError as error:
                    print(f"{PROG}: {error}", file=sys.stderr)
                    return 1
            if restored or removed:
                if not _merge_for_update(first_boot=first_boot):
                    return 1
                for layer in restored:
                    if not _probe_layer(plane_root, layer, ""):
                        return 1
                for layer in removed:
                    if not _probe_absent(plane_root, layer):
                        return 1
            for layer in [*restored, *removed]:
                _warn(f"rolled back failed layer {layer.name}")
            return 1

        changed_layers = [candidate.layer for candidate in candidates]
        if not _apply_layer_scriptlets(changed_layers):
            return 1
        _activate_enabled_units(changed_layers)
        for candidate in candidates:
            _say(f"merged {candidate.digest} ({candidate.layer.name})")

        if first_boot:
            for layer in layers:
                if layer.required and not _capability_present(plane_root, layer):
                    _warn(
                        f"required capability is missing after first-boot fetch: {layer.capability}"
                    )
                    return 1
        if unchanged:
            _say(f"unchanged layers: {unchanged}")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _boot(host: str, layers: list[Layer], directory: Path, plane_root: str) -> int:
    try:
        retired = _retire_legacy(host, layers, directory)
    except OSError as error:
        print(f"{PROG}: {error}", file=sys.stderr)
        return 1
    installed_layers = [layer for layer in layers if (directory / layer.asset).is_file()]
    if not _merge_boot():
        return 1
    for name in retired:
        _say(f"boot: retired legacy {name}")
    for layer in installed_layers:
        if not _probe_layer(plane_root, layer, ""):
            return 1
        _say(f"boot: refreshed {directory / layer.asset}")
    if installed_layers and not _apply_layer_scriptlets(installed_layers):
        return 1
    if not installed_layers:
        _say("boot: refreshed (no layers installed)")
    return 0


def _main(argv: list[str]) -> int:
    boot = False
    first_boot = False
    for arg in argv:
        if arg == "--boot":
            boot = True
        elif arg == "--first-boot":
            first_boot = True
        else:
            print(f"usage: {PROG} [--boot|--first-boot]", file=sys.stderr)
            return 2
    if boot and first_boot:
        print(f"usage: {PROG} [--boot|--first-boot]", file=sys.stderr)
        return 2
    try:
        host, repo, layers = _load_config()
    except ValueError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr)
        return 1
    if not layers:
        mode = "boot" if boot else "first-boot" if first_boot else "update"
        _say(f"{mode}: no layers configured")
        return 0
    if not repo:
        print(f"{PROG}: SYSEXT_REPO is unset", file=sys.stderr)
        return 1
    directory = Path(env_default("SYSEXT_DIR", "/var/lib/extensions"))
    plane_root = env_default("SYSEXT_PLANE_ROOT", "")
    if not _shadow_check(layers):
        return 1
    if boot:
        return _boot(host, layers, directory, plane_root)
    if first_boot:
        required = [layer for layer in layers if layer.required]
        if all(_capability_present(plane_root, layer) for layer in required):
            _say("first-boot: required layers already present")
            return 0
    return _update(
        repo=repo,
        host=host,
        layers=layers,
        directory=directory,
        plane_root=plane_root,
        first_boot=first_boot,
    )


def command(argv: list[str]) -> int:
    return _main(argv)


COMMANDS = {"sysext-update": command}
