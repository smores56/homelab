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


input_type = option("--input-type")
extract = option("--extract")
source = args[-1]
if input_type == "json":
    document = json.load(open(source, encoding="utf-8"))
    if extract:
        value = document
        for part in re.findall(r'\\["([^"]+)"\\]', extract):
            value = value[part]
        dump(value)
    else:
        dump(document)
else:
    if extract:
        raise SystemExit(2)
    sys.stdout.write(open(source, encoding="utf-8").read())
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
    bundle = json.dumps({"restic": {"password": "foo"}, "misc": {"flag": "bar"}})
    case = make_case(
        tmp_path,
        {"boot.json": bundle},
        f"# comment\n\nrestic-password.yaml boot.json restic.password {USER} {GROUP} 0400 value\n"
        f"misc.yaml boot.json misc.flag {USER} {GROUP} 0400 document\n",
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
        "json",
        "--output-type",
        "yaml",
        "--extract",
        '["restic"]["password"]',
        str(case.src / "boot.json"),
    ]
    assert "wrote" in result.stdout
    assert f"({USER}:{GROUP} 0400 value)" in result.stdout


def test_whole_bundle_document_and_yaml_output_alias(tmp_path: Path) -> None:
    bundle = json.dumps({"restic": {"password": "foo"}, "flag": "bar"})
    case = make_case(
        tmp_path,
        {"boot.json": bundle},
        f"whole.yaml boot.json * {USER} {GROUP} 0600 yaml\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    text = (case.dst / "whole.yaml").read_text(encoding="utf-8")
    assert "restic:" in text and "password: foo" in text and "flag: bar" in text
    assert stat.S_IMODE((case.dst / "whole.yaml").stat().st_mode) == 0o600
    assert f"({USER}:{GROUP} 0600 document)" in result.stdout
    assert log_entries(case.log)[0]["argv"][-1] == str(case.src / "boot.json")


def test_legacy_five_column_manifest_extracts_its_scalar(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"old.yaml": "password: old\n"},
        f"old.yaml {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    assert (case.dst / "old.yaml").read_text(encoding="utf-8") == "old\n"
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
    bundle = json.dumps(
        {
            "r2": {
                "r2_access_key_id": "id123",
                "r2_secret_access_key": "secret456",
                "r2_region": "auto",
            }
        }
    )
    case = make_case(
        tmp_path,
        {"boot.json": bundle},
        f"r2-credentials.yaml boot.json r2 {USER} {GROUP} 0400 env\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 0, result.stderr
    assert (case.dst / "r2-credentials.yaml").read_text(encoding="utf-8") == (
        "AWS_ACCESS_KEY_ID=id123\nAWS_SECRET_ACCESS_KEY=secret456\nAWS_DEFAULT_REGION=auto\n"
    )
    assert "secret456" not in result.stdout + result.stderr
    assert '["r2"]' in log_entries(case.log)[0]["argv"]


def test_env_output_defaults_region_and_accepts_aws_names_and_quotes(tmp_path: Path) -> None:
    bundle = json.dumps({"r2": {"r2_access_key_id": "id123", "r2_secret_access_key": "secret456"}})
    case = make_case(
        tmp_path,
        {"boot.json": bundle},
        f"r2-credentials.yaml boot.json r2 {USER} {GROUP} 0400 env\n",
    )
    assert run_cli("sops-decrypt", env=case.env()).returncode == 0
    assert (case.dst / "r2-credentials.yaml").read_text(encoding="utf-8") == (
        "AWS_ACCESS_KEY_ID=id123\nAWS_SECRET_ACCESS_KEY=secret456\nAWS_DEFAULT_REGION=auto\n"
    )

    raw = "---\nAWS_ACCESS_KEY_ID: 'id9'\nr2_secret_access_key: \"sec9\"\n...\n"
    raw_case = make_case(
        tmp_path / "raw",
        {"boot.json": "{}"},
        f"r2-credentials.yaml boot.json * {USER} {GROUP} 0400 env\n",
    )
    result = run_cli("sops-decrypt", env=raw_case.env(FAKE_SOPS_RAW=raw))
    assert result.returncode == 0, result.stderr
    assert (raw_case.dst / "r2-credentials.yaml").read_text(encoding="utf-8") == (
        "AWS_ACCESS_KEY_ID=id9\nAWS_SECRET_ACCESS_KEY=sec9\nAWS_DEFAULT_REGION=auto\n"
    )


@pytest.mark.parametrize(
    "document",
    [
        {"r2": {"r2_access_key_id": "id123"}},
        {"r2": {"token": "value"}},
        {"r2": {"r2_secret_access_key": "secret456"}},
    ],
)
def test_env_output_fails_closed_on_bad_credentials(
    tmp_path: Path, document: dict[str, object]
) -> None:
    case = make_case(
        tmp_path,
        {"boot.json": json.dumps(document)},
        f"r2-credentials.yaml boot.json r2 {USER} {GROUP} 0400 env\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 1
    assert "is not an R2 credential document; cannot write it as env" in result.stderr
    assert not (case.dst / "r2-credentials.yaml").exists()


def test_value_with_multiple_lines_or_empty_value_fails(tmp_path: Path) -> None:
    multi = make_case(
        tmp_path,
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        f"restic-password.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=multi.env(FAKE_SOPS_RAW="one\ntwo\n"))
    assert result.returncode == 1
    assert "did not extract to one scalar" in result.stderr

    empty = make_case(
        tmp_path / "empty",
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        f"restic-password.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=empty.env(FAKE_SOPS_RAW="\n"))
    assert result.returncode == 1
    assert "extracted to an empty value" in result.stderr

    quoted = make_case(
        tmp_path / "quoted",
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        f"restic-password.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=quoted.env(FAKE_SOPS_RAW='  "foo"  \n'))
    assert result.returncode == 0, result.stderr
    assert (quoted.dst / "restic-password.yaml").read_text(encoding="utf-8") == "foo\n"


def test_missing_identity_source_manifest_and_unknown_ids_fail_closed(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        f"out.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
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
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        "out.yaml boot.json restic.password ghost-user root 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=unknown_user.env())
    assert result.returncode == 1
    assert "unknown user: ghost-user" in result.stderr

    unknown_group = make_case(
        tmp_path / "group",
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        f"out.yaml boot.json restic.password {USER} ghost-group 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=unknown_group.env())
    assert result.returncode == 1
    assert "unknown group: ghost-group" in result.stderr


def test_manifest_set_must_match_the_ciphertext_directory(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {
            "boot.json": json.dumps({"restic": {"password": "foo"}}),
            "extra.yaml": "password: extra\n",
        },
        f"out.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env())
    assert result.returncode == 1
    assert "ciphertext set and manifest disagree" in result.stderr
    assert "extra.yaml" in result.stderr
    assert not (case.dst / "out.yaml").exists()


def test_manifest_row_validation_rejects_bad_shapes_and_missing_ciphertext(tmp_path: Path) -> None:
    bundle = json.dumps({"restic": {"password": "foo"}})
    bad_name = make_case(
        tmp_path / "name",
        {"boot.json": bundle},
        f"../out.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=bad_name.env())
    assert result.returncode == 1 and "bad name:" in result.stderr

    bad_mode = make_case(
        tmp_path / "mode",
        {"boot.json": bundle},
        f"out.yaml boot.json restic.password {USER} {GROUP} 0644 value\n",
    )
    result = run_cli("sops-decrypt", env=bad_mode.env())
    assert result.returncode == 1 and "mode must be 0400 or 0600: 0644" in result.stderr

    bad_output = make_case(
        tmp_path / "output",
        {"boot.json": bundle},
        f"out.yaml boot.json restic.password {USER} {GROUP} 0400 mystery\n",
    )
    result = run_cli("sops-decrypt", env=bad_output.env())
    assert result.returncode == 1 and "unknown output for out.yaml: mystery" in result.stderr

    bad_key = make_case(
        tmp_path / "key",
        {"boot.json": bundle},
        f"out.yaml boot.json restic..password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=bad_key.env())
    assert result.returncode == 1
    assert "bad key path for boot.json: restic..password" in result.stderr

    empty_bundle = make_case(
        tmp_path / "missing",
        {"missing.yaml": ""},
        f"out.yaml missing.yaml * {USER} {GROUP} 0400 document\n",
    )
    result = run_cli("sops-decrypt", env=empty_bundle.env())
    assert result.returncode == 1
    assert "missing ciphertext missing.yaml" in result.stderr


def test_decrypt_failure_leaves_no_plaintext_output_or_temp(tmp_path: Path) -> None:
    case = make_case(
        tmp_path,
        {"boot.json": json.dumps({"restic": {"password": "foo"}})},
        f"restic-password.yaml boot.json restic.password {USER} {GROUP} 0400 value\n",
    )
    result = run_cli("sops-decrypt", env=case.env(FAKE_SOPS_FAIL="3"))
    assert result.returncode == 1
    assert "failed to decrypt restic-password.yaml from boot.json" in result.stderr
    assert "foo" not in result.stdout + result.stderr
    assert not (case.dst / "restic-password.yaml").exists()
    assert not list(case.dst.glob(".*"))
