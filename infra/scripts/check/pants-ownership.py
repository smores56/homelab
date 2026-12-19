#!/usr/bin/env python3
"""Fail closed when a changed existing path has no Pants target owner.

The guard reads the same merge-base diff Pants does: tracked changes from the
merge-base to the working tree (with renames reported by destination) plus
untracked non-ignored files. Existing changed paths are checked against Pants's
own graph through `pants peek`; there is no second path table or whitelist.

A path that exists and is visible to Pants but has no owning target fails with
`unowned path: <path>` and exit status 1. Pants 2.32 cannot match deleted or
renamed-away paths to current owners, and cannot scan an absolute symlink such
as the laptop's Umbriel config; those are reported as fallback reasons on
stdout (`fallback: deleted path: ...`, `fallback: renamed-away path: ...`,
`fallback: pants-invisible path: ...`) with exit status 0 so the caller runs
the full suite instead of failing or running nothing.

Usage:
  infra/scripts/check/pants-ownership.py [--base REF] [--scope machine|user]
  infra/scripts/check/pants-ownership.py --paths-file FILE [--scope ...]

The machine guard owns every path outside `user/`; the user guard owns only
paths under `user/`.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

BATCH_SIZE = 100
SCOPE_MACHINE = "machine"
SCOPE_USER = "user"


def normalized(path: str) -> str:
    value = path.strip()
    while value.startswith("./"):
        value = value[2:]
    return value.rstrip("/") if value != "/" else value


def in_scope(path: str, scope: str) -> bool:
    if scope == SCOPE_USER:
        return path.startswith("user/")
    return not path.startswith("user/")


def git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=False,
    )


def merge_base(root: Path, base: str) -> str:
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip()
        if message:
            print(message, file=sys.stderr)
        print(f"pants-ownership: {base} has no merge base with HEAD", file=sys.stderr)
        raise SystemExit(1)
    return result.stdout.decode().strip()


def paths_from_file(path: Path) -> list[str]:
    values = []
    for line in path.read_text().splitlines():
        item = normalized(line)
        if item:
            values.append(item)
    return values


def classify_existing(
    root: Path,
    candidates: list[str],
    fallback: list[str],
    scope: str,
) -> tuple[list[str], list[str]]:
    """Split candidates into visible existing paths and filesystem fallbacks."""
    visible: set[str] = set()
    reasons = list(fallback)
    for raw in sorted(set(candidates)):
        path = normalized(raw)
        if not path or not in_scope(path, scope):
            continue
        full = root / path
        try:
            info = os.lstat(full)
        except FileNotFoundError:
            reasons.append(f"deleted path: {path}")
            continue
        except OSError as error:
            print(f"pants-ownership: cannot stat {path}: {error}", file=sys.stderr)
            raise SystemExit(1) from error
        if stat.S_ISLNK(info.st_mode):
            try:
                target = os.readlink(full)
            except OSError as error:
                print(f"pants-ownership: cannot readlink {path}: {error}", file=sys.stderr)
                raise SystemExit(1) from error
            if os.path.isabs(target):
                # Pants 2.32 cannot scan a symlink whose target is absolute.
                reasons.append(f"pants-invisible path: {path}")
                continue
            if not os.path.exists(full):
                reasons.append(f"pants-invisible path: {path}")
                continue
        if not (full.is_file() or stat.S_ISLNK(info.st_mode)):
            # Directories are not repository paths; only files are owned.
            continue
        visible.add(path)
    return sorted(visible), reasons


def git_changed(
    root: Path,
    base: str,
    scope: str,
) -> tuple[list[str], list[str]]:
    merge = merge_base(root, base)
    candidates: list[str] = []
    fallback: list[str] = []

    diff = git(root, "diff", "--name-status", "-z", "-M", merge)
    if diff.returncode != 0:
        print(diff.stderr.decode(errors="replace"), file=sys.stderr, end="")
        raise SystemExit(1)
    tokens = diff.stdout.decode(errors="surrogateescape").split("\0")
    index = 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if not status:
            continue
        kind = status[0]
        if kind in ("R", "C"):
            if index + 1 >= len(tokens):
                break
            source = normalized(tokens[index])
            destination = normalized(tokens[index + 1])
            index += 2
            if kind == "R" and in_scope(source, scope):
                fallback.append(f"renamed-away path: {source}")
            if destination:
                candidates.append(destination)
        else:
            if index >= len(tokens):
                break
            path = normalized(tokens[index])
            index += 1
            if not path:
                continue
            if kind == "D":
                if in_scope(path, scope):
                    fallback.append(f"deleted path: {path}")
            else:
                candidates.append(path)

    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if untracked.returncode != 0:
        print(untracked.stderr.decode(errors="replace"), file=sys.stderr, end="")
        raise SystemExit(1)
    for token in untracked.stdout.decode(errors="surrogateescape").split("\0"):
        path = normalized(token)
        if path and in_scope(path, scope):
            candidates.append(path)
    return classify_existing(root, candidates, fallback, scope)


def explicit_changed(root: Path, paths: list[str], scope: str) -> tuple[list[str], list[str]]:
    candidates: list[str] = []
    fallback: list[str] = []
    for raw in paths:
        path = normalized(raw)
        if not path or not in_scope(path, scope):
            continue
        if not os.path.lexists(root / path):
            fallback.append(f"deleted path: {path}")
            continue
        candidates.append(path)
    return classify_existing(root, candidates, fallback, scope)


def ensure_build(root: Path) -> None:
    if (root / "BUILD").is_file():
        return
    generator = root / "infra/scripts/pants-build.py"
    tags = root / "tests/tags.tsv"
    if not (generator.is_file() and tags.is_file()):
        return
    result = subprocess.run(
        [sys.executable, str(generator), "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr, end="")
        raise SystemExit(1)


def parse_peek(stdout: str) -> list[dict[str, object]]:
    text = stdout.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("[")
        if start < 0:
            raise
        data = json.loads(text[start:])
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def add_sources(targets: list[dict[str, object]], sources: set[str]) -> None:
    for target in targets:
        raw = target.get("sources")
        if isinstance(raw, list):
            for value in raw:
                if isinstance(value, str):
                    sources.add(normalized(value))
        elif isinstance(raw, str):
            sources.add(normalized(raw))
        single = target.get("source_raw")
        if isinstance(single, str):
            sources.add(normalized(single))


def run_peek(root: Path, paths: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["pants", "peek", *paths],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def is_unmatched_glob(result: subprocess.CompletedProcess[str]) -> bool:
    combined = f"{result.stdout}\n{result.stderr}"
    return "Unmatched glob" in combined or "Pants cannot find a file" in combined


def resolve_owners(
    root: Path,
    visible: list[str],
) -> tuple[set[str], list[str]]:
    """Resolve owned paths through `pants peek`; return sources and invisible paths."""
    ensure_build(root)
    sources: set[str] = set()
    invisible: list[str] = []
    for start in range(0, len(visible), BATCH_SIZE):
        batch = visible[start : start + BATCH_SIZE]
        result = run_peek(root, batch)
        if result.returncode == 0:
            try:
                add_sources(parse_peek(result.stdout), sources)
                continue
            except json.JSONDecodeError as error:
                print(f"pants-ownership: unreadable Pants peek output: {error}", file=sys.stderr)
                raise SystemExit(1) from error
        # A Pants-invisible path fails the whole batch; classify one by one so
        # the reason names the path and a configuration failure is not hidden.
        for path in batch:
            single = run_peek(root, [path])
            if single.returncode == 0:
                try:
                    add_sources(parse_peek(single.stdout), sources)
                except json.JSONDecodeError as error:
                    print(
                        f"pants-ownership: unreadable Pants peek output for {path}: {error}",
                        file=sys.stderr,
                    )
                    raise SystemExit(1) from error
            elif is_unmatched_glob(single):
                invisible.append(path)
            else:
                print(
                    f"pants-ownership: pants peek failed for {path}: "
                    f"{single.stderr.strip() or single.stdout.strip()}",
                    file=sys.stderr,
                )
                raise SystemExit(1)
    return sources, invisible


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--scope", choices=(SCOPE_MACHINE, SCOPE_USER), default=SCOPE_MACHINE)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--paths-file", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()

    if args.paths_file is not None:
        if not args.paths_file.is_file():
            print(f"pants-ownership: {args.paths_file} is not a file", file=sys.stderr)
            return 2
        visible, fallback = explicit_changed(root, paths_from_file(args.paths_file), args.scope)
    else:
        visible, fallback = git_changed(root, args.base, args.scope)

    sources, invisible = resolve_owners(root, visible)
    invisible_set = set(invisible)
    for path in invisible:
        fallback.append(f"pants-invisible path: {path}")

    unowned = sorted(path for path in visible if path not in sources and path not in invisible_set)
    if unowned:
        for path in unowned:
            print(f"unowned path: {path}", file=sys.stderr)
        return 1

    # Keep the first reason for each path in a stable order so the gate records
    # a deterministic explanation.
    seen: set[str] = set()
    for reason in sorted(fallback):
        if reason in seen:
            continue
        seen.add(reason)
        print(f"fallback: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
