"""Repo-wide home-layout drift check.

Scans machine and user runtime/config files for absolute path literals whose
root is a home-shaped path component. A literal whose root is not HOME_ROOT is
reported as ``path:line: expected ... actual ...``. Native sysusers user rows
and tmpfiles home rows cannot import Python, so they are parsed and compared
against ``home(account)`` instead.

Excluded from the literal scan: documentation and runbooks (``*.md`` and
``docs/``), test and fixture trees (any ``tests/`` or ``fixtures/`` path part),
generated/dependency directories, and the central layout module's own
``HOME_ROOT =`` assignment. Full-line ``#`` comments are documentation too and
are skipped.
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

CENTRAL_MODULE = "units/tooling/src/homelab/tooling/home_layout.py"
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
_DIRECTORY_TMPFILES_TYPES = frozenset({"d", "D", "v"})
# The backup services mount the state dataset here; it is not an account home.
_NON_ACCOUNT_HOME_ROOTS = frozenset({"/state/home"})
_HOME_PATH = re.compile(
    r"(?<![\w/])(?P<root>/(?:[A-Za-z0-9._-]+/)?home)"
    r"(?P<rest>/[A-Za-z0-9._@%+={}$-]+(?:/[A-Za-z0-9._@%+={}$-]+)*)?"
    r"(?=$|[^A-Za-z0-9._-])"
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


def _expected_home(user: str, home_root: str) -> str:
    canonical = home(user)
    if home_root == HOME_ROOT:
        return canonical
    prefix = "" if home_root == "/" else home_root.rstrip("/")
    return f"{prefix}/{canonical.removeprefix(HOME_ROOT + '/')}"


def _literal_findings(relative: str, text: str, home_root: str, *, central: bool) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if central and stripped.startswith("HOME_ROOT ="):
            continue
        for match in _HOME_PATH.finditer(line):
            root = match.group("root")
            rest = match.group("rest")
            if root in _NON_ACCOUNT_HOME_ROOTS:
                continue
            if root != home_root:
                literal = match.group(0).rstrip("/")
                findings.append(
                    f"{relative}:{lineno}: expected home root {home_root} actual {root} ({literal})"
                )
            elif rest is None:
                findings.append(
                    f"{relative}:{lineno}: expected shared HOME_ROOT reference actual {root}"
                )
    return findings


def _sysusers_findings(relative: str, text: str, home_root: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError:
            findings.append(f"{relative}:{lineno}: cannot parse native sysusers row")
            continue
        if len(tokens) < 5 or tokens[0] != "u":
            continue
        user = tokens[1]
        actual = tokens[4]
        try:
            expected = _expected_home(user, home_root)
        except ValueError:
            findings.append(f"{relative}:{lineno}: expected a valid account name actual {user!r}")
            continue
        if actual != expected:
            findings.append(f"{relative}:{lineno}: expected {expected} actual {actual}")
    return findings


def _tmpfiles_findings(relative: str, text: str, home_root: str) -> list[str]:
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError:
            findings.append(f"{relative}:{lineno}: cannot parse native tmpfiles row")
            continue
        if len(tokens) < 5 or tokens[0] not in _DIRECTORY_TMPFILES_TYPES:
            continue
        path = tokens[1]
        owner = tokens[3]
        if _HOME_PATH.match(path) is None:
            continue
        try:
            expected = _expected_home(owner, home_root)
        except ValueError:
            continue
        if path != expected and not path.startswith(expected + "/"):
            findings.append(f"{relative}:{lineno}: expected {expected} actual {path}")
    return findings


def home_layout_findings(root: Path, home_root: str = HOME_ROOT) -> list[str]:
    """Return every home-layout finding under one repository root."""
    repo = root.resolve()
    configured_root = home_root.rstrip("/") or "/"
    findings: list[str] = []
    for path in _iter_files(repo):
        relative = path.relative_to(repo).as_posix()
        text = _read_text(path)
        if text is None:
            continue
        findings.extend(
            _literal_findings(
                relative,
                text,
                configured_root,
                central=relative == CENTRAL_MODULE,
            )
        )
        if path.suffix == ".conf" and path.parent.name == "sysusers.d":
            findings.extend(_sysusers_findings(relative, text, configured_root))
        elif path.suffix == ".conf" and path.parent.name == "tmpfiles.d":
            findings.extend(_tmpfiles_findings(relative, text, configured_root))
        elif relative == _PRINCIPALS_SYSUSERS:
            findings.extend(_sysusers_findings(relative, text, configured_root))
        elif relative == _PRINCIPALS_TMPFILES:
            findings.extend(_tmpfiles_findings(relative, text, configured_root))
    return sorted(findings)


def _command(args: list[str]) -> int:
    root: Path | None = None
    home_root = HOME_ROOT
    index = 0
    while index < len(args):
        argument = args[index]
        if argument in {"-h", "--help"}:
            print("usage: homelab-tooling check-home-layout [--root DIR] [--home-root PATH]")
            return 0
        if argument in {"--root", "--home-root"}:
            if index + 1 >= len(args):
                print(f"check-home-layout: {argument} needs a value", file=sys.stderr)
                return 2
            value = args[index + 1]
            if argument == "--root":
                root = Path(value)
            else:
                if not value.startswith("/"):
                    print(
                        f"check-home-layout: --home-root must be absolute: {value}", file=sys.stderr
                    )
                    return 2
                home_root = value.rstrip("/") or "/"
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
    findings = home_layout_findings(repo, home_root)
    if findings:
        for finding in findings:
            print(finding, file=sys.stderr)
        print(f"check-home-layout: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("check-home-layout: home layout matches the shared definition")
    return 0


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-home-layout": _command}
