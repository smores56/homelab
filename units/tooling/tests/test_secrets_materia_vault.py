"""Materia runtime vault isolation and migration behavior tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

CLI = [sys.executable, "-m", "homelab.tooling.cli"]
NEEDS_SOPS = pytest.mark.skipif(
    shutil.which("sops") is None or shutil.which("age-keygen") is None,
    reason="sops or age-keygen is not installed",
)


def _run(
    args: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def _component_fixture(tmp_path: Path) -> Path:
    work = tmp_path / "repo"
    (work / "units" / "materia" / "state" / "components" / "demo").mkdir(parents=True)
    (work / "units" / "server" / "state" / "scripts").mkdir(parents=True)
    (work / "units" / "materia" / "state" / "components" / "demo" / "MANIFEST.toml").write_text(
        """\
Secrets = ["demo-secret"]

[[Services]]
Service = "demo.service"
RestartedBy = []
""",
        encoding="utf-8",
    )
    (work / "units" / "materia" / "state" / "components" / "demo" / "demo.container").write_text(
        "Secret=materia-demo-secret,type=mount,target=/run/secrets/demo\n",
        encoding="utf-8",
    )
    (work / "units" / "server" / "state" / "scripts" / "good.sh").write_text(
        "ok\n", encoding="utf-8"
    )
    return work


def test_check_passes_on_the_tracked_tree(repo_root: Path) -> None:
    result = _run([*CLI, "materia-vault", "check"], cwd=repo_root)
    assert result.returncode == 0, result.stderr
    assert "component(s)" in result.stdout
    assert "declared secret(s)" in result.stdout


def test_a_component_secret_consumed_only_inside_its_component_passes(
    tmp_path: Path,
) -> None:
    work = _component_fixture(tmp_path)
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode == 0, result.stderr
    assert "1 component(s), 1 declared secret(s)" in result.stdout


def test_a_secret_read_outside_its_component_fails(tmp_path: Path) -> None:
    work = _component_fixture(tmp_path)
    (work / "units" / "server" / "state" / "scripts" / "bad.sh").write_text(
        "Secret=materia-demo-secret,type=mount\n", encoding="utf-8"
    )
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "outside demo references materia-demo-secret" in result.stdout + result.stderr


def test_a_declared_secret_with_no_component_consumer_fails(tmp_path: Path) -> None:
    work = _component_fixture(tmp_path)
    (work / "units" / "materia" / "state" / "components" / "demo" / "demo.container").write_text(
        "no secret here\n", encoding="utf-8"
    )
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "declares demo-secret but no component resource consumes" in (
        result.stdout + result.stderr
    )


def test_a_vault_key_that_disagrees_with_the_component_declarations_fails(
    tmp_path: Path,
) -> None:
    work = _component_fixture(tmp_path)
    vault = work / "units" / "materia" / "state" / "secrets" / "vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text(
        """\
components:
  demo:
    demo-secret: ENC[AES256_GCM,data:x,type:str]
  other:
    orphan: ENC[AES256_GCM,data:y,type:str]
sops:
""",
        encoding="utf-8",
    )
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "orphan components.other.orphan" in result.stdout + result.stderr


def test_a_vault_in_the_indentation_sops_writes_matches_the_component_declarations(
    tmp_path: Path,
) -> None:
    work = _component_fixture(tmp_path)
    vault = work / "units" / "materia" / "state" / "secrets" / "vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text(
        """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:x,type:str]
sops:
    age: []
