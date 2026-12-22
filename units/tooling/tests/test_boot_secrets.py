"""Synthetic-fixture tests for the age-encrypted server boot secret bundle."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling import boot_secrets

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]
SOURCE = str(REPO / "units/tooling/src")
INDEX = REPO / "units/secrets/state/index.json"
RECIPIENT = "age1fixtureone"
OTHER_RECIPIENT = "age1fixturetwo"
IDENTITY = "AGE-SECRET-KEY-FIXTURE-age1fixtureone\n"
OTHER_IDENTITY = "AGE-SECRET-KEY-FIXTURE-age1fixturetwo\n"
SECRET_VALUES = {
    "restic": "synthetic-restic-value",
    "access": "synthetic-access-id",
    "r2-secret": "synthetic-secret-key",
    "tailscale": "tskey-synthetic",
    "hash": "$6$synthetic$hashvalue",
    "ping": "https://example.invalid/deploy",
}
SOPS_OUTPUTS = {
    '["hosts"]["server"]["restic"]["password"]': "synthetic-restic-value",
    '["hosts"]["server"]["r2"]': (
        "access_key_id: synthetic-access-id\nsecret_access_key: synthetic-secret-key\n"
    ),
    '["hosts"]["server"]["tailscale"]': "auth_key: tskey-synthetic\n",
    '["hosts"]["server"]["smores"]["password_hash"]': "$6$synthetic$hashvalue",
    '["hosts"]["server"]["notifications"]': ("smortress-deploy: https://example.invalid/deploy\n"),
}

FAKE_SOPS_IMPL = r"""
import json
import os
import sys

