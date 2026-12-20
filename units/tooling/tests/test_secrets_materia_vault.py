"""Materia runtime vault isolation behavior tests."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

CLI = [sys.executable, "-m", "homelab.tooling.cli"]


def _run(
    args: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def _component_fixture(tmp_path: Path) -> Path:
    work = tmp_path / "repo"
    (work / "units" / "materia" / "state" / "components" / "demo").mkdir(parents=True)
    (work / "units" / "hosts" / "server" / "state" / "scripts").mkdir(parents=True)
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
    (work / "units" / "hosts" / "server" / "state" / "scripts" / "good.sh").write_text(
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
    (work / "units" / "hosts" / "server" / "state" / "scripts" / "bad.sh").write_text(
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


FINAL_VAULT_TEXT = """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:x,type:str]
dotfiles:
    engine:
        github:
            personal_pat: ENC[AES256_GCM,data:y,type:str]
hosts:
    server:
        r2:
            access_key_id: ENC[AES256_GCM,data:z,type:str]
recovery:
    cloudflare:
        r2_access_keys:
            restic_backup_ro:
                access_key_id: ENC[AES256_GCM,data:r,type:str]
tofu:
    cloudflare:
        api_tokens:
            platform_zone_ro: ENC[AES256_GCM,data:t,type:str]
sops:
    age: []
    version: 3.12.0
"""


def _write_central_vault(work: Path, text: str = FINAL_VAULT_TEXT) -> None:
    vault = work / "units" / "materia" / "state" / "secrets" / "vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("out_of_order", [False, True])
def test_vault_with_unit_owner_roots_matches_the_component_declarations(
    tmp_path: Path, out_of_order: bool
) -> None:
    work = _component_fixture(tmp_path)
    text = FINAL_VAULT_TEXT
    if out_of_order:
        text = """\
sops:
    version: 3.12.0
tofu:
    cloudflare:
        api_tokens:
            platform_zone_ro: ENC[AES256_GCM,data:t,type:str]
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:x,type:str]
hosts:
    server:
        r2:
            access_key_id: ENC[AES256_GCM,data:z,type:str]
"""
    _write_central_vault(work, text)
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode == 0, result.stderr
    assert "1 component(s), 1 declared secret(s)" in result.stdout


@pytest.mark.parametrize(
    ("old", "new", "path"),
    [
        (
            "personal_pat: ENC[AES256_GCM,data:y,type:str]",
            "personal_pat: synthetic-plaintext",
            "dotfiles.engine.github.personal_pat",
        ),
        (
            "access_key_id: ENC[AES256_GCM,data:z,type:str]",
            "access_key_id: synthetic-plaintext",
            "hosts.server.r2.access_key_id",
        ),
        (
            "platform_zone_ro: ENC[AES256_GCM,data:t,type:str]",
            "platform_zone_ro: synthetic-plaintext",
            "tofu.cloudflare.api_tokens.platform_zone_ro",
        ),
        (
            "access_key_id: ENC[AES256_GCM,data:r,type:str]",
            "access_key_id: synthetic-plaintext",
            "recovery.cloudflare.r2_access_keys.restic_backup_ro.access_key_id",
        ),
    ],
)
def test_a_plaintext_leaf_in_an_extra_root_fails(
    tmp_path: Path, old: str, new: str, path: str
) -> None:
    work = _component_fixture(tmp_path)
    _write_central_vault(work, FINAL_VAULT_TEXT.replace(old, new))
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert f"unencrypted leaf {path}" in result.stdout + result.stderr


def test_an_unexpected_vault_root_fails(tmp_path: Path) -> None:
    work = _component_fixture(tmp_path)
    _write_central_vault(
        work,
        FINAL_VAULT_TEXT.replace("dotfiles:", "boot:"),
    )
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "unexpected root boot" in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:x,type:str]
tofu:
    cloudflare:
        api_tokens:
            platform_zone_ro: ENC[AES256_GCM,data:t,type:str]
            platform_zone_ro: ENC[AES256_GCM,data:u,type:str]
sops:
    version: 3.12.0
""",
            "duplicate key tofu.cloudflare.api_tokens.platform_zone_ro",
        ),
        (
            """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:x,type:str]
hosts:
    server:
        r2:
            access_key_id: ENC[AES256_GCM,data:z,type:str]
              nested: ENC[AES256_GCM,data:u,type:str]
sops:
    version: 3.12.0
""",
            "expected indentation",
        ),
    ],
)
def test_malformed_vault_structure_fails_without_leaking_values(
    tmp_path: Path, text: str, message: str
) -> None:
    work = _component_fixture(tmp_path)
    _write_central_vault(work, text)
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert message in output
    assert "ENC[" not in output


def test_a_secret_consumed_by_another_component_fails(tmp_path: Path) -> None:
    work = _component_fixture(tmp_path)
    other = work / "units" / "materia" / "state" / "components" / "other"
    other.mkdir(parents=True)
    (other / "MANIFEST.toml").write_text(
        """\
Secrets = []
""",
        encoding="utf-8",
    )
    (other / "other.container").write_text(
        "Secret=materia-demo-secret,type=mount,target=/run/secrets/demo\n",
        encoding="utf-8",
    )
    _write_central_vault(work)
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "outside demo references materia-demo-secret" in result.stdout + result.stderr


@pytest.mark.parametrize("suffix", [".toml", ".yaml", ".yml"])
def test_a_cross_component_reference_in_yaml_or_toml_resource_fails(
    tmp_path: Path, suffix: str
) -> None:
    work = _component_fixture(tmp_path)
    resource = work / "units/hosts/server/state/rootfs/etc/demo" / f"config{suffix}"
    resource.parent.mkdir(parents=True)
    resource.write_text("secret = 'materia-demo-secret'\n", encoding="utf-8")
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "outside demo references materia-demo-secret" in result.stdout + result.stderr


@pytest.mark.parametrize("suffix", [".toml", ".yaml", ".yml"])
def test_a_retired_reference_in_yaml_or_toml_resource_fails(tmp_path: Path, suffix: str) -> None:
    work = _component_fixture(tmp_path)
    resource = work / "units/materia/state/components/demo" / f"profiles{suffix}"
    resource.write_text(
        'password-file = "/run/homelab/secrets/agent-assistant-password.yaml"\n',
        encoding="utf-8",
    )
    result = _run([*CLI, "materia-vault", "check", "--repo", str(work)])
    assert result.returncode != 0
    assert "still reads /run/homelab/secrets/agent-assistant-password.yaml" in (
        result.stdout + result.stderr
    )
