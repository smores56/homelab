"""Cloudflare-derived boot secret fixture behavior.

Every test mints its own age identity and SOPS config under tmp_path and derives
into its own bundle, so nothing here reads the operator's key or committed
ciphertext.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

CLI = [sys.executable, "-m", "homelab.tooling.cli"]

pytestmark = pytest.mark.skipif(
    shutil.which("sops") is None or shutil.which("age-keygen") is None,
    reason="sops or age-keygen is not installed",
)


def _env(work: Path, **extra: str) -> dict[str, str]:
    env = os.environ.copy()
    env["SOPS_AGE_KEY_FILE"] = str(work / "key.txt")
    env.update(extra)
    return env


def _run(
    args: list[str],
    work: Path,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        raise AssertionError(result.stdout + result.stderr)
    return result


def _fixture_work(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    (work / "secrets").mkdir(parents=True)
    key_file = work / "key.txt"
    _run(["age-keygen", "-o", str(key_file)], work, env=_env(work))
    recipient = ""
    for line in key_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("# public key:"):
            recipient = line.split()[-1]
    assert recipient
    (work / ".sops.yaml").write_text(
        f"""\
keys:
  - &test {recipient}
creation_rules:
  - path_regex: .*
    key_groups:
      - age:
          - *test
""",
        encoding="utf-8",
    )
    cloudflare = work / "cloudflare.yml"
    cloudflare.write_text(
        f"""\
restic-backup-rw-access-key-id: {"a" * 32}
restic-backup-rw-secret-access-key: {"b" * 64}
platform-zone-rw-api-token: cf-token
""",
        encoding="utf-8",
    )
    encrypted = _run(
        [
            "sops",
            "--config",
            str(work / ".sops.yaml"),
            "--encrypt",
            "--input-type",
            "yaml",
            "--output-type",
            "json",
            "--filename-override",
            str(work / "secrets" / "cloudflare.json"),
            str(cloudflare),
        ],
        work,
        env=_env(work),
    )
    (work / "secrets" / "cloudflare.json").write_text(encrypted.stdout, encoding="utf-8")
    cloudflare.unlink()
    boot_plain = work / "boot.plain.json"
    boot_plain.write_text(
        '{"restic":{"password":"keep"},"r2":{"r2_access_key_id":"old",'
        '"r2_secret_access_key":"old"},"acme":{"token":"retired"}}',
        encoding="utf-8",
    )
    encrypted_boot = _run(
        [
            "sops",
            "--config",
            str(work / ".sops.yaml"),
            "--encrypt",
            "--input-type",
            "json",
            "--output-type",
            "json",
            "--filename-override",
            str(work / "secrets" / "boot.json"),
            str(boot_plain),
        ],
        work,
        env=_env(work),
    )
    (work / "secrets" / "boot.json").write_text(encrypted_boot.stdout, encoding="utf-8")
    boot_plain.unlink()
    return work


def _derive(work: Path, **extra: str) -> subprocess.CompletedProcess[str]:
    env = _env(
        work,
        CLOUDFLARE_SECRETS_FILE=str(work / "secrets" / "cloudflare.json"),
        SMORTRESS_BOOT_BUNDLE=str(work / "secrets" / "boot.json"),
        SMORTRESS_SOPS_CONFIG=str(work / ".sops.yaml"),
        **extra,
    )
    return subprocess.run(
        [*CLI, "cloudflare-derive"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _derived(work: Path, expression: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "sops",
            "-d",
            "--input-type",
            "json",
            "--output-type",
            "json",
            "--extract",
            expression,
            str(work / "secrets" / "boot.json"),
        ],
        cwd=work,
        env=_env(work),
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_r2_id_is_derived(tmp_path: Path) -> None:
    work = _fixture_work(tmp_path)
    result = _derive(work)
    assert result.returncode == 0, result.stderr
    assert _derived(work, '["r2"]["r2_access_key_id"]').stdout.strip() == "a" * 32


def test_the_r2_secret_is_derived(tmp_path: Path) -> None:
    work = _fixture_work(tmp_path)
    result = _derive(work)
    assert result.returncode == 0, result.stderr
    assert _derived(work, '["r2"]["r2_secret_access_key"]').stdout.strip() == "b" * 64


def test_the_retired_acme_token_is_deleted(tmp_path: Path) -> None:
    work = _fixture_work(tmp_path)
    result = _derive(work)
    assert result.returncode == 0, result.stderr
    acme = _derived(work, '["acme"]')
    assert acme.returncode != 0 or acme.stdout.strip() == ""


def test_every_other_bundle_key_is_preserved(tmp_path: Path) -> None:
    work = _fixture_work(tmp_path)
    result = _derive(work)
    assert result.returncode == 0, result.stderr
    assert _derived(work, '["restic"]["password"]').stdout.strip() == "keep"


def _bad_cloudflare(work: Path) -> None:
    plain = work / "cloudflare-bad.yml"
    plain.write_text(
        f"""\
restic-backup-rw-access-key-id: {"a" * 32}
restic-backup-rw-secret-access-key: truncated
""",
        encoding="utf-8",
    )
    encrypted = _run(
        [
            "sops",
            "--config",
            str(work / ".sops.yaml"),
            "--encrypt",
            "--input-type",
            "yaml",
            "--output-type",
            "json",
            "--filename-override",
            str(work / "secrets" / "cloudflare.json"),
            str(plain),
        ],
        work,
        env=_env(work),
    )
    (work / "secrets" / "cloudflare.json").write_text(encrypted.stdout, encoding="utf-8")
    plain.unlink()


def _derived_once_with_a_bad_secret(tmp_path: Path) -> tuple[Path, Path]:
    work = _fixture_work(tmp_path)
    result = _derive(work)
    assert result.returncode == 0, result.stderr
    good = work / "boot.good"
    shutil.copy2(work / "secrets" / "boot.json", good)
    _bad_cloudflare(work)
    return work, good


def test_a_key_of_the_wrong_shape_is_refused(tmp_path: Path) -> None:
    work, _ = _derived_once_with_a_bad_secret(tmp_path)
    result = _derive(work)
    assert result.returncode != 0
    assert "is not 64 hex characters" in result.stderr


def test_a_refused_derivation_leaves_the_bundle_alone(tmp_path: Path) -> None:
    work, good = _derived_once_with_a_bad_secret(tmp_path)
    result = _derive(work)
    assert result.returncode != 0
    assert (work / "secrets" / "boot.json").read_bytes() == good.read_bytes()
