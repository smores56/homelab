"""Behavior tests for the boot sops-decrypt command."""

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
from typing import Any

import pytest

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]
USER = pwd.getpwuid(os.getuid()).pw_name
GROUP = grp.getgrgid(os.getgid()).gr_name


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child = os.environ.copy()
    source = str(REPO / "units" / "tooling" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def write_stub(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


FAKE_SOPS_IMPL = """
import json
import os
import re
import sys

args = sys.argv[1:]
log = os.environ.get("FAKE_SOPS_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({"argv": args, "age": os.environ.get("SOPS_AGE_KEY_FILE", "")}) + "\\n"
        )
if os.environ.get("FAKE_SOPS_FAIL"):
    sys.exit(int(os.environ["FAKE_SOPS_FAIL"]))
if "FAKE_SOPS_RAW" in os.environ:
    sys.stdout.write(os.environ["FAKE_SOPS_RAW"])
    sys.exit(0)


def option(name):
    if name in args:
        return args[args.index(name) + 1]
    return None


def dump(value, indent=0):
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict):
                print(" " * indent + f"{key}:")
                dump(item, indent + 2)
            else:
                print(" " * indent + f"{key}: {item}")
    else:
        print(value)


def parse_scalar(raw):
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def parse_yaml(text):
    entries = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        content = raw.strip()
        key, sep, rest = content.partition(":")
        if not sep:
            raise SystemExit(2)
        entries.append((indent, key.strip().strip("'\\""), rest.strip()))
    if not entries:
        return {}

    def parse_block(index, indent):
        result = {}
        while index < len(entries):
            current, key, rest = entries[index]
            if current < indent:
                break
            if current > indent:
                raise SystemExit(2)
            index += 1
            if rest:
                result[key] = parse_scalar(rest)
            elif index < len(entries) and entries[index][0] > indent:
                result[key], index = parse_block(index, entries[index][0])
            else:
                result[key] = {}
        return result, index

    document, _ = parse_block(0, entries[0][0])
    return document


def load_document(text):
    stripped = text.lstrip()
    if stripped.startswith(("{", "[")):
        return json.loads(text)
    return parse_yaml(text)


input_type = option("--input-type")
extract = option("--extract")
source = args[-1]
with open(source, encoding="utf-8") as handle:
    text = handle.read()
document = json.loads(text) if input_type == "json" else load_document(text)
if extract:
    value = document
    for part in re.findall(r'\\["([^"]+)"\\]', extract):
        value = value[part]
    dump(value)
else:
    dump(document)
"""


def make_case(tmp_path: Path, bundles: dict[str, str], manifest: str) -> SimpleNamespace:
    tmp_path.mkdir(parents=True, exist_ok=True)
    src = tmp_path / "src"
    dst = tmp_path / "run"
    src.mkdir(exist_ok=True)
    for name, content in bundles.items():
        (src / name).write_text(content, encoding="utf-8")
    manifest_path = tmp_path / "manifest"
    manifest_path.write_text(manifest, encoding="utf-8")
    age = tmp_path / "age.txt"
    age.write_text("AGE-SECRET-KEY-TEST\n", encoding="utf-8")
    impl = tmp_path / "fake_sops_impl.py"
    impl.write_text(FAKE_SOPS_IMPL, encoding="utf-8")
    sops = tmp_path / "sops"
    write_stub(sops, f"#!/bin/sh\nexec '{sys.executable}' '{impl}' \"$@\"\n")
    log = tmp_path / "sops.log"
    case = SimpleNamespace(
        src=src,
        dst=dst,
        manifest=manifest_path,
        age=age,
        sops=sops,
        log=log,
    )

    def env(**extra: str) -> dict[str, str]:
        values = {
            "SMORTRESS_AGE_KEY": str(age),
            "SMORTRESS_SECRETS_SRC": str(src),
            "SMORTRESS_SECRETS_DST": str(dst),
            "HOMELAB_SECRETS_MANIFEST": str(manifest_path),
            "SOPS_BIN": str(sops),
            "FAKE_SOPS_LOG": str(log),
        }
        values.update(extra)
        return values

    case.env = env
    return case


def log_entries(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_bundle_value_is_extracted_as_a_bare_scalar(tmp_path: Path) -> None:
    bundle = """\
hosts:
  server:
    restic:
      password: foo
    misc:
      flag: bar
"""
    case = make_case(
        tmp_path,
        {"vault.yml": bundle},
        f"# comment\n\nrestic-password.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n"
        f"misc.yaml vault.yml hosts.server.misc.flag {USER} {GROUP} 0400 document\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    assert (case.dst / "restic-password.yaml").read_text(encoding="utf-8") == "foo\n"
    assert (case.dst / "misc.yaml").read_text(encoding="utf-8") == "bar\n"
    assert stat.S_IMODE((case.dst / "restic-password.yaml").stat().st_mode) == 0o400
    assert stat.S_IMODE(case.dst.stat().st_mode) == 0o700
    assert not list(case.dst.glob(".*"))
    entries = log_entries(case.log)
    assert entries[0]["age"] == str(case.age)
    assert entries[0]["argv"] == [
        "--decrypt",
        "--input-type",
        "yaml",
        "--output-type",
        "yaml",
        "--extract",
        '["hosts"]["server"]["restic"]["password"]',
        str(case.src / "vault.yml"),
    ]
    assert "wrote" in result.stdout
    assert f"({USER}:{GROUP} 0400 value)" in result.stdout


def test_full_boot_manifest_extracts_host_paths_from_one_vault_with_modes(
    tmp_path: Path,
) -> None:
    bundle = """\
components:
  demo:
    demo-secret: ENC[synthetic]
hosts:
  server:
    restic:
      password: synthetic-restic-value
    r2:
      access_key_id: synthetic-access-id
      secret_access_key: synthetic-secret-value
    tailscale:
      auth_key: tskey-synthetic-key
    smores:
      password_hash: "$6$synthetic$hashvalue"
    notifications:
      smortress-deploy: https://example.invalid/ping
"""
    manifest = "\n".join(
        [
            f"restic-password.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value",
            f"r2-credentials.yaml vault.yml hosts.server.r2 {USER} {GROUP} 0400 env",
            f"tailscale.yaml vault.yml hosts.server.tailscale {USER} {GROUP} 0400 document",
            f"smores-password-hash.yaml vault.yml hosts.server.smores.password_hash {USER} {GROUP} 0400 value",
            f"notifications.yaml vault.yml hosts.server.notifications {USER} {GROUP} 0400 document",
        ]
    )
    case = make_case(tmp_path, {"vault.yml": bundle}, manifest + "\n")
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    assert (case.dst / "restic-password.yaml").read_text(encoding="utf-8") == (
        "synthetic-restic-value\n"
    )
    assert (case.dst / "r2-credentials.yaml").read_text(encoding="utf-8") == (
        "AWS_ACCESS_KEY_ID=synthetic-access-id\n"
        "AWS_SECRET_ACCESS_KEY=synthetic-secret-value\n"
        "AWS_DEFAULT_REGION=auto\n"
    )
    assert (case.dst / "tailscale.yaml").read_text(encoding="utf-8") == (
        "auth_key: tskey-synthetic-key\n"
    )
    assert (case.dst / "smores-password-hash.yaml").read_text(encoding="utf-8") == (
        "$6$synthetic$hashvalue\n"
    )
    assert (case.dst / "notifications.yaml").read_text(encoding="utf-8") == (
        "smortress-deploy: https://example.invalid/ping\n"
    )
    for name in (
        "restic-password.yaml",
        "r2-credentials.yaml",
        "tailscale.yaml",
        "smores-password-hash.yaml",
        "notifications.yaml",
    ):
        assert stat.S_IMODE((case.dst / name).stat().st_mode) == 0o400
    assert not list(case.dst.glob(".*"))
    combined = result.stdout + result.stderr
    for value in (
        "synthetic-restic-value",
        "synthetic-access-id",
        "synthetic-secret-value",
        "tskey-synthetic-key",
        "hashvalue",
        "example.invalid/ping",
    ):
        assert value not in combined
    entries = log_entries(case.log)
    assert len(entries) == 5
    assert {entry["argv"][-1] for entry in entries} == {str(case.src / "vault.yml")}
    assert {entry["argv"][entry["argv"].index("--input-type") + 1] for entry in entries} == {"yaml"}
    extracts = {entry["argv"][entry["argv"].index("--extract") + 1] for entry in entries}
    assert extracts == {
        '["hosts"]["server"]["restic"]["password"]',
        '["hosts"]["server"]["r2"]',
        '["hosts"]["server"]["tailscale"]',
        '["hosts"]["server"]["smores"]["password_hash"]',
        '["hosts"]["server"]["notifications"]',
    }


@pytest.mark.parametrize(
    ("name", "key", "output", "message"),
    [
        ("whole.yaml", "*", "document", "wildcard key is not allowed"),
        (
            "ssh.yaml",
            "dotfiles.engine.ssh.smortress_private_key",
            "value",
            "key must be under hosts.server",
        ),
    ],
)
def test_boot_manifest_keys_are_limited_to_hosts_server_paths(
    tmp_path: Path, name: str, key: str, output: str, message: str
) -> None:
    bundle = """\
dotfiles:
  engine:
    ssh:
      smortress_private_key: synthetic-private-key
hosts:
  server:
    restic:
      password: foo
"""
    case = make_case(
        tmp_path,
        {"vault.yml": bundle},
        f"{name} vault.yml {key} {USER} {GROUP} 0400 {output}\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 1
    assert message in result.stderr
    assert not (case.dst / name).exists()
    assert log_entries(case.log) == []


def test_legacy_five_column_manifest_extracts_its_scalar(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"old.yml": "password: old\n"},
        f"old.yml {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    assert (case.dst / "old.yml").read_text(encoding="utf-8") == "old\n"
    argv = log_entries(case.log)[0]["argv"]
    assert "--extract" not in argv
    assert argv[:5] == ["--decrypt", "--input-type", "yaml", "--output-type", "yaml"]


def test_legacy_value_refuses_multiple_keys_and_strips_quotes(tmp_path: Path) -> None:
    bad = make_case(
        tmp_path,
        {"old.yaml": "one: a\ntwo: b\n"},
        f"old.yaml {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=bad.env())
    assert result.returncode == 1
    assert "is not a single scalar; cannot write it as value" in result.stderr
    assert not (bad.dst / "old.yaml").exists()

    quoted = make_case(
        tmp_path / "quoted",
        {"old.yaml": "# note\n\npassword: 'quoted-value'\n"},
        f"old.yaml {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=quoted.env())
    assert result.returncode == 0, result.stderr
    assert (quoted.dst / "old.yaml").read_text(encoding="utf-8") == "quoted-value\n"


def test_env_output_renders_r2_document_as_aws_dotenv(tmp_path: Path) -> None:
    bundle = """\
hosts:
  server:
    r2:
      access_key_id: id123
      secret_access_key: secret456
"""
    case = make_case(
        tmp_path,
        {"vault.yml": bundle},
        f"r2-credentials.yaml vault.yml hosts.server.r2 {USER} {GROUP} 0400 env\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    assert (case.dst / "r2-credentials.yaml").read_text(encoding="utf-8") == (
        "AWS_ACCESS_KEY_ID=id123\nAWS_SECRET_ACCESS_KEY=secret456\nAWS_DEFAULT_REGION=auto\n"
    )
    assert "secret456" not in result.stdout + result.stderr
    assert '["hosts"]["server"]["r2"]' in log_entries(case.log)[0]["argv"]


def test_env_output_accepts_quotes_and_rejects_unsupported_shapes(tmp_path: Path) -> None:
    raw = "---\naccess_key_id: 'id9'\nsecret_access_key: \"sec9\"\n...\n"
    raw_case = make_case(
        tmp_path / "raw",
        {"vault.yml": "hosts: {}\n"},
        f"r2-credentials.yaml vault.yml hosts.server.r2 {USER} {GROUP} 0400 env\n",
    )
    result = run_cli("sops-decrypt", env=raw_case.env(FAKE_SOPS_RAW=raw))
    assert result.returncode == 0, result.stderr
    assert (raw_case.dst / "r2-credentials.yaml").read_text(encoding="utf-8") == (
        "AWS_ACCESS_KEY_ID=id9\nAWS_SECRET_ACCESS_KEY=sec9\nAWS_DEFAULT_REGION=auto\n"
    )


@pytest.mark.parametrize(
    "document",
    [
        "hosts:\n  server:\n    r2:\n      access_key_id: id123\n",
        "hosts:\n  server:\n    r2:\n      token: value\n",
        "hosts:\n  server:\n    r2:\n      secret_access_key: secret456\n",
        (
            "hosts:\n  server:\n    r2:\n      access_key_id: id123\n"
            "      secret_access_key: secret456\n      region: auto\n"
        ),
        (
            "hosts:\n  server:\n    r2:\n      r2_access_key_id: id123\n"
            "      r2_secret_access_key: secret456\n"
        ),
        "hosts:\n  server:\n    r2: not-a-mapping\n",
    ],
)
def test_env_output_fails_closed_on_bad_credentials(tmp_path: Path, document: str) -> None:
    case = make_case(
        tmp_path,
        {"vault.yml": document},
        f"r2-credentials.yaml vault.yml hosts.server.r2 {USER} {GROUP} 0400 env\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 1
    assert "is not an R2 credential document; cannot write it as env" in result.stderr
    assert not (case.dst / "r2-credentials.yaml").exists()


def test_value_with_multiple_lines_or_empty_value_fails(tmp_path: Path) -> None:
    bundle = "hosts:\n  server:\n    restic:\n      password: foo\n"
    multi = make_case(
        tmp_path,
        {"vault.yml": bundle},
        f"restic-password.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=multi.env(FAKE_SOPS_RAW="one\ntwo\n"))
    assert result.returncode == 1
    assert "did not extract to one scalar" in result.stderr

    empty = make_case(
        tmp_path / "empty",
        {"vault.yml": bundle},
        f"restic-password.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=empty.env(FAKE_SOPS_RAW="\n"))
    assert result.returncode == 1
    assert "extracted to an empty value" in result.stderr

    quoted = make_case(
        tmp_path / "quoted",
        {"vault.yml": bundle},
        f"restic-password.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=quoted.env(FAKE_SOPS_RAW='  "foo"  \n'))
    assert result.returncode == 0, result.stderr
    assert (quoted.dst / "restic-password.yaml").read_text(encoding="utf-8") == "foo\n"


def test_missing_identity_source_manifest_and_unknown_ids_fail_closed(tmp_path: Path) -> None:
    bundle = "hosts:\n  server:\n    restic:\n      password: foo\n"
    manifest = f"out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n"
    case = make_case(tmp_path, {"vault.yml": bundle}, manifest)
    missing_age = case.env(SMORTRESS_AGE_KEY=str(tmp_path / "missing-age"))
    result = run_cli("sops-decrypt", env=missing_age)
    assert result.returncode == 1
    assert "is missing; stage the age identity from the recovery kit" in result.stderr

    missing_src = case.env(SMORTRESS_SECRETS_SRC=str(tmp_path / "missing-src"))
    result = run_cli("sops-decrypt", env=missing_src)
    assert result.returncode == 1
    assert f"{tmp_path / 'missing-src'} is missing" in result.stderr

    missing_manifest = case.env(HOMELAB_SECRETS_MANIFEST=str(tmp_path / "missing-manifest"))
    result = run_cli("sops-decrypt", env=missing_manifest)
    assert result.returncode == 1
    assert f"{tmp_path / 'missing-manifest'} is missing" in result.stderr

    unknown_user = make_case(
        tmp_path / "user",
        {"vault.yml": bundle},
        "out.yaml vault.yml hosts.server.restic.password ghost-user root 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=unknown_user.env())
    assert result.returncode == 1
    assert "unknown user: ghost-user" in result.stderr

    unknown_group = make_case(
        tmp_path / "group",
        {"vault.yml": bundle},
        f"out.yaml vault.yml hosts.server.restic.password {USER} ghost-group 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=unknown_group.env())
    assert result.returncode == 1
    assert "unknown group: ghost-group" in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="running as root can install root-owned outputs")
def test_non_root_manifest_owner_is_refused_before_decrypt(tmp_path: Path) -> None:
    bundle = "hosts:\n  server:\n    restic:\n      password: foo\n"
    case = make_case(
        tmp_path,
        {"vault.yml": bundle},
        "out.yaml vault.yml hosts.server.restic.password root root 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 1
    assert "must install as root:root" in result.stderr
    assert not (case.dst / "out.yaml").exists()
    assert log_entries(case.log) == []


def test_manifest_set_must_match_the_ciphertext_directory(tmp_path: Path) -> None:
    bundle = "hosts:\n  server:\n    restic:\n      password: foo\n"
    case = make_case(
        tmp_path,
        {"vault.yml": bundle, "extra.yaml": "password: extra\n"},
        f"out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 1
    assert "ciphertext set and manifest disagree" in result.stderr
    assert "extra.yaml" in result.stderr
    assert not (case.dst / "out.yaml").exists()


def test_manifest_row_validation_rejects_bad_shapes_and_missing_ciphertext(tmp_path: Path) -> None:
    bundle = "hosts:\n  server:\n    restic:\n      password: foo\n"
    bad_name = make_case(
        tmp_path / "name",
        {"vault.yml": bundle},
        f"../out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=bad_name.env())
    assert result.returncode == 1 and "bad name:" in result.stderr

    bad_bundle = make_case(
        tmp_path / "bundle",
        {"bad$name.yml": "secret\n"},
        f"out.yaml bad$name.yml * {USER} {GROUP} 0400 document\n",
    )
    result = run_cli("sops-decrypt", env=bad_bundle.env())
    assert result.returncode == 1 and "bad bundle: bad$name.yml" in result.stderr

    bad_mode = make_case(
        tmp_path / "mode",
        {"vault.yml": bundle},
        f"out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0644 value\n",
    )
    result = run_cli("sops-decrypt", env=bad_mode.env())
    assert result.returncode == 1 and "mode must be 0400 or 0600: 0644" in result.stderr

    bad_output = make_case(
        tmp_path / "output",
        {"vault.yml": bundle},
        f"out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 mystery\n",
    )
    result = run_cli("sops-decrypt", env=bad_output.env())
    assert result.returncode == 1 and "unknown output for out.yaml: mystery" in result.stderr

    bad_key = make_case(
        tmp_path / "key",
        {"vault.yml": bundle},
        f"out.yaml vault.yml hosts..server {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=bad_key.env())
    assert result.returncode == 1
    assert "bad key path for vault.yml: hosts..server" in result.stderr

    empty_bundle = make_case(
        tmp_path / "missing",
        {"vault.yml": ""},
        f"out.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=empty_bundle.env())
    assert result.returncode == 1
    assert "missing ciphertext vault.yml" in result.stderr


def test_decrypt_failure_leaves_no_plaintext_output_or_temp(tmp_path: Path) -> None:
    bundle = "hosts:\n  server:\n    restic:\n      password: foo\n"
    case = make_case(
        tmp_path,
        {"vault.yml": bundle},
        f"restic-password.yaml vault.yml hosts.server.restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env(FAKE_SOPS_FAIL="3"))
    assert result.returncode == 1
    assert "failed to decrypt restic-password.yaml from vault.yml" in result.stderr
    assert "foo" not in result.stdout + result.stderr
    assert not (case.dst / "restic-password.yaml").exists()
    assert not list(case.dst.glob(".*"))
