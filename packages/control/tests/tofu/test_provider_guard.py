"""Behavior of the provider allowlist guard against fixtures and committed state."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from homelab.control.inventory.tofu_state import state_dir

ADDED_PROVIDER = """\
terraform {
  required_providers {
    cloudflare = { source = "cloudflare/cloudflare" }
    aws        = { source = "hashicorp/aws" }
  }
}
"""
REMOTE_MODULE = """\
module "vpc" {
  source = "registry.opentofu.org/terraform-aws-modules/vpc/aws"
}
"""
LOCAL_MODULE = """\
module "x" {
  source = "./modules/x"
}
"""


def _run_checker(
    repo_root: Path, *args: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.control.cli",
            "check-tofu-providers",
            *args,
        ],
        cwd=cwd or repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _fixture(repo_root: Path, tmp_path: Path, name: str, main_tf: str | None) -> Path:
    config = tmp_path / name
    config.mkdir()
    shutil.copy2(state_dir(repo_root) / ".terraform.lock.hcl", config / ".terraform.lock.hcl")
    if main_tf is not None:
        (config / "main.tf").write_text(main_tf, encoding="utf-8")
    return config


def test_committed_state_declares_only_locked_providers_and_local_modules(
    repo_root: Path,
) -> None:
    result = _run_checker(repo_root, "tofu/state")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "cloudflare/cloudflare" in result.stdout
    assert "tailscale/tailscale" in result.stdout


def test_checker_default_directory_is_units_tofu_state(repo_root: Path) -> None:
    result = _run_checker(repo_root)
    assert result.returncode == 0, result.stdout + result.stderr


def test_checker_refuses_an_added_provider_and_names_it(repo_root: Path, tmp_path: Path) -> None:
    config = _fixture(repo_root, tmp_path, "added", ADDED_PROVIDER)
    result = _run_checker(repo_root, str(config))
    assert result.returncode != 0
    assert "hashicorp/aws" in result.stdout + result.stderr


def test_checker_refuses_a_remote_module_and_names_it(repo_root: Path, tmp_path: Path) -> None:
    config = _fixture(repo_root, tmp_path, "remote", REMOTE_MODULE)
    result = _run_checker(repo_root, str(config))
    assert result.returncode != 0
    assert "terraform-aws-modules/vpc/aws" in result.stdout + result.stderr


def test_checker_allows_a_local_module_source(repo_root: Path, tmp_path: Path) -> None:
    config = _fixture(repo_root, tmp_path, "local", LOCAL_MODULE)
    (config / "modules" / "x").mkdir(parents=True)
    result = _run_checker(repo_root, str(config))
    assert result.returncode == 0, result.stdout + result.stderr


def test_checker_fails_closed_without_a_lock_file(repo_root: Path, tmp_path: Path) -> None:
    config = _fixture(repo_root, tmp_path, "nolock", None)
    (config / ".terraform.lock.hcl").unlink()
    result = _run_checker(repo_root, str(config))
    assert result.returncode != 0
    assert ".terraform.lock.hcl" in result.stdout + result.stderr
