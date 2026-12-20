"""Materia runtime vault isolation behavior tests."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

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