args = sys.argv[1:]
log = os.environ.get("FAKE_SOPS_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"argv": args}) + "\n")
if os.environ.get("FAKE_SOPS_FAIL"):
    sys.exit(int(os.environ["FAKE_SOPS_FAIL"]))
values = json.loads(os.environ["FAKE_SOPS_VALUES"])
if "--extract" in args:
    key = args[args.index("--extract") + 1]
else:
    print("fake sops expected --extract", file=sys.stderr)
    sys.exit(2)
if key not in values:
    print(f"fake sops has no fixture for {key}", file=sys.stderr)
    sys.exit(2)
sys.stdout.write(values[key])
"""

FAKE_AGE_IMPL = r"""
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
log = os.environ.get("FAKE_AGE_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"argv": args}) + "\n")
if os.environ.get("FAKE_AGE_FAIL"):
    print("age: synthetic encryption failure", file=sys.stderr)
    sys.exit(7)
if "--encrypt" in args:
    recipients = [args[i + 1] for i, arg in enumerate(args) if arg == "--recipient"]
    if not recipients:
        print("age: no recipients", file=sys.stderr)
        sys.exit(1)
    data = sys.stdin.buffer.read()
    sys.stdout.buffer.write(
        b"FAKEAGE1\n" + recipients[0].encode("ascii") + b"\n" + data[::-1]
    )
    sys.exit(0)
if "--decrypt" in args:
    identity = args[args.index("--identity") + 1]
    source = args[-1]
    raw = Path(source).read_bytes()
    header, _, rest = raw.partition(b"\n")
    if header != b"FAKEAGE1":
        print("age: error: invalid header", file=sys.stderr)
        sys.exit(1)
    recipient, _, payload = rest.partition(b"\n")
    marker = "AGE-SECRET-KEY-FIXTURE-" + recipient.decode("ascii")
    key = Path(identity).read_text(encoding="utf-8")
    if marker not in key:
        print("age: error: no identity matched any of the recipients", file=sys.stderr)
        sys.exit(1)
    sys.stdout.buffer.write(payload[::-1])
    sys.exit(0)
print("age: unexpected arguments", file=sys.stderr)
sys.exit(2)
"""


def write_stub(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def make_scripts(tmp_path: Path) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    sops_impl = tmp_path / "fake_sops_impl.py"
    age_impl = tmp_path / "fake_age_impl.py"
    sops_impl.write_text(FAKE_SOPS_IMPL, encoding="utf-8")
    age_impl.write_text(FAKE_AGE_IMPL, encoding="utf-8")
    sops = write_stub(
        bin_dir / "sops",
        f"#!/bin/sh\nexec '{sys.executable}' '{sops_impl}' \"$@\"\n",
    )
    age = write_stub(
        bin_dir / "age",
        f"#!/bin/sh\nexec '{sys.executable}' '{age_impl}' \"$@\"\n",
    )
    vault = tmp_path / "vault.yml"
    vault.write_text("synthetic encrypted fixture\n", encoding="utf-8")
    return {
        "sops": sops,
        "age": age,
        "vault": vault,
        "sops_log": tmp_path / "sops.log",
        "age_log": tmp_path / "age.log",
    }


def run_cli(
    args: list[str],
    *,
    scripts: dict[str, Path],
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": SOURCE,
            "FAKE_SOPS_VALUES": json.dumps(SOPS_OUTPUTS),
            "FAKE_SOPS_LOG": str(scripts["sops_log"]),
            "FAKE_AGE_LOG": str(scripts["age_log"]),
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "boot-secrets", *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def render_args(
    scripts: dict[str, Path],
    out: Path,
    *extra: str,
) -> list[str]:
    return [
        "render",
        "--repo",
        str(REPO),
        "--index",
        str(INDEX),
        "--vault",
        str(scripts["vault"]),
        "--recipient",
        RECIPIENT,
        "--out",
        str(out),
        "--sops-bin",
        str(scripts["sops"]),
        "--age-bin",
        str(scripts["age"]),
        *extra,
    ]


def decode_bundle(path: Path, *, identity: str = IDENTITY) -> dict[str, str]:
    raw = path.read_bytes()
    header, recipient, payload = raw.split(b"\n", 2)
    assert header == b"FAKEAGE1"
    assert recipient.decode("ascii") in identity
    document = json.loads(payload[::-1].decode("utf-8"))
    assert document["format"] == boot_secrets.FORMAT
    return document["outputs"]


def all_plaintext_values() -> list[str]:
    return [*SECRET_VALUES.values(), "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]


def test_render_encrypts_every_boot_leaf_without_printing_or_persisting_plaintext(
    tmp_path: Path,
) -> None:
    scripts = make_scripts(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    out = out_dir / "boot-secrets"
    result = run_cli(render_args(scripts, out), scripts=scripts)
    assert result.returncode == 0, result.stderr
    assert f"wrote age-encrypted boot bundle {out}" in result.stdout
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert sorted(path.name for path in out_dir.iterdir()) == ["boot-secrets"]
    raw = out.read_bytes()
    combined = result.stdout + result.stderr
    for value in all_plaintext_values():
        assert value.encode("utf-8") not in raw
        assert value not in combined
    assert decode_bundle(out) == {
        "restic-password.yaml": "synthetic-restic-value\n",
        "r2-credentials.yaml": (
            "AWS_ACCESS_KEY_ID=synthetic-access-id\n"
            "AWS_SECRET_ACCESS_KEY=synthetic-secret-key\n"
            "AWS_DEFAULT_REGION=auto\n"
        ),
        "tailscale.yaml": "auth_key: tskey-synthetic\n",
        "smores-password-hash.yaml": "$6$synthetic$hashvalue\n",
        "notifications.yaml": "smortress-deploy: https://example.invalid/deploy\n",
    }
    sops_entries = [
        json.loads(line) for line in scripts["sops_log"].read_text(encoding="utf-8").splitlines()
    ]
    assert len(sops_entries) == len(SOPS_OUTPUTS)
    assert {entry["argv"][-1] for entry in sops_entries} == {str(scripts["vault"])}
    assert {entry["argv"][entry["argv"].index("--extract") + 1] for entry in sops_entries} == set(
        SOPS_OUTPUTS
    )
    age_entries = [
        json.loads(line) for line in scripts["age_log"].read_text(encoding="utf-8").splitlines()
    ]
    assert len(age_entries) == 1
    argv = age_entries[0]["argv"]
    assert argv[:3] == ["--encrypt", "--recipient", RECIPIENT]
    assert all(value not in " ".join(argv) for value in SECRET_VALUES.values())
    assert str(scripts["sops_log"]) not in combined
    assert str(scripts["vault"]) not in combined


def test_render_accepts_explicit_input_without_invoking_sops(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    source = tmp_path / "input.json"
    source.write_text(
        json.dumps(
            {
                "hosts": {
                    "server": {
                        "restic": {"password": "input-restic"},
                        "r2": {
                            "access_key_id": "input-access",
                            "secret_access_key": "input-secret",
                        },
                        "tailscale": {"auth_key": "tskey-input"},
                        "smores": {"password_hash": "$6$input$hash"},
                        "notifications": {"smortress-deploy": "https://example.invalid/input"},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "bundle"
    result = run_cli(
        [
            "render",
            "--input",
            str(source),
            "--recipient",
            RECIPIENT,
            "--out",
            str(out),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert result.returncode == 0, result.stderr
    assert decode_bundle(out) == {
        "restic-password.yaml": "input-restic\n",
        "r2-credentials.yaml": (
            "AWS_ACCESS_KEY_ID=input-access\n"
            "AWS_SECRET_ACCESS_KEY=input-secret\n"
            "AWS_DEFAULT_REGION=auto\n"
        ),
        "tailscale.yaml": "auth_key: tskey-input\n",
        "smores-password-hash.yaml": "$6$input$hash\n",
        "notifications.yaml": "smortress-deploy: https://example.invalid/input\n",
    }
    for value in (
        "input-restic",
        "input-access",
        "input-secret",
        "tskey-input",
        "$6$input$hash",
        "example.invalid/input",
    ):
        assert value not in result.stdout + result.stderr
    assert not scripts["sops_log"].exists()
    assert scripts["age_log"].exists()


def test_render_refuses_input_and_vault_together_and_bad_input(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    source = tmp_path / "input.json"
    source.write_text("{}", encoding="utf-8")
    both = run_cli(
        [
            "render",
            "--input",
            str(source),
            "--vault",
            str(scripts["vault"]),
            "--out",
            str(tmp_path / "bundle"),
            "--age-bin",
            str(scripts["age"]),
            "--sops-bin",
            str(scripts["sops"]),
        ],
        scripts=scripts,
    )
    assert both.returncode == 1
    assert "--input and --vault are mutually exclusive" in both.stderr
    assert not (tmp_path / "bundle").exists()

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json", encoding="utf-8")
    bad = run_cli(
        [
            "render",
            "--input",
            str(malformed),
            "--recipient",
            RECIPIENT,
            "--out",
            str(tmp_path / "bad-bundle"),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert bad.returncode == 1
    assert "is not valid JSON" in bad.stderr
    assert not (tmp_path / "bad-bundle").exists()
    assert not scripts["age_log"].exists()


def test_render_never_overwrites_without_force_and_rotates_with_force(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    out = tmp_path / "bundle"
    first = run_cli(render_args(scripts, out), scripts=scripts)
    assert first.returncode == 0, first.stderr
    original = out.read_bytes()

    second = run_cli(render_args(scripts, out), scripts=scripts)
    assert second.returncode == 1
    assert "already exists; pass --force to replace it" in second.stderr
    assert out.read_bytes() == original
    assert not list(tmp_path.glob(".bundle.*"))

    rotated = run_cli(
        [
            "render",
            "--repo",
            str(REPO),
            "--index",
            str(INDEX),
            "--vault",
            str(scripts["vault"]),
            "--recipient",
            OTHER_RECIPIENT,
            "--out",
            str(out),
            "--force",
            "--sops-bin",
            str(scripts["sops"]),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert rotated.returncode == 0, rotated.stderr
    assert out.read_bytes() != original
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    document = decode_bundle(out, identity=OTHER_IDENTITY)
    assert document["restic-password.yaml"] == "synthetic-restic-value\n"


def test_render_refuses_symlinks_even_with_force(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    target = tmp_path / "target"
    target.write_text("keep\n", encoding="utf-8")
    link = tmp_path / "bundle"
    link.symlink_to(target)
    result = run_cli(render_args(scripts, link, "--force"), scripts=scripts)
    assert result.returncode == 1
    assert "refusing to replace symlink" in result.stderr
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep\n"
    assert not scripts["sops_log"].exists()


def test_render_failures_leave_no_output_or_plaintext(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    missing = run_cli(
        render_args(scripts, tmp_path / "missing-bundle", "--vault", str(tmp_path / "absent.yml")),
        scripts=scripts,
    )
    assert missing.returncode == 1
    assert "central vault is missing or empty" in missing.stderr
    assert not (tmp_path / "missing-bundle").exists()

    empty = tmp_path / "empty.yml"
    empty.write_text("", encoding="utf-8")
    empty_result = run_cli(
        render_args(scripts, tmp_path / "empty-bundle", "--vault", str(empty)),
        scripts=scripts,
    )
    assert empty_result.returncode == 1
    assert "central vault is missing or empty" in empty_result.stderr

    sops_fail = run_cli(
        render_args(scripts, tmp_path / "sops-bundle"),
        scripts=scripts,
        extra_env={"FAKE_SOPS_FAIL": "3"},
    )
    assert sops_fail.returncode == 1
    assert "failed to decrypt" in sops_fail.stderr
    assert not (tmp_path / "sops-bundle").exists()
    assert not scripts["age_log"].exists()

    # Clear the earlier failure log, then fail during encryption after output
    # plaintext exists only in the age subprocess pipeline.
    scripts["sops_log"].unlink()
    age_fail = run_cli(
        render_args(scripts, tmp_path / "age-bundle"),
        scripts=scripts,
        extra_env={"FAKE_AGE_FAIL": "1"},
    )
    assert age_fail.returncode == 1
    assert "age encryption failed: age: synthetic encryption failure" in age_fail.stderr
    assert not (tmp_path / "age-bundle").exists()
    for result in (missing, empty_result, sops_fail, age_fail):
        combined = result.stdout + result.stderr
        for value in all_plaintext_values():
            assert value not in combined
    assert (
        sorted(
            path.name
            for path in tmp_path.iterdir()
            if path.name.startswith((".sops-bundle.", ".age-bundle.", ".missing-bundle."))
        )
        == []
    )


def test_explicit_input_render_failure_leaves_no_output(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    source = tmp_path / "input.json"
    source.write_text(
        json.dumps({"hosts": {"server": {"restic": {"password": "one\ntwo"}}}}),
        encoding="utf-8",
    )
    out = tmp_path / "bundle"
    result = run_cli(
        [
            "render",
            "--input",
            str(source),
            "--recipient",
            RECIPIENT,
            "--out",
            str(out),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert result.returncode == 1
    assert "value must be one non-empty scalar" in result.stderr
    assert not out.exists()
    assert not scripts["age_log"].exists()


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda index: index["bundles"].update({"extra.yaml": "boot-secrets"}),
            "bundles names outputs with no entry",
        ),
        (
            lambda index: index["outputs"][0].update({"bundle": "vault.yml"}),
            "bundle must be boot-secrets",
        ),
        (
            lambda index: index["outputs"][0].update({"uid": "smores"}),
            "output must be owned by root:root",
        ),
        (
            lambda index: index["outputs"][0].update({"mode": "0644"}),
            "mode must be 0400 or 0600",
        ),
        (
            lambda index: index["outputs"][0].update({"key": "*"}),
            "wildcard or empty key is not allowed",
        ),
        (
            lambda index: index["outputs"][0].update({"key": "dotfiles.engine.ssh.key"}),
            "key must be under hosts.server",
        ),
        (
            lambda index: index["outputs"][0].update({"output": "mystery"}),
            "unknown output",
        ),
        (
            lambda index: index["outputs"][1].update({"name": index["outputs"][0]["name"]}),
            "duplicate output",
        ),
        (
            lambda index: index.update({"operator": ["retired.yaml"]}),
            "index has a retired operator file list",
        ),
    ],
)
def test_output_index_validation_fails_closed(
    tmp_path: Path,
    mutate: object,
    message: str,
) -> None:
    scripts = make_scripts(tmp_path)
    index = {
        "bundles": {"restic-password.yaml": "boot-secrets", "r2-credentials.yaml": "boot-secrets"},
        "outputs": [
            {
                "name": "restic-password.yaml",
                "bundle": "boot-secrets",
                "key": "hosts.server.restic.password",
                "uid": "root",
                "gid": "root",
                "mode": "0400",
                "output": "value",
            },
            {
                "name": "r2-credentials.yaml",
                "bundle": "boot-secrets",
                "key": "hosts.server.r2",
                "uid": "root",
                "gid": "root",
                "mode": "0400",
                "output": "env",
            },
        ],
    }
    assert callable(mutate)
    mutate(index)
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps(index), encoding="utf-8")
    out = tmp_path / "bundle"
    result = run_cli(
        [
            "render",
            "--index",
            str(index_path),
            "--vault",
            str(scripts["vault"]),
            "--recipient",
            RECIPIENT,
            "--out",
            str(out),
            "--sops-bin",
            str(scripts["sops"]),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert result.returncode == 1
    assert message in result.stderr
    assert not out.exists()
    assert not scripts["sops_log"].exists()
    assert not scripts["age_log"].exists()


def test_non_object_index_fails_closed(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    index_path = tmp_path / "index.json"
    index_path.write_text("[]\n", encoding="utf-8")
    out = tmp_path / "bundle"
    result = run_cli(
        [
            "render",
            "--index",
            str(index_path),
            "--vault",
            str(scripts["vault"]),
            "--recipient",
            RECIPIENT,
            "--out",
            str(out),
            "--sops-bin",
            str(scripts["sops"]),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert result.returncode == 1
    assert "index must be a JSON object" in result.stderr
    assert not out.exists()
    assert not scripts["sops_log"].exists()
    assert not scripts["age_log"].exists()


def test_render_output_shapes_fail_closed_on_bad_sops_extracts() -> None:
    value = {
        "name": "restic-password.yaml",
        "bundle": "boot-secrets",
        "key": "hosts.server.restic.password",
        "uid": "root",
        "gid": "root",
        "mode": "0400",
        "output": "value",
    }
    env = {
        "name": "r2-credentials.yaml",
        "bundle": "boot-secrets",
        "key": "hosts.server.r2",
        "uid": "root",
        "gid": "root",
        "mode": "0400",
        "output": "env",
    }
    doc = {
        "name": "notifications.yaml",
        "bundle": "boot-secrets",
        "key": "hosts.server.notifications",
        "uid": "root",
        "gid": "root",
        "mode": "0400",
        "output": "document",
    }
    with pytest.raises(boot_secrets.BootSecretsError, match="did not extract to one scalar"):
        boot_secrets.render_output_text(value, "one\ntwo\n")
    with pytest.raises(boot_secrets.BootSecretsError, match="empty scalar"):
        boot_secrets.render_output_text(value, "\n")
    with pytest.raises(boot_secrets.BootSecretsError, match="not an R2 credential document"):
        boot_secrets.render_output_text(env, "access_key_id: only-one\n")
    with pytest.raises(boot_secrets.BootSecretsError, match="missing its R2 credential values"):
        boot_secrets.render_output_text(env, "access_key_id: \nsecret_access_key: x\n")
    with pytest.raises(boot_secrets.BootSecretsError, match="document output is empty"):
        boot_secrets.render_output_text(doc, "\n")
    assert boot_secrets.render_output_text(doc, "a: b") == "a: b\n"
    assert (
        boot_secrets.render_output_value(doc, {"ping": "https://example.invalid/a"})
        == "ping: https://example.invalid/a\n"
    )


def test_check_repository_validates_manifest_and_vault_keys(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    index = {
        "bundles": {"restic-password.yaml": "boot-secrets"},
        "outputs": [
            {
                "name": "restic-password.yaml",
                "bundle": "boot-secrets",
                "key": "hosts.server.restic.password",
                "uid": "root",
                "gid": "root",
                "mode": "0400",
                "output": "value",
            }
        ],
    }
    index_path = repo / "units/secrets/state/index.json"
    index_path.parent.mkdir(parents=True)
    index_path.write_text(json.dumps(index), encoding="utf-8")
    manifest = repo / "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(boot_secrets.render_manifest(index), encoding="utf-8")
    vault = repo / "units/materia/state/secrets/vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text(
        "hosts:\n  server:\n    restic:\n      password: ENC[AES256_GCM,data:x]\nsops:\n",
        encoding="utf-8",
    )
    assert boot_secrets.check_repository(repo) == []
    manifest.write_text("tampered\n", encoding="utf-8")
    assert boot_secrets.check_repository(repo) == ["manifest differs from the rendered index"]
    manifest.write_text(boot_secrets.render_manifest(index), encoding="utf-8")
    vault.write_text("hosts:\n  server: {}\n", encoding="utf-8")
    assert boot_secrets.check_repository(repo) == [
        "restic-password.yaml: key does not resolve in central vault"
    ]


def test_cli_check_accepts_the_committed_boot_contract(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    result = run_cli(["check", "--repo", str(REPO)], scripts=scripts)
    assert result.returncode == 0, result.stderr
    assert "boot-secrets: index, manifest and vault keys agree" in result.stdout


def test_render_defaults_to_the_canonical_machine_recipient(tmp_path: Path) -> None:
    scripts = make_scripts(tmp_path)
    out = tmp_path / "bundle"
    result = run_cli(
        [
            "render",
            "--repo",
            str(REPO),
            "--index",
            str(INDEX),
            "--vault",
            str(scripts["vault"]),
            "--out",
            str(out),
            "--sops-bin",
            str(scripts["sops"]),
            "--age-bin",
            str(scripts["age"]),
        ],
        scripts=scripts,
    )
    assert result.returncode == 0, result.stderr
    header, recipient, _payload = out.read_bytes().split(b"\n", 2)
    assert header == b"FAKEAGE1"
    assert recipient.decode("ascii") == boot_secrets.MACHINE
    entry = json.loads(scripts["age_log"].read_text(encoding="utf-8").splitlines()[0])
    assert entry["argv"][:3] == ["--encrypt", "--recipient", boot_secrets.MACHINE]
    assert boot_secrets.MACHINE not in result.stdout + result.stderr
