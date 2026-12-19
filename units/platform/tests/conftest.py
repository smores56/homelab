"""Fixtures shared by the platform unit's behavior tests."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture
def run_sourced(repo_root: Path) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Source a shell library and run a snippet against real temporary files."""

    def run(library: str, snippet: str, *args: str) -> subprocess.CompletedProcess[str]:
        script = 'set -uo pipefail\nlib=$1\nshift\nsource "$lib"\n' + snippet
        return subprocess.run(
            ["bash", "-c", script, "bash", str(repo_root / library), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    return run


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr
