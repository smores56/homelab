"""OpenTofu formatting and offline validation checks for the native state."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_tofu_sources_are_canonically_formatted(repo_root: Path) -> None:
    tofu = shutil.which("tofu")
    if tofu is None:
        pytest.skip("tofu is not on PATH (mise installs it; CI runs this group)")
    result = subprocess.run(
        [tofu, "fmt", "-check", "-recursive", "units/tofu/state"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
