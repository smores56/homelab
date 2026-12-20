"""The shell entrypoints stay thin shims and the workspace metadata stays wired."""

from __future__ import annotations

import os
import stat
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import run_env

SHIM_COMMANDS = {
    "bootstrap-task.sh": "bootstrap",
    "decrypt-secrets.sh": "decrypt-secrets",
    "prune-dotfile-state.sh": "prune-dotfile-state",
    "install-user-dirs.sh": "install-user-dirs",
    "link-sdlc-skills.sh": "link-sdlc-skills",
    "retire-old-units.sh": "retire-old-units",
    "add-sudo-credential.sh": "add-sudo-credential",
    "check-sudo-pins.sh": "check-sudo-pins",
    "check-yubikey-interfaces.sh": "check-yubikey-interfaces",
    "install-desktop-theme.sh": "install-desktop-theme",
    "install-zjstatus.sh": "install-zjstatus",
    "prune-opencode-projects.sh": "prune-opencode-projects",
}


def test_pyproject_declares_package_console_entrypoints_and_dev_dependency(user_unit: Path) -> None:
    manifest = tomllib.loads((user_unit / "pyproject.toml").read_text(encoding="utf-8"))
    assert manifest["project"]["name"] == "homelab-dotfiles"
    scripts = manifest["project"]["scripts"]
    assert scripts["homelab-dotfiles"] == "homelab.dotfiles.cli:main"
    expected_targets = {
        "bootstrap": "homelab.dotfiles.bootstrap:main",
        "decrypt-secrets": "homelab.dotfiles.secrets:main",
        "install-desktop-theme": "homelab.dotfiles.desktop_theme:main",
        "install-user-dirs": "homelab.dotfiles.user_dirs:main",
        "link-sdlc-skills": "homelab.dotfiles.skills:main",
        "opencode-projects": "homelab.dotfiles.opencode_projects:main",
        "prune-dotfile-state": "homelab.dotfiles.dotfiles_state:main",
        "retire-old-units": "homelab.dotfiles.retire:main",
        "add-sudo-credential": "homelab.dotfiles.sudo:add_credential_main",
        "check-sudo-pins": "homelab.dotfiles.sudo:check_pins_main",
        "check-yubikey-interfaces": "homelab.dotfiles.yubikey:main",
        "install-zjstatus": "homelab.dotfiles.zellij_plugin:zjstatus_main",
    }
    assert set(expected_targets.values()) <= set(scripts.values())
    assert "homelab-core" in manifest["dependency-groups"]["dev"]
    assert manifest["tool"]["uv"]["sources"]["homelab-core"] == {"workspace": True}


@pytest.mark.parametrize(("filename", "command"), sorted(SHIM_COMMANDS.items()))
def test_scripts_are_thin_executable_shims(state_root: Path, filename: str, command: str) -> None:
    path = state_root / "scripts" / filename
    assert path.is_file()
    assert path.stat().st_mode & stat.S_IXUSR
    text = path.read_text(encoding="utf-8")
    assert f"python3 -m homelab.dotfiles.cli {command}" in text
    assert len(text.splitlines()) <= 8


def test_shim_help_dispatches_to_python_package(
    state_root: Path, tmp_path: Path, clean_env
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    python_bin = Path(sys.executable).parent
    path = f"{python_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"
    env = clean_env(home, path=path)
    result = run_env(["/bin/sh", str(state_root / "scripts/retire-old-units.sh")], env=env)
    assert result.returncode == 2
    assert "usage:" in result.stderr


def test_user_shell_glue_is_documented_and_retired_files_are_gone(
    state_root: Path, user_unit: Path
) -> None:
    assert not (state_root / "scripts/opencode-projects.py").exists()
    assert not (state_root / "scripts/sops-policy.py").exists()
    assert (state_root / "scripts/bootstrap.sh").is_file()
    assert (state_root / "scripts/install-mise.sh").is_file()
    assert (state_root / "scripts/detect-envs.sh").is_file()
    readme = (user_unit / "README.md").read_text(encoding="utf-8")
    assert "state/" in readme
    assert "units/dotfiles/engine" in readme
