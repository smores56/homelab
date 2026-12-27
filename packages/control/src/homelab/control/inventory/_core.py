"""Shared helpers for the homelab tooling command modules.

The command modules stay thin: parsing and terminal output live beside each
command, while this module holds only the pieces every command needs -- the
error return shape, repository discovery, and the small shell-env reader used
for the repository's pins/facts files.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NoReturn


class ToolError(Exception):
    """A command refusal carrying the message and process exit status."""

    def __init__(self, message: str = "", code: int = 2) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def run_command(
    impl: Callable[[list[str]], int],
    argv: list[str],
) -> int:
    """Run one command implementation, printing a formatted refusal on failure."""

    try:
        return impl(argv)
    except ToolError as exc:
        if exc.message:
            print(exc.message, file=sys.stderr)
        return exc.code


def die(prefix: str, message: str, code: int = 2) -> NoReturn:
    raise ToolError(f"{prefix}: {message}", code)


def git_toplevel() -> Path | None:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    line = proc.stdout.strip()
    return Path(line) if line else None


def repo_root() -> Path:
    """Find the checkout this invocation belongs to.

    Commands used from a fixture checkout behave like the old scripts: the
    git top level wins. Otherwise walk up from the working directory, then
    fall back to the source tree the package was imported from.
    """

    git_root = git_toplevel()
    if git_root is not None:
        return git_root
    cwd = Path.cwd().resolve()
    for parent in (cwd, *cwd.parents):
        if (parent / "packages" / "control" / "pyproject.toml").is_file():
            return parent
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "packages" / "control" / "pyproject.toml").is_file():
            return parent
        if parent.name == "control" and parent.parent.name == "packages":
            return parent.parent.parent
    return cwd


def require_git_repo_root(prefix: str, message: str = "not a git checkout") -> Path:
    root = git_toplevel()
    if root is None:
        die(prefix, message, 2)
    return root


def glob_match(path: str, pattern: str) -> bool:
    """Match a path the way bash `case` does, with `/` not special."""

    return fnmatch.fnmatchcase(path, pattern)


_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def expand_variables(value: str, env: Mapping[str, str]) -> str:
    previous = None
    current = value
    for _ in range(10):
        if current == previous:
            break
        previous = current

        def replace(match: re.Match[str]) -> str:
            name = match.group(1) or match.group(2)
            return env.get(name, "")

        current = _VARIABLE.sub(replace, current)
    return current


def _parse_shell_value(raw: str, env: Mapping[str, str]) -> str:
    text = raw.lstrip()
    if text.startswith("'"):
        end = text.find("'", 1)
        if end == -1:
            raise ValueError("unterminated single quote")
        return text[1:end]
    if text.startswith('"'):
        out: list[str] = []
        index = 1
        while index < len(text):
            char = text[index]
            if char == "\\" and index + 1 < len(text):
                following = text[index + 1]
                if following in ('"', "\\", "$", "`"):
                    out.append(following)
                    index += 2
                    continue
            if char == '"':
                break
            out.append(char)
            index += 1
        return expand_variables("".join(out), env)
    # Unquoted shell value: a comment begins at an unquoted `#` that starts a
    # word, and surrounding whitespace is not part of the word.
    match = re.search(r"(^|\s)#", text)
    if match is not None:
        text = text[: match.start()]
    return expand_variables(text.strip(), env)


def load_shell_env(path: Path, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Read a KEY=VALUE env file with the expansion the build shells relied on."""

    values = dict(os.environ if base is None else base)
    text = path.read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[len("export ") :].lstrip()
        if "=" not in stripped:
            raise ValueError(f"{path}: not an assignment: {line.strip()}")
        name, raw = stripped.split("=", 1)
        name = name.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"{path}: invalid variable name: {name}")
        values[name] = _parse_shell_value(raw, values)
    return values
