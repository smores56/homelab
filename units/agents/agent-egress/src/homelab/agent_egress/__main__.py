"""Entry point: ``python3 -m homelab.agent_egress proxy``.

The image serves one listener: the allowlist forward proxy. It takes the policy
document, the source label it enforces, and the address to listen on.
"""

from __future__ import annotations

import argparse
import sys

from . import proxy


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-egress")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("proxy", "allowlist forward proxy"),):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--policy", required=True, help="policy document (JSON)")
        command.add_argument(
            "--source", required=True, help="the label whose allowlist this listener enforces"
        )
        command.add_argument("--listen", required=True, metavar="HOST:PORT")
    args = parser.parse_args(argv)

    # One command, and the branch stays: argparse owns the choice, so a second
    # listener added here is a line, not a refactor.
    return proxy.main(["--policy", args.policy, "--source", args.source, "--listen", args.listen])


if __name__ == "__main__":
    sys.exit(main())
