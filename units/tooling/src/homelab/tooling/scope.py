"""Filter affected workspace test tasks by the owning unit's declared scope.

The machine and user lanes share one affected selector; each lane passes its
scope so a machine job never runs a user-scope unit's tests and a user job
never runs a machine-scope unit's tests.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

SCOPES = frozenset({"machine", "user"})
GROUP_DOCUMENT = "README.md"
MAX_UNIT_DEPTH = 2
UNIT_TASK = re.compile(r"^//(?P<unit>units/[^:]+):(?P<task>.+)$")

# Keep this stdlib-only copy of the grouped-unit discovery rules in step with
# units/homelab/src/homelab/core/units.py: source-tree CLI invocations run with
# only units/boot-helper/src and units/tooling/src on PYTHONPATH and have no workspace
# packages installed.


def _unit_id(repo_root: Path, unit_dir: Path) -> str:
    return unit_dir.relative_to(repo_root).as_posix()


def _read_unit_scope(repo_root: Path, unit_dir: Path) -> str:
    manifest = unit_dir / "unit.toml"
    if not manifest.is_file():
        raise ValueError(f"{manifest.relative_to(repo_root)} is missing")
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    scope = data.get("scope")
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError(f"{manifest.relative_to(repo_root)} has an invalid scope")
    return scope


def _reject_nested_units(repo_root: Path, unit_dir: Path) -> None:
    own_manifest = unit_dir / "unit.toml"
    for candidate in sorted(unit_dir.rglob("unit.toml")):
        if candidate == own_manifest:
            continue
        nested = candidate.parent
        raise ValueError(
            f"nested unit {_unit_id(repo_root, nested)} under {_unit_id(repo_root, unit_dir)}; "
            f"units are allowed only at depth one or two (max depth {MAX_UNIT_DEPTH})"
        )


def _validate_group(repo_root: Path, group_dir: Path) -> list[Path]:
    label = _unit_id(repo_root, group_dir)
    entries = sorted(group_dir.iterdir(), key=lambda path: path.name)
    missing_manifest = (group_dir / "unit.toml").relative_to(repo_root)
    if not entries:
        raise ValueError(f"empty group {label}: no child units ({missing_manifest} is missing)")
    children: list[Path] = []
    group_scope: str | None = None
    for entry in entries:
        if entry.name == GROUP_DOCUMENT:
            if not entry.is_file():
                raise ValueError(f"group {label}/{GROUP_DOCUMENT} must be a file")
            continue
        if not entry.is_dir():
            raise ValueError(
                f"group {label} may contain only child units and {GROUP_DOCUMENT}: {entry.name}"
            )
        if not (entry / "unit.toml").is_file():
            raise ValueError(
                f"group {label} contains non-unit directory {entry.name}; nested groups and "
                "group config are not allowed"
            )
        _reject_nested_units(repo_root, entry)
        child_scope = _read_unit_scope(repo_root, entry)
        if group_scope is not None and child_scope != group_scope:
            raise ValueError(
                f"group {label} mixes scopes {group_scope!r} and {child_scope!r} at {entry.name}"
            )
        group_scope = child_scope
        children.append(entry)
    if not children:
        raise ValueError(f"empty group {label}: no child units ({missing_manifest} is missing)")
    return children


def discover_unit_directories(repo_root: Path) -> list[Path]:
    """Discover depth-one and depth-two units and validate group containers."""
    units_root = repo_root / "units"
    if not units_root.is_dir():
        raise ValueError(f"{repo_root} has no units/ directory")
    units: list[Path] = []
    for top in sorted(units_root.iterdir(), key=lambda path: path.name):
        if not top.is_dir():
            continue
        if (top / "unit.toml").is_file():
            _reject_nested_units(repo_root, top)
            units.append(top)
        else:
            units.extend(_validate_group(repo_root, top))
    return sorted(units, key=lambda path: _unit_id(repo_root, path))


def load_unit_scopes(repo_root: Path) -> dict[str, str]:
    """Load unit scopes keyed by canonical repo-relative unit root path."""
    return {
        _unit_id(repo_root, unit_dir): _read_unit_scope(repo_root, unit_dir)
        for unit_dir in discover_unit_directories(repo_root)
    }


def filter_affected_tasks(payload: dict[str, Any], repo_root: Path, scope: str) -> list[str]:
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}; expected one of {sorted(SCOPES)}")
    unit_scopes = load_unit_scopes(repo_root)
    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list):
        raise ValueError("affected payload has no tasks list")
    selected: list[str] = []
    for entry in raw_tasks:
        if not isinstance(entry, dict):
            raise ValueError("affected task entry must be an object")
        name = entry.get("name")
        if not isinstance(name, str):
            raise ValueError("affected task entry has no string name")
        match = UNIT_TASK.fullmatch(name)
        if match is None:
            if name.startswith("//units/"):
                raise ValueError(f"task {name} is not a valid unit task")
            # Non-unit shared tasks are not scoped to a domain.
            selected.append(name)
            continue
        unit = match.group("unit")
        if unit not in unit_scopes:
            raise ValueError(f"task {name} names unknown unit {unit}")
        if unit_scopes[unit] == scope:
            selected.append(name)
    return selected


def filter_affected_tasks_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="homelab-tooling filter-affected-tasks",
        description="Filter `mise run --affected-json test` output to one scope.",
    )
    parser.add_argument("--scope", choices=sorted(SCOPES), required=True)
    parser.add_argument("--repo", default=".")
    args = parser.parse_args(argv)
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("affected payload must be an object")
        tasks = filter_affected_tasks(payload, Path(args.repo).resolve(), args.scope)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"filter-affected-tasks: {exc}", file=sys.stderr)
        return 1
    for task in tasks:
        print(task)
    return 0


COMMANDS = {"filter-affected-tasks": filter_affected_tasks_command}
