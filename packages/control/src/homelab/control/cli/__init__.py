"""The one `homelab-control` console dispatcher.

Command modules in the inventory, render, release, verify and operate layers
export ``COMMANDS: dict[str, Callable[[list[str]], int]]``. Dispatching one
command scans those module sources and imports only the matching module, so
adding a command needs only its module and tests, never an edit here.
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
PACKAGE = "homelab.control"
LAYERS = ("inventory", "render", "release", "verify", "operate", "cli")
LAYER_DIR = Path(__file__).resolve().parent.parent


def load_commands() -> dict[str, Command]:
    commands: dict[str, Command] = {}
    for layer in LAYERS:
        package = importlib.import_module(f"{PACKAGE}.{layer}")
        for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda item: item.name):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{PACKAGE}.{layer}.{info.name}")
            for name, command in getattr(module, "COMMANDS", {}).items():
                if name in commands:
                    raise RuntimeError(f"duplicate homelab-control command: {name}")
                commands[name] = command
    return commands


def _command_markers(name: str) -> tuple[bytes, bytes]:
    return (f'"{name}"'.encode(), f"'{name}'".encode())


def _mentions_command(source: bytes, markers: tuple[bytes, bytes]) -> bool:
    return any(marker in source for marker in markers)


def _candidate_modules(name: str) -> Iterator[str]:
    """Yield modules whose source mentions ``name``, without importing them.

    Boot compatibility wrappers forward to their implementation module, so the
    wrapper's forwarded target is checked before deciding not to import it.
    """
    markers = _command_markers(name)
    for layer in LAYERS:
        layer_dir = LAYER_DIR / layer
        if not layer_dir.is_dir():
            continue
        direct = name.replace("-", "_")
        paths = sorted(
            (
                path
                for path in layer_dir.glob("*.py")
                if not path.name.startswith("_") and path.name != "__init__.py"
            ),
            key=lambda path: (path.stem != direct, path.name),
        )
        for path in paths:
            source = path.read_bytes()
            if not _mentions_command(source, markers):
                forwarded = re.search(rb"from homelab\.boot import (\w+) as _impl", source)
                if forwarded is None:
                    continue
                spec = importlib.util.find_spec(f"homelab.boot.{forwarded.group(1).decode()}")
                if spec is None or spec.origin is None:
                    continue
                if not _mentions_command(Path(spec.origin).read_bytes(), markers):
                    continue
            yield f"{layer}.{path.stem}"


def find_command(name: str) -> Command | None:
    for module_name in _candidate_modules(name):
        module = importlib.import_module(f"{PACKAGE}.{module_name}")
        command = getattr(module, "COMMANDS", {}).get(name)
        if command is not None:
            return command
    return None


def usage(commands: dict[str, Command], stream: TextIO | None = None) -> None:
    stream = sys.stdout if stream is None else stream
    print("usage: homelab-control <command> [args...]", file=stream)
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
        commands = load_commands()
        command = commands.get(name)
        if command is None:
            print(f"homelab-control: unknown command {name!r}", file=sys.stderr)
            usage(commands, sys.stderr)
            return 2
    return command(rest)


if __name__ == "__main__":
    raise SystemExit(main())
