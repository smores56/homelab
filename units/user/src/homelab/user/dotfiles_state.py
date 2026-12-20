"""Drop mise dotfile records left behind by a checkout at another path."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from .common import log, state_dir, state_root

PREFIX = "dotfiles-state"
BLOCK_RE = re.compile(r"^\[\[(links|paths)\]\]\s*$")
TARGET_RE = re.compile(r'^target = "(.*)"$')
SOURCE_RE = re.compile(r'^source = "(.*)"$')
LINK_RE = re.compile(r'^link = "(.*)"$')


def _record_files(root: Path) -> list[Path]:
    files: list[Path] = []
    if root.is_dir():
        files.extend(sorted(p for p in root.glob("*.toml") if p.is_file()))
        groups = root / "groups"
        if groups.is_dir():
            files.extend(sorted(p for p in groups.glob("*.toml") if p.is_file()))
    return files


def _record_source(path: Path, root: Path) -> tuple[str | None, str | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        return None, str(error)
    regex = LINK_RE if path.parent == root / "groups" else SOURCE_RE
    for line in text.splitlines():
        match = regex.match(line)
        if match:
            return match.group(1), None
    return "", None


def _targets(text: str) -> list[str]:
    values: list[str] = []
    for line in text.splitlines():
        match = TARGET_RE.match(line)
        if match:
            values.append(match.group(1))
    return values


def _drop_twins(text: str, dead: set[str]) -> tuple[str, str]:
    """Return (status, text): drop blocks whose target is dead.

    Status is ``keep`` when no block was dropped, ``pruned`` when a rewrite is
    needed, and ``empty`` when every block was dropped.
    """
    header: list[str] = []
    kept: list[str] = []
    block: list[str] | None = None
    dropped_any = False
    kept_any = False

    def flush() -> None:
        nonlocal block, dropped_any, kept_any
        if block is None:
            return
        if any(
            (match := TARGET_RE.match(line)) is not None and match.group(1) in dead
            for line in block
        ):
            dropped_any = True
        else:
            kept_any = True
            kept.extend(block)
        block = None

    for line in text.splitlines(keepends=True):
        if BLOCK_RE.match(line.rstrip("\n")):
            flush()
            block = [line]
            continue
        if block is not None:
            block.append(line)
        else:
            header.append(line)
    flush()
    if not dropped_any:
        return "keep", text
    if not kept_any:
        return "empty", ""
    return "pruned", "".join(header + kept)


def main(argv: list[str] | None = None) -> int:
    del argv
    root = state_root()
    state = state_dir() / "mise" / "dotfiles"
    if not state.is_dir():
        return 0
    files = _record_files(state)
    foreign = False
    sources: dict[Path, str] = {}
    for path in files:
        source, error = _record_source(path, state)
        if error is not None:
            log(PREFIX, f"cannot read {path}: {error}")
            return 1
        assert source is not None
        if source and not source.startswith(f"{root}/"):
            foreign = True
        sources[path] = source
    if not foreign:
        return 0

    live: set[str] = set()
    for path in files:
        source = sources[path]
        if not source.startswith(f"{root}/"):
            continue
        try:
            live.update(_targets(path.read_text(encoding="utf-8")))
        except OSError as error:
            log(PREFIX, f"cannot read {path}: {error}")
            return 1
    if not live:
        return 0

    dangling: set[str] = set()
    absent: set[str] = set()
    for path in files:
        source = sources[path]
        if not source or source.startswith(f"{root}/"):
            continue
        try:
            targets = _targets(path.read_text(encoding="utf-8"))
        except OSError as error:
            log(PREFIX, f"cannot read {path}: {error}")
            return 1
        for target in targets:
            candidate = Path(target)
            if candidate.is_symlink() and not candidate.exists():
                dangling.add(target)
            elif not candidate.exists() and not candidate.is_symlink():
                absent.add(target)

    dead = live | dangling | absent
    changed = 0
    for path in files:
        source = sources[path]
        if not source or source.startswith(f"{root}/"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            log(PREFIX, f"cannot read {path}: {error}")
            return 1
        status, rewritten = _drop_twins(text, dead)
        if status == "pruned":
            path.write_text(rewritten, encoding="utf-8")
            changed += 1
        elif status == "empty":
            path.unlink()
            changed += 1

    for target in dangling:
        if target in live:
            continue
        Path(target).unlink(missing_ok=True)

    if changed:
        log(PREFIX, f"updated {changed} state file(s) from another checkout path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