""",
        encoding="utf-8",
    )
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode == 0, result.stderr
    assert "1 component(s), 1 declared secret(s)" in result.stdout


def _write_sops_config(work: Path) -> str:
    key_file = work / "key.txt"
    env = os.environ.copy()
    env["SOPS_AGE_KEY_FILE"] = str(key_file)
    result = subprocess.run(
        ["age-keygen", "-o", str(key_file)],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    del result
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
    return str(key_file)


def _encrypt_json(work: Path, name: str, document: dict, env: dict[str, str]) -> None:
    plain = work / f"{name}.plain.json"
    plain.write_text(json.dumps(document), encoding="utf-8")
    destination = work / "secrets" / name
    result = subprocess.run(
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
            str(destination),
            str(plain),
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=work,
    )
    assert result.returncode == 0, result.stderr
    destination.write_text(result.stdout, encoding="utf-8")
    plain.unlink()


@NEEDS_SOPS
def test_the_migration_round_trips_the_retired_bundles_and_prints_no_value(
    tmp_path: Path,
) -> None:
    work = tmp_path / "migrate"
    (work / "secrets").mkdir(parents=True)
    key_file = _write_sops_config(work)
    env = os.environ.copy()
    env["SOPS_AGE_KEY_FILE"] = key_file
    values = {
        "immich": "immich-db-value-fixture",
        "opdshelf": "opdshelf-value-fixture",
        "bkey": "beszel-key-value-fixture",
        "btoken": "beszel-token-value-fixture",
        "immich_key": "agent-immich-key-fixture",
        "mail": "agent-mail-password-fixture",
        "ui": "assistant-password-fixture",
        "simplefin": "simplefin-url-fixture",
        "tinyfish": "tinyfish-key-fixture",
        "github": "github-token-fixture",
    }
    _encrypt_json(
        work,
        "apps.json",
        {
            "immich": {"db_password": values["immich"]},
            "opdshelf": {"admin_password": values["opdshelf"]},
            "beszel": {"agent_key": values["bkey"], "agent_token": values["btoken"]},
            "agent": {
                "immich_api_key": values["immich_key"],
                "thundermail_app_password": values["mail"],
            },
        },
        env,
    )
    _encrypt_json(
        work,
        "agents.json",
        {
            "ui": {"assistant_password": values["ui"]},
            "simplefin": {"access_url": values["simplefin"]},
            "tinyfish": {"api_key": values["tinyfish"]},
            "agent": {"github_token": values["github"]},
        },
        env,
    )
    vault = work / "units" / "materia" / "state" / "secrets" / "vault.yml"
    result = _run(
        [*CLI, "materia-vault", "migrate", "--repo", str(work)],
        cwd=work,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    combined = result.stdout + result.stderr
    assert "wrote and verified" in combined
    for value in values.values():
        assert value not in combined
    assert vault.is_file() and vault.stat().st_size > 0

    decrypted = subprocess.run(
        ["sops", "--decrypt", "--input-type", "yaml", "--output-type", "json", str(vault)],
        capture_output=True,
        text=True,
        env=env,
        cwd=work,
    )
    assert decrypted.returncode == 0, decrypted.stderr
    components = json.loads(decrypted.stdout)["components"]
    assert components["immich"]["immich-db-password"] == values["immich"]
    assert components["agent"]["tinyfish-api-key"] == values["tinyfish"]
    assert components["host-jobs"]["agent-github-token"] == values["github"]

    again = _run(
        [*CLI, "materia-vault", "migrate", "--repo", str(work)],
        cwd=work,
        env=env,
    )
    assert again.returncode != 0
    again_output = again.stdout + again.stderr
    assert "already" in again_output or "exists" in again_output


def test_the_migration_refuses_a_missing_identity_before_writing_the_vault(
    tmp_path: Path,
) -> None:
    work = tmp_path / "no-key"
    (work / "secrets").mkdir(parents=True)
    (work / ".sops.yaml").write_text("keys: []\n", encoding="utf-8")
    env = os.environ.copy()
    for name in ("SOPS_AGE_KEY_FILE", "SOPS_AGE_KEY", "SOPS_AGE_KEY_CMD"):
        env.pop(name, None)
    result = _run(
        [*CLI, "materia-vault", "migrate", "--repo", str(work)],
        cwd=work,
        env=env,
    )
    assert result.returncode != 0
    assert "SOPS_AGE_KEY" in result.stdout + result.stderr
    assert not (work / "units" / "materia" / "state" / "secrets" / "vault.yml").exists()
