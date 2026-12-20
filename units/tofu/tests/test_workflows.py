"""Workflow guards that govern the tofu plan and apply credential split."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

PLAN = ".github/workflows/tofu-plan-pr.yml"
APPLY = ".github/workflows/tofu-apply.yml"
DRIFT = ".github/workflows/tofu-drift.yml"
PROVIDER_GUARD = (
    'PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" python3 -m homelab.tooling.cli '
    "check-tofu-providers units/tofu/state"
)


def _workflow(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def _code_lines(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def test_plan_guard_admits_a_ci_change_only_from_the_owner(repo_root: Path) -> None:
    workflow = _workflow(repo_root, PLAN)
    assert "ACTOR: ${{ github.actor }}" in workflow
    assert "OWNER: ${{ github.repository_owner }}" in workflow
    assert 'if [[ $ACTOR != "$OWNER" ]]; then' in workflow
    assert "only the owner may plan a CI change" in workflow
    assert "# guard: ci-change-owner-only" in workflow


def test_plan_guard_treats_units_tofu_state_changes_as_tofu_changes(repo_root: Path) -> None:
    workflow = _workflow(repo_root, PLAN)
    assert "grep -qE '^units/tofu/state/'" in workflow
    assert r"grep -qE '^units/tofu/state/.*\.tf\.json$'" in workflow
    assert PROVIDER_GUARD in workflow


def test_apply_workflow_applies_the_saved_plan_and_never_auto_approves(
    repo_root: Path,
) -> None:
    workflow = _workflow(repo_root, APPLY)
    code = _code_lines(workflow)
    assert "-detailed-exitcode" in code
    assert re.search(r"apply .*-no-color tfplan", code)
    assert "-auto-approve" not in code
    assert '"units/tofu/state/**"' in workflow


@pytest.mark.parametrize("relative", [PLAN, APPLY, DRIFT])
def test_tofu_workflows_point_at_the_unit_state_directory(repo_root: Path, relative: str) -> None:
    workflow = _workflow(repo_root, relative)
    assert "-chdir=units/tofu/state" in workflow


@pytest.mark.parametrize("relative", [PLAN, APPLY, DRIFT])
def test_every_tofu_workflow_runs_the_provider_allowlist_guard(
    repo_root: Path, relative: str
) -> None:
    workflow = _workflow(repo_root, relative)
    assert PROVIDER_GUARD in workflow


@pytest.mark.parametrize("relative", [PLAN, APPLY, DRIFT])
def test_tofu_workflow_actions_stay_sha_pinned(repo_root: Path, relative: str) -> None:
    workflow = _workflow(repo_root, relative)
    for match in re.finditer(r"(?m)^\s*-?\s*uses:\s*(\S+)", workflow):
        reference = match.group(1)
        if reference.startswith("./"):
            continue
        assert re.search(r"@[0-9a-f]{40}$", reference), reference
