#!/usr/bin/env python3
"""Named sysext layer manifests: resolution, image config and boundary checks.

A host's layers live under
``units/hosts/<host>/state/sysext/layers/<layer>/manifest.toml``.  The layer
name is host-qualified (``<host>-<layer>``); short names are qualified with the
host so the asset convention is always ``<host>-<layer>.sysext.raw``. The
matching extension-release file and release stream derive from that same name.

The ``resolve`` command prints shell-safe assignments for the shell recipes,
``config`` renders the image-owned layer configuration the updater reads, and
``check`` enforces the strict file boundary between the bootc image and every
layer.  This file uses only the Python standard library so the publish job and
build-time image fragments can invoke it directly.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import shlex
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

HOSTS = ("server", "edge", "laptop", "tang")
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
UNIT_RE = re.compile(
    r"^[A-Za-z0-9_.@:-]+\.(?:service|timer|socket|target|path|mount|automount|slice|scope|device|swap)$"
)
ALLOWED_KEYS = frozenset(
    {
        "name",
        "layer",
        "description",
        "source_dir",
        "payload",
        "packages",
        "required",
        "capability",
        "probe",
        "reload_manager",
        "restart_units",
        "reload_or_restart_units",
        "extension_reload_manager",
        "extension_restart_units",
        "extension_reload_or_restart_units",
        "metadata",
        "enable_units",
        "enable_user_units",
        "sysusers",
        "tmpfiles",
        "udev_reload",
        "closure",
        "requires",
        "dependencies",
    }
)
QUADLETS = "/usr/share/containers/systemd"
SHA_RE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")


class LayerError(Exception):
    """A layer manifest, payload or boundary could not be used."""


@dataclass(frozen=True)
class Layer:
    host: str
    name: str
    directory: Path
    manifest: Path
    source_dir: Path
    payload: Path
    packages: Path | None
    description: str = ""
    required: bool = False
    capability: str = ""
    reload_manager: bool = False
    restart_units: tuple[str, ...] = ()
    reload_or_restart_units: tuple[str, ...] = ()
    enable_units: tuple[str, ...] = ()
    enable_user_units: tuple[str, ...] = ()
    sysusers: bool = False
    tmpfiles: bool = False
    udev_reload: bool = False
    closure: bool = False
    requires: tuple[str, ...] = ()
    legacy: bool = False

    @property
    def asset(self) -> str:
        if self.legacy or self.name == self.host:
            return f"{self.host}.sysext.raw"
        return f"{self.name}.sysext.raw"

    @property
    def release_tag(self) -> str:
        stem = self.host if self.legacy or self.name == self.host else self.name
        return f"sysext-{stem}-latest"

    @property
    def extension_release(self) -> str:
        stem = self.host if self.legacy or self.name == self.host else self.name
        return f"extension-release.{stem}"


def _quote(value: str) -> str:
    return shlex.quote(value)


def _canonical_name(host: str, raw: str) -> str:
    if not raw:
        raise LayerError(f"{host}: layer name is empty")
    if raw == host or raw.startswith(f"{host}-"):
        name = raw
    else:
        name = f"{host}-{raw}"
    if not NAME_RE.fullmatch(name):
        raise LayerError(f"{host}: invalid layer name: {raw!r}")
    return name


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _resolve_relative(base: Path, raw: object, label: str, repo: Path | None) -> Path:
    if not isinstance(raw, str) or not raw:
        raise LayerError(f"{label} must be a non-empty path")
    candidate = Path(raw)
    if candidate.is_absolute():
        result = candidate
    else:
        result = base / candidate
    result = result.resolve()
    if repo is not None and not _inside(result, repo):
        raise LayerError(f"{label} escapes the repository: {raw}")
    return result


def _unit_list(manifest: dict[str, object], key: str, path: Path) -> tuple[str, ...]:
    raw = manifest.get(key, [])
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        raise LayerError(f"{path}: {key} must be a list of unit names")
    seen: list[str] = []
    for item in raw:
        candidate = item
        if key in ("enable_units", "enable_user_units"):
            if ":" in item:
                target, candidate = item.split(":", 1)
                if not UNIT_RE.fullmatch(target) or not target.endswith(".target"):
                    raise LayerError(f"{path}: invalid enable target: {item!r}")
            if not UNIT_RE.fullmatch(candidate):
                raise LayerError(f"{path}: invalid enabled unit: {item!r}")
        elif not UNIT_RE.fullmatch(candidate):
            raise LayerError(f"{path}: invalid unit name in {key}: {item!r}")
        if item in seen:
            raise LayerError(f"{path}: duplicate entry in {key}: {item!r}")
        seen.append(item)
    return tuple(seen)


def manifest_metadata_bool(
    metadata: dict[str, object], key: str, data: dict[str, object], alias: str
) -> bool:
    if key in metadata:
        value = metadata[key]
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value in ("0", "1"):
            return value == "1"
        raise LayerError(f"{key} must be 0, 1, true or false")
    raw = data.get(alias)
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str) and raw in ("0", "1"):
        return raw == "1"
    raise LayerError(f"{alias} must be true, false, 0 or 1")


def manifest_metadata_units(
    metadata: dict[str, object], key: str, data: dict[str, object], alias: str, path: Path
) -> tuple[str, ...]:
    raw = data.get(alias, metadata.get(key, []))
    if isinstance(raw, str):
        raw = raw.split()
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        raise LayerError(f"{path}: {alias} must be a list of unit names")
    return _unit_list({alias: raw}, alias, path)


def _parse_manifest(
    host: str,
    manifest_path: Path,
    *,
    repo: Path | None,
    require_paths: bool,
    directory_name: str | None = None,
) -> Layer:
    try:
        data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise LayerError(f"{host}: cannot read {manifest_path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise LayerError(f"{host}: malformed manifest {manifest_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise LayerError(f"{host}: malformed manifest {manifest_path}")
    unknown = set(data) - ALLOWED_KEYS
    if unknown:
        raise LayerError(
            f"{host}: unknown manifest fields in {manifest_path}: {', '.join(sorted(unknown))}"
        )
    raw_name = data.get("name", data.get("layer", directory_name or manifest_path.parent.name))
    if not isinstance(raw_name, str) or not raw_name:
        raise LayerError(f"{host}: manifest {manifest_path} needs a string name")
    name = _canonical_name(host, raw_name)
    if directory_name is not None:
        try:
            expected = (
                directory_name
                if directory_name.startswith(f"{host}-")
                else f"{host}-{directory_name}"
            )
        except TypeError:
            expected = directory_name
        if raw_name not in (directory_name, expected) or (
            name != directory_name and name != expected
        ):
            raise LayerError(
                f"{host}: layer directory {directory_name!r} names layer {name!r} in {manifest_path}"
            )
    description = data.get("description", "")
    if not isinstance(description, str):
        raise LayerError(f"{path_label(host, manifest_path)}: description must be a string")
    source_raw = data.get("source_dir", ".")
    source_dir = _resolve_relative(
        manifest_path.parent,
        source_raw,
        f"{host} layer {name} source_dir",
        repo,
    )
    payload_raw = data.get("payload", "payload.tsv")
    payload = _resolve_relative(
        source_dir,
        payload_raw,
        f"{host} layer {name} payload",
        repo,
    )
    packages_raw = data.get("packages")
    if packages_raw is None:
        packages_candidate = source_dir / "packages.txt"
        packages = packages_candidate.resolve()
    else:
        packages = _resolve_relative(
            source_dir,
            packages_raw,
            f"{host} layer {name} packages",
            repo,
        )
    if require_paths:
        if not payload.is_file():
            raise LayerError(f"{host}: layer {name} has no payload manifest: {payload}")
        if packages_raw is not None and not packages.is_file():
            raise LayerError(f"{host}: layer {name} has no package table: {packages}")
        if not source_dir.is_dir():
            raise LayerError(f"{host}: layer {name} source_dir is not a directory: {source_dir}")
    required = data.get("required", False)
    if not isinstance(required, bool):
        raise LayerError(f"{host}: layer {name} required must be true or false")
    capability = data.get("capability", data.get("probe", ""))
    if not isinstance(capability, str):
        raise LayerError(f"{host}: layer {name} capability must be a string")
    if capability and not capability.startswith("/"):
        raise LayerError(f"{host}: layer {name} capability must be an absolute path: {capability}")
    if required and not capability:
        raise LayerError(f"{host}: required layer {name} names no capability path")
    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        raise LayerError(f"{host}: layer {name} metadata must be a table")
    reload_raw = data.get(
        "reload_manager",
        manifest_metadata_bool(
            metadata, "EXTENSION_RELOAD_MANAGER", data, "extension_reload_manager"
        ),
    )
    if isinstance(reload_raw, str) and reload_raw in ("0", "1"):
        reload_manager = reload_raw == "1"
    elif isinstance(reload_raw, bool):
        reload_manager = reload_raw
    else:
        raise LayerError(f"{host}: layer {name} reload_manager must be true or false")
    restart_units = _unit_list(data, "restart_units", manifest_path)
    if not restart_units:
        restart_units = manifest_metadata_units(
            metadata, "EXTENSION_RESTART_UNITS", data, "extension_restart_units", manifest_path
        )
    reload_or_restart = _unit_list(data, "reload_or_restart_units", manifest_path)
    if not reload_or_restart:
        reload_or_restart = manifest_metadata_units(
            metadata,
            "EXTENSION_RELOAD_OR_RESTART_UNITS",
            data,
            "extension_reload_or_restart_units",
            manifest_path,
        )
    overlap = set(restart_units) & set(reload_or_restart)
    if overlap:
        raise LayerError(
            f"{host}: layer {name} lists units in both restart lists: {', '.join(sorted(overlap))}"
        )
    enable_units = _unit_list(data, "enable_units", manifest_path)
    enable_user_units = _unit_list(data, "enable_user_units", manifest_path)

    def bool_field(key: str) -> bool:
        raw = data.get(key, False)
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw in ("0", "1"):
            return raw == "1"
        raise LayerError(f"{host}: layer {name} {key} must be true or false")

    sysusers = bool_field("sysusers")
    tmpfiles = bool_field("tmpfiles")
    udev_reload = bool_field("udev_reload")
    closure = bool_field("closure")
    requires_raw = data.get("requires", data.get("dependencies", []))
    if not isinstance(requires_raw, list) or any(
        not isinstance(item, str) for item in requires_raw
    ):
        raise LayerError(f"{host}: layer {name} requires must be a list of layer names")
    requires = tuple(dict.fromkeys(requires_raw))
    return Layer(
        host=host,
        name=name,
        directory=manifest_path.parent,
        manifest=manifest_path,
        source_dir=source_dir,
        payload=payload,
        packages=packages if packages_raw is not None or packages.is_file() else None,
        description=description,
        required=required,
        capability=capability,
        reload_manager=reload_manager,
        restart_units=restart_units,
        reload_or_restart_units=reload_or_restart,
        enable_units=enable_units,
        enable_user_units=enable_user_units,
        sysusers=sysusers,
        tmpfiles=tmpfiles,
        udev_reload=udev_reload,
        closure=closure,
        requires=requires,
    )


def path_label(host: str, path: Path) -> str:
    return f"{host}: {path}"


def layers_dir_for(repo: Path, host: str, layers_dir: Path | None = None) -> Path:
    if layers_dir is not None:
        return layers_dir
    return repo / "units" / "hosts" / host / "state" / "sysext" / "layers"


def load_layers(
    repo: Path | None,
    host: str,
    *,
    layers_dir: Path | None = None,
    require_paths: bool = True,
) -> list[Layer]:
    if host not in HOSTS:
        raise LayerError(f"unknown host: {host}")
    base: Path
    if layers_dir is not None:
        base = layers_dir
    elif repo is not None:
        base = layers_dir_for(repo, host)
    else:
        raise LayerError("a repo or layers directory is required")
    layers: list[Layer] = []
    if base.is_dir():
        for child in sorted(base.iterdir(), key=lambda item: item.name):
            if not child.is_dir():
                continue
            manifest = child / "manifest.toml"
            if not manifest.is_file():
                continue
            layer = _parse_manifest(
                host,
                manifest,
                repo=repo,
                require_paths=require_paths,
                directory_name=child.name,
            )
            if any(existing.name == layer.name for existing in layers):
                raise LayerError(f"{host}: duplicate layer name: {layer.name}")
            layers.append(layer)
    if not layers and layers_dir is None and repo is not None:
        sysext = repo / "units" / "hosts" / host / "state" / "sysext"
        legacy_payload = sysext / "payload.tsv"
        if legacy_payload.is_file():
            packages = sysext / "packages.txt"
            layers.append(
                Layer(
                    host=host,
                    name=host,
                    directory=sysext,
                    manifest=sysext / "manifest.toml",
                    source_dir=sysext,
                    payload=legacy_payload,
                    packages=packages if packages.is_file() else None,
                    legacy=True,
                )
            )
    names = {layer.name for layer in layers}
    closure_layers = [layer.name for layer in layers if layer.closure]
    if len(closure_layers) > 1:
        raise LayerError(
            f"{host}: more than one closure layer: {', '.join(sorted(closure_layers))}"
        )
    dependency_names: dict[str, tuple[str, ...]] = {}
    for layer in layers:
        deps: list[str] = []
        for requirement in layer.requires:
            wanted = _canonical_name(host, requirement)
            if wanted not in names:
                raise LayerError(f"{host}: layer {layer.name} requires unknown layer {requirement}")
            if wanted == layer.name:
                raise LayerError(f"{host}: layer {layer.name} requires itself")
            deps.append(wanted)
        dependency_names[layer.name] = tuple(deps)
    ordered: list[Layer] = []
    remaining = list(layers)
    while remaining:
        ready = [
            layer
            for layer in remaining
            if all(
                dep not in {item.name for item in remaining} for dep in dependency_names[layer.name]
            )
        ]
        if not ready:
            cycle = ", ".join(sorted(item.name for item in remaining))
            raise LayerError(f"{host}: layer requirement cycle: {cycle}")
        chosen = ready[0]
        ordered.append(chosen)
        remaining.remove(chosen)
    return ordered


def select_layer(repo: Path, host: str, requested: str = "") -> Layer:
    layers = load_layers(repo, host)
    if not layers:
        raise LayerError(
            f"{host}: no sysext layers are defined under units/hosts/{host}/state/sysext/layers"
        )
    if not requested:
        if len(layers) != 1:
            names = ", ".join(layer.name for layer in layers)
            raise LayerError(f"{host}: --layer is required (layers: {names})")
        return layers[0]
    canonical = _canonical_name(host, requested)
    for layer in layers:
        if requested in (layer.name, layer.directory.name) or canonical == layer.name:
            return layer
    names = ", ".join(layer.name for layer in layers)
    raise LayerError(f"{host}: unknown layer {requested!r} (layers: {names})")


def _resolve_output(layer: Layer) -> str:
    values = {
        "LAYER_NAME": layer.name,
        "LAYER_ASSET": layer.asset,
        "LAYER_EXTENSION_RELEASE": layer.extension_release,
        "LAYER_RELEASE_TAG": layer.release_tag,
        "LAYER_DIR": str(layer.directory),
        "LAYER_MANIFEST": str(layer.manifest),
        "SOURCE_DIR": str(layer.source_dir),
        "PAYLOAD_MANIFEST": str(layer.payload),
        "PACKAGES_FILE": str(layer.packages) if layer.packages else "",
        "REQUIRED": "1" if layer.required else "0",
        "CAPABILITY": layer.capability,
        "RELOAD_MANAGER": "1" if layer.reload_manager else "0",
        "RESTART_UNITS": " ".join(layer.restart_units),
        "RELOAD_OR_RESTART_UNITS": " ".join(layer.reload_or_restart_units),
        "ENABLE_UNITS": " ".join(layer.enable_units),
        "ENABLE_USER_UNITS": " ".join(layer.enable_user_units),
        "SYSUSERS": "1" if layer.sysusers else "0",
        "TMPFILES": "1" if layer.tmpfiles else "0",
        "UDEV_RELOAD": "1" if layer.udev_reload else "0",
        "CLOSURE": "1" if layer.closure else "0",
        "LAYER_REQUIRES": " ".join(layer.requires),
    }
    return "".join(f"{key}={_quote(value)}\n" for key, value in values.items())


def _toml_string(value: str) -> str:
    return json.dumps(value)


def _toml_array(values: tuple[str, ...]) -> str:
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"


def write_config(host: str, layers: list[Layer], out: Path) -> None:
    lines = [
        "# Generated at image build from the host's sysext layer manifests; do not edit.",
        f"host = {_toml_string(host)}",
    ]
    if not layers:
        lines.append("layers = []")
    for layer in layers:
        lines.extend(
            [
                "",
                "[[layers]]",
                f"name = {_toml_string(layer.name)}",
                f"asset = {_toml_string(layer.asset)}",
                f"release = {_toml_string(layer.release_tag)}",
                f"extension_release = {_toml_string(layer.extension_release)}",
                f"required = {'true' if layer.required else 'false'}",
                f"capability = {_toml_string(layer.capability)}",
                f"enable_units = {_toml_array(layer.enable_units)}",
                f"enable_user_units = {_toml_array(layer.enable_user_units)}",
                f"sysusers = {'true' if layer.sysusers else 'false'}",
                f"tmpfiles = {'true' if layer.tmpfiles else 'false'}",
                f"udev_reload = {'true' if layer.udev_reload else 'false'}",
                f"closure = {'true' if layer.closure else 'false'}",
                f"restart_units = {_toml_array(layer.restart_units)}",
                f"reload_or_restart_units = {_toml_array(layer.reload_or_restart_units)}",
                f"reload_manager = {'true' if layer.reload_manager else 'false'}",
                f"requires = {_toml_array(layer.requires)}",
            ]
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _normpath(path: str) -> str:
    normalized = posixpath.normpath(path)
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    return normalized


def parse_payload_rows(manifest: Path) -> list[tuple[str, str]]:
    try:
        text = manifest.read_text(encoding="utf-8")
    except OSError as exc:
        raise LayerError(f"cannot read payload manifest {manifest}: {exc}") from exc
    rows: list[tuple[str, str]] = []
    for raw_line in text.split("\n"):
        line = raw_line.removesuffix("\r")
        if line.startswith("\t"):
            raise LayerError(f"malformed payload manifest: {manifest}")
        if re.fullmatch(r"\s*", line) or re.match(r"^\s*#", line):
            continue
        if line.count("\t") + 1 != 2:
            raise LayerError(f"malformed payload manifest: {manifest}")
        source, dest = line.split("\t", 1)
        if not source or not dest:
            raise LayerError(f"malformed payload manifest: {manifest}")
        if dest.endswith("/"):
            dest += source.rsplit("/", 1)[-1]
        rows.append((source, _normpath(dest)))
    return rows


def _validate_destination(dest: str, label: str) -> None:
    if dest == "/etc" or dest.startswith("/etc/"):
        raise LayerError(f"sysext-boundary: /etc is forbidden in a sysext layer: {dest} ({label})")
    if not (dest.startswith("/usr/") or dest.startswith("/opt/")):
        raise LayerError(f"sysext-boundary: the payload holds /usr and /opt only: {dest} ({label})")
    if any(part in (".", "..") for part in dest.split("/")):
        raise LayerError(f"sysext-boundary: unsafe payload path: {dest}")


def _generated_unit(filename: str) -> str | None:
    if "." not in filename:
        return None
    stem, kind = filename.rsplit(".", 1)
    if kind == "container":
        return f"{stem}.service"
    if kind in ("build", "image", "kube", "network", "pod", "volume"):
        return f"{stem}-{kind}.service"
    return None


def _copy_lines(text: str) -> list[str]:
    joined: list[str] = []
    buffer = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.lstrip().startswith("#"):
            continue
        if line.endswith("\\"):
            buffer += line[:-1] + " "
            continue
        joined.append(buffer + line)
        buffer = ""
    if buffer:
        joined.append(buffer)
    return joined


def _image_installed_paths(image: Path, repo: Path) -> tuple[set[str], list[str], list[str]]:
    try:
        text = image.read_text(encoding="utf-8")
    except OSError as exc:
        raise LayerError(f"cannot read image definition {image}: {exc}") from exc
    stage = -1
    rows: list[tuple[int, str, list[str]]] = []
    for line in _copy_lines(text):
        stripped = line.strip()
        if not stripped:
            continue
        match = re.match(r"(?i)^FROM(?:\s|$)", stripped)
        if match:
            stage += 1
            continue
        match = re.match(r"(?i)^(COPY|ADD)\s+(.*)$", stripped)
        if not match:
            continue
        tokens = [token.strip('"') for token in match.group(2).split()]
        if any(token.startswith("--from") for token in tokens):
            continue
        args = [token for token in tokens if token and not token.startswith("--")]
        if len(args) < 2:
            continue
        dest, sources = args[-1], args[:-1]
        rows.append((stage, dest, sources))
    last = max((row[0] for row in rows), default=-1)
    installed: set[str] = set()
    quadlets: list[str] = []
    bad_quadlets: list[str] = []
    for row_stage, dest, sources in rows:
        if row_stage != last:
            continue
        dest_norm = _normpath(dest)
        dirflag = dest.endswith("/")
        for source in sources:
            source_path = Path(source)
            if not source_path.is_absolute():
                source_path = repo / source
            if source_path.is_dir():
                for child in sorted(source_path.rglob("*")):
                    if not (child.is_file() or child.is_symlink()):
                        continue
                    rel = child.relative_to(source_path).as_posix()
                    base = dest_norm.rstrip("/")
                    target = f"{base}/{rel}" if base and base != "/" else f"/{rel}"
                    installed.add(_normpath(target))
            elif source_path.exists() or source_path.is_symlink():
                if dirflag:
                    target = f"{dest_norm.rstrip('/')}/{source_path.name}"
                elif dest_norm.endswith("/"):
                    target = f"{dest_norm}{source_path.name}"
                else:
                    target = dest_norm
                installed.add(_normpath(target))
            elif dirflag:
                installed.add(_normpath(f"{dest_norm.rstrip('/')}/{Path(source).name}"))
            else:
                installed.add(_normpath(dest_norm))
    for path in sorted(installed):
        if path.startswith("/etc/containers/systemd/") or path.startswith(
            "/run/containers/systemd/"
        ):
            bad_quadlets.append(path)
        if path.startswith(f"{QUADLETS}/"):
            rel = path[len(QUADLETS) + 1 :]
            if "/" in rel:
                continue
            unit = _generated_unit(rel)
            if unit is not None:
                quadlets.append(unit)
    return installed, quadlets, bad_quadlets


def _check_image_quadlets(
    installed: set[str], quadlets: list[str], bad: list[str], boundary: set[str]
) -> None:
    errors: list[str] = []
    for path in bad:
        errors.append(f"the image ships {path}, outside /usr: move it to a payload row")
    for unit in quadlets:
        if unit not in boundary:
            source = next(
                (
                    path
                    for path in sorted(installed)
                    if path.startswith(f"{QUADLETS}/")
                    and _generated_unit(posixpath.basename(path)) == unit
                ),
                unit,
            )
            errors.append(
                f"the image ships {source} ({unit}) in {QUADLETS} and it is not the boot path: "
                "move it to a payload row"
            )
    if errors:
        raise LayerError("sysext-boundary: " + "; ".join(errors))


def _read_boundary(path: Path | None) -> set[str]:
    if path is None:
        return set()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LayerError(f"no boundary list: {path}: {exc}") from exc
    return {line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}


def _check_rows_and_files(
    *,
    repo: Path,
    image: Path,
    boundary_path: Path | None,
    manifests: list[Path],
    host: str,
    payload_args: list[str],
    files_args: list[str],
    image_files_path: Path | None,
) -> int:
    installed, quadlets, bad_quadlets = _image_installed_paths(image, repo)
    if image_files_path is not None:
        try:
            for line in image_files_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    installed.add(_normpath(line))
        except OSError as exc:
            raise LayerError(f"cannot read image file list {image_files_path}: {exc}") from exc
    boundary = _read_boundary(boundary_path)
    _check_image_quadlets(installed, quadlets, bad_quadlets, boundary)
    installed_names = {posixpath.basename(path) for path in installed}

    # A staged payload directory is the complete tree for its layer: it
    # already carries that layer's authored rows plus pinned releases. Skip
    # the matching static manifest so checking the staged layer against the
    # host's other layers and image does not count its own rows twice.
    explicit_labels = {
        (spec.split("=", 1)[0] if "=" in spec else f"payload{index}")
        for index, spec in enumerate(payload_args, 1)
    } | {
        (spec.split("=", 1)[0] if "=" in spec else f"files{index}")
        for index, spec in enumerate(files_args, 1)
    }
    layer_rows: list[tuple[str, list[tuple[str, str]]]] = []
    if host:
        layer_objects = load_layers(repo, host)
        for layer in layer_objects:
            if layer.name in explicit_labels:
                continue
            rows = parse_payload_rows(layer.payload)
            layer_rows.append((layer.name, rows))
    for manifest in manifests:
        try:
            rows = parse_payload_rows(manifest)
        except LayerError:
            raise
        layer_rows.append((str(manifest), rows))

    owners: dict[str, str] = {}
    for label, rows in layer_rows:
        for _source, dest in rows:
            _validate_destination(dest, label)
            if dest in owners:
                raise LayerError(
                    f"sysext-boundary: collision: {dest} is shipped by both "
                    f"{owners[dest]} and {label}"
                )
            owners[dest] = label
            if dest in installed:
                raise LayerError(
                    f"sysext-boundary: {dest} is in the payload and in {image}: "
                    "drop it from the image first"
                )
            name = posixpath.basename(dest)
            if name in boundary:
                raise LayerError(
                    f"sysext-boundary: {name} is in the payload and in {boundary_path}: "
                    "the boot path cannot ride the extension"
                )
            if dest.startswith(f"{QUADLETS}/") and dest[len(QUADLETS) + 1 :].count("/") == 0:
                unit = _generated_unit(name)
                if unit is not None:
                    if unit in installed_names:
                        raise LayerError(
                            f"sysext-boundary: {name} generates {unit}, which the image "
                            "installs: drop it from the image first"
                        )
                    if unit in boundary:
                        raise LayerError(
                            f"sysext-boundary: {name} generates {unit}, which is in "
                            f"{boundary_path}: the boot path cannot ride the extension"
                        )

    def collect_dir(label: str, directory: Path) -> dict[str, str]:
        found: dict[str, str] = {}
        if not directory.is_dir():
            raise LayerError(f"sysext-boundary: no payload tree: {directory}")
        for child in sorted(directory.rglob("*")):
            if not (child.is_file() or child.is_symlink()):
                continue
            rel = "/" + child.relative_to(directory).as_posix()
            _validate_destination(rel, label)
            if rel in found:
                raise LayerError(f"sysext-boundary: collision within {label}: {rel} appears twice")
            found[rel] = label
        return found

    generated: list[tuple[str, dict[str, str]]] = []
    for index, spec in enumerate(payload_args, 1):
        if "=" in spec:
            label, raw_dir = spec.split("=", 1)
        else:
            label, raw_dir = f"payload{index}", spec
        generated.append((label, collect_dir(label, Path(raw_dir))))
    for index, spec in enumerate(files_args, 1):
        if "=" in spec:
            label, raw_file = spec.split("=", 1)
        else:
            label, raw_file = f"files{index}", spec
        path = Path(raw_file)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise LayerError(f"sysext-boundary: cannot read file list {path}: {exc}") from exc
        mapping: dict[str, str] = {}
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            dest = _normpath(line)
            _validate_destination(dest, label)
            mapping[dest] = label
        generated.append((label, mapping))

    for label, mapping in generated:
        for dest in mapping:
            if dest in owners:
                raise LayerError(
                    f"sysext-boundary: collision: {dest} is shipped by both "
                    f"{owners[dest]} and {label}"
                )
            if dest in installed:
                raise LayerError(
                    f"sysext-boundary: {dest} is in the payload and in the image: "
                    "drop it from the image first"
                )
            owners[dest] = label
    return 0


PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+~-]*$")


def _logical_lines(text: str) -> list[str]:
    lines: list[str] = []
    buffer = ""
    for raw in text.splitlines():
        if raw.lstrip().startswith("#"):
            continue
        line = raw.rstrip()
        if line.endswith("\\"):
            buffer += line[:-1] + " "
            continue
        lines.append((buffer + line).strip())
        buffer = ""
    if buffer.strip():
        lines.append(buffer.strip())
    return lines


def _image_package_names(image: Path) -> list[str]:
    try:
        text = image.read_text(encoding="utf-8")
    except OSError as exc:
        raise LayerError(f"cannot read image definition {image}: {exc}") from exc
    packages: set[str] = set()
    for line in _logical_lines(text):
        for command in line.split(";"):
            match = re.match(
                r"^\s*(?:RUN\s+)?dnf5\b(.*?)\binstall\b(.*)$",
                command,
            )
            if match is None:
                continue
            for token in match.group(2).split():
                token = token.strip("'\"")
                if token and not token.startswith("-") and PACKAGE_NAME_RE.fullmatch(token):
                    packages.add(token)
    return sorted(packages)


def _cmd_image_packages(args: argparse.Namespace) -> int:
    for name in _image_package_names(Path(args.image)):
        print(name)
    return 0


def _cmd_closure(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    layers = load_layers(repo, args.host)
    closure = [layer.name for layer in layers if layer.closure]
    print(closure[0] if closure else "")
    return 0


def _cmd_resolve(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    layer = select_layer(repo, args.host, args.layer)
    sys.stdout.write(_resolve_output(layer))
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    host = args.host
    repo: Path | None = None
    layers_dir: Path | None = None
    if args.layers_dir:
        layers_dir = Path(args.layers_dir).resolve()
    elif args.repo:
        repo = Path(args.repo).resolve()
    else:
        repo = Path.cwd().resolve()
    layers = load_layers(
        repo,
        host,
        layers_dir=layers_dir,
        require_paths=args.require_paths,
    )
    write_config(host, layers, Path(args.out))
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    image = Path(args.image)
    boundary = Path(args.boundary) if args.boundary else None
    manifests = [Path(path) for path in args.manifest]
    image_files = Path(args.image_files) if args.image_files else None
    if args.layer:
        if not args.host:
            raise LayerError("--layer needs --host")
        select_layer(repo, args.host, args.layer)
    try:
        return _check_rows_and_files(
            repo=repo,
            image=image,
            boundary_path=boundary,
            manifests=manifests,
            host=args.host,
            payload_args=args.payload,
            files_args=args.files,
            image_files_path=image_files,
        )
    except LayerError as exc:
        message = str(exc)
        if not message.startswith("sysext-boundary:"):
            message = f"sysext-boundary: {message}"
        print(message, file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sysext-layer")
    sub = parser.add_subparsers(dest="command", required=True)
    resolve = sub.add_parser("resolve")
    resolve.add_argument("--repo")
    resolve.add_argument("--host", required=True)
    resolve.add_argument("--layer", default="")
    config = sub.add_parser("config")
    config.add_argument("--repo")
    config.add_argument("--host", required=True)
    config.add_argument("--layers-dir")
    config.add_argument("--out", required=True)
    config.add_argument("--require-paths", action="store_true")
    image_packages = sub.add_parser("image-packages")
    image_packages.add_argument("--image", required=True)
    closure = sub.add_parser("closure")
    closure.add_argument("--repo")
    closure.add_argument("--host", required=True)
    check = sub.add_parser("check")
    check.add_argument("--repo")
    check.add_argument("--host", default="")
    check.add_argument("--layer", default="")
    check.add_argument("--image", required=True)
    check.add_argument("--boundary")
    check.add_argument("--manifest", action="append", default=[])
    check.add_argument("--payload", action="append", default=[])
    check.add_argument("--files", action="append", default=[])
    check.add_argument("--image-files")
    args = parser.parse_args(argv)
    try:
        if args.command == "resolve":
            return _cmd_resolve(args)
        if args.command == "config":
            return _cmd_config(args)
        if args.command == "image-packages":
            return _cmd_image_packages(args)
        if args.command == "closure":
            return _cmd_closure(args)
        return _cmd_check(args)
    except LayerError as exc:
        print(f"sysext-layer: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
