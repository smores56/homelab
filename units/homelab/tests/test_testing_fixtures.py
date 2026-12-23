"""The shared homelab.testing pytest plugin exposes real workspace fixtures."""

from __future__ import annotations

from pathlib import Path


def test_repo_root_points_at_the_uv_workspace(repo_root: Path) -> None:
    manifest = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.uv.workspace]" in manifest
    assert (repo_root / "units/homelab/pyproject.toml").is_file()


def test_workspace_pyproject_fixture_loads_the_root_manifest(
    workspace_pyproject: dict,
) -> None:
    workspace = workspace_pyproject["tool"]["uv"]["workspace"]
    assert workspace["members"] == [
        "units/*",
        "units/hosts/*",
        "units/agents/*",
        "units/dotfiles/*",
    ]
    assert {"units/hosts", "units/agents", "units/dotfiles"} <= set(workspace["exclude"])
    assert {
        "units/agents/agent-runtime",
        "units/agents/assistant",
        "units/agents/browser",
    } <= set(workspace["exclude"])
    assert workspace_pyproject["project"]["requires-python"] == ">=3.14"
