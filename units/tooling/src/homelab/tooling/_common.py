"""Small shared helpers for the migrated deploy and operator tooling."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path


class CliExit(Exception):
    """Stop a command early with an explicit process status."""

    def __init__(self, code: int = 1) -> None:
        super().__init__(code)
        self.code = code


def repo_root() -> Path:
    """The checkout root for the tooling source tree."""
    return Path(__file__).resolve().parents[5]


def env_default(name: str, default: str) -> str:
    """Read an environment knob with shell ``${VAR:-default}`` semantics."""
    value = os.environ.get(name)
    return value if value else default


def run(
    args: list[str],
    *,
    capture: bool = False,
    merge_stderr: bool = False,
    stdin_text: str | None = None,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    text: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run one subprocess, treating a missing binary like a shell 127."""
    try:
        if capture:
            return subprocess.run(
                args,
                input=stdin_text,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT if merge_stderr else subprocess.DEVNULL,
                text=text,
                cwd=cwd,
                env=env,
                check=False,
            )
        return subprocess.run(
            args,
            input=stdin_text,
            cwd=cwd,
            env=env,
            text=text,
            check=False,
        )
    except OSError as error:
        message = f"{args[0]}: {error}\n"
        if capture:
            return subprocess.CompletedProcess(args, 127, message, None if merge_stderr else "")
        print(message, end="", file=sys.stderr)
        return subprocess.CompletedProcess(args, 127, "", "")


def load_shell_env(path: Path) -> dict[str, str]:
    """Read simple KEY=VALUE assignments from a sourced host facts file."""
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        value = re.sub(
            r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)",
            lambda match: values.get(match.group(1) or match.group(2), ""),
            value,
        )
        values[key] = value
    return values


def bash_quote(value: str) -> str:
    """Approximate bash ``printf %q`` for dry-run command plans."""
    if not value:
        return "''"
    safe = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_@%+=:,./-")
    if all(char in safe for char in value):
        return value
    escaped: list[str] = []
    for char in value:
        if char in safe:
            escaped.append(char)
        else:
            escaped.append("\\" + char)
    return "".join(escaped)


def last_line(text: str) -> str:
    """The final line of captured command output, without a trailing newline."""
    if text.endswith("\n"):
        text = text[:-1]
    return text.rsplit("\n", 1)[-1]
