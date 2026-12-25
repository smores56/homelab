"""Seed the official self-updating OpenCode desktop install into the home prefix."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .common import data_dir, digest_file, home, log, run, uname_s

PREFIX = "opencode-desktop"
METADATA_URL = "https://opencode.ai/update/api/latest/desktop/opencode"
TARGET = "linux-x64-zst"
LEGACY_APPIMAGES = (
    "opencode-desktop-linux-x86_64.AppImage",
    "opencode-desktop-linux-arm64.AppImage",
)


def _unlink(path: Path) -> None:
    if path.is_file() or path.is_symlink():
        path.unlink(missing_ok=True)


def _remove_legacy(prefix: Path) -> None:
    """Clear known AppImage-era files before the first upstream install.

    Upstream refuses to overwrite unmanaged files or a non-empty install
    prefix without a valid install.json. Remove only those known legacy paths;
    the owner's ~/.local/bin/opencode CLI wrapper is deliberately left alone so
    upstream skips it.
    """
    for name in LEGACY_APPIMAGES:
        _unlink(prefix / name)
    _unlink(data_dir() / "applications" / "ai.opencode.desktop.desktop")
    for icon in (data_dir() / "icons" / "hicolor").glob("*/apps/opencode.png"):
        _unlink(icon)


def _curl(curl: str, url: str, output: Path, timeout: int) -> bool:
    result = subprocess.run(
        [
            curl,
            "-fsSL",
            "--retry",
            "3",
            "--connect-timeout",
            "10",
            "--max-time",
            str(timeout),
            "-o",
            str(output),
            url,
        ],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0 and output.is_file()


def _fetch_target(curl: str, root: Path) -> tuple[str, str] | None:
    metadata_path = root / "latest.json"
    if not _curl(curl, METADATA_URL, metadata_path, 60):
        return None
    try:
        data = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        return None
    targets = metadata.get("targets")
    if not isinstance(targets, dict):
        return None
    target = targets.get(TARGET)
    if not isinstance(target, dict):
        return None
    url = target.get("url")
    sha256 = target.get("sha256")
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    if not isinstance(sha256, str) or len(sha256) != 64:
        return None
    try:
        digest = bytes.fromhex(sha256)
    except ValueError:
        return None
    if len(digest) != 32:
        return None
    return url, sha256.lower()


def _has_registered_install(prefix: Path) -> bool:
    manifest_path = prefix / "install.json"
    if not manifest_path.is_file():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(manifest, dict) and manifest.get("xdg_registered") is True


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        print("usage: install-opencode-desktop.sh", file=sys.stderr)
        return 2
    if uname_s() != "Linux":
        return 0
    prefix = home() / ".local" / "opt" / PREFIX
    if _has_registered_install(prefix):
        # Once installed and registered, the app's own updater owns releases,
        # desktop entry, icons and deltas. Bootstrap only seeds the first
        # install and retries one that has not registered its desktop entry.
        return 0
    curl = shutil.which("curl")
    if not curl:
        log(PREFIX, "curl not found; cannot install OpenCode desktop")
        return 1
    with tempfile.TemporaryDirectory(prefix=f"{PREFIX}.") as temporary:
        root = Path(temporary)
        target = _fetch_target(curl, root)
        if target is None:
            log(PREFIX, f"could not read the release metadata at {METADATA_URL}")
            return 1
        archive_url, sha256 = target
        archive = root / "opencode-desktop-linux-x86_64.tar.zst"
        if not _curl(curl, archive_url, archive, 600):
            log(PREFIX, f"could not download {archive_url}")
            return 1
        if digest_file(archive) != sha256:
            log(PREFIX, f"checksum mismatch for {archive_url}")
            return 1
        extracted = root / "unpacked"
        extracted.mkdir()
        try:
            with tarfile.open(archive, "r:*") as tar:
                tar.extractall(extracted, filter="data")
        except (OSError, tarfile.TarError):
            log(PREFIX, "could not extract the OpenCode desktop archive")
            return 1
        binary = extracted / "bin" / "opencode"
        if binary.is_symlink() or not binary.is_file() or not os.access(binary, os.X_OK):
            log(PREFIX, "the OpenCode desktop archive has no executable bin/opencode")
            return 1
        _remove_legacy(prefix)
        result = run(
            [str(binary), "--install-linux", "--prefix", str(prefix)],
            capture=True,
        )
        detail = (result.stderr or result.stdout).strip()
        if result.returncode != 0:
            log(
                PREFIX,
                f"upstream installer failed: {detail}" if detail else "upstream installer failed",
            )
            return 1
        try:
            manifest = json.loads((prefix / "install.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            log(PREFIX, "the upstream installer did not write a valid install.json")
            return 1
        if not isinstance(manifest, dict) or manifest.get("xdg_registered") is not True:
            log(
                PREFIX,
                f"the upstream installer did not register the desktop entry: {detail}"
                if detail
                else "the upstream installer did not register the desktop entry",
            )
            return 1
    log(PREFIX, f"installed official OpenCode desktop at {prefix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
