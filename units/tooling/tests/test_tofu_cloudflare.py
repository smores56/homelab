"""SOPS-backed OpenTofu Cloudflare wrapper refusal and credential behavior."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

CLI = [sys.executable, "-m", "homelab.tooling.cli"]
TOKEN_EXTRACT = '["tofu"]["cloudflare"]["api_tokens"]["platform_zone_rw"]'
STATE_ID_EXTRACT = '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["access_key_id"]'
STATE_SECRET_EXTRACT = (
    '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["secret_access_key"]'
)

FAKE_SOPS = """\
#!/usr/bin/env bash
printf 'sops %s\\n' "$*" >>"$STUB_LOG"
[[ ${FAKE_SOPS_EMPTY:-} == 1 ]] && exit 0
extract=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --extract) extract=$2; shift 2 ;;
    *) shift ;;
  esac
done
case "$extract" in
  '["tofu"]["cloudflare"]["api_tokens"]["platform_zone_rw"]') printf 'token-from-vault' ;;
  '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["access_key_id"]') printf 'state-access-id' ;;
  '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["secret_access_key"]') printf 'state-secret' ;;
  *) printf 'unexpected extract: %s\\n' "$extract" >&2; exit 1 ;;
esac
"""


def _vault(tmp_path: Path, *, write: bool = True) -> Path:
    vault = tmp_path / "units" / "materia" / "state" / "secrets" / "vault.yml"
    if write:
        vault.parent.mkdir(parents=True, exist_ok=True)
        vault.write_text(
            """\
tofu:
  cloudflare:
    api_tokens:
      platform_zone_rw: synthetic-platform-zone-rw
      platform_zone_ro: synthetic-platform-zone-ro
    r2_access_keys:
      tofu_state_rw:
        access_key_id: synthetic-state-id
        secret_access_key: synthetic-state-secret
      tofu_state_ro:
        access_key_id: synthetic-state-id-ro
        secret_access_key: synthetic-state-secret-ro
""",
            encoding="utf-8",
        )
    return vault


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    work = tmp_path
    bin_dir = work / "bin"
    bin_dir.mkdir()
    log = work / "log"
    log.write_text("", encoding="utf-8")
    (bin_dir / "sops").write_text(FAKE_SOPS, encoding="utf-8")
    (bin_dir / "tofu").write_text(
        """\
#!/usr/bin/env bash
printf 'tofu %s AWS=%s/%s TOKEN=%s\\n' "$*" "${AWS_ACCESS_KEY_ID:-}" "${AWS_SECRET_ACCESS_KEY:-}" "${CLOUDFLARE_API_TOKEN:-}" >>"$STUB_LOG"
exit 0
""",
        encoding="utf-8",
    )
    for path in bin_dir.iterdir():
        path.chmod(0o755)
    return work, bin_dir, log


def _env(
    bin_dir: Path,
    log: Path,
    *,
    remove: tuple[str, ...] = (),
    **extra: str,
) -> dict[str, str]:
    env = os.environ.copy()
    for name in remove:
        env.pop(name, None)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["STUB_LOG"] = str(log)
    env.update(extra)
    return env


def _run(
    args: list[str],
    repo_root: Path,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*CLI, "tofu-cloudflare", *args],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_leftover_state_directory_is_refused_before_tofu_runs(
    repo_root: Path, tmp_path: Path
) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    legacy = work / "legacy"
    legacy.mkdir()
    env = _env(
        bin_dir,
        log,
        remove=("CLOUDFLARE_API_TOKEN",),
        CLOUDFLARE_API_TOKEN="token",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(legacy),
        CLOUDFLARE_SECRETS_FILE=str(_vault(tmp_path, write=False)),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 1
    assert "this repository state is authoritative" in result.stdout + result.stderr
    assert log.read_text(encoding="utf-8") == ""


def test_an_unreadable_central_vault_is_refused(repo_root: Path, tmp_path: Path) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    env = _env(
        bin_dir,
        log,
        remove=("CLOUDFLARE_API_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(_vault(tmp_path, write=False)),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 1
    assert "cannot read" in result.stdout + result.stderr
    assert log.read_text(encoding="utf-8") == ""


def test_a_vault_without_the_state_pair_is_refused_not_borrowed_from_the_backup_pair(
    repo_root: Path, tmp_path: Path
) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    vault = _vault(tmp_path)
    env = _env(
        bin_dir,
        log,
        remove=("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        FAKE_SOPS_EMPTY="1",
        CLOUDFLARE_API_TOKEN="token",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(vault),
        R2_ACCESS_KEY_ID="backup-id",
        R2_SECRET_ACCESS_KEY="backup-secret",
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "tofu.cloudflare.r2_access_keys.tofu_state_rw.access_key_id" in output
    assert "tofu.cloudflare.r2_access_keys.tofu_state_rw.secret_access_key" in output
    lines = log.read_text(encoding="utf-8").splitlines()
    assert any(STATE_ID_EXTRACT in line and str(vault) in line for line in lines)
    assert any(STATE_SECRET_EXTRACT in line and str(vault) in line for line in lines)
    assert not any(line.startswith("tofu ") for line in lines)


def test_the_provided_pair_reaches_tofu_unchanged(repo_root: Path, tmp_path: Path) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    vault = _vault(tmp_path)
    env = _env(
        bin_dir,
        log,
        remove=("AWS_DEFAULT_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        CLOUDFLARE_API_TOKEN="token",
        AWS_ACCESS_KEY_ID="id",
        AWS_SECRET_ACCESS_KEY="secret",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(vault),
    )
    result = _run(["plan", "-no-color"], repo_root, env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert any("sops " in line for line in lines) is False
    assert any("tofu -chdir=" in line for line in lines)
    assert any(" plan -no-color" in line for line in lines)
    assert any("AWS=id/secret TOKEN=token" in line for line in lines)


def test_the_state_pair_comes_from_the_central_vault_state_keys(
    repo_root: Path, tmp_path: Path
) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    vault = _vault(tmp_path)
    env = _env(
        bin_dir,
        log,
        remove=("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        CLOUDFLARE_API_TOKEN="token",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(vault),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert any("AWS=state-access-id/state-secret" in line for line in lines)
    assert any(STATE_ID_EXTRACT in line and str(vault) in line for line in lines)
    assert any(STATE_SECRET_EXTRACT in line and str(vault) in line for line in lines)
    combined = result.stdout + result.stderr
    assert "state-access-id" not in combined
    assert "state-secret" not in combined


def test_the_zone_token_and_state_pair_are_extracted_from_the_central_vault(
    repo_root: Path, tmp_path: Path
) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    vault = _vault(tmp_path)
    env = _env(
        bin_dir,
        log,
        remove=(
            "CLOUDFLARE_API_TOKEN",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
        ),
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(vault),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    for extract in (TOKEN_EXTRACT, STATE_ID_EXTRACT, STATE_SECRET_EXTRACT):
        assert any(extract in line and str(vault) in line for line in lines), extract
    assert any("AWS=state-access-id/state-secret TOKEN=token-from-vault" in line for line in lines)
    combined = result.stdout + result.stderr
    assert "token-from-vault" not in combined
    assert "state-access-id" not in combined
    assert "state-secret" not in combined
