"""CLI handler for the pure state renderer commands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from homelab.control.inventory._checks import resolve_repo
from homelab.control.render import state


def _command(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-control state")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("render", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--repo", type=Path, default=None)
        if name == "render":
            cmd.add_argument("--output", type=Path, required=True)
            cmd.add_argument("--image-digests", type=Path, default=None)
            cmd.add_argument("--require-digests", action="store_true")
        else:
            cmd.add_argument("--image-digests", type=Path, default=None)
    parsed = parser.parse_args(args)
    repo = resolve_repo(parsed.repo)
    try:
        digests = state.load_image_digests(parsed.image_digests)
        if parsed.command == "check":
            state.check_source_layout(repo)
            first = state.render(repo, digests, require_digests=bool(digests))
            second = state.render(repo, digests, require_digests=bool(digests))
            if first.files != second.files:
                raise state.StateRenderError("renderer output is not deterministic")
            print(
                f"ok   rendered {len(first.files)} deterministic native state file(s) "
                f"from {len(first.components)} component(s)"
            )
            return 0
        result = state.render(repo, digests, require_digests=parsed.require_digests)
        state.write_output(parsed.output, result)
        print(f"rendered {len(result.files)} file(s) to {parsed.output}")
        return 0
    except state.StateRenderError as exc:
        print(f"state: {exc}", file=sys.stderr)
        return 1


COMMANDS = {"state": _command}
