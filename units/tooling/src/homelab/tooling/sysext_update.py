"""Fetch, verify and merge this host's runtime extension.

The timer path fetches the published release, checks its sha256, verifies the
extension-release matches this host's os-release, installs it beside the
previous image and forces a signed-only merge. The ``--boot`` path fetches
nothing and refreshes what is already on disk.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from ._common import env_default, run

PROG = "sysext-update"
SHA_RE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")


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


def _check_checksum(work: Path, asset_name: str) -> tuple[bool, str]:
    checksum_file = work / f"{asset_name}.sha256"
    try:
        lines = [line for line in checksum_file.read_text(encoding="utf-8").splitlines() if line]
    except OSError:
        return False, ""
    if not lines:
        return False, ""
    want = lines[0].split(" ")[0]
    for line in lines:
        match = SHA_RE.match(line)
        if match is None:
            return False, want
        digest, filename = match.groups()
        candidate = work / filename
        if not candidate.is_file() or _sha256(candidate) != digest.lower():
            return False, want
    return True, want


def _check_release(
    image: Path,
    *,
    work: Path,
    name: str,
    host_id: str,
    host_version: str,
) -> tuple[bool, str]:
    try:
        mount_dir = Path(tempfile.mkdtemp(prefix="root.", dir=work))
    except OSError:
        return False, ""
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
        return False, ""
    release = mount_dir / "usr/lib/extension-release.d" / f"extension-release.{name}"
    target_id = ""
    target_version = ""
    try:
        content = release.read_text(encoding="utf-8")
    except OSError:
        content = ""
    for line in content.splitlines():
        if line.startswith("ID="):
            target_id = line[len("ID=") :]
        elif line.startswith("VERSION_ID="):
            target_version = line[len("VERSION_ID=") :]
    run(["umount", str(mount_dir)], capture=True)
    try:
        mount_dir.rmdir()
    except OSError:
        pass
    if not target_id or not target_version:
        _warn(f"the release carries no ID/VERSION_ID for {name}: refusing {image}")
        return False, ""
    if target_id != host_id or target_version != host_version:
        _warn(
            f"release-moved: the release targets {target_id} {target_version} "
            f"and this host runs {host_id} {host_version}; refusing {image}"
        )
        return False, ""
    return True, target_version


def _probe_plane(plane_root: str, name: str, release_version: str) -> bool:
    release = Path(f"{plane_root}/usr/lib/extension-release.d/extension-release.{name}")
    if not release.is_file() or not os.access(release, os.R_OK):
        _warn(f"the merge did not land {release}")
        return False
    merged = ""
    try:
        for line in release.read_text(encoding="utf-8").splitlines():
            if line.startswith("VERSION_ID="):
                merged = line[len("VERSION_ID=") :]
    except OSError:
        merged = ""
    expected = release_version or merged
    if not merged or merged != expected:
        _warn(f"the merged plane is version '{merged}', not '{expected}'")
        return False
    return True


def _merge_now() -> bool:
    proc = run(
        ["systemd-sysext", "refresh", "--always-refresh=yes", "--image-policy=root=signed"],
        capture=False,
    )
    return proc.returncode == 0


def _main(argv: list[str]) -> int:
    name = os.environ.get("SYSEXT_NAME")
    if not name:
        print(f"{PROG}: SYSEXT_NAME is unset", file=sys.stderr)
        return 1
    repo = os.environ.get("SYSEXT_REPO")
    if not repo:
        print(f"{PROG}: SYSEXT_REPO is unset", file=sys.stderr)
        return 1
    directory = Path(env_default("SYSEXT_DIR", "/var/lib/extensions"))
    asset = f"{name}.sysext.raw"
    installed = directory / asset
    base = f"https://github.com/{repo}/releases/download/sysext-{name}-latest"
    plane_root = env_default("SYSEXT_PLANE_ROOT", "")
    release_version = ""

    boot = False
    for arg in argv:
        if arg == "--boot":
            boot = True
        else:
            print(f"usage: {PROG} [--boot]", file=sys.stderr)
            return 2

    shadow_dirs = env_default(
        "SYSEXT_SHADOW_DIRS",
        "/etc/extensions /run/extensions /usr/local/lib/extensions /usr/lib/extensions",
    ).split()
    for shadow in shadow_dirs:
        if (Path(shadow) / asset).is_file():
            _warn(
                f"{shadow}/{asset} shadows {installed}; remove it and re-run: "
                "systemd-sysext merges the earlier directory first"
            )
            return 1

    merged = ""
    if boot:
        probe = installed.is_file()
        if not _merge_now():
            return 1
        if probe and not _probe_plane(plane_root, name, release_version):
            return 1
        merged = f"boot: refreshed {installed}"
        _say(merged)
        return 0

    tmp_parent = env_default("TMPDIR", "/var/tmp")
    try:
        work = Path(tempfile.mkdtemp(prefix="sysext.", dir=tmp_parent))
    except OSError as error:
        print(f"{PROG}: {error}", file=sys.stderr)
        return 1
    try:
        for url_path, destination in (
            (f"{base}/{asset}", work / asset),
            (f"{base}/{asset}.sha256", work / f"{asset}.sha256"),
        ):
            fetched = run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--connect-timeout",
                    "10",
                    "--max-time",
                    "600" if url_path == f"{base}/{asset}" else "60",
                    "-o",
                    str(destination),
                    url_path,
                ],
                capture=False,
            )
            if fetched.returncode != 0:
                return fetched.returncode

        checksum_ok, want = _check_checksum(work, asset)
        if not checksum_ok:
            return 1

        if installed.is_file() and _sha256(installed) == want:
            _say(f"already at {want}")
        else:
            host = _host_release()
            ok, target_version = _check_release(
                work / asset,
                work=work,
                name=name,
                host_id=host.get("ID", ""),
                host_version=host.get("VERSION_ID", ""),
            )
            if not ok:
                return 1
            release_version = target_version
            try:
                directory.mkdir(parents=True, exist_ok=True)
                os.chmod(directory, 0o755)
                if installed.is_file():
                    shutil.copy2(installed, directory / f"{asset}.prev")
                new_path = directory / f"{asset}.new"
                shutil.copyfile(work / asset, new_path)
                os.chmod(new_path, 0o644)
                os.replace(new_path, installed)
            except OSError as error:
                print(f"{PROG}: {error}", file=sys.stderr)
                return 1
            if not _merge_now():
                return 1
            if not _probe_plane(plane_root, name, release_version):
                return 1
        merged = f"merged {want}"
        _say(merged)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def command(argv: list[str]) -> int:
    return _main(argv)


COMMANDS = {"sysext-update": command}
