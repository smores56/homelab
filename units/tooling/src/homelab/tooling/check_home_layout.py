"""Reject stale home-root literals and mismatched native home rows.

Runtime and config files may not name a home root other than ``HOME_ROOT`` or
repeat the central ``HOME_ROOT =`` assignment. Native sysusers/tmpfiles rows
cannot import Python, so their home fields are compared to ``home(user)``.
Docs, tests, fixtures, generated dirs and full-line ``#`` comments are skipped.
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

CENTRAL_MODULE = "units/boot-helper/src/homelab/boot_helper/_common.py"
_NATIVE_FILES = {
    "units/materia/state/components/principals/principals.conf.gotmpl": "u",
    "units/materia/state/components/principals/homes.conf.gotmpl": "dir",
}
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
_DIRECTORY_TYPES = frozenset({"d", "D", "v"})
# The backup services mount the state dataset here; it is not an account home.
_NON_ACCOUNT_HOME_ROOTS = frozenset({"/state/home"})
_HOME_PATH = re.compile(
    r"(?<![\w/])(?P<root>/(?:[A-Za-z0-9._-]+/)?home)"
    r"(?P<rest>/[A-Za-z0-9._@%+={}$-]+(?:/[A-Za-z0-9._@%+={}$-]+)*)?"
    r"(?=$|[^A-Za-z0-9._-])"
)


def _iter_files(repo: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = sorted(name for name in dirnames if name not in _SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix != ".md" and not path.is_symlink() and path.is_file():
                yield path


def _read_text(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return None if "\0" in text else text


def _native_kind(relative: str, path: Path) -> str | None:
    if path.suffix == ".conf" and path.parent.name == "sysusers.d":
        return "u"
    if path.suffix == ".conf" and path.parent.name == "tmpfiles.d":
        return "dir"
    return _NATIVE_FILES.get(relative)


def _native_findings(relative: str, kind: str, text: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError:
            continue
        if kind == "u":
            if len(tokens) < 5 or tokens[0] != "u":
                continue
            account, actual = tokens[1], tokens[4]
        else:
            if len(tokens) < 5 or tokens[0] not in _DIRECTORY_TYPES:
                continue
            actual, account = tokens[1], tokens[3]
            if _HOME_PATH.match(actual) is None:
                continue
        try:
            expected = home(account)
        except ValueError:
            continue
        if kind == "u":
            matches = actual == expected
        else:
            matches = actual == expected or actual.startswith(expected + "/")
        if not matches:
            findings.append(f"{relative}:{lineno}: expected {expected} actual {actual}")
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
        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith("#") or (
                relative == CENTRAL_MODULE and stripped.startswith("HOME_ROOT =")
            ):
                continue
            for match in _HOME_PATH.finditer(line):
                root_text = match.group("root")
                if root_text in _NON_ACCOUNT_HOME_ROOTS:
                    continue
                if root_text != HOME_ROOT:
                    literal = match.group(0).rstrip("/")
                    findings.append(
                        f"{relative}:{lineno}: expected home root {HOME_ROOT} "
                        f"actual {root_text} ({literal})"
                    )
                elif match.group("rest") is None:
                    findings.append(
                        f"{relative}:{lineno}: expected shared HOME_ROOT reference actual {root_text}"
                    )
        kind = _native_kind(relative, path)
        if kind is not None:
            findings.extend(_native_findings(relative, kind, text))
    return sorted(findings)


def _command(args: list[str]) -> int:
    if args:
        print("usage: homelab-tooling check-home-layout", file=sys.stderr)
        return 2
    findings = home_layout_findings(resolve_repo())
    if findings:
        for finding in findings:
            print(finding, file=sys.stderr)
        print(f"check-home-layout: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("check-home-layout: home layout matches the shared definition")
    return 0


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-home-layout": _command}
