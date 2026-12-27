"""The shared homelab.testing pytest plugin exposes real workspace fixtures."""

from __future__ import annotations

from pathlib import Path


def test_repo_root_points_at_the_uv_workspace(repo_root: Path) -> None:
    manifest = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.uv.workspace]" in manifest
    assert (repo_root / "packages/control/pyproject.toml").is_file()


def test_workspace_pyproject_fixture_loads_the_root_manifest(
    workspace_pyproject: dict,
) -> None:
    workspace = workspace_pyproject["tool"]["uv"]["workspace"]
    assert workspace["members"] == [
        "dotfiles/engine",
        "hosts/edge",
        "hosts/laptop",
        "hosts/server",
        "hosts/tang",
        "images/recovery",
        "packages/boot",
        "packages/control",
        "packages/proxy",
        "packages/sdlc",
        "packages/testing",
    ]
    assert "exclude" not in workspace
    assert workspace_pyproject["project"]["requires-python"] == ">=3.14"
