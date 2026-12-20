"""Behavior of the deployed hourly git-fetch and unattended dotfiles apply."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import TypedDict

from conftest import write_executable


class _Fixture(TypedDict):
    home: Path
    remote: Path
    pusher: Path
    checkout: Path
    state_home: Path
    log: Path
    env: dict[str, str]
    global_config: Path
    script: Path


def _git(
    repo: Path,
    *args: str,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env.update(
        {
            "GIT_AUTHOR_NAME": "fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        }
    )
    if env:
        full_env.update(env)
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=full_env,
        capture_output=True,
        text=True,
        check=check,
    )


def _write(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(tmp_path: Path, dotfiles_group: Path) -> _Fixture:
    home = tmp_path / "home"
    remote = tmp_path / "remote.git"
    pusher = tmp_path / "pusher"
    checkout = tmp_path / "checkout"
    state_home = tmp_path / "xdg-state"
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    (home / ".local/bin").mkdir(parents=True)
    (home / ".config").mkdir(parents=True)
    remote.mkdir()
    _git(remote, "init", "--bare", "--initial-branch=main", "-q")
    _git(tmp_path, "init", "--initial-branch=main", "-q", str(pusher))
    _post = "units/dotfiles/engine/state/global/conf.d/dotfiles.toml"
    _write(pusher, _post, "# base dotfiles config\n")
    _write(pusher, "README.md", "fixture\n")
    _git(pusher, "add", "-A")
    _git(pusher, "commit", "-qm", "initial")
    _git(pusher, "remote", "add", "origin", str(remote))
    _git(pusher, "push", "-qu", "origin", "main")
    _git(tmp_path, "clone", "-q", str(remote), str(checkout))
    _git(checkout, "branch", "--set-upstream-to=origin/main", "main")
    (home / ".config/mise").symlink_to(checkout / "units/dotfiles/engine/state/global")
    global_config = tmp_path / "gitconfig"
    _git(
        tmp_path,
        "config",
        "--file",
        str(global_config),
        "maintenance.repo",
        str(checkout),
    )
    log = tmp_path / "mise.log"
    write_executable(
        home / ".local/bin/mise",
        f'#!/bin/sh\nprintf "%s\\n" "$*" >>"{log}"\n'
        'if [ -n "${FAKE_MISE_FAIL:-}" ]; then\n'
        '  printf "Error: refusing to overwrite %s\\n" "$FAKE_MISE_FAIL" >&2\n'
        "  exit 1\n"
        "fi\n"
        "exit 0\n",
    )
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_STATE_HOME": str(state_home),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "GIT_CONFIG_GLOBAL": str(global_config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "TMPDIR": str(tmpdir),
        "DOTFILES_APPLY_TIMEOUT": "30",
        "PATH": os.environ["PATH"],
        "LANG": "C.UTF-8",
        "TERM": "dumb",
    }
    return {
        "home": home,
        "remote": remote,
        "pusher": pusher,
        "checkout": checkout,
        "state_home": state_home,
        "log": log,
        "env": env,
        "global_config": global_config,
        "script": _script(dotfiles_group),
    }


def _script(dotfiles_group: Path) -> Path:
    return dotfiles_group / "common/state/home/.local/bin/git-fetch-all"


def _run_script(fixture: _Fixture, extra_env: dict[str, str] | None = None):
    env = dict(fixture["env"])
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["/bin/sh", str(fixture["script"])],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _commit_and_push(fixture: _Fixture, relative: str, text: str) -> None:
    _write(fixture["pusher"], relative, text)
    _git(fixture["pusher"], "add", "-A")
    _git(fixture["pusher"], "commit", "-qm", f"change {relative}")
    _git(fixture["pusher"], "push", "-q", "origin", "main")


def test_git_fetch_classifies_grouped_paths_and_fast_forwards(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    fixture = _fixture(tmp_path, dotfiles_group)
    marker = fixture["state_home"] / "dotfiles-bootstrap.needed"
    cases = [
        ("units/dotfiles/engine/src/homelab/dotfiles/extra.py", False),
        ("units/dotfiles/engine/tests/test_extra.py", False),
        ("units/dotfiles/engine/README.md", False),
        ("units/dotfiles/engine/state/README.md", False),
        ("units/dotfiles/engine/state/global/conf.d/dotfiles.toml", False),
        (
            "units/dotfiles/engine/state/global/conf.d/personal/mise.personal.toml",
            False,
        ),
        (
            "units/dotfiles/personal/state/home/.config/fixture/new.conf",
            False,
        ),
        (
            "units/dotfiles/personal/state/home/.config/systemd/user/fixture.service",
            True,
        ),
        ("units/dotfiles/personal/state/mise.personal.toml", True),
        ("units/dotfiles/personal/unit.toml", False),
        ("units/dotfiles/personal/README.md", False),
        ("units/dotfiles/engine/state/scripts/fixture.sh", True),
        ("units/dotfiles/engine/state/global/config.toml", True),
        ("units/tooling/src/homelab/tooling/fixture.py", False),
        ("docs/fixture.md", False),
    ]
    observed = 0
    for relative, expected_marker in cases:
        marker.unlink(missing_ok=True)
        fixture["log"].unlink(missing_ok=True)
        _commit_and_push(fixture, relative, f"change {observed}\n")
        observed += 1
        result = _run_script(fixture)
        assert result.returncode == 0, (relative, result.stdout + result.stderr)
        assert not marker.exists() or marker.is_file()
        if expected_marker:
            assert marker.is_file(), relative
            assert relative in marker.read_text(encoding="utf-8")
        else:
            assert not marker.exists(), relative
        assert _git(fixture["checkout"], "rev-parse", "HEAD").stdout.strip() == (
            _git(fixture["pusher"], "rev-parse", "HEAD").stdout.strip()
        ), relative
        assert "dot apply --prune" in fixture["log"].read_text(encoding="utf-8")


def test_git_fetch_leaves_dirty_checkout_and_surfaces_apply_failure(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    fixture = _fixture(tmp_path, dotfiles_group)
    cleanup = fixture["checkout"] / "README.md"
    before = _git(fixture["checkout"], "rev-parse", "HEAD").stdout.strip()
    _commit_and_push(fixture, "units/dotfiles/personal/state/home/.config/fixture", "x\n")
    cleanup.write_text("dirty\n", encoding="utf-8")
    dirty = _run_script(fixture)
    assert dirty.returncode == 0, dirty.stdout + dirty.stderr
    assert not (fixture["state_home"] / "dotfiles-bootstrap.needed").exists()
    assert not (fixture["state_home"] / "dotfiles-apply.failed").exists()
    assert _git(fixture["checkout"], "rev-parse", "HEAD").stdout.strip() == before
    assert not fixture["log"].exists()

    # A clean checkout applies, but an apply failure is caught and written to the
    # prompt marker instead of prompting or overwriting a user file.
    cleanup.write_text("fixture\n", encoding="utf-8")
    _commit_and_push(fixture, "units/dotfiles/personal/state/home/.config/fixture2", "y\n")
    failed = _run_script(fixture, {"FAKE_MISE_FAIL": "~/.config/fixture/user-file"})
    assert failed.returncode == 0, failed.stdout + failed.stderr
    apply_marker = fixture["state_home"] / "dotfiles-apply.failed"
    assert apply_marker.is_file()
    marker_text = apply_marker.read_text(encoding="utf-8")
    assert "refusing to overwrite ~/.config/fixture/user-file" in marker_text
    assert "dot apply --prune" in fixture["log"].read_text(encoding="utf-8")
    assert _git(fixture["checkout"], "rev-parse", "HEAD").stdout.strip() == (
        _git(fixture["pusher"], "rev-parse", "HEAD").stdout.strip()
    )
