"""Repo-wide home-layout drift check.

Scans machine and user runtime/config files for absolute path literals whose
root is a home-shaped path component. A literal whose root is not HOME_ROOT is
reported as ``path:line: expected ... actual ...``. Native sysusers user rows
and tmpfiles home rows cannot import Python, so they are parsed and compared
against ``home(account)`` instead.

Excluded from the literal scan: documentation and runbooks (``*.md`` and
``docs/``), test and fixture trees (any ``tests/`` or ``fixtures/`` path part),
and generated/dependency directories. Comments are documentation too and are
skipped.
"""

from __future__ import annotations

import os
import re
import shlex
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

from ._checks import resolve_repo
from .home_layout import HOME_ROOT, home

_PRINCIPALS_SYSUSERS = "units/materia/state/components/principals/principals.conf"
_PRINCIPALS_TMPFILES = "units/materia/state/components/principals/homes.conf"
_SKIP_DIRS = frozenset(
    {
        ".git",
        ".worktrees",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".terraform",
        ".cache",
        "node_modules",
        "dist",
        "build",
        "tests",
        "fixtures",
        "docs",
    }
)
_SKIP_SUFFIXES = frozenset({".md"})
_HOME_PATH = re.compile(
    r"(?<![\w/])(?P<root>/(?:[A-Za-z0-9._-]+/)?home)"
    r"(?P<rest>/[A-Za-z0-9._@%+={}$-]+(?:/[A-Za-z0-9._@%+={}$-]+)*)(?=$|/|[^\w-])"
)


def _iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in _SKIP_DIRS)
        current = Path(dirpath)
        for name in sorted(filenames):
            if Path(name).suffix in _SKIP_SUFFIXES:
                continue
            path = current / name
            if path.is_symlink() or not path.is_file():
                continue
            yield path


def _read_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _literal_findings(relative: str, text: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for match in _HOME_PATH.finditer(line):
            root = match.group("root")
            if root == HOME_ROOT:
                continue
            literal = match.group(0).rstrip("/")
            findings.append(
                f"{relative}:{lineno}: expected home root {HOME_ROOT} actual {root} ({literal})"
            )
    return findings


def _sysusers_findings(relative: str, text: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError:
            continue
        if len(tokens) < 6 or tokens[0] != "u":
            continue
        user = tokens[1]
        actual = tokens[-2]
        try:
            expected = home(user)
        except ValueError:
            findings.append(f"{relative}:{lineno}: expected a valid account name actual {user!r}")
            continue
        if actual != expected:
            findings.append(f"{relative}:{lineno}: expected {expected} actual {actual}")
    return findings


def _tmpfiles_findings(relative: str, text: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError:
            continue
        if len(tokens) < 5 or tokens[0] != "d":
            continue
        path = tokens[1]
        owner = tokens[3]
        if _HOME_PATH.match(path) is None:
            continue
        try:
            expected = home(owner)
        except ValueError:
            continue
        if path != expected and not path.startswith(expected + "/"):
            findings.append(f"{relative}:{lineno}: expected {expected} actual {path}")
    return findings


def home_layout_findings(root: Path) -> list[str]:
    """Return every home-layout finding under one repository root."""
    repo = root.resolve()
    findings: list[str] = []
    for path in _iter_files(repo):
        relative = path.relative_to(repo).as_posix()
        text = _read_text(path)
        if text is None:
            continue
        findings.extend(_literal_findings(relative, text))
        if path.suffix == ".conf" and path.parent.name == "sysusers.d":
            findings.extend(_sysusers_findings(relative, text))
        elif path.suffix == ".conf" and path.parent.name == "tmpfiles.d":
            findings.extend(_tmpfiles_findings(relative, text))
        elif relative == _PRINCIPALS_SYSUSERS:
            findings.extend(_sysusers_findings(relative, text))
        elif relative == _PRINCIPALS_TMPFILES:
            findings.extend(_tmpfiles_findings(relative, text))
    return sorted(findings)


def _command(args: list[str]) -> int:
    root: Path | None = None
    index = 0
    while index < len(args):
        argument = args[index]
        if argument in {"-h", "--help"}:
            print("usage: homelab-tooling check-home-layout [--root DIR]")
            return 0
        if argument == "--root":
            if index + 1 >= len(args):
                print("check-home-layout: --root needs a value", file=sys.stderr)
                return 2
            root = Path(args[index + 1])
            index += 2
            continue
        print(f"check-home-layout: unknown argument: {argument}", file=sys.stderr)
        return 2
    if root is not None:
        repo = root.resolve()
    else:
        repo = resolve_repo()
    if not repo.is_dir():
        print(f"check-home-layout: no such repository: {repo}", file=sys.stderr)
        return 2
    findings = home_layout_findings(repo)
    if findings:
        for finding in findings:
            print(finding, file=sys.stderr)
        print(f"check-home-layout: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("check-home-layout: home layout matches the shared definition")
    return 0


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-home-layout": _command}
