"""Filter affected workspace test tasks by their source lane.

The workspace has machine projects under ``packages/``, ``hosts/`` and
``images/`` and the user-facing dotfiles engine under ``dotfiles/engine``.
The affected selector returns mise task names like ``//hosts/server:test``;
this module resolves each named project root to its lane so a machine job
never runs a user-scope test and the user lane never runs a machine test.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCOPES = frozenset({"machine", "user"})
PROJECT_TASK = re.compile(r"^//(?P<project>[^:]*):(?P<task>.+)$")


def _project_roots(repo_root: Path) -> list[Path]:
    roots: list[Path] = []
    for group in ("packages", "hosts", "images"):
        group_dir = repo_root / group
        if not group_dir.is_dir():
            continue
        for child in sorted(group_dir.iterdir(), key=lambda item: item.name):
            if child.is_dir() and (child / "pyproject.toml").is_file():
                roots.append(child)
    engine = repo_root / "dotfiles" / "engine"
    if (engine / "pyproject.toml").is_file():
        roots.append(engine)
    return sorted(roots, key=lambda path: path.relative_to(repo_root).as_posix())


def discover_project_directories(repo_root: Path) -> list[Path]:
    """Every workspace project root discoverable from source metadata."""

    return _project_roots(repo_root)


def _scope_for(relative: str) -> str:
    return "user" if relative.startswith("dotfiles/") else "machine"


def load_project_scopes(repo_root: Path) -> dict[str, str]:
    """Load lanes keyed by canonical repo-relative project root path."""

    return {
        root.relative_to(repo_root).as_posix(): _scope_for(root.relative_to(repo_root).as_posix())
        for root in _project_roots(repo_root)
    }


def filter_affected_tasks(payload: dict[str, Any], repo_root: Path, scope: str) -> list[str]:
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}; expected one of {sorted(SCOPES)}")
    project_scopes = load_project_scopes(repo_root)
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
        if not name.startswith("//"):
            selected.append(name)
            continue
        match = PROJECT_TASK.fullmatch(name)
        if match is None:
            raise ValueError(f"task {name} is not a valid workspace task")
        project = match.group("project")
        if not project:
            # Root-level tasks are not owned by a source lane.
            selected.append(name)
            continue
        if project not in project_scopes:
            raise ValueError(f"task {name} names unknown project {project}")
        if project_scopes[project] == scope:
            selected.append(name)
    return selected


def filter_affected_tasks_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="homelab-control filter-affected-tasks",
        description="Filter `mise run --affected-json test` output to one lane.",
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
