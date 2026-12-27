"""Shared secrets/index/SOPS-policy helpers and standalone index entrypoint."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from homelab.control.inventory import secrets


def test_the_canonical_policy_render_matches_the_committed_config(repo_root: Path) -> None:
    rendered = secrets.render("platform")
    assert rendered == (repo_root / ".sops.yaml").read_text(encoding="utf-8")
    assert f"homelab-control sops-policy {secrets.DIGEST}" in rendered
    assert "secrets/vault\\.yml$" in rendered
    assert "packages/control/state" not in rendered
    assert "dotfiles/engine/state/secrets" not in rendered
    assert sorted(secrets.PROFILES) == ["platform"]
    with pytest.raises(ValueError, match="unknown secrets bundle"):
        secrets.bundle_relative_path("other.json")


def test_index_helpers_render_metadata_without_decrypting(repo_root: Path) -> None:
    index_path = repo_root / "secrets" / "index.json"
    index = secrets.load_index(index_path)
    manifest = secrets.render_manifest(index)
    rows = manifest.splitlines()
    assert len(rows) == len(index["outputs"])
    for output, row in zip(index["outputs"], rows, strict=True):
        assert row.split()[:6] == [
            output["name"],
            output["bundle"],
            output["key"],
            output["uid"],
            output["gid"],
            output["mode"],
        ]
    assert secrets.index_bundles(index) == ["boot-secrets"]
    assert secrets.index_bundle(index, "notifications.yaml") == "boot-secrets"
    assert secrets.bundle_relative_path("boot-secrets").as_posix() == ("secrets/vault.yml")
    table = secrets.render_table(index)
    assert table.startswith("| Secret | Where it lives | Installed as | Read by |")
    assert "`secrets/vault.yml`" in table
    assert "projected into `boot-secrets`" in table
    assert "`hosts.server.notifications`" in table


def test_the_standalone_index_entrypoint_serves_the_boot_controller(
    repo_root: Path,
) -> None:
    index_path = repo_root / "secrets" / "index.json"
    module_file = Path(secrets.__file__ or "")
    assert module_file.is_file()
    result = subprocess.run(
        [sys.executable, str(module_file), "bundles", "--index", str(index_path)],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["boot-secrets"]
