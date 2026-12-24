"""Behavior tests for the boot age-encrypted secret bundle decrypt command."""

from __future__ import annotations

import grp
import json
import os
import pwd
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]
USER = pwd.getpwuid(os.getuid()).pw_name
GROUP = grp.getgrgid(os.getgid()).gr_name
RECIPIENT = "age1fixture"
IDENTITY = f"AGE-SECRET-KEY-FIXTURE-{RECIPIENT}\n"
BUNDLE_FORMAT = "homelab-boot-secrets-v1"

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
    print("age: synthetic decrypt failure", file=sys.stderr)
    sys.exit(int(os.environ["FAKE_AGE_FAIL"]))
if os.environ.get("FAKE_AGE_DECRYPT_RAW") is not None:
    sys.stdout.write(os.environ["FAKE_AGE_DECRYPT_RAW"])
    sys.exit(0)
if "--decrypt" not in args:
    print("fake age expected --decrypt", file=sys.stderr)
    sys.exit(2)
identity = args[args.index("--identity") + 1]
source = args[-1]
raw = Path(source).read_bytes()
header, _, rest = raw.partition(b"\n")
if header != b"FAKEAGE1":
    print("age: error: invalid header", file=sys.stderr)
    sys.exit(1)
recipient, _, payload = rest.partition(b"\n")
key = Path(identity).read_text(encoding="utf-8")
if f"AGE-SECRET-KEY-FIXTURE-{recipient.decode('ascii')}" not in key:
    print("age: error: no identity matched any of the recipients", file=sys.stderr)
    sys.exit(1)
