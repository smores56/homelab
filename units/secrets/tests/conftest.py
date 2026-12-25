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
def tooling_cli() -> list[str]:
    return [sys.executable, "-m", "homelab.tooling.cli"]


@pytest.fixture
def scratch_repo(
    tooling_cli: list[str],
) -> Callable[[Path], tuple[Path, list[str]]]:
    """Create a scratch git checkout holding the rendered central-vault policy."""

    def make(tmp_path: Path) -> tuple[Path, list[str]]:
        repo = tmp_path / "repo"
        (repo / "secrets").mkdir(parents=True)
        (repo / "components").mkdir()
        rendered = run_command([*tooling_cli, "sops-policy", "render", "--profile", "platform"])
        assert rendered.returncode == 0, rendered.stderr
        config = repo / ".sops.yaml"
        config.write_text(rendered.stdout, encoding="utf-8")
        recipients = re.findall(r"age1[0-9a-z]+", rendered.stdout.split("creation_rules:", 1)[0])
        initialized = run_command(["git", "init", "-q", str(repo)])
        assert initialized.returncode == 0, initialized.stderr
        return repo, recipients

    return make
