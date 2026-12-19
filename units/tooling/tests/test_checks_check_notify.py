"""CLI smoke for the notify declaration checker."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def run_checker(repo_root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "check-notify"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def test_check_notify_passes_on_the_repository(repo_root: Path):
    proc = run_checker(repo_root)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "checks, 0 problems" in proc.stdout


def test_check_notify_help_exits_zero(repo_root: Path):
    proc = subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "check-notify", "--help"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "usage: check-notify" in proc.stdout
