"""Behavior of the PR secret boundary check."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

GUARDS = (
    "fork-only",
    "ci-change-owner-only",
    "exec-refused",
    "json-config-refused",
    "provider-allowlist",
    "read-only-credentials",
    "read-only-probe",
)


def git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".github" / "workflows").mkdir(parents=True)
    return repo


def add_workflow(repo: Path, name: str, text: str) -> None:
    (repo / ".github" / "workflows" / name).write_text(text)


def exempt_workflow(*, with_guards: bool = True) -> str:
    guards = "\n".join(f"        # guard: {name}" for name in GUARDS) if with_guards else ""
    return f"""\
on:
  workflow_call:
jobs:
  plan:
    steps:
      - env:
          TOKEN: ${{{{ secrets.CLOUDFLARE_PLAN_API_TOKEN }}}}
          CLIENT: ${{{{ secrets.TAILSCALE_PLAN_OAUTH_CLIENT_ID }}}}
        run: |
{guards}
          echo ${{{{ secrets.GITHUB_TOKEN }}}}
"""


def run_checker(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "check-pr-secret-boundary"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_no_workflow_files_is_a_success(tmp_path: Path):
    repo = tmp_path / "empty"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    proc = run_checker(repo)
    assert proc.returncode == 0
    assert "no workflow files under .github/workflows" in combined(proc)


def test_github_token_only_passes(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "ci.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - run: echo ${{ secrets.GITHUB_TOKEN }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode == 0, combined(proc)
    assert "no pull_request workflow references secrets beyond GITHUB_TOKEN" in combined(proc)


def test_repository_workflows_pass(repo_root: Path):
    proc = run_checker(repo_root)
    assert proc.returncode == 0, combined(proc)
    assert "no pull_request workflow references secrets beyond GITHUB_TOKEN" in combined(proc)


def test_pull_request_secret_reference_fails(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "ci.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - run: echo ${{ secrets.CLOUDFLARE_API_TOKEN }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    output = combined(proc)
    assert (
        ".github/workflows/ci.yml: pull_request workflow references secrets.CLOUDFLARE_API_TOKEN"
        in output
    )


def test_pull_request_target_is_forbidden(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(repo, "ci.yml", "on:\n  pull_request_target:\n")
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert "pull_request_target runs with base-repo secrets; forbidden" in combined(proc)


def test_path_spelling_of_secrets_directory_is_not_a_credential_reference(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "ci.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - run: echo docs/secrets.NAME and ${{ secrets.GITHUB_TOKEN }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode == 0, combined(proc)


def test_local_reusable_workflow_is_followed(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "ci.yml",
        """\
on:
  pull_request:
jobs:
  call:
    uses: ./.github/workflows/reusable.yml
""",
    )
    add_workflow(
        repo,
        "reusable.yml",
        """\
on:
  workflow_call:
jobs:
  call:
    steps:
      - run: echo ${{ secrets.R2_STATE_ACCESS_KEY_ID }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    output = combined(proc)
    assert (
        ".github/workflows/reusable.yml: pull_request workflow references secrets.R2_STATE_ACCESS_KEY_ID"
        in output
    )


def test_missing_local_reusable_workflow_fails(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "ci.yml",
        """\
on:
  pull_request:
jobs:
  call:
    uses: ./.github/workflows/missing.yml
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert "a pull_request workflow uses a local workflow that is not here" in combined(proc)


def test_exempt_workflow_must_keep_its_guard_markers(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(repo, "tofu-plan-pr.yml", exempt_workflow(with_guards=False))
    proc = run_checker(repo)
    assert proc.returncode != 0
    output = combined(proc)
    assert "missing guard 'fork-only'" in output
    assert "missing guard 'read-only-probe'" in output


def test_exempt_workflow_with_guards_and_read_only_credentials_passes(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(repo, "tofu-plan-pr.yml", exempt_workflow())
    proc = run_checker(repo)
    assert proc.returncode == 0, combined(proc)


def test_exempt_workflow_may_not_hold_write_credentials(tmp_path: Path):
    repo = git_repo(tmp_path)
    workflow = exempt_workflow() + "      - run: echo ${{ secrets.CLOUDFLARE_API_TOKEN }}\n"
    add_workflow(repo, "tofu-plan-pr.yml", workflow)
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert "the pre-merge plan may hold only the read-only credentials" in combined(proc)


def add_action(repo: Path, name: str, text: str) -> None:
    directory = repo / ".github" / "actions" / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "action.yml").write_text(text)


def test_pr_workflow_follows_local_composite_action_secrets(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - uses: ./.github/actions/demo
""",
    )
    add_action(
        repo,
        "demo",
        """\
runs:
  using: composite
  steps:
    - shell: bash
      run: echo ${{ secrets.R2_STATE_ACCESS_KEY_ID }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert (
        ".github/actions/demo/action.yml: pull_request workflow references "
        "secrets.R2_STATE_ACCESS_KEY_ID" in combined(proc)
    )


def test_pr_workflow_follows_transitive_composite_actions(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - uses: ./.github/actions/outer
""",
    )
    add_action(
        repo,
        "outer",
        """\
runs:
  using: composite
  steps:
    - uses: ./.github/actions/inner
""",
    )
    add_action(
        repo,
        "inner",
        """\
runs:
  using: composite
  steps:
    - shell: bash
      run: echo ${{ secrets.TAILSCALE_OAUTH_CLIENT_SECRET }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert (
        ".github/actions/inner/action.yml: pull_request workflow references "
        "secrets.TAILSCALE_OAUTH_CLIENT_SECRET" in combined(proc)
    )


def test_missing_local_composite_action_fails(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - uses: ./.github/actions/missing
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert "a pull_request workflow uses a local action that is not here" in combined(proc)


def test_composite_action_with_only_github_token_passes(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yml",
        """\
on:
  pull_request:
jobs:
  check:
    steps:
      - uses: ./.github/actions/demo
""",
    )
    add_action(
        repo,
        "demo",
        """\
runs:
  using: composite
  steps:
    - shell: bash
      run: echo ${{ secrets.GITHUB_TOKEN }}
""",
    )
    proc = run_checker(repo)
    assert proc.returncode == 0, combined(proc)
