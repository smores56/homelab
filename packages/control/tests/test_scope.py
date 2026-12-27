"""Project-lane filtering for the shared affected-test selector."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.control.inventory.scope import (
    discover_project_directories,
    filter_affected_tasks,
    load_project_scopes,
)

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "packages" / "control" / "src"


def write_project(repo: Path, relative: str) -> None:
    project = repo / relative
    project.mkdir(parents=True, exist_ok=True)
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "{relative.replace("/", "-")}"\n', encoding="utf-8"
    )


def payload() -> dict[str, object]:
    return {
        "base": "a" * 40,
        "head": "b" * 40,
        "projects": [],
        "tasks": [
            {"name": "//packages/control:test"},
            {"name": "//hosts/server:test"},
            {"name": "//dotfiles/engine:test"},
            {"name": "//packages/control:lint"},
            {"name": "//:shared"},
        ],
    }


def test_filter_selects_projects_by_lane_and_keeps_root_tasks(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    for relative in (
        "packages/control",
        "packages/boot",
        "hosts/server",
        "images/recovery",
        "dotfiles/engine",
    ):
        write_project(repo, relative)
    assert load_project_scopes(repo) == {
        "dotfiles/engine": "user",
        "hosts/server": "machine",
        "images/recovery": "machine",
        "packages/boot": "machine",
        "packages/control": "machine",
    }
    assert filter_affected_tasks(payload(), repo, "machine") == [
        "//packages/control:test",
        "//hosts/server:test",
        "//packages/control:lint",
        "//:shared",
    ]
    assert filter_affected_tasks(payload(), repo, "user") == [
        "//dotfiles/engine:test",
        "//:shared",
    ]
    roots = [path.relative_to(repo).as_posix() for path in discover_project_directories(repo)]
    assert roots == [
        "dotfiles/engine",
        "hosts/server",
        "images/recovery",
        "packages/boot",
        "packages/control",
    ]


@pytest.mark.parametrize(
    "task",
    [
        "//packages/ghost:test",
        "//hosts/missing:test",
        "//dotfiles/other:test",
        "//packages/no-colon",
        "//packages/control:test:extra",
    ],
)
def test_unknown_malformed_or_unregistered_projects_fail_closed(tmp_path: Path, task: str) -> None:
    repo = tmp_path / "repo"
    write_project(repo, "packages/control")
    write_project(repo, "dotfiles/engine")
    if task == "//packages/control:test:extra":
        # A task suffix may contain colons; only the project part is checked.
        assert filter_affected_tasks({"tasks": [{"name": task}]}, repo, "machine") == [task]
        return
    with pytest.raises(ValueError, match="unknown project|not a valid workspace task"):
        filter_affected_tasks({"tasks": [{"name": task}]}, repo, "machine")


def test_scope_fails_closed_on_bad_scope_or_payload(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_project(repo, "packages/control")
    with pytest.raises(ValueError, match="unknown scope"):
        filter_affected_tasks(payload(), repo, "all")
    with pytest.raises(ValueError, match="no tasks list"):
        filter_affected_tasks({}, repo, "machine")
    with pytest.raises(ValueError, match="must be a string name|no string name"):
        filter_affected_tasks({"tasks": [{"name": 1}]}, repo, "machine")


def test_filter_affected_tasks_cli_and_list(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_project(repo, "packages/control")
    write_project(repo, "hosts/server")
    write_project(repo, "dotfiles/engine")
    env = {
        "PYTHONPATH": f"{SRC}:{REPO / 'packages' / 'boot' / 'src'}",
        "PATH": "/usr/bin:/bin",
    }
    listed = subprocess.run(
        [sys.executable, "-S", "-m", "homelab.control.cli", "--list"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert listed.returncode == 0, listed.stderr
    assert "filter-affected-tasks" in listed.stdout.splitlines()
    filtered = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.control.cli",
            "filter-affected-tasks",
            "--scope",
            "user",
            "--repo",
            str(repo),
        ],
        input=json.dumps(payload()),
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert filtered.returncode == 0, filtered.stderr
    assert filtered.stdout.splitlines() == ["//dotfiles/engine:test", "//:shared"]
    bad = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.control.cli",
            "filter-affected-tasks",
            "--scope",
            "all",
        ],
        input="{}",
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2
