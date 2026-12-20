"""Drop mise dotfile records left behind by a checkout at another path."""

from __future__ import annotations

import errno
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from .common import live_source_roots, log, state_dir, state_root

PREFIX = "dotfiles-state"
BLOCK_RE = re.compile(r"^\[\[(links|paths)\]\]\s*$")
TARGET_RE = re.compile(r'^target = "(.*)"$')
SOURCE_RE = re.compile(r'^source = "(.*)"$')
LINK_RE = re.compile(r'^link = "(.*)"$')


class _StateError(Exception):
    """An unreadable record or target: prune must not mutate anything."""


@dataclass(frozen=True)
class _Record:
    path: Path
    text: str
    source: str
    live: bool


def _toml_files(directory: Path) -> list[Path]:
    try:
        info = os.stat(directory)
    except OSError as error:
        if _missing(error):
            return []
        raise _StateError(f"cannot read {directory}: {error}") from error
    if not stat.S_ISDIR(info.st_mode):
        return []
    try:
        with os.scandir(directory) as entries:
            return sorted(
                Path(entry.path)
                for entry in entries
                if entry.name.endswith(".toml") and entry.is_file()
            )
    except OSError as error:
        raise _StateError(f"cannot read {directory}: {error}") from error


def _record_files(root: Path) -> list[Path]:
    files = _toml_files(root)
    files.extend(_toml_files(root / "groups"))
    return files


def _record_source(path: Path, root: Path, text: str) -> str:
    regex = LINK_RE if path.parent == root / "groups" else SOURCE_RE
    for line in text.splitlines():
        match = regex.match(line)
        if match:
            return match.group(1)
    return ""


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


def _canonical_source(source: str, engine_root: Path) -> Path:
    path = Path(source)
    if not path.is_absolute():
        path = engine_root / path
    return path.resolve(strict=False)


def _is_live_source(canonical: Path, roots: tuple[Path, ...]) -> bool:
    return any(canonical == root or canonical.is_relative_to(root) for root in roots)


def _read_records(state: Path, roots: tuple[Path, ...], engine_root: Path) -> list[_Record]:
    files = _record_files(state)
    records: list[_Record] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise _StateError(f"cannot read {path}: {error}") from error
        source = _record_source(path, state, text)
        if not source:
            records.append(_Record(path, text, source, False))
            continue
        try:
            canonical = _canonical_source(source, engine_root)
        except (OSError, RuntimeError) as error:
            raise _StateError(f"cannot resolve {path}: {error}") from error
        records.append(_Record(path, text, source, _is_live_source(canonical, roots)))
    return records


def _missing(error: OSError) -> bool:
    return isinstance(error, (FileNotFoundError, NotADirectoryError)) or error.errno in {
        errno.ENOENT,
        errno.ENOTDIR,
    }


def _probe_target(target: str) -> str:
    """Return exists/dangling/absent, or fail closed when the path is unreadable."""
    candidate = Path(target)
    try:
        info = os.lstat(candidate)
    except OSError as error:
        if _missing(error):
            return "absent"
        raise _StateError(f"cannot inspect target {target}: {error}") from error
    if not stat.S_ISLNK(info.st_mode):
        return "exists"
    try:
        os.stat(candidate)
    except OSError as error:
        if _missing(error):
            return "dangling"
        raise _StateError(f"cannot inspect target {target}: {error}") from error
    return "exists"


def main(argv: list[str] | None = None) -> int:
    del argv
    engine_root = state_root()
    state = state_dir() / "mise" / "dotfiles"
    try:
        roots = live_source_roots()
        records = _read_records(state, roots, engine_root)
    except (_StateError, OSError, RuntimeError) as error:
        log(PREFIX, str(error))
        return 1
    foreign = [record for record in records if record.source and not record.live]
    if not foreign:
        return 0

    live: set[str] = set()
    for record in records:
        if record.source and record.live:
            live.update(_targets(record.text))
    if not live:
        return 0

    claimed: set[str] = set(live)
    for record in records:
        if not record.source:
            claimed.update(_targets(record.text))

    dangling: set[str] = set()
    absent: set[str] = set()
    try:
        stale_targets = {target for record in foreign for target in _targets(record.text)}
        for target in stale_targets:
            status = _probe_target(target)
            if status == "dangling":
                dangling.add(target)
            elif status == "absent":
                absent.add(target)
    except _StateError as error:
        log(PREFIX, str(error))
        return 1

    dead = live | dangling | absent
    changed = 0
    for record in foreign:
        status, rewritten = _drop_twins(record.text, dead)
        if status == "pruned":
            record.path.write_text(rewritten, encoding="utf-8")
            changed += 1
        elif status == "empty":
            record.path.unlink()
            changed += 1

    for target in dangling:
        if target in claimed:
            continue
        Path(target).unlink(missing_ok=True)

    if changed:
        log(PREFIX, f"updated {changed} state file(s) from another checkout path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
