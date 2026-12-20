"""Install the pinned zjstatus Zellij wasm plugin and grant its permission block."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .common import cache_dir, data_dir, digest_file, home, log, state_dir, uname_s

NAME = "zjstatus"
VERSION = "0.25.0"
SHA256 = "282ceab219e56e1908c9fac33907241fe6c3e1ef7d85faab3e5f438cef87b8fe"
PERMISSIONS = ["ChangeApplicationState", "ReadApplicationState", "RunCommands"]


def _paths() -> tuple[Path, Path, Path | None, Path | None]:
    plugin_override = os.environ.get("ZJSTATUS_PLUGIN_DIR") or None
    cache_override = os.environ.get("ZJSTATUS_CACHE_FILE") or None
    if uname_s() == "Darwin":
        support = home() / "Library" / "Application Support"
        caches = home() / "Library" / "Caches"
        plugin_default = support / "org.Zellij-Contributors.Zellij" / "plugins"
        cache_default = caches / "org.Zellij-Contributors.Zellij" / "permissions.kdl"
        plugin = Path(plugin_override) if plugin_override else plugin_default
        cache = Path(cache_override) if cache_override else cache_default
        legacy_plugin = None if plugin_override else support / "Zellij" / "plugins"
        legacy_cache = None if cache_override else caches / "Zellij" / "permissions.kdl"
        return plugin, cache, legacy_plugin, legacy_cache
    plugin_default = data_dir() / "zellij" / "plugins"
    cache_default = cache_dir() / "zellij" / "permissions.kdl"
    return (
        Path(plugin_override) if plugin_override else plugin_default,
        Path(cache_override) if cache_override else cache_default,
        None,
        None,
    )


def _kdl_block(name: str, permissions: list[str]) -> str:
    lines = [f"{name} {{"]
    for permission in permissions:
        lines.append(f"    {permission}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _grant(cache: Path, name: str, permissions: list[str]) -> None:
    cache.parent.mkdir(parents=True, exist_ok=True)
    retained: list[str] = []
    if cache.is_file():
        skip = False
        for line in cache.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True):
            if re.match(rf"^\s*{re.escape(name)}\s*\{{", line):
                skip = True
                continue
            if skip:
                if re.match(r"^\s*\}\s*$", line):
                    skip = False
                continue
            retained.append(line)
    text = "".join(retained)
    if text and not text.endswith("\n"):
        text += "\n"
    if text:
        text += "\n"
    text += _kdl_block(name, permissions)
    temporary = cache.with_name(cache.name + f".tmp.{os.getpid()}")
    temporary.write_text(text, encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, cache)


def zjstatus_main(argv: list[str] | None = None) -> int:
    del argv
    base = os.environ.get(
        "ZJSTATUS_BASE_URL",
        f"https://github.com/dj95/zjstatus/releases/download/v{VERSION}",
    )
    expected = os.environ.get("ZJSTATUS_SHA256", SHA256)
    plugin_dir, cache, legacy_plugin, legacy_cache = _paths()
    dest = plugin_dir / f"{NAME}.wasm"
    stamp = state_dir() / "dotfiles" / f"{NAME}.stamp"
    installed = digest_file(dest) if dest.is_file() else ""
    matched = (
        installed == expected
        and stamp.is_file()
        and stamp.read_text(encoding="utf-8").strip() == f"{VERSION} {expected} {installed}"
    )
    if not matched:
        with tempfile.TemporaryDirectory(prefix=f"{NAME}.") as temporary:
            downloaded = Path(temporary) / f"{NAME}.wasm"
            curl = shutil.which("curl")
            result = (
                subprocess.run(
                    [
                        curl,
                        "-fsSL",
                        "--retry",
                        "3",
                        "--connect-timeout",
                        "10",
                        "-o",
                        str(downloaded),
                        f"{base}/{NAME}.wasm",
                    ],
                    capture_output=True,
                    check=False,
                )
                if curl
                else None
            )
            if result is None or result.returncode != 0:
                log("zjstatus", f"could not download {base}/{NAME}.wasm")
                return 1
            got = digest_file(downloaded)
            if got != expected:
                log(
                    "zjstatus",
                    f"checksum mismatch for {base}/{NAME}.wasm: expected {expected}, got {got}",
                )
                return 1
            dest.parent.mkdir(parents=True, exist_ok=True)
            stamp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(downloaded, dest)
            os.chmod(dest, 0o644)
            stamp.write_text(f"{VERSION} {expected} {got}\n", encoding="utf-8")
            log("zjstatus", f"installed {dest}")
            if legacy_plugin is not None:
                legacy_plugin.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(downloaded, legacy_plugin / f"{NAME}.wasm")
                os.chmod(legacy_plugin / f"{NAME}.wasm", 0o644)
    _grant(cache, NAME, PERMISSIONS)
    if legacy_cache is not None:
        _grant(legacy_cache, NAME, PERMISSIONS)
    return 0


if __name__ == "__main__":
    raise SystemExit(zjstatus_main(sys.argv[1:]))
