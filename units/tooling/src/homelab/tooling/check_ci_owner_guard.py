"""The owner guard for the code that decides what CI runs."""

from __future__ import annotations

import sys
from collections.abc import Callable


def _guarded(path: str) -> bool:
    if path.startswith(".github/workflows/") or path.startswith(".github/actions/"):
        return True
    if path in {"mise.toml", "mise.lock"}:
        return True
    if path.startswith("units/") and path.endswith("/mise.toml"):
        return True
    return path.startswith("units/tooling/src/homelab/tooling/")


def _command(args: list[str]) -> int:
    if len(args) != 2:
        print(
            "usage: check-ci-owner-guard <actor> <owner> < <changed paths>",
            file=sys.stderr,
        )
        return 2
    actor, owner = args
    status = 0
    for path in sys.stdin.read().splitlines():
        if not path:
            continue
        if not _guarded(path):
            continue
        if actor != owner:
            print(
                f"ci-owner-guard: {path} decides this check, and {actor} is not {owner}",
                file=sys.stderr,
            )
            status = 1
    return status


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-ci-owner-guard": _command}
