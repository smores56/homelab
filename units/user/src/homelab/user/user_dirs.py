"""Install XDG user dirs, desktop bookmarks and private OpenCode stores."""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

from .common import config_root, home, log, state_root

PREFIX = "install-user-dirs"
MANAGED_BOOKMARKS = (
    ("HOME", "Home"),
    ("XDG_DOCUMENTS_DIR", "Documents"),
    ("XDG_DOWNLOAD_DIR", "Downloads"),
    ("XDG_PICTURES_DIR", "Pictures"),
    ("XDG_REPOS_DIR", "Repos"),
    ("XDG_SYNC_DIR", "Sync"),
)


def _parse_dirs(source: Path, home_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in source.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^(XDG_[A-Z][A-Z0-9_]*_DIR)=(.*)$", line)
        if not match:
            continue
        name, value = match.groups()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        value = value.replace("${HOME}", str(home_path)).replace("$HOME", str(home_path))
        values[name] = value
    return values


def _seed_bookmarks(
    bookmarks: Path,
    home_path: Path,
    values: dict[str, str],
    names: list[str],
) -> None:
    if bookmarks.is_symlink():
        log(PREFIX, f"{bookmarks} is a symlink; leaving it alone")
        return
    bookmarks.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for variable, label in MANAGED_BOOKMARKS:
        value = str(home_path) if variable == "HOME" else values.get(variable)
        if variable != "HOME":
            if variable not in names or not value:
                continue
        lines.append(f"file://{value} {label}")
    lines.append("trash:/// Trash")
    if bookmarks.is_file():
        for existing in bookmarks.read_text(encoding="utf-8", errors="replace").splitlines():
            if not existing:
                continue
            uri, _, label = existing.partition(" ")
            if not label:
                label = "Unnamed"
            if uri in {f"file://{home_path}", "trash:///"}:
                continue
            if f"XDG_{label}_DIR" in names:
                continue
            if any(
                uri == f"file://{values.get(variable, '')}" for variable, _ in MANAGED_BOOKMARKS[1:]
            ):
                continue
            lines.append(existing)
    text = "\n".join(lines) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix=f"{bookmarks.name}.", dir=bookmarks.parent)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(temporary, bookmarks)


def main(argv: list[str] | None = None) -> int:
    del argv
    root = state_root()
    source_dir = root / "common" / ".config"
    confdir = config_root()
    home_path = home()
    envs = os.environ.get("DOTFILES_ENVS") or os.environ.get("MISE_ENV", "")
    sync = "desktop-linux" in envs.split(",")
    for name in ("user-dirs.dirs", "user-dirs.conf"):
        destination = confdir / name
        source = source_dir / name
        if destination.is_symlink() and os.readlink(destination) == str(source):
            continue
        if destination.exists() or destination.is_symlink():
            destination.unlink()
            log(PREFIX, f"replaced the copy at {destination}")
    values = _parse_dirs(source_dir / "user-dirs.dirs", home_path)
    names = list(values)
    for name in names:
        value = values[name]
        if name == "XDG_SYNC_DIR" and not sync:
            continue
        if not value:
            continue
        directory = Path(value)
        if directory.is_symlink():
            continue
        if name == "XDG_SYNC_DIR":
            old_umask = os.umask(0o077)
            try:
                directory.mkdir(parents=True, exist_ok=True)
            finally:
                os.umask(old_umask)
            directory.chmod(0o700)
        else:
            directory.mkdir(parents=True, exist_ok=True)
    if sync:
        _seed_bookmarks(confdir / "gtk-3.0" / "bookmarks", home_path, values, names)
    old_umask = os.umask(0o077)
    try:
        for relative in (
            ".local/share/opencode",
            ".local/state/opencode",
            ".cache/opencode",
        ):
            directory = home_path / relative
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(0o700)
    finally:
        os.umask(old_umask)
    if (home_path / "Repos").is_symlink():
        log(
            PREFIX,
            f"{home_path / 'Repos'} is a symlink (~/Repos); migrate the tree it names, then remove the link",
        )
    if (home_path / "Sync").is_symlink():
        log(
            PREFIX,
            f"{home_path / 'Sync'} is a symlink (~/Sync); remove it once the file plane is migrated",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
