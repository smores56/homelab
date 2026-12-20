"""The image-owned login wrapper: merged compositor, or a login shell fallback.

The disk unlock is the only authentication, so a missing runtime extension never
adds a password prompt. greetd starts this wrapper directly, so mise's [env]
never reaches the compositor: put the dotfiles overrides and Flatpak's exported
desktop entries in the session environment here, before any app inherits it.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import TextIO

COMPOSITOR = "/usr/bin/start-umbriel"
FALLBACK_SHELL = "/bin/sh"
DEFAULT_DATA_DIRS = "/usr/local/share:/usr/share"


def session_data_dirs(env: Mapping[str, str]) -> str:
    """Expose the dotfiles overrides and Flatpak exports alongside the system dirs."""

    data_home = env.get("XDG_DATA_HOME") or f"{env.get('HOME', '')}/.local/share"
    data_dirs = env.get("XDG_DATA_DIRS") or DEFAULT_DATA_DIRS
    return (
        f"{data_home}:{data_home}/flatpak/exports/share:/var/lib/flatpak/exports/share:{data_dirs}"
    )


def _replace(file: str, argv: list[str], env: Mapping[str, str]) -> None:
    os.execvpe(file, argv, env)


def run(
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    compositor: str = COMPOSITOR,
    shell: str = FALLBACK_SHELL,
    executable: Callable[[str], bool] | None = None,
    exec_fn: Callable[[str, list[str], Mapping[str, str]], None] | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Export the session environment and exec the compositor or a login shell."""

    base_env = os.environ if env is None else env
    stream = sys.stderr if stderr is None else stderr
    is_executable = (lambda path: os.access(path, os.X_OK)) if executable is None else executable
    replace = _replace if exec_fn is None else exec_fn

    session_env = dict(base_env)
    session_env["XDG_DATA_DIRS"] = session_data_dirs(base_env)
    if is_executable(compositor):
        command = [compositor, *argv]
    else:
        print("umbriel is not installed; starting a login shell", file=stream)
        command = [shell, "-l"]

    try:
        replace(command[0], command, session_env)
    except OSError as error:
        print(f"start-session: {error}", file=stream)
        return 127
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
