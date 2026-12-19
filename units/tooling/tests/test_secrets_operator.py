"""Operator CLI behavior against the committed secrets index and ciphertext."""

from __future__ import annotations

import grp
import os
import pwd
import subprocess
import sys
from pathlib import Path

CLI = [sys.executable, "-m", "homelab.tooling.cli"]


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
        if line.startswith("restic-password.yaml\tboot.json\t")
    ]
    assert len(rows) == 1


def test_stage_writes_the_bundle_with_its_mode(repo_root: Path, tmp_path: Path) -> None:
    destination = tmp_path / "dst"
    env = os.environ.copy()
    env.update(
        {
            "SMORTRESS_SECRETS_SRC": str(destination),
            "SMORTRESS_ROOT_CMD": "",
            "SMORTRESS_STAGE_OWNER": pwd.getpwuid(os.getuid()).pw_name,
            "SMORTRESS_STAGE_GROUP": grp.getgrgid(os.getgid()).gr_name,
        }
    )
    result = _run(
        [*CLI, "secrets-operator", "stage", "restic-password.yaml", "--no-restart"],
        repo_root,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    staged = destination / "boot.json"
    assert staged.is_file()
    assert staged.stat().st_size > 0
    assert staged.stat().st_mode & 0o777 == 0o600
    assert "staged boot.json into" in result.stdout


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
    assert "units/secrets/state/boot.json" in log.read_text(encoding="utf-8")


def test_verify_runs_the_keyless_checks(repo_root: Path) -> None:
    result = _run([*CLI, "secrets-operator", "verify"], repo_root)
    assert result.returncode == 0, result.stderr
    assert "canonical" in result.stdout
    assert "render the committed manifest" in result.stdout
