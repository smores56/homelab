"""Fixtures for the native Materia unit contract suite."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from homelab.control.render.state import render, write_output


@pytest.fixture(scope="session")
def state_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A freshly rendered native Materia repository from the named sources."""

    external = os.environ.get("HOMELAB_STATE_ROOT")
    if external:
        return Path(external)
    repo_root = Path(__file__).resolve().parents[4]
    output = tmp_path_factory.mktemp("rendered-state")
    write_output(output, render(repo_root))
    return output
