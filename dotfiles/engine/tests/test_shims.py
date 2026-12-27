"""The shell entrypoints stay thin shims and the workspace metadata stays wired."""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import run_env

SHIM_COMMANDS = {
    "bootstrap-task.sh": "bootstrap",
    "install-user-dirs.sh": "install-user-dirs",
    "add-sudo-credential.sh": "add-sudo-credential",
    "check-sudo-pins.sh": "check-sudo-pins",
    "install-desktop-theme.sh": "install-desktop-theme",
    "install-opencode-desktop.sh": "install-opencode-desktop",
    "install-zjstatus.sh": "install-zjstatus",
}


def test_pyproject_declares_package_console_entrypoints_and_workspace_metadata(
    user_unit: Path,
) -> None:
    manifest = tomllib.loads((user_unit / "pyproject.toml").read_text(encoding="utf-8"))
    assert manifest["project"]["name"] == "homelab-dotfiles"
    scripts = manifest["project"]["scripts"]
    assert scripts["homelab-dotfiles"] == "homelab.dotfiles.cli:main"
    expected_targets = {
        "homelab-dotfiles-bootstrap": "homelab.dotfiles.bootstrap:main",
        "homelab-dotfiles-install-desktop-theme": "homelab.dotfiles.desktop_theme:main",
        "homelab-dotfiles-install-opencode-desktop": "homelab.dotfiles.opencode_desktop:main",
        "homelab-dotfiles-install-user-dirs": "homelab.dotfiles.user_dirs:main",
        "homelab-dotfiles-sudo-credential": "homelab.dotfiles.sudo:add_credential_main",
        "homelab-dotfiles-check-sudo-pins": "homelab.dotfiles.sudo:check_pins_main",
        "homelab-dotfiles-install-zjstatus": "homelab.dotfiles.zellij_plugin:zjstatus_main",
    }
    for name, target in expected_targets.items():
        assert scripts[name] == target
    assert "dependency-groups" not in manifest
    assert "homelab-testing" not in manifest["tool"]["uv"]["sources"]
    assert manifest["tool"]["homelab"]["workspace"]["test_inputs"]


@pytest.mark.parametrize(("filename", "command"), sorted(SHIM_COMMANDS.items()))
def test_scripts_are_thin_executable_shims(state_root: Path, filename: str, command: str) -> None:
    path = state_root / "scripts" / filename
    assert path.is_file()
    assert path.stat().st_mode & 0o100
    text = path.read_text(encoding="utf-8")
    assert f"python3 -m homelab.dotfiles.cli {command}" in text
    assert len(text.splitlines()) <= 8


@pytest.mark.parametrize(
    ("filename", "usage"),
    (
        ("install-desktop-theme.sh", "usage: install-desktop-theme.sh"),
        ("install-opencode-desktop.sh", "usage: install-opencode-desktop.sh"),
    ),
)
def test_shim_help_dispatches_to_python_package(
    state_root: Path, tmp_path: Path, clean_env, filename: str, usage: str
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    python_bin = Path(sys.executable).parent
    path = f"{python_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"
    env = clean_env(home, path=path)
    result = run_env(["/bin/sh", str(state_root / "scripts" / filename), "--help"], env=env)
    assert result.returncode == 2, result.stderr
    assert usage in result.stderr


def test_user_shell_glue_is_documented_and_retired_files_are_gone(
    state_root: Path, user_unit: Path
) -> None:
    for retired in (
        "check-yubikey-interfaces.sh",
        "install-homebrew.sh",
        "link-sdlc-skills.sh",
        "prune-dotfile-state.sh",
        "prune-opencode-projects.sh",
        "retire-old-units.sh",
        "decrypt-secrets.sh",
    ):
        assert not (state_root / "scripts" / retired).exists(), retired
    assert not (state_root / "scripts/opencode-projects.py").exists()
    assert not (state_root / "scripts/sops-policy.py").exists()
    assert (state_root / "scripts/bootstrap.sh").is_file()
    assert (state_root / "scripts/install-mise.sh").is_file()
    assert (state_root / "scripts/detect-envs.sh").is_file()
    readme = (user_unit / "README.md").read_text(encoding="utf-8")
    assert "state/" in readme
    assert "dotfiles/engine" in readme
    for retired in (
        "install-homebrew.sh",
        "link-sdlc-skills.sh",
        "prune-dotfile-state.sh",
        "prune-opencode-projects.sh",
        "retire-old-units.sh",
        "check-agent-boundary.sh",
        "check-yubikey-interfaces.sh",
    ):
        assert retired not in readme, retired


def test_sdlc_shim_resolves_the_homelab_checkout(
    dotfiles_group: Path, tmp_path: Path, clean_env
) -> None:
    shim = dotfiles_group / "profiles/common/home/.local/bin/sdlc"
    text = shim.read_text(encoding="utf-8")
    assert "HOMELAB_CHECKOUT" in text
    assert "packages/sdlc/src/homelab/sdlc/sdlc_commands.py" in text
    assert "smores56/ai-sdlc" not in text

    checkout = tmp_path / "homelab"
    tool = checkout / "packages/sdlc/src/homelab/sdlc/sdlc_commands.py"
    tool.parent.mkdir(parents=True)
    tool.write_text("import sys\nprint('sdlc-tool', *sys.argv[1:])\n", encoding="utf-8")
    env = clean_env(tmp_path / "home")
    env["HOMELAB_CHECKOUT"] = str(checkout)
    result = run_env(["/bin/sh", str(shim), "status"], env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "sdlc-tool status"

    missing = run_env(
        ["/bin/sh", str(shim)], env={**env, "HOMELAB_CHECKOUT": str(tmp_path / "missing")}
    )
    assert missing.returncode != 0
    assert "HOMELAB_CHECKOUT" in missing.stderr
