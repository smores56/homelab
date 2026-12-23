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
SECRET = "synthetic-restic-value"

FAKE_SOPS = r"""
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
log = os.environ.get("CALL_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write("sops " + " ".join(args) + "\n")
if "rotate" in args:
    vault = Path(args[-1])
    vault.write_text("synthetic-rotated-ciphertext\n", encoding="utf-8")
    sys.exit(0)
if "--decrypt" in args and "--extract" in args:
    key = args[args.index("--extract") + 1]
    if key != '["hosts"]["server"]["restic"]["password"]':
        print(f"unexpected extract {key}", file=sys.stderr)
        sys.exit(2)
    sys.stdout.write(os.environ["FAKE_SECRET"])
    sys.exit(0)
if "--decrypt" in args:
    sys.stdout.write("synthetic-rotated-ciphertext\n")
    sys.exit(0)
print("unexpected fake sops invocation", file=sys.stderr)
sys.exit(2)
"""

FAKE_AGE_ENCRYPT = r"""
import json
import os
import sys

args = sys.argv[1:]
log = os.environ.get("CALL_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write("age " + " ".join(args) + "\n")
if "--encrypt" not in args:
    print("fake age expected --encrypt", file=sys.stderr)
    sys.exit(2)
data = sys.stdin.buffer.read()
sys.stdout.buffer.write(b"FAKEAGE1\n" + data[::-1])
"""


def _run(
    args: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def write_stub(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def make_work_repo(tmp_path: Path) -> dict[str, Path]:
    work = tmp_path / "repo"
    (work / "units/materia/state/secrets").mkdir(parents=True)
    (work / "units/secrets/state").mkdir(parents=True)
    vault = work / "units/materia/state/secrets/vault.yml"
    vault.write_text("synthetic-vault-ciphertext\n", encoding="utf-8")
    (work / ".sops.yaml").write_text("creation_rules: []\n", encoding="utf-8")
    index = work / "units/secrets/state/index.json"
    index.write_text(
        json.dumps(
            {
                "bundles": {"restic-password.yaml": "boot-secrets"},
                "outputs": [
                    {
                        "name": "restic-password.yaml",
                        "bundle": "boot-secrets",
                        "key": "hosts.server.restic.password",
                        "uid": "root",
                        "gid": "root",
                        "mode": "0400",
                        "consumer": "units/materia/state/components/backups/profiles.toml",
                        "output": "value",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    bin_dir = tmp_path / "bin"
    sops_impl = tmp_path / "fake_sops.py"
    age_impl = tmp_path / "fake_age.py"
    sops_impl.write_text(FAKE_SOPS, encoding="utf-8")
    age_impl.write_text(FAKE_AGE_ENCRYPT, encoding="utf-8")
    sops = write_stub(
        bin_dir / "sops", f"#!/bin/sh\nexec '{sys.executable}' '{sops_impl}' \"$@\"\n"
    )
    age = write_stub(bin_dir / "age", f"#!/bin/sh\nexec '{sys.executable}' '{age_impl}' \"$@\"\n")
    log = tmp_path / "calls.log"
    log.write_text("", encoding="utf-8")
    destination = tmp_path / "dst" / "boot-secrets"
    destination.parent.mkdir()
    return {
        "work": work,
        "vault": vault,
        "index": index,
        "sops": sops,
        "age": age,
        "log": log,
        "destination": destination,
        "bin": bin_dir,
    }


def operator_env(fixture: dict[str, Path], **extra: str) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{fixture['bin']}{os.pathsep}{env['PATH']}",
            "CALL_LOG": str(fixture["log"]),
            "FAKE_SECRET": SECRET,
            "SOPS_BIN": str(fixture["sops"]),
            "AGE_BIN": str(fixture["age"]),
            "SMORTRESS_BOOT_SECRETS_DEST": str(fixture["destination"]),
            "SMORTRESS_ROOT_CMD": "",
            "SMORTRESS_STAGE_OWNER": USER,
            "SMORTRESS_STAGE_GROUP": GROUP,
        }
    )
    env.update(extra)
    return env


def test_list_shows_the_output_bundle_and_consumer(repo_root: Path) -> None:
    result = _run([*CLI, "secrets-operator", "list"], repo_root)
    assert result.returncode == 0, result.stderr
    rows = [
        line
        for line in result.stdout.splitlines()
        if line.startswith("restic-password.yaml\tboot-secrets\t")
    ]
    assert len(rows) == 1


def test_stage_renders_the_encrypted_boot_bundle_with_its_mode(
    repo_root: Path, tmp_path: Path
) -> None:
    fixture = make_work_repo(tmp_path)
    result = _run(
        [*CLI, "secrets-operator", "stage", "restic-password.yaml", "--no-restart"],
        fixture["work"],
        env=operator_env(fixture),
    )
    assert result.returncode == 0, result.stderr
    staged = fixture["destination"]
    assert staged.is_file()
    assert not (staged.parent / f"{staged.name}.new").exists()
    assert staged.read_bytes().startswith(b"FAKEAGE1\n")
    assert staged.read_bytes() != fixture["vault"].read_bytes()
    assert staged.stat().st_mode & 0o777 == 0o600
    assert "staged boot-secrets into" in result.stdout
    assert (
        "restic-password.yaml: units/materia/state/components/backups/profiles.toml"
        in result.stdout
    )
    assert SECRET not in result.stdout + result.stderr
    calls = fixture["log"].read_text(encoding="utf-8").splitlines()
    assert len(calls) == 2
    assert calls[0].startswith("sops --decrypt ")
    assert calls[1].startswith("age --encrypt --recipient ")
    assert SECRET not in "\n".join(calls)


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


def test_rotate_re_wraps_the_vault_and_stages_a_fresh_boot_bundle(tmp_path: Path) -> None:
    fixture = make_work_repo(tmp_path)
    systemctl = write_stub(
        fixture["bin"] / "systemctl",
        f'#!/bin/sh\nprintf "systemctl %s\\n" "$*" >>"{fixture["log"]}"\nexit 0\n',
    )
    env = operator_env(fixture, SMORTRESS_SYSTEMCTL=str(systemctl))
    result = _run(
        [*CLI, "secrets-operator", "rotate", "restic-password.yaml"],
        fixture["work"],
        env=env,
    )
    assert result.returncode == 0, result.stderr
    calls = fixture["log"].read_text(encoding="utf-8").splitlines()
    assert calls[0] == (
        f"sops --config {fixture['work'] / '.sops.yaml'} rotate --in-place {fixture['vault']}"
    )
    assert any(call.startswith("age --encrypt --recipient ") for call in calls)
    assert calls[-1] == "systemctl restart sops-decrypt.service"
    destination = fixture["destination"]
    assert destination.read_bytes().startswith(b"FAKEAGE1\n")
    assert destination.read_bytes() != fixture["vault"].read_bytes()
    assert destination.stat().st_mode & 0o777 == 0o600
    assert f"generated a new data key for {fixture['vault']}" in result.stdout
    assert "staged boot-secrets into" in result.stdout
    assert "restarted sops-decrypt.service" in result.stdout
    assert SECRET not in result.stdout + result.stderr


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
    assert "index, manifest and vault keys agree" in result.stdout
