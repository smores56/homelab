"""The one `homelab-tooling` console dispatcher.

Command modules beside this file export
``COMMANDS: dict[str, Callable[[list[str]], int]]``. Dispatching one command
scans the module sources and imports only that module, so adding a command
needs only its module and tests, never an edit to this dispatcher.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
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


def _command_markers(name: str) -> tuple[bytes, bytes]:
    return (f'"{name}"'.encode(), f"'{name}'".encode())


def _mentions_command(source: bytes, markers: tuple[bytes, bytes]) -> bool:
    return any(marker in source for marker in markers)


def _candidate_modules(name: str) -> Iterator[str]:
    """Yield modules whose source mentions ``name``, without importing them.

    Command modules declare literal ``COMMANDS`` keys beside the dispatcher.
    Reading those source files keeps one command dispatch from importing every
    command module. Boot-helper compatibility wrappers forward to their
    implementation module, so follow that import when checking the wrapper.
    """
    package_path = Path(__file__).resolve().parent
    markers = _command_markers(name)
    direct = name.replace("-", "_")
    paths = sorted(
        (
            path
            for path in package_path.glob("*.py")
            if not path.name.startswith("_") and path.name != "cli.py"
        ),
        key=lambda path: (path.stem != direct, path.name),
    )
    for path in paths:
        source = path.read_bytes()
        if not _mentions_command(source, markers):
            forwarded = re.search(rb"from homelab\.boot_helper import (\w+) as _impl", source)
            if forwarded is None:
                continue
            spec = importlib.util.find_spec(f"homelab.boot_helper.{forwarded.group(1).decode()}")
            if spec is None or spec.origin is None:
                continue
            if not _mentions_command(Path(spec.origin).read_bytes(), markers):
                continue
        yield path.stem


def find_command(name: str) -> Command | None:
    for module_name in _candidate_modules(name):
        module = importlib.import_module(f"{PACKAGE}.{module_name}")
        command = getattr(module, "COMMANDS", {}).get(name)
        if command is not None:
            return command
    return None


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
    if not args or args[0] in {"-h", "--help"}:
        usage(load_commands())
        return 0
    if args[0] == "--list":
        for name in sorted(load_commands()):
            print(name)
        return 0
    name, rest = args[0], args[1:]
    command = find_command(name)
    if command is None:
        # Dynamic or unusual COMMANDS definitions still resolve through full scan.
        commands = load_commands()
        command = commands.get(name)
        if command is None:
            print(f"homelab-tooling: unknown command {name!r}", file=sys.stderr)
            usage(commands, sys.stderr)
            return 2
    return command(rest)


if __name__ == "__main__":
    raise SystemExit(main())
