"""Unit-scope filtering for the shared affected-test selector."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling.scope import filter_affected_tasks, load_unit_scopes

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def write_unit(repo: Path, name: str, scope: str) -> None:
    unit = repo / "units" / name
    unit.mkdir(parents=True)
    (unit / "unit.toml").write_text(f'kind = "library"\nscope = "{scope}"\n', encoding="utf-8")


def affected_payload() -> dict[str, object]:
    return {
        "base": "a" * 40,
        "head": "b" * 40,
        "projects": [],
        "tasks": [
            {"name": "//units/machine:test"},
            {"name": "//units/user:test"},
            {"name": "//units/other-user:test"},
            {"name": "//units/machine:lint"},
            {"name": "//:shared"},
        ],
    }


def test_filter_selects_only_the_requested_scope_and_keeps_shared_tasks(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "machine", "machine")
    write_unit(repo, "user", "user")
    write_unit(repo, "other-user", "user")
    assert load_unit_scopes(repo) == {
        "machine": "machine",
        "user": "user",
        "other-user": "user",
    }
    assert filter_affected_tasks(affected_payload(), repo, "machine") == [
        "//units/machine:test",
        "//units/machine:lint",
        "//:shared",
    ]
    assert filter_affected_tasks(affected_payload(), repo, "user") == [
        "//units/user:test",
        "//units/other-user:test",
        "//:shared",
    ]


def test_scope_filter_fails_closed_on_bad_input(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "machine", "machine")
    with pytest.raises(ValueError, match="unknown scope"):
        filter_affected_tasks(affected_payload(), repo, "all")
    with pytest.raises(ValueError, match="no tasks list"):
        filter_affected_tasks({}, repo, "machine")
    with pytest.raises(ValueError, match="unknown unit"):
        filter_affected_tasks({"tasks": [{"name": "//units/ghost:test"}]}, repo, "machine")
    with pytest.raises(ValueError, match="invalid scope"):
        write_unit(repo, "broken", "global")
        load_unit_scopes(repo)
    (repo / "units" / "broken" / "unit.toml").write_text(
        'kind = "library"\nscope = "machine"\n', encoding="utf-8"
    )
    (repo / "units" / "machine" / "unit.toml").unlink()
    with pytest.raises(ValueError, match="is missing"):
        load_unit_scopes(repo)


def test_filter_affected_tasks_cli_emits_selected_tasks(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "machine", "machine")
    write_unit(repo, "user", "user")
    write_unit(repo, "other-user", "user")
    env = {"PYTHONPATH": str(SRC), "PATH": "/usr/bin:/bin"}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "filter-affected-tasks",
            "--scope",
            "user",
            "--repo",
            str(repo),
        ],
        input=json.dumps(affected_payload()),
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "//units/user:test",
        "//units/other-user:test",
        "//:shared",
    ]

    bad = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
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
