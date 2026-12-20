"""Fixtures for the native Materia unit contract suite."""

from __future__ import annotations

from pathlib import Path

import pytest
from homelab.materia.source import STATE_RELATIVE


@pytest.fixture
def state_root(repo_root: Path) -> Path:
    """The exact hand-maintained native Materia source root."""
    return repo_root / STATE_RELATIVE
