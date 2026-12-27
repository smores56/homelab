"""CLI handler for the generated workspace model."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from homelab.control.inventory import workspace
from homelab.control.inventory._checks import resolve_repo


def _command(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-control workspace")
    sub = parser.add_subparsers(dest="command", required=True)
    sync = sub.add_parser("sync", help="regenerate workspace files or check drift")
    sync.add_argument("--repo", type=Path, default=None)
    sync.add_argument("--check", action="store_true")
    parsed = parser.parse_args(args)
    repo = resolve_repo(parsed.repo)
    try:
        if parsed.check:
            stale = workspace.drift(repo)
            if stale:
                for relative in stale:
                    print(f"workspace sync: stale generated file: {relative}", file=sys.stderr)
                print(
                    "workspace sync: run `mise run workspace:sync` to regenerate",
                    file=sys.stderr,
                )
                return 1
            model = workspace.load_model(repo)
            print(
                f"ok   workspace sync: {len(model.members)} member(s), "
                f"{len(model.build_contexts)} build context(s) up to date"
            )
            return 0
        changed = workspace.write_sync(repo)
        if not changed:
            print("workspace sync: generated files already up to date")
            return 0
        for relative in changed:
            print(f"workspace sync: updated {relative}")
    except workspace.WorkspaceError as exc:
        print(f"workspace: {exc}", file=sys.stderr)
        return 1
    return 0


COMMANDS = {"workspace": _command}
