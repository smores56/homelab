"""Shared fixtures for the machine secrets unit tests."""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest


def run_command(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def policy_path(repo_root: Path) -> Path:
    return repo_root / "infra" / "scripts" / "sops-policy.py"


@pytest.fixture
def scratch_repo(
    policy_path: Path,
) -> Callable[[Path, str], tuple[Path, list[str]]]:
    """Create a scratch git checkout holding one rendered policy profile."""

    def make(tmp_path: Path, profile: str) -> tuple[Path, list[str]]:
        repo = tmp_path / "repo"
        repo.mkdir()
        configs = {
            "platform": ".sops.yaml",
            "apps": ".sops.yaml",
            "dotfiles": "common/.config/sops/sops.yaml",
        }
        assert profile in configs
        if profile == "platform":
            (repo / "units" / "secrets" / "state").mkdir(parents=True)
        else:
            (repo / "secrets").mkdir()
        rendered = run_command([sys.executable, str(policy_path), "render", "--profile", profile])
        assert rendered.returncode == 0, rendered.stderr
        config = repo / configs[profile]
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(rendered.stdout, encoding="utf-8")
        recipients = re.findall(r"age1[0-9a-z]+", rendered.stdout.split("creation_rules:", 1)[0])
        initialized = run_command(["git", "init", "-q", str(repo)])
        assert initialized.returncode == 0, initialized.stderr
        return repo, recipients

    return make
