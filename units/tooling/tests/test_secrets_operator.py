"""Operator CLI behavior against the committed secrets index and ciphertext."""

from __future__ import annotations

import grp
import json
import os
import pwd
import subprocess
import sys
from pathlib import Path

CLI = [sys.executable, "-m", "homelab.tooling.cli"]
USER = pwd.getpwuid(os.getuid()).pw_name
GROUP = grp.getgrgid(os.getgid()).gr_name


def _run(
    args: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def test_list_shows_the_output_bundle_and_consumer(repo_root: Path) -> None:
    result = _run([*CLI, "secrets-operator", "list"], repo_root)
    assert result.returncode == 0, result.stderr
    rows = [
        line
        for line in result.stdout.splitlines()
        if line.startswith("restic-password.yaml\tvault.yml\t")
    ]
    assert len(rows) == 1


def test_stage_writes_the_bundle_with_its_mode(repo_root: Path, tmp_path: Path) -> None:
    destination = tmp_path / "dst"
    env = os.environ.copy()
    env.update(
        {
            "SMORTRESS_SECRETS_SRC": str(destination),
            "SMORTRESS_ROOT_CMD": "",
            "SMORTRESS_STAGE_OWNER": USER,
            "SMORTRESS_STAGE_GROUP": GROUP,
        }
    )
    result = _run(
        [*CLI, "secrets-operator", "stage", "restic-password.yaml", "--no-restart"],
        repo_root,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    staged = destination / "vault.yml"
    assert staged.is_file()
    assert staged.read_bytes() == (repo_root / "units/materia/state/secrets/vault.yml").read_bytes()
    assert staged.stat().st_mode & 0o777 == 0o600
    assert "staged vault.yml into" in result.stdout


def test_edit_opens_the_committed_ciphertext(repo_root: Path, tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sops = bin_dir / "sops"
    sops.write_text('#!/bin/sh\nprintf \'%s\\n\' "$@" >"$SOPS_LOG"\n', encoding="utf-8")
    sops.chmod(0o755)
    log = tmp_path / "sops.args"
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}{os.pathsep}{env['PATH']}",
            "SOPS_LOG": str(log),
            "SOPS_BIN": "sops",
        }
    )
    result = _run([*CLI, "secrets-operator", "edit", "restic-password.yaml"], repo_root, env=env)
    assert result.returncode == 0, result.stderr
    assert "units/materia/state/secrets/vault.yml" in log.read_text(encoding="utf-8")


def test_rotate_re_wraps_and_stages_the_central_vault(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    (work / "units" / "secrets" / "state").mkdir(parents=True)
    vault = work / "units" / "materia" / "state" / "secrets" / "vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text("synthetic-ciphertext\n", encoding="utf-8")
    (work / ".sops.yaml").write_text("creation_rules: []\n", encoding="utf-8")
    (work / "units" / "secrets" / "state" / "index.json").write_text(
        json.dumps(
            {
                "bundles": {"restic-password.yaml": "vault.yml"},
                "outputs": [
                    {
                        "name": "restic-password.yaml",
                        "bundle": "vault.yml",
                        "key": "hosts.server.restic.password",
                        "uid": "root",
                        "gid": "root",
                        "mode": "0400",
                        "consumer": "units/materia/state/components/agent/profiles.toml",
                        "output": "value",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    sops = bin_dir / "sops"
    sops.write_text(
        '#!/bin/sh\nprintf \'sops %s\\n\' "$*" >>"$CALL_LOG"\nexit 0\n',
        encoding="utf-8",
    )
    systemctl = bin_dir / "systemctl"
    systemctl.write_text(
        '#!/bin/sh\nprintf \'systemctl %s\\n\' "$*" >>"$CALL_LOG"\nexit 0\n',
        encoding="utf-8",
    )
    for path in (sops, systemctl):
        path.chmod(0o755)
    destination = tmp_path / "dst"
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}{os.pathsep}{env['PATH']}",
            "CALL_LOG": str(log),
            "SOPS_BIN": str(sops),
            "SMORTRESS_SYSTEMCTL": str(systemctl),
            "SMORTRESS_SECRETS_SRC": str(destination),
            "SMORTRESS_ROOT_CMD": "",
            "SMORTRESS_STAGE_OWNER": USER,
            "SMORTRESS_STAGE_GROUP": GROUP,
        }
    )
    result = _run([*CLI, "secrets-operator", "rotate", "restic-password.yaml"], work, env=env)
    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls[0] == (
        f"sops --config {work / '.sops.yaml'} rotate --in-place {work / 'units/materia/state/secrets/vault.yml'}"
    )
    assert calls[1] == "systemctl restart sops-decrypt.service"
    assert (destination / "vault.yml").read_text(encoding="utf-8") == "synthetic-ciphertext\n"
    assert (destination / "vault.yml").stat().st_mode & 0o777 == 0o600
    assert f"generated a new data key for {vault}" in result.stdout
    assert "staged vault.yml into" in result.stdout
    assert "restarted sops-decrypt.service" in result.stdout


def test_cloudflare_derive_is_not_registered(repo_root: Path) -> None:
    listed = _run([*CLI, "--list"], repo_root)
    assert listed.returncode == 0, listed.stderr
    commands = listed.stdout.splitlines()
    assert "secrets-operator" in commands
    assert "cloudflare-derive" not in commands
    unknown = _run([*CLI, "cloudflare-derive"], repo_root)
    assert unknown.returncode == 2
    assert "unknown command" in unknown.stderr
    for relative in (
        "units/tooling/src/homelab/tooling/secret_operator.py",
        "units/tooling/src/homelab/tooling/secrets.py",
        "units/tooling/src/homelab/tooling/tofu.py",
        "units/recovery/src/homelab/recovery/blob.py",
    ):
        source = (repo_root / relative).read_text(encoding="utf-8")
        for stale in (
            "cloudflare-derive",
            "cloudflare_derive",
            "restic-backup-rw",
            "restic_backup_rw",
        ):
            assert stale not in source, f"{relative} names {stale}"


def test_verify_runs_the_keyless_checks(repo_root: Path) -> None:
    result = _run([*CLI, "secrets-operator", "verify"], repo_root)
    assert result.returncode == 0, result.stderr
    assert "canonical" in result.stdout
    assert "render the committed manifest" in result.stdout