sys.stdout.buffer.write(payload[::-1])
"""


def write_stub(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def encode_bundle(outputs: dict[str, str], *, recipient: str = RECIPIENT) -> bytes:
    payload = json.dumps(
        {"format": BUNDLE_FORMAT, "outputs": outputs}, sort_keys=True, indent=2
    ).encode("utf-8")
    return b"FAKEAGE1\n" + recipient.encode("ascii") + b"\n" + payload[::-1]


def manifest_row(
    name: str,
    key: str,
    output: str,
    *,
    bundle: str = "boot-secrets",
    mode: str = "0400",
    uid: str = USER,
    gid: str = GROUP,
) -> str:
    return f"{name} {bundle} {key} {uid} {gid} {mode} {output}"


def make_case(
    tmp_path: Path,
    outputs: dict[str, str],
    manifest: str,
    *,
    source: bytes | None = None,
) -> SimpleNamespace:
    tmp_path.mkdir(parents=True, exist_ok=True)
    bundle = tmp_path / "boot-secrets"
    bundle.write_bytes(encode_bundle(outputs) if source is None else source)
    bundle.chmod(0o600)
    manifest_path = tmp_path / "secrets.manifest"
    manifest_path.write_text(manifest, encoding="utf-8")
    identity = tmp_path / "keys.txt"
    identity.write_text(IDENTITY, encoding="utf-8")
    impl = tmp_path / "fake_age_impl.py"
    impl.write_text(FAKE_AGE_IMPL, encoding="utf-8")
    age = write_stub(
        tmp_path / "bin/age",
        f"#!/bin/sh\nexec '{sys.executable}' '{impl}' \"$@\"\n",
    )
    return SimpleNamespace(
        tmp_path=tmp_path,
        bundle=bundle,
        manifest=manifest_path,
        identity=identity,
        age=age,
        log=tmp_path / "age.log",
        dst=tmp_path / "run",
    )


def case_env(case: SimpleNamespace, **extra: str) -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env.update(
        {
            "PYTHONPATH": os.pathsep.join(
                part
                for part in (
                    str(REPO / "units/boot-helper/src"),
                    str(REPO / "units/tooling/src"),
                    existing,
                )
                if part
            ),
            "SMORTRESS_BOOT_SECRETS": str(case.bundle),
            "SMORTRESS_BOOT_SECRETS_DST": str(case.dst),
            "HOMELAB_SECRETS_MANIFEST": str(case.manifest),
            "SMORTRESS_AGE_KEY": str(case.identity),
            "AGE_BIN": str(case.age),
            "FAKE_AGE_LOG": str(case.log),
        }
    )
    env.update(extra)
    return env


def run_cli(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "sops-decrypt"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def log_entries(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


FULL_OUTPUTS = {
    "restic-password.yaml": "synthetic-restic-value\n",
    "r2-credentials.yaml": (
        "AWS_ACCESS_KEY_ID=synthetic-access-id\n"
        "AWS_SECRET_ACCESS_KEY=synthetic-secret-value\n"
        "AWS_DEFAULT_REGION=auto\n"
    ),
    "tailscale.yaml": "auth_key: tskey-synthetic\n",
    "smores-password-hash.yaml": "$6$synthetic$hashvalue\n",
    "notifications.yaml": "smortress-deploy: https://example.invalid/ping\n",
}
FULL_ROWS = [
    manifest_row("restic-password.yaml", "hosts.server.restic.password", "value"),
    manifest_row("r2-credentials.yaml", "hosts.server.r2", "env"),
    manifest_row("tailscale.yaml", "hosts.server.tailscale", "document"),
    manifest_row("smores-password-hash.yaml", "hosts.server.smores.password_hash", "value"),
    manifest_row("notifications.yaml", "hosts.server.notifications", "document"),
]


def test_boot_bundle_writes_every_manifest_output_modes_and_shapes(tmp_path: Path) -> None:
    case = make_case(tmp_path, FULL_OUTPUTS, "\n".join(FULL_ROWS) + "\n")
    result = run_cli(case_env(case))
    assert result.returncode == 0, result.stderr
    for name, expected in FULL_OUTPUTS.items():
        path = case.dst / name
        assert path.read_text(encoding="utf-8") == expected
        assert stat.S_IMODE(path.stat().st_mode) == 0o400
    assert stat.S_IMODE(case.dst.stat().st_mode) == 0o700
    assert sorted(path.name for path in case.dst.iterdir()) == sorted(FULL_OUTPUTS)
    assert not list(case.dst.glob(".*"))
    entries = log_entries(case.log)
    assert len(entries) == 1
    assert entries[0]["argv"] == ["--decrypt", "--identity", str(case.identity), str(case.bundle)]
    combined = result.stdout + result.stderr
    for value in (
        "synthetic-restic-value",
        "synthetic-access-id",
        "synthetic-secret-value",
        "tskey-synthetic",
        "hashvalue",
        "example.invalid/ping",
    ):
        assert value not in combined
    uid_text = "root" if os.geteuid() == 0 else str(os.geteuid())
    gid_text = "root" if os.getegid() == 0 else str(os.getegid())
    for name, output in (
        ("restic-password.yaml", "value"),
        ("r2-credentials.yaml", "env"),
        ("tailscale.yaml", "document"),
        ("smores-password-hash.yaml", "value"),
        ("notifications.yaml", "document"),
    ):
        assert (
            f"sops-decrypt: wrote {case.dst / name} ({uid_text}:{gid_text} 0400 {output})"
        ) in result.stdout


def test_manifest_0600_mode_and_legacy_env_names_are_preserved(tmp_path: Path) -> None:
    outputs = {"notifications.yaml": "smortress-deploy: https://example.invalid/ping\n"}
    case = make_case(
        tmp_path,
        outputs,
        manifest_row("notifications.yaml", "hosts.server.notifications", "document", mode="0600")
        + "\n",
    )
    env = case_env(case)
    env.pop("SMORTRESS_BOOT_SECRETS")
    env.pop("SMORTRESS_BOOT_SECRETS_DST")
    env["SMORTRESS_SECRETS_SRC"] = str(case.bundle)
    env["SMORTRESS_SECRETS_DST"] = str(case.dst)
    result = run_cli(env)
    assert result.returncode == 0, result.stderr
    output = case.dst / "notifications.yaml"
    assert output.read_text(encoding="utf-8") == outputs["notifications.yaml"]
    assert stat.S_IMODE(output.stat().st_mode) == 0o600


def test_rotation_replaces_run_outputs_without_overwriting_the_host_bundle(
    tmp_path: Path,
) -> None:
    rows = manifest_row("restic-password.yaml", "hosts.server.restic.password", "value") + "\n"
    case = make_case(tmp_path, {"restic-password.yaml": "old-value\n"}, rows)
    first = run_cli(case_env(case))
    assert first.returncode == 0, first.stderr
    assert (case.dst / "restic-password.yaml").read_text(encoding="utf-8") == "old-value\n"

    rotated_bytes = encode_bundle({"restic-password.yaml": "rotated-value\n"})
    case.bundle.write_bytes(rotated_bytes)
    second = run_cli(case_env(case))
    assert second.returncode == 0, second.stderr
    assert (case.dst / "restic-password.yaml").read_text(encoding="utf-8") == "rotated-value\n"
    assert stat.S_IMODE((case.dst / "restic-password.yaml").stat().st_mode) == 0o400
    assert case.bundle.read_bytes() == rotated_bytes
    assert len(log_entries(case.log)) == 2


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        (
            f"../out.yaml boot-secrets hosts.server.restic.password {USER} {GROUP} 0400 value\n",
            "bad name: ../out.yaml",
        ),
        (
            f"out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
            "bad bundle: vault.yml",
        ),
        (
            f"out.yaml boot-secrets * {USER} {GROUP} 0400 document\n",
            "wildcard key is not allowed for out.yaml",
        ),
        (
            f"out.yaml boot-secrets hosts..server {USER} {GROUP} 0400 value\n",
            "bad key path for boot-secrets: hosts..server",
        ),
        (
            f"out.yaml boot-secrets dotfiles.engine.ssh.key {USER} {GROUP} 0400 value\n",
            "out.yaml key must be under hosts.server",
        ),
        (
            f"out.yaml boot-secrets hosts.server.restic.password {USER} {GROUP} 0644 value\n",
            "mode must be 0400 or 0600: 0644",
        ),
        (
            "out.yaml boot-secrets hosts.server.restic.password ghost-user root 0400 value\n",
            "unknown user: ghost-user",
        ),
        (
            f"out.yaml boot-secrets hosts.server.restic.password {USER} ghost-group 0400 value\n",
            "unknown group: ghost-group",
        ),
        (
            f"out.yaml boot-secrets hosts.server.restic.password {USER} {GROUP} 0400 mystery\n",
            "unknown output for out.yaml: mystery",
        ),
        (
            f"out.yaml boot-secrets hosts.server.restic.password {USER} {GROUP} 0400\n",
            "manifest row must have 7 columns",
        ),
        ("# only a comment\n", "manifest has no outputs"),
    ],
)
def test_manifest_validation_fails_before_age_decrypt(
    tmp_path: Path, manifest: str, message: str
) -> None:
    case = make_case(tmp_path, {"restic-password.yaml": "synthetic-value\n"}, manifest)
    result = run_cli(case_env(case))
    assert result.returncode == 1
    assert message in result.stderr
    assert "synthetic-value" not in result.stdout + result.stderr
    assert not case.dst.exists()
    assert log_entries(case.log) == []


def test_duplicate_manifest_name_is_refused(tmp_path: Path) -> None:
    row = manifest_row("restic-password.yaml", "hosts.server.restic.password", "value")
    case = make_case(tmp_path, {"restic-password.yaml": "value\n"}, row + "\n" + row + "\n")
    result = run_cli(case_env(case))
    assert result.returncode == 1
    assert "duplicate name: restic-password.yaml" in result.stderr
    assert log_entries(case.log) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="running as root installs root-owned outputs")
def test_non_root_manifest_owner_is_refused_before_decrypt(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"restic-password.yaml": "synthetic-value\n"},
        manifest_row(
            "restic-password.yaml",
            "hosts.server.restic.password",
            "value",
            uid="root",
            gid="root",
        )
        + "\n",
    )
    result = run_cli(case_env(case))
    assert result.returncode == 1
    assert "must install as root:root" in result.stderr
    assert "synthetic-value" not in result.stdout + result.stderr
    assert not case.dst.exists()
    assert log_entries(case.log) == []


def test_missing_identity_bundle_and_manifest_fail_closed(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"restic-password.yaml": "synthetic-value\n"},
        manifest_row("restic-password.yaml", "hosts.server.restic.password", "value") + "\n",
    )
    missing_identity = run_cli(case_env(case, SMORTRESS_AGE_KEY=str(tmp_path / "missing-key")))
    assert missing_identity.returncode == 1
    assert "is missing; stage the age identity from the recovery kit" in missing_identity.stderr
    assert not case.dst.exists()

    empty_identity = tmp_path / "empty-key"
    empty_identity.write_text("", encoding="utf-8")
    empty = run_cli(case_env(case, SMORTRESS_AGE_KEY=str(empty_identity)))
    assert empty.returncode == 1
    assert "is missing; stage the age identity from the recovery kit" in empty.stderr

    missing_bundle = run_cli(
        case_env(case, SMORTRESS_BOOT_SECRETS=str(tmp_path / "missing-bundle"))
    )
    assert missing_bundle.returncode == 1
    assert f"{tmp_path / 'missing-bundle'} is missing" in missing_bundle.stderr

    missing_manifest = run_cli(
        case_env(case, HOMELAB_SECRETS_MANIFEST=str(tmp_path / "missing-manifest"))
    )
    assert missing_manifest.returncode == 1
    assert f"{tmp_path / 'missing-manifest'} is missing" in missing_manifest.stderr
    assert log_entries(case.log) == []
    for result in (missing_identity, empty, missing_bundle, missing_manifest):
        assert "synthetic-value" not in result.stdout + result.stderr


def test_age_failure_and_wrong_identity_leave_no_outputs_or_plaintext(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"restic-password.yaml": "synthetic-value\n"},
        manifest_row("restic-password.yaml", "hosts.server.restic.password", "value") + "\n",
    )
    failed = run_cli(case_env(case, FAKE_AGE_FAIL="3"))
    assert failed.returncode == 1
    assert "failed to decrypt boot bundle: age: synthetic decrypt failure" in failed.stderr
    assert "synthetic-value" not in failed.stdout + failed.stderr
    assert not case.dst.exists()
    assert not list(tmp_path.glob(".install.*"))

    wrong = tmp_path / "wrong-key"
    wrong.write_text("AGE-SECRET-KEY-FIXTURE-age1other\n", encoding="utf-8")
    mismatch = run_cli(case_env(case, SMORTRESS_AGE_KEY=str(wrong)))
    assert mismatch.returncode == 1
    assert "failed to decrypt boot bundle" in mismatch.stderr
    assert not case.dst.exists()


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("not json", "boot bundle is not a valid JSON document"),
        ('{"format": "other", "outputs": {"out.yaml": "x"}}', "boot bundle has an unknown format"),
        (
            json.dumps(
                {
                    "format": BUNDLE_FORMAT,
                    "outputs": {"out.yaml": "x"},
                    "extra": True,
                }
            ),
            "boot bundle has unknown top-level fields",
        ),
        (
            json.dumps({"format": BUNDLE_FORMAT, "outputs": {}}),
            "boot bundle has no outputs",
        ),
        (
            json.dumps({"format": BUNDLE_FORMAT, "outputs": {"../evil.yaml": "x"}}),
            "boot bundle has a bad output name",
        ),
        (
            json.dumps({"format": BUNDLE_FORMAT, "outputs": {"out.yaml": ""}}),
            "boot bundle output out.yaml is empty or not text",
        ),
    ],
)
def test_malformed_bundle_fails_closed(tmp_path: Path, raw: str, message: str) -> None:
    case = make_case(
        tmp_path,
        {"restic-password.yaml": "synthetic-value\n"},
        manifest_row("restic-password.yaml", "hosts.server.restic.password", "value") + "\n",
    )
    result = run_cli(case_env(case, FAKE_AGE_DECRYPT_RAW=raw))
    assert result.returncode == 1
    assert message in result.stderr
    assert "synthetic-value" not in result.stdout + result.stderr
    assert not case.dst.exists()


def test_bundle_outputs_and_manifest_must_match_exactly(tmp_path: Path) -> None:
    rows = manifest_row("restic-password.yaml", "hosts.server.restic.password", "value") + "\n"
    missing = make_case(tmp_path / "missing", {}, rows)
    result = run_cli(
        case_env(missing, FAKE_AGE_DECRYPT_RAW=json.dumps({"format": BUNDLE_FORMAT, "outputs": {}}))
    )
    assert result.returncode == 1
    assert "boot bundle has no outputs" in result.stderr

    extra = make_case(
        tmp_path / "extra",
        {
            "restic-password.yaml": "synthetic-value\n",
            "extra.yaml": "synthetic-extra\n",
        },
        rows,
    )
    result = run_cli(case_env(extra))
    assert result.returncode == 1
    assert "boot bundle outputs and manifest disagree" in result.stderr
    assert "extra.yaml" in result.stderr
    assert "synthetic-value" not in result.stdout + result.stderr
    assert "synthetic-extra" not in result.stdout + result.stderr
    assert not extra.dst.exists()

    other = make_case(
        tmp_path / "other",
        {"other.yaml": "synthetic-other\n"},
        rows,
    )
    result = run_cli(case_env(other))
    assert result.returncode == 1
    assert "boot bundle outputs and manifest disagree" in result.stderr
    assert "missing restic-password.yaml" in result.stderr
    assert "extra other.yaml" in result.stderr
    assert not other.dst.exists()


def test_legacy_retired_bundle_outputs_are_ignored_on_upgrade(tmp_path: Path) -> None:
    rows = [
        manifest_row("smores-password-hash.yaml", "hosts.server.smores.password_hash", "value"),
        manifest_row("notifications.yaml", "hosts.server.notifications", "document"),
    ]
    outputs = {
        "restic-password.yaml": "synthetic-retired-restic\n",
        "r2-credentials.yaml": "AWS_ACCESS_KEY_ID=synthetic-retired-r2\n",
        "tailscale.yaml": "auth_key: synthetic-retired-tailscale\n",
        "smores-password-hash.yaml": "$6$synthetic$hashvalue\n",
        "notifications.yaml": "smortress-deploy: https://example.invalid/ping\n",
    }
    case = make_case(tmp_path, outputs, "\n".join(rows) + "\n")
    result = run_cli(case_env(case))
    assert result.returncode == 0, result.stderr
    assert sorted(path.name for path in case.dst.iterdir()) == [
        "notifications.yaml",
        "smores-password-hash.yaml",
    ]
    assert (case.dst / "notifications.yaml").read_text(encoding="utf-8") == outputs[
        "notifications.yaml"
    ]
    assert (case.dst / "smores-password-hash.yaml").read_text(encoding="utf-8") == outputs[
        "smores-password-hash.yaml"
    ]
    combined = result.stdout + result.stderr
    for value in (
        "synthetic-retired-restic",
        "synthetic-retired-r2",
        "synthetic-retired-tailscale",
    ):
        assert value not in combined


def test_default_boot_paths_are_the_host_boot_contract() -> None:
    from homelab.boot_helper import server_services

    assert server_services.BOOT_BUNDLE_NAME == "boot-secrets"
    assert server_services.BOOT_BUNDLE_FORMAT == BUNDLE_FORMAT
    assert server_services.BOOT_BUNDLE_PATH == "/var/lib/homelab/boot-secrets"
    assert server_services.BOOT_MANIFEST_PATH == "/usr/share/homelab/secrets.manifest"
