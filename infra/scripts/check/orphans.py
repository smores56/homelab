#!/usr/bin/env python3
"""Fail when a Python module under infra/lib/python or apps is imported by nothing.

The tree keeps what an entrypoint reaches. A module that no unit, image,
program, or test imports is code nothing runs: it costs a reader, a reviewer
and a suite, and it drifts from the contract it claims to implement (design
#1058 §5). This is the mechanical half of that rule; deleting the module is the
human half.

Three things count as a reference, because all three are how this tree runs
Python:

- an import in any tracked ``.py`` file, absolute or relative;
- a test module (it is a consumer, not a library: the rule is "imported by no
  code and no test");
- ``__main__.py`` and anything a tracked file runs as ``-m <module>``, which is
  how every program in this tree is started (units, Containerfiles, scripts).

usage:
  infra/scripts/check/orphans.py
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
# The two directories the packages are imported from: pyproject.toml's pythonpath
# is [".", "infra/lib/python"], and the images copy the same shape. A module's dotted
# name is therefore its path below one of these roots.
ROOTS = (Path("infra/lib/python"), Path("."))
# A scan root this repository owns: everything else is a program, not a package
# the rule is about.
OWNED = ("infra/lib/python/", "apps/")


def tracked() -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [rel for rel in result.stdout.splitlines() if not rel.startswith("user/")]


def module_of(rel: str) -> str | None:
    """The dotted name of a tracked path, or None when it is not importable."""
    path = Path(rel)
    if path.suffix != ".py":
        return None
    # Longest root first: infra/lib/python's packages are imported from there, not as
    # `lib.python.<package>` from the repository root.
    root = next((candidate for candidate in ROOTS if path.is_relative_to(candidate)), None)
    if root is None:
        return None
    dotted = path.relative_to(root).with_suffix("").parts
    if dotted[-1] == "__init__":
        dotted = dotted[:-1]
    return ".".join(dotted)


def package_of(rel: str) -> str:
    """The package a file's relative imports are resolved against."""
    dotted = module_of(rel) or ""
    path = Path(rel)
    if path.stem == "__init__":
        return dotted
    return dotted.rpartition(".")[0]


class Modules:
    """The tree's importable names, resolved the way Python would find them."""

    def __init__(self, names: dict[str, str]) -> None:
        self.by_name = names

    def resolve(self, name: str) -> set[str]:
        """Every module a dotted import can mean.

        The tree is imported three ways -- `apps.<package>` from the root,
        `<package>` with infra/lib/python on the path, and a bare sibling name the
        test's own directory provides -- so an import is matched against the
        suffix of a module name rather than assumed to be absolute.
        """
        if not name:
            return set()
        found = set()
        for full in self.by_name:
            if full == name or full.endswith("." + name):
                found.add(full)
        return found

    def parents(self, name: str) -> set[str]:
        parts = name.split(".")
        return {".".join(parts[:n]) for n in range(1, len(parts))}

    def imports(self, rel: str) -> set[str]:
        source = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(source)
        except SyntaxError as error:
            print(f"{rel}: cannot be parsed: {error}", file=sys.stderr)
            return set()
        found: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found |= self.resolve(alias.name)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    package = package_of(rel).split(".")
                    package = package[: len(package) - (node.level - 1)]
                    base = ".".join([*package, base]) if base else ".".join(package)
                found |= self.resolve(base)
                for alias in node.names:
                    found |= self.resolve(f"{base}.{alias.name}" if base else alias.name)
        return found | {parent for name in found for parent in self.parents(name)}


MODULE_RUN = re.compile(r"-m\s+([A-Za-z_][A-Za-z0-9_.]*)")


def invoked_modules(files: list[str]) -> set[str]:
    """`-m <module>` targets in every tracked file, which is how programs run."""
    names: set[str] = set()
    for rel in files:
        if rel.endswith(".py"):
            continue
        try:
            text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        names.update(MODULE_RUN.findall(text))
    return names


def orphans(files: list[str], modules: Modules) -> list[str]:
    roots = {name for name in modules.by_name if is_consumer(name)}
    for name in invoked_modules(files):
        for found in modules.resolve(name):
            roots.add(found)
    reached = set(roots)
    pending = list(roots)
    while pending:
        name = pending.pop()
        for other in modules.imports(modules.by_name[name]):
            if other in modules.by_name and other not in reached:
                reached.add(other)
                pending.append(other)
    return sorted(
        path
        for name, path in modules.by_name.items()
        if name not in reached and is_owned(path) and not is_initializer(name)
    )


def is_consumer(name: str) -> bool:
    """A test module or an entrypoint: what an orphan is measured against."""
    return "tests" in name.split(".") or name.endswith("__main__")


def is_initializer(name: str) -> bool:
    return name.rpartition(".")[2] == "__init__"


def is_owned(path: str) -> bool:
    return path.startswith(OWNED)


def main() -> int:
    files = tracked()
    names = {}
    for rel in files:
        name = module_of(rel)
        if name is not None:
            names[name] = rel
    modules = Modules(names)
    found = orphans(files, modules)
    owned = [path for name, path in modules.by_name.items() if is_owned(path)]
    if found:
        for path in found:
            print(f"FAIL {path}: imported by no code and no test", file=sys.stderr)
        print(f"\n{len(found)} orphans, {len(owned)} modules", file=sys.stderr)
        return 1
    print(f"ok   every one of {len(owned)} modules is imported by code or a test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
