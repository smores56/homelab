"""CLI smoke for the rendered boot plane graph checker."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_check_plane_graph_passes_on_the_repository(repo_root: Path):
    proc = subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "check-plane-graph"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "checks, 0 problems" in proc.stdout
