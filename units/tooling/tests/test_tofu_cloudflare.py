"""SOPS-backed OpenTofu Cloudflare wrapper refusal and credential behavior."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

CLI = [sys.executable, "-m", "homelab.tooling.cli"]


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    work = tmp_path
    bin_dir = work / "bin"
    bin_dir.mkdir()
    log = work / "log"
    log.write_text("", encoding="utf-8")
    (bin_dir / "sops").write_text(
        """\
#!/usr/bin/env bash
printf 'sops %s\\n' "$*" >>"$STUB_LOG"
[[ ${FAKE_SOPS_EMPTY:-} == 1 ]] && exit 0
case "$*" in
  *homelab-tofu-state-rw-access-key-id*) printf 'state-access-id' ;;
  *homelab-tofu-state-rw-secret-access-key*) printf 'state-secret' ;;
  *homelab-tofu-state* | *-ro-*) printf 'wrong-pair' ;;
esac
exit 0
""",
        encoding="utf-8",
    )
    (bin_dir / "tofu").write_text(
        """\
#!/usr/bin/env bash
printf 'tofu %s AWS=%s/%s\\n' "$*" "${AWS_ACCESS_KEY_ID:-}" "${AWS_SECRET_ACCESS_KEY:-}" >>"$STUB_LOG"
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
        CLOUDFLARE_SECRETS_FILE=str(work / "none.json"),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 1
    assert "this repository state is authoritative" in result.stdout + result.stderr
    assert log.read_text(encoding="utf-8") == ""


def test_an_unreadable_operator_store_is_refused(repo_root: Path, tmp_path: Path) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    env = _env(
        bin_dir,
        log,
        remove=("CLOUDFLARE_API_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(work / "missing.json"),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 1
    assert "cannot read" in result.stdout + result.stderr
    assert log.read_text(encoding="utf-8") == ""


def test_a_store_without_the_state_pair_is_refused_not_borrowed_from_the_backup_pair(
    repo_root: Path, tmp_path: Path
) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    store = work / "cloudflare.json"
    store.write_text("{}", encoding="utf-8")
    env = _env(
        bin_dir,
        log,
        remove=("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        FAKE_SOPS_EMPTY="1",
        CLOUDFLARE_API_TOKEN="token",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(store),
        R2_ACCESS_KEY_ID="backup-id",
        R2_SECRET_ACCESS_KEY="backup-secret",
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "homelab-tofu-state-rw-access-key-id" in output
    assert "homelab-tofu-state-rw-secret-access-key" in output
    assert "tofu " not in log.read_text(encoding="utf-8")


def test_the_provided_pair_reaches_tofu_unchanged(repo_root: Path, tmp_path: Path) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    store = work / "cloudflare.json"
    store.write_text("{}", encoding="utf-8")
    env = _env(
        bin_dir,
        log,
        remove=("AWS_DEFAULT_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        CLOUDFLARE_API_TOKEN="token",
        AWS_ACCESS_KEY_ID="id",
        AWS_SECRET_ACCESS_KEY="secret",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(store),
    )
    result = _run(["plan", "-no-color"], repo_root, env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert any("sops " in line for line in lines) is False
    assert any("tofu -chdir=" in line for line in lines)
    assert any(" plan -no-color" in line for line in lines)
    assert any("AWS=id/secret" in line for line in lines)


def test_the_state_pair_comes_from_the_two_state_keys_not_another_pair(
    repo_root: Path, tmp_path: Path
) -> None:
    work, bin_dir, log = _fixture(tmp_path)
    store = work / "cloudflare.json"
    store.write_text("{}", encoding="utf-8")
    env = _env(
        bin_dir,
        log,
        remove=("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
        CLOUDFLARE_API_TOKEN="token",
        CLOUDFLARE_LEGACY_TOFU_DIR=str(work / "no-legacy"),
        CLOUDFLARE_SECRETS_FILE=str(store),
    )
    result = _run(["plan"], repo_root, env)
    assert result.returncode == 0, result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert any("AWS=state-access-id/state-secret" in line for line in lines)
