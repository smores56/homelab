"""SOPS drift checker behavior and mutation tests."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def commit(repo: Path) -> None:
    added = run(["git", "-C", str(repo), "add", "-A"])
    assert added.returncode == 0, added.stderr
    committed = run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ]
    )
    assert committed.returncode == 0, committed.stderr


@pytest.fixture
def drift_fixture(tmp_path: Path, repo_root: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for relative in (
        "infra/scripts/sops-policy.py",
        "infra/scripts/check/sops-drift.sh",
        "infra/scripts/check/lib.sh",
        ".sops.yaml",
        "units/secrets/state/boot.json",
    ):
        destination = repo / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / relative, destination)
    initialized = run(["git", "init", "-q", str(repo)])
    assert initialized.returncode == 0, initialized.stderr
    commit(repo)
    return repo


def drift_output(repo: Path) -> subprocess.CompletedProcess[str]:
    return run(["bash", str(repo / "infra/scripts/check/sops-drift.sh")], cwd=repo)


def mutation_fails(repo: Path, fragment: str, mutate: Callable[[Path], None]) -> None:
    mutate(repo)
    result = drift_output(repo)
    output = result.stdout + result.stderr
    assert result.returncode != 0, (
        f"the comparison passed a mutated tree; it was looking for {fragment}"
    )
    assert fragment in output


def test_the_drift_comparison_passes_on_the_committed_tree(repo_root: Path) -> None:
    result = run(["bash", str(repo_root / "infra/scripts/check/sops-drift.sh")], cwd=repo_root)
    assert result.returncode == 0, result.stderr
    assert "FAIL" not in result.stdout
    assert "checks, 0 problems" in result.stdout
    assert "the policy check accepts the ciphertext and config" in result.stdout


def test_the_committed_config_is_the_render_of_the_committed_policy(repo_root: Path) -> None:
    rendered = run(
        [
            sys.executable,
            str(repo_root / "infra/scripts/sops-policy.py"),
            "render",
            "--profile",
            "platform",
        ],
        cwd=repo_root,
    )
    assert rendered.returncode == 0, rendered.stderr
    committed = (repo_root / ".sops.yaml").read_text(encoding="utf-8")
    assert rendered.stdout == committed


def test_the_drift_checker_is_tracked_as_an_executable(repo_root: Path) -> None:
    result = run(
        ["git", "-C", str(repo_root), "ls-files", "-s", "infra/scripts/check/sops-drift.sh"]
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split()[0] == "100755"


def test_a_tracked_symlink_is_not_read_as_a_ciphertext(drift_fixture: Path) -> None:
    link = drift_fixture / "hosts" / "laptop" / "rootfs" / "etc" / "greetd" / "config.toml"
    link.parent.mkdir(parents=True)
    link.symlink_to("/usr/share/greetd/config.toml")
    commit(drift_fixture)
    result = run(
        [
            sys.executable,
            str(drift_fixture / "infra/scripts/sops-policy.py"),
            "check",
            "--repo",
            str(drift_fixture),
        ]
    )
    assert result.returncode == 0, result.stderr


def test_the_comparison_fetches_and_pins_nothing_from_dotfiles(repo_root: Path) -> None:
    checker = (repo_root / "infra/scripts/check/sops-drift.sh").read_text(encoding="utf-8")
    for token in ("dotfiles_ref", "smores56/dotfiles", "git fetch"):
        assert token not in checker


def test_the_comparison_runs_the_keyless_policy_check(repo_root: Path) -> None:
    checker = (repo_root / "infra/scripts/check/sops-drift.sh").read_text(encoding="utf-8")
    assert "check --repo" in checker


def test_the_ci_check_job_runs_the_drift_guards(repo_root: Path) -> None:
    workflow = (repo_root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    match = re.search(r"(?ms)^  check:\n.*?(?=^  [a-z-]+:\n|\Z)", workflow)
    assert match is not None
    job = match.group(0)
    assert "infra/scripts/check/sops-drift.sh" in job
    assert "infra/scripts/check/plane-graph.sh" in job


def test_a_config_with_an_edited_recipient_fails(drift_fixture: Path) -> None:
    def mutate(repo: Path) -> None:
        config = repo / ".sops.yaml"
        text, count = re.subn(
            r"(?m)^  - &yk3 .*$", "  - &yk3 age1replaced", config.read_text(encoding="utf-8")
        )
        assert count == 1
        config.write_text(text, encoding="utf-8")

    mutation_fails(drift_fixture, "the committed config is the canonical render", mutate)


def test_a_config_with_an_edited_creation_rule_fails(drift_fixture: Path) -> None:
    def mutate(repo: Path) -> None:
        config = repo / ".sops.yaml"
        text, count = re.subn(
            r"(?m)^  - path_regex: .*$",
            "  - path_regex: ^units/secrets/state/.*$",
            config.read_text(encoding="utf-8"),
        )
        assert count == 1
        config.write_text(text, encoding="utf-8")

    mutation_fails(drift_fixture, "the committed config is the canonical render", mutate)


def test_a_missing_config_fails(drift_fixture: Path) -> None:
    mutation_fails(
        drift_fixture,
        "the committed config is the canonical render",
        lambda repo: (repo / ".sops.yaml").unlink(),
    )


def test_a_ciphertext_with_a_rewritten_recipient_fails(drift_fixture: Path) -> None:
    def mutate(repo: Path) -> None:
        boot = repo / "units/secrets/state/boot.json"
        data, count = re.subn(rb"age1[0-9a-z]{20,}", b"age1replaced", boot.read_bytes(), count=1)
        assert count == 1
        boot.write_bytes(data)

    mutation_fails(drift_fixture, "recipients are", mutate)
