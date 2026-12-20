"""Shared output and repository helpers for tooling checks."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path


class Checker:
    """The counting ok/fail report every check command prints."""

    def __init__(self) -> None:
        self.checks = 0
        self.problems = 0

    def ok(self, what: str) -> None:
        self.checks += 1
        print(f"ok   {what}")

    def fail(self, what: str, why: str | None = None) -> None:
        self.checks += 1
        self.problems += 1
        if why:
            print(f"FAIL {what}: {why}", file=sys.stderr)
        else:
            print(f"FAIL {what}", file=sys.stderr)

    def summary(self) -> int:
        print(f"\n{self.checks} checks, {self.problems} problems")
        return 0 if self.problems == 0 else 1


def git_toplevel() -> Path | None:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        return None
    return Path(proc.stdout.strip())


def resolve_repo(start: Path | None = None) -> Path:
    cwd = (start or Path.cwd()).resolve()
    proc = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return Path(proc.stdout.strip())
    return cwd


def tree_files(repo: Path) -> Iterator[Path]:
    """Every file on disk in repo, pruning only the repository's .git and .worktrees."""
    root = repo.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        if current == root:
            dirnames[:] = [name for name in dirnames if name not in {".git", ".worktrees"}]
        dirnames.sort()
        for name in sorted(filenames):
            yield current / name
