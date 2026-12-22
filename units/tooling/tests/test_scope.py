"""Unit-scope filtering for the shared affected-test selector."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.core import units as core_units
from homelab.tooling.scope import discover_unit_directories, filter_affected_tasks, load_unit_scopes

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"
HELPER_SRC = REPO / "units" / "boot-helper" / "src"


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
            {"name": "//units/dotfiles/engine:test"},
            {"name": "//units/dotfiles/other:test"},
            {"name": "//units/machine:lint"},
            {"name": "//units/agents/agent-egress:test"},
            {"name": "//units/dotfiles/work:test"},
            {"name": "//:shared"},
        ],
    }


def test_filter_selects_only_the_requested_scope_and_keeps_shared_tasks(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "machine", "machine")
    write_unit(repo, "dotfiles/engine", "user")
    write_unit(repo, "dotfiles/other", "user")
    write_unit(repo, "agents/agent-egress", "machine")
    write_unit(repo, "dotfiles/work", "user")
    assert load_unit_scopes(repo) == {
        "units/agents/agent-egress": "machine",
        "units/dotfiles/work": "user",
        "units/machine": "machine",
        "units/dotfiles/engine": "user",
        "units/dotfiles/other": "user",
    }
    assert filter_affected_tasks(affected_payload(), repo, "machine") == [
        "//units/machine:test",
        "//units/machine:lint",
        "//units/agents/agent-egress:test",
        "//:shared",
    ]
    assert filter_affected_tasks(affected_payload(), repo, "user") == [
        "//units/dotfiles/engine:test",
        "//units/dotfiles/other:test",
        "//units/dotfiles/work:test",
        "//:shared",
    ]


def test_duplicate_leaf_basenames_resolve_by_full_path(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "alpha/shared", "machine")
    write_unit(repo, "beta/shared", "user")
    payload = {
        "tasks": [
            {"name": "//units/alpha/shared:test"},
            {"name": "//units/beta/shared:test"},
        ]
    }
    assert load_unit_scopes(repo) == {
        "units/alpha/shared": "machine",
        "units/beta/shared": "user",
    }
    assert filter_affected_tasks(payload, repo, "machine") == ["//units/alpha/shared:test"]
    assert filter_affected_tasks(payload, repo, "user") == ["//units/beta/shared:test"]


@pytest.mark.parametrize(
    "task",
    [
        "//units/ghost:test",
        "//units/agents:test",
        "//units/agents/agent-egress/extra:test",
        "//units/agents/missing:test",
        "//units/no-colon",
        "//units/:test",
    ],
)
def test_unknown_or_group_unit_tasks_fail_closed(tmp_path: Path, task: str) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "agents/agent-egress", "machine")
    with pytest.raises(ValueError, match="unknown unit|not a valid unit task"):
        filter_affected_tasks({"tasks": [{"name": task}]}, repo, "machine")
    assert filter_affected_tasks({"tasks": [{"name": "//:shared"}]}, repo, "machine") == [
        "//:shared"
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
    write_unit(repo, "dotfiles/engine", "user")
    write_unit(repo, "dotfiles/other", "user")
    write_unit(repo, "agents/agent-egress", "machine")
    write_unit(repo, "dotfiles/work", "user")
    env = {"PYTHONPATH": f"{SRC}:{HELPER_SRC}", "PATH": "/usr/bin:/bin"}
    result = subprocess.run(
        [
            sys.executable,
            "-S",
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
        "//units/dotfiles/engine:test",
        "//units/dotfiles/other:test",
        "//units/dotfiles/work:test",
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


def test_source_tree_cli_lists_and_filters_without_workspace_packages(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "agents/agent-egress", "machine")
    env = {"PYTHONPATH": f"{SRC}:{HELPER_SRC}", "PATH": "/usr/bin:/bin"}
    listed = subprocess.run(
        [sys.executable, "-S", "-m", "homelab.tooling.cli", "--list"],
        env=env,
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert listed.returncode == 0, listed.stderr
    assert "filter-affected-tasks" in listed.stdout.splitlines()
    filtered = subprocess.run(
        [
            sys.executable,
            "-S",
            "-m",
            "homelab.tooling.cli",
            "filter-affected-tasks",
            "--scope",
            "machine",
            "--repo",
            str(repo),
        ],
        input=json.dumps({"tasks": [{"name": "//units/agents/agent-egress:test"}]}),
        env=env,
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert filtered.returncode == 0, filtered.stderr
    assert filtered.stdout.splitlines() == ["//units/agents/agent-egress:test"]


def test_scope_discovery_matches_core_unit_discovery(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write_unit(repo, "machine", "machine")
    write_unit(repo, "agents/agent-egress", "machine")
    write_unit(repo, "dotfiles/work", "user")
    (repo / "units/dotfiles/README.md").write_text("docs\n", encoding="utf-8")
    assert load_unit_scopes(repo) == core_units.load_unit_scopes(repo)
    assert [path.relative_to(repo).as_posix() for path in discover_unit_directories(repo)] == [
        path.relative_to(repo).as_posix() for path in core_units.discover_unit_directories(repo)
    ]
    mixed = tmp_path / "mixed"
    write_unit(mixed, "group/machine", "machine")
    write_unit(mixed, "group/user", "user")
    for discover in (discover_unit_directories, core_units.discover_unit_directories):
        with pytest.raises(ValueError, match="mixes scopes"):
            discover(mixed)


def test_scope_discovery_enforces_group_contract(tmp_path: Path) -> None:
    empty = tmp_path / "empty-repo"
    (empty / "units/empty").mkdir(parents=True)
    with pytest.raises(ValueError, match="empty group"):
        load_unit_scopes(empty)

    mixed = tmp_path / "mixed-repo"
    write_unit(mixed, "group/machine-unit", "machine")
    write_unit(mixed, "group/user-unit", "user")
    with pytest.raises(ValueError, match="mixes scopes"):
        load_unit_scopes(mixed)

    nested = tmp_path / "nested-repo"
    child = nested / "units/group/child"
    child.mkdir(parents=True)
    (child / "unit.toml").write_text('kind = "library"\nscope = "machine"\n', encoding="utf-8")
    deeper = child / "state/deeper"
    deeper.mkdir(parents=True)
    (deeper / "unit.toml").write_text('kind = "library"\nscope = "machine"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="nested unit"):
        load_unit_scopes(nested)

    readme_only = tmp_path / "readme-only-repo"
    group = readme_only / "units/empty"
    group.mkdir(parents=True)
    (group / "README.md").write_text("docs\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty group"):
        load_unit_scopes(readme_only)
