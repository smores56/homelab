"""The containers policy renderer composes the shared contract with one role table."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

POLICY_DIR = Path("units/platform/state/containers")
RENDERER = POLICY_DIR / "render-policy.sh"


def run_renderer(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(repo_root / RENDERER), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_each_role_renders_the_base_contract_plus_its_registry_table(repo_root: Path):
    assert os.access(repo_root / RENDERER, os.X_OK)
    base = json.loads((repo_root / POLICY_DIR / "policy.json").read_text())
    for table_path in sorted((repo_root / POLICY_DIR / "policy.d").glob("*.json")):
        role = table_path.stem
        proc = run_renderer(repo_root, role)
        assert proc.returncode == 0, proc.stderr
        rendered = json.loads(proc.stdout)
        assert rendered["default"] == base["default"]
        assert rendered["transports"]["docker"] == json.loads(table_path.read_text())


def test_missing_role_table_is_refused(repo_root: Path):
    proc = run_renderer(repo_root, "nas")
    assert proc.returncode == 2
    assert "no registry table" in proc.stderr
    assert "policy.d/nas.json" in proc.stderr


def test_usage_error_names_roles(repo_root: Path):
    proc = run_renderer(repo_root)
    assert proc.returncode == 2
    assert "usage:" in proc.stderr
    assert "roles:" in proc.stderr
