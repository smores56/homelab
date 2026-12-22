"""Behavior of the workflow action pin guard."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PINNED = "actions/checkout@08c6903cd8c0fde910a37f88322edcfb5dd907a8"


def git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def run_checker(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "check-action-pins"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def add_workflow(repo: Path, name: str, text: str) -> None:
    directory = repo / ".github" / "workflows"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text)


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_no_workflow_files_is_a_success(tmp_path: Path):
    repo = git_repo(tmp_path)
    proc = run_checker(repo)
    assert proc.returncode == 0
    assert "no workflow files under .github/workflows" in combined(proc)


def test_pinned_remote_and_local_references_pass(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yml",
        f"""\
jobs:
  check:
    steps:
      - uses: {PINNED} # v5
      - uses: ./local-action
      - uses: docker://alpine:3.20
""",
    )
    proc = run_checker(repo)
    assert proc.returncode == 0, combined(proc)
    assert "all action references are SHA-pinned" in combined(proc)


def test_repository_workflows_are_pinned(repo_root: Path):
    proc = run_checker(repo_root)
    assert proc.returncode == 0, combined(proc)
    assert "all action references are SHA-pinned" in combined(proc)


def test_unpinned_tag_fails_with_file_and_line(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yml",
        """\
jobs:
  check:
    steps:
      - uses: actions/checkout@v5
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    output = combined(proc)
    assert (
        ".github/workflows/check.yml:4: action is not pinned to a full SHA: actions/checkout@v5"
        in output
    )
    assert "pin every action to a 40-character commit SHA" in output


def test_quoted_and_dash_list_references_are_checked(tmp_path: Path):
    repo = git_repo(tmp_path)
    add_workflow(
        repo,
        "check.yaml",
        f"""\
jobs:
  check:
    steps:
      - uses: "{PINNED}"
      - uses: 'actions/setup-python@v5'
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert "actions/setup-python@v5" in combined(proc)


def add_action(repo: Path, name: str, text: str) -> None:
    directory = repo / ".github" / "actions" / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "action.yml").write_text(text)


def test_composite_action_uses_are_checked_for_sha_pins(tmp_path: Path) -> None:
    repo = git_repo(tmp_path)
    add_action(
        repo,
        "demo",
        """\
runs:
  using: composite
  steps:
    - uses: actions/checkout@v5
""",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert (
        ".github/actions/demo/action.yml:4: action is not pinned to a full SHA: "
        "actions/checkout@v5" in combined(proc)
    )


def test_pinned_composite_action_passes(tmp_path: Path) -> None:
    repo = git_repo(tmp_path)
    add_action(
        repo,
        "demo",
        f"""\
runs:
  using: composite
  steps:
    - uses: {PINNED} # v5
    - uses: ./.github/actions/other
    - shell: bash
      run: echo ok
""",
    )
    proc = run_checker(repo)
    assert proc.returncode == 0, combined(proc)
