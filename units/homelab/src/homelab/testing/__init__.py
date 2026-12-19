"""Shared pytest fixtures for homelab unit suites."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest


def _workspace_root() -> Path:
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        manifest = parent / "pyproject.toml"
        if manifest.is_file() and "[tool.uv.workspace]" in manifest.read_text(encoding="utf-8"):
            return parent
    raise RuntimeError("could not locate the homelab uv workspace root")


@pytest.fixture
def repo_root() -> Path:
    """The repository root containing the uv workspace."""
    return _workspace_root()


@pytest.fixture
def workspace_pyproject(repo_root: Path) -> dict:
    """The parsed root pyproject.toml for workspace assertions."""
    return tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
