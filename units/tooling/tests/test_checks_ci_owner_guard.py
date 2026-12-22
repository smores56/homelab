"""The owner guard for the code that decides what CI runs."""

from __future__ import annotations

import subprocess
import sys


def guard(actor: str, owner: str, *paths: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "check-ci-owner-guard",
            actor,
            owner,
        ],
        input="\n".join(paths) + ("\n" if paths else ""),
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_the_owner_may_edit_the_mise_task_graph():
    proc = guard("smores56", "smores56", "mise.toml", "units/homelab/mise.toml")
    assert proc.returncode == 0, combined(proc)
    assert combined(proc) == ""


def test_another_actor_may_not_edit_a_mise_task_config_or_lockfile():
    for path in ("mise.toml", "mise.lock", "units/homelab/mise.toml"):
        proc = guard("someone", "smores56", path)
        assert proc.returncode == 1
        assert f"{path} decides this check" in combined(proc)


def test_another_actor_may_not_edit_the_retained_check_code():
    paths = (
        "units/tooling/src/homelab/tooling/check_action_pins.py",
        "units/tooling/src/homelab/tooling/check_pr_secret_boundary.py",
        "units/tooling/src/homelab/tooling/check_plane_graph.py",
    )
    for path in paths:
        proc = guard("someone", "smores56", path)
        assert proc.returncode == 1
        assert f"{path} decides this check" in combined(proc)


def test_another_actor_may_not_edit_a_workflow_or_composite_action():
    proc = guard(
        "someone",
        "smores56",
        ".github/workflows/check.yml",
        ".github/workflows/publish.yml",
        ".github/actions/install-ci-tools/action.yml",
    )
    assert proc.returncode == 1
    output = combined(proc)
    assert ".github/workflows/check.yml decides this check" in output
    assert ".github/workflows/publish.yml decides this check" in output
    assert ".github/actions/install-ci-tools/action.yml decides this check" in output


def test_the_owner_may_edit_user_unit_mise_config_and_another_actor_may_not():
    proc = guard(
        "smores56", "smores56", ".github/workflows/publish.yml", "units/dotfiles/engine/mise.toml"
    )
    assert proc.returncode == 0, combined(proc)
    proc = guard("someone", "smores56", "units/dotfiles/engine/mise.toml")
    assert proc.returncode == 1
    assert "units/dotfiles/engine/mise.toml decides this check" in combined(proc)


def test_nested_unit_mise_configs_are_owner_guarded() -> None:
    nested = (
        "units/agents/agent-egress/mise.toml",
        "units/hosts/server/mise.toml",
        "units/dotfiles/engine/mise.toml",
    )
    proc = guard("smores56", "smores56", *nested)
    assert proc.returncode == 0, combined(proc)
    for path in nested:
        denied = guard("someone", "smores56", path)
        assert denied.returncode == 1
        assert f"{path} decides this check" in combined(denied)


def test_another_actor_may_land_a_diff_that_touches_none_of_the_guarded_paths():
    proc = guard(
        "someone",
        "smores56",
        "docs/secrets.md",
        "units/hosts/server/state/scripts/update-restart.sh",
    )
    assert proc.returncode == 0, combined(proc)
    assert combined(proc) == ""


def test_a_diff_with_no_paths_passes_for_any_actor():
    proc = guard("someone", "smores56")
    assert proc.returncode == 0, combined(proc)
    assert combined(proc) == ""


def test_one_guarded_path_among_many_fails_the_guard():
    proc = guard(
        "someone",
        "smores56",
        "docs/secrets.md",
        "mise.toml",
        "units/hosts/server/state/scripts/update-restart.sh",
    )
    assert proc.returncode == 1
    assert "mise.toml decides this check" in combined(proc)


def test_the_guard_without_its_two_arguments_is_a_usage_error():
    proc = subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "check-ci-owner-guard"],
        input="",
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "usage:" in combined(proc)
