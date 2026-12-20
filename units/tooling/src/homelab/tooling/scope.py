"""Filter affected workspace test tasks by the owning unit's declared scope.

The machine and user gates share one affected selector; each gate passes its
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

UNIT_TASK = re.compile(r"^//units/(?P<unit>[^/:]+):(?P<task>.+)$")
SCOPES = frozenset({"machine", "user"})


def load_unit_scopes(repo_root: Path) -> dict[str, str]:
    units_dir = repo_root / "units"
    scopes: dict[str, str] = {}
    for unit_dir in sorted(path for path in units_dir.iterdir() if path.is_dir()):
        manifest = unit_dir / "unit.toml"
        if not manifest.is_file():
            raise ValueError(f"{manifest.relative_to(repo_root)} is missing")
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        scope = data.get("scope")
        if not isinstance(scope, str) or scope not in SCOPES:
            raise ValueError(f"{manifest.relative_to(repo_root)} has an invalid scope")
        scopes[unit_dir.name] = scope
    return scopes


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
