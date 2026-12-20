"""Workflow scope invariants for the machine and user gates."""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WF = REPO / ".github" / "workflows"


def active(path: Path) -> str:
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )


def test_machine_workflow_is_scoped_to_machine_tests() -> None:
    ci = active(WF / "ci.yml")
    assert re.search(r"(?m)^\s*MISE_SCOPE:\s*machine\s*$", ci)
    assert "MISE_SCOPE: user" not in ci
    assert "MISE_SCOPE: all" not in ci
    assert "//units/dotfiles/engine:test" not in ci
    assert "units/dotfiles/engine/state" not in ci
    assert "jdx/mise-action@" in ci
    assert "install: false" not in ci
    assert "hashFiles('mise.lock')" in ci
    assert "run: mise run check" in ci


def test_user_workflow_runs_only_the_user_scope_and_keeps_new_paths() -> None:
    text = active(WF / "user.yml")
    assert re.search(r"(?m)^\s*MISE_SCOPE:\s*user\s*$", text)
    assert "MISE_SCOPE: machine" not in text
    assert "MISE_SCOPE: all" not in text
    for forbidden in ("CHECK_FULL", "GATE_FULL", "check:all"):
        assert forbidden not in text
    assert re.search(r"(?m)^\s*schedule\s*:", text) is None
    assert re.search(r"(?m)^\s*workflow_dispatch\s*:", text) is None
    assert "MISE_AFFECTED_BASE: ${{ needs.decide.outputs.base }}" in text
    assert "MISE_AFFECTED_HEAD: HEAD" in text
    assert "run: mise run check" in text
    assert "run: mise run test" not in text
    assert 'ln -s "$PWD/units/dotfiles/engine/state/global" "$HOME/.config/mise"' in text
    assert "cd units/dotfiles/engine/state && mise install --locked" in text
    assert '-v "$PWD:/src:ro"' in text
    assert (
        "sh units/dotfiles/engine/tests/apply-lane.sh desktop-linux,personal /usr/local/bin/mise"
        in text
    )

    match = re.search(r"grep -Eq '([^']+)'", text)
    assert match is not None
    pattern = match.group(1)
    for path in (
        "units/dotfiles/engine/src/homelab/dotfiles/cli.py",
        "units/dotfiles/work/state/home/shellrc",
        "units/homelab/tests/test_scope_boundary.py",
        "pyproject.toml",
        "uv.lock",
        "mise.toml",
        "units/ruff.toml",
        ".github/workflows/user.yml",
    ):
        assert re.search(pattern, path), path
    for path in (
        "units/hosts/server/src/homelab/server/check_access.py",
        "README.md",
        ".github/workflows/ci.yml",
    ):
        assert re.search(pattern, path) is None, path


def test_root_mise_check_wires_scope_filtering_and_boundary_guard() -> None:
    text = (REPO / "mise.toml").read_text(encoding="utf-8")
    assert "scope=${MISE_SCOPE:-all}" in text
    assert 'homelab-tooling filter-affected-tasks --scope "$scope"' in text
    assert "units/homelab/tests/test_scope_boundary.py" in text
    assert "units/homelab/tests/test_workspace_dependencies.py" in text
    assert "units/homelab/tests/test_task_sources.py" in text


def test_tofu_plan_owner_guard_matches_nested_unit_mise_configs() -> None:
    text = active(WF / "tofu-plan-pr.yml")
    match = re.search(r"if grep -qE '([^']+)'", text)
    assert match is not None
    pattern = match.group(1)
    for path in (
        "units/agents/agent-egress/mise.toml",
        "units/hosts/server/mise.toml",
        "units/dotfiles/engine/mise.toml",
    ):
        assert re.search(pattern, path), path
    assert re.search(pattern, "docs/secrets.md") is None


def test_grouped_user_path_selection_fixture() -> None:
    text = active(WF / "user.yml")
    match = re.search(r"grep -Eq '([^']+)'", text)
    assert match is not None
    grouped = match.group(1)
    for path in (
        "units/dotfiles/engine/src/homelab/dotfiles/cli.py",
        "units/dotfiles/work/state/home/shellrc",
        "units/homelab/tests/test_scope_boundary.py",
    ):
        assert re.search(grouped, path), path
    for path in ("units/agents/agent-egress/src/x.py", "README.md"):
        assert re.search(grouped, path) is None, path
