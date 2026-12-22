"""Boot-output index, manifest shadow and generated documentation checks."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.secrets import bundle_path, load_index
from homelab.tooling import secrets as tooling_secrets
from homelab.tooling.secrets import yaml_key_paths


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def test_the_bundle_paths_resolve_every_indexed_output(repo_root: Path) -> None:
    index = load_index(repo_root)
    assert "operator" not in index
    outputs = index.get("outputs", [])
    assert isinstance(outputs, list) and outputs
    central = repo_root / "units/materia/state/secrets/vault.yml"
    assert central.is_file(), "units/materia/state/secrets/vault.yml"
    assert central.stat().st_size > 0
    assert index.get("bundles") == {output["name"]: "boot-secrets" for output in outputs}
    paths = yaml_key_paths(central.read_text(encoding="utf-8"))
    for output in outputs:
        assert output["bundle"] == "boot-secrets"
        assert bundle_path(repo_root, output["bundle"]) == central
        assert tuple(output["key"].split(".")) in paths, output["key"]


def test_the_shadow_check_renders_the_committed_manifest(repo_root: Path) -> None:
    result = run(
        [sys.executable, "-m", "homelab.tooling.cli", "secrets-check", "--shadow"],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    assert "output(s) render the committed manifest" in result.stdout


def test_the_full_check_resolves_the_central_vault(repo_root: Path) -> None:
    result = run(
        [sys.executable, "-m", "homelab.tooling.cli", "secrets-check"],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    assert "output(s), 1 bundle(s)" in result.stdout


def test_the_document_table_is_checked_against_the_index(repo_root: Path) -> None:
    result = run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "secrets-index",
            "table",
            "--check",
        ],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    assert "output(s) render" in result.stdout


def test_the_rendered_table_names_the_central_vault_and_boot_bundle(repo_root: Path) -> None:
    result = run(
        [sys.executable, "-m", "homelab.tooling.cli", "secrets-index", "table"],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    rows = [line for line in result.stdout.splitlines() if line.startswith("| `")]
    assert rows
    assert all("`units/materia/state/secrets/vault.yml`" in row for row in rows)
    assert all("projected into `boot-secrets`" in row for row in rows)
    assert "`hosts.server.smores.password_hash`" in result.stdout


def test_no_secret_row_is_hand_kept_outside_the_generated_table(repo_root: Path) -> None:
    document = (repo_root / "docs/secrets.md").read_text(encoding="utf-8")
    lines = document.splitlines()
    start = lines.index(
        "<!-- BEGIN GENERATED: secrets table (homelab-tooling secrets-index table) -->"
    )
    end = lines.index("<!-- END GENERATED: secrets table -->")
    outside = [
        line
        for line in [*lines[:start], *lines[end + 1 :]]
        if re.match(r"^\| `[a-z0-9-]+\.yaml`", line)
    ]
    assert outside == []
    assert document.count("BEGIN GENERATED: secrets table") == 1


def _write_malicious_shadow_fixture(tmp_path: Path, output: dict[str, object]) -> Path:
    repo = tmp_path / "repo"
    vault = repo / "units/materia/state/secrets/vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text(
        """\
dotfiles:
  engine:
    ssh:
      smortress_private_key: ENC[AES256_GCM,data:synthetic,type:str]
hosts:
  server:
    restic:
      password: ENC[AES256_GCM,data:synthetic,type:str]
sops:
  age:
    - recipient: """
        + "age1"
        + "a" * 20
        + """
""",
        encoding="utf-8",
    )
    index = {
        "bundles": {str(output["name"]): "boot-secrets"},
        "outputs": [output],
    }
    (repo / "units/secrets/state").mkdir(parents=True)
    (repo / "units/secrets/state/index.json").write_text(json.dumps(index), encoding="utf-8")
    manifest = repo / "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(tooling_secrets.render_manifest(index), encoding="utf-8")
    return repo


@pytest.mark.parametrize(
    ("output", "message"),
    [
        (
            {
                "name": "restic-password.yaml",
                "bundle": "boot-secrets",
                "key": "hosts.server.restic.password",
                "uid": "smores",
                "gid": "smores",
                "mode": "0400",
                "output": "value",
            },
            "owner must be root:root",
        ),
        (
            {
                "name": "ssh.yaml",
                "bundle": "boot-secrets",
                "key": "dotfiles.engine.ssh.smortress_private_key",
                "uid": "root",
                "gid": "root",
                "mode": "0400",
                "output": "value",
            },
            "must be under hosts.server",
        ),
        (
            {
                "name": "whole.yaml",
                "bundle": "boot-secrets",
                "key": "*",
                "uid": "root",
                "gid": "root",
                "mode": "0400",
                "output": "document",
            },
            "wildcard key is not allowed",
        ),
    ],
)
def test_boot_output_owners_keys_and_wildcards_are_restricted_without_decrypting(
    tmp_path: Path, output: dict[str, object], message: str
) -> None:
    repo = _write_malicious_shadow_fixture(tmp_path, output)
    result = run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "secrets-check",
            "--shadow",
            "--repo",
            str(repo),
        ]
    )
    assert result.returncode != 0
    assert message in result.stderr
