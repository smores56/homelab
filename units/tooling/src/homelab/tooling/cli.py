"""The one `homelab-tooling` console dispatcher.

Command modules beside this file export
``COMMANDS: dict[str, Callable[[list[str]], int]]``. Scanning them at startup
keeps parallel modules independent: adding a command needs only its module and
tests, never an edit to this dispatcher.
"""

from __future__ import annotations

import importlib
import pkgutil
import sys
from collections.abc import Callable
from typing import TextIO

Command = Callable[[list[str]], int]
PACKAGE = __package__ or "homelab.tooling"


def load_commands() -> dict[str, Command]:
    package = importlib.import_module(PACKAGE)
    commands: dict[str, Command] = {}
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda item: item.name):
        if info.name.startswith("_") or info.name == "cli":
            continue
        module = importlib.import_module(f"{PACKAGE}.{info.name}")
        for name, command in getattr(module, "COMMANDS", {}).items():
            if name in commands:
                raise RuntimeError(f"duplicate homelab-tooling command: {name}")
            commands[name] = command
    return commands


def usage(commands: dict[str, Command], stream: TextIO | None = None) -> None:
    stream = sys.stdout if stream is None else stream
    print("usage: homelab-tooling <command> [args...]", file=stream)
    if commands:
        print("\ncommands:", file=stream)
        for name in sorted(commands):
            print(f"  {name}", file=stream)
    else:
        print("\n(no commands installed)", file=stream)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    commands = load_commands()
    if not args or args[0] in {"-h", "--help"}:
        usage(commands)
        return 0
    if args[0] == "--list":
        for name in sorted(commands):
            print(name)
        return 0
    name, rest = args[0], args[1:]
    command = commands.get(name)
    if command is None:
        print(f"homelab-tooling: unknown command {name!r}", file=sys.stderr)
        usage(commands, sys.stderr)
        return 2
    return command(rest)


if __name__ == "__main__":
    raise SystemExit(main())
