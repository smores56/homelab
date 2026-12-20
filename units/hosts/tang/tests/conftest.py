"""Shared fixtures for the tang host unit tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def tang_unit(repo_root: Path) -> Path:
    return repo_root / "units/hosts/tang"


@pytest.fixture
def platform_state(repo_root: Path) -> Path:
    return repo_root / "units/platform/state"
