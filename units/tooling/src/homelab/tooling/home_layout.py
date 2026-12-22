"""The shared host home layout and its query/check command.

``HOME_ROOT`` and ``home(user)`` are the one definition of a host account's
home path. Python callers import ``home``; shell scripts and runbooks query
``homelab-tooling home-layout``. Native files whose syntax cannot evaluate
Python (sysusers/tmpfiles) stay hand-maintained and are compared against this
same definition by the checker.
"""

from __future__ import annotations

import pwd
import re
import sys
from collections.abc import Callable

from homelab.boot_helper._common import HOME_ROOT

_ACCOUNT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*\Z")
_USAGE = "usage: homelab-tooling home-layout <root|path USER|check USER...>"


def home(user: str) -> str:
    """Return the canonical home path for one account name."""
    if not isinstance(user, str) or _ACCOUNT_NAME.fullmatch(user) is None:
        raise ValueError(f"invalid account name: {user!r}")
    return f"{HOME_ROOT}/{user}"


def _usage() -> int:
    print(_USAGE, file=sys.stderr)
    return 2


def _check(args: list[str]) -> int:
    failures = 0
    for user in args:
        try:
            expected = home(user)
        except ValueError as error:
            print(f"home-layout: {error}", file=sys.stderr)
            return 2
        try:
            actual = pwd.getpwnam(user).pw_dir
        except KeyError:
            print(f"FAIL {user} expected={expected} actual=missing")
            failures += 1
            continue
        if actual == expected:
            print(f"ok {user} {actual}")
        else:
            print(f"FAIL {user} expected={expected} actual={actual}")
            failures += 1
    if failures:
        print(
            f"home-layout: {failures} of {len(args)} user home(s) differ from {HOME_ROOT}",
            file=sys.stderr,
        )
        return 1
    return 0


def _command(args: list[str]) -> int:
    if not args:
        return _usage()
    command, rest = args[0], args[1:]
    if command in {"-h", "--help"}:
        print(_USAGE)
        return 0
    if command == "root":
        if rest:
            return _usage()
        print(HOME_ROOT)
        return 0
    if command == "path":
        if len(rest) != 1:
            return _usage()
        try:
            print(home(rest[0]))
        except ValueError as error:
            print(f"home-layout: {error}", file=sys.stderr)
            return 2
        return 0
    if command == "check":
        if not rest:
            return _usage()
        return _check(rest)
    return _usage()


COMMANDS: dict[str, Callable[[list[str]], int]] = {"home-layout": _command}
