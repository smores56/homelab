"""Fails unless every remote action reference is pinned to a full commit SHA."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

from homelab.control.inventory._checks import git_toplevel

USES = re.compile(r"^[ \t]*(?:-[ \t]*)?uses:[ \t]*(\S+)")
SHA = re.compile(r"[0-9a-f]{40}")


def _workflow_files(root: Path) -> list[Path]:
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    return [*sorted(workflows.glob("*.yml")), *sorted(workflows.glob("*.yaml"))]


def _action_files(root: Path) -> list[Path]:
    actions = root / ".github" / "actions"
    if not actions.is_dir():
        return []
    return [
        *sorted(actions.rglob("action.yml")),
        *sorted(actions.rglob("action.yaml")),
    ]


def _command(args: list[str]) -> int:
    del args
    root = git_toplevel()
    if root is None:
        return 1
    files = [*_workflow_files(root), *_action_files(root)]
    if not files:
        print("no workflow files under .github/workflows")
        return 0
    status = 0
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            match = USES.match(line)
            if match is None:
                continue
            value = match.group(1).replace('"', "").replace("'", "")
            if value.startswith(("./", "docker://")):
                continue
            ref = value.rsplit("@", 1)[-1] if "@" in value else value
            if SHA.fullmatch(ref) is None:
                print(
                    f"{relative}:{lineno}: action is not pinned to a full SHA: {value}",
                    file=sys.stderr,
                )
                status = 1
    if status != 0:
        print("pin every action to a 40-character commit SHA", file=sys.stderr)
        return 1
    print("all action references are SHA-pinned")
    return 0


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-action-pins": _command}
