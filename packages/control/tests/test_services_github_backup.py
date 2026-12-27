"""Behavior tests for the GitHub backup git and askpass helpers."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child = os.environ.copy()
    source = str(REPO / "packages" / "control" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.control.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def write_stub(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def record_git(tmp_path: Path) -> Path:
    log = tmp_path / "git-argv"
    stub = tmp_path / "record-git"
    write_stub(
        stub,
        f"""#!/bin/sh
printf '%s\\n' "$@" > "{log}"
""",
    )
    return stub


def test_git_shim_strips_classic_and_fine_grained_credentials(tmp_path: Path) -> None:
    stub = record_git(tmp_path)
    log = tmp_path / "git-argv"
    env = {"GIT_REAL": str(stub)}
    result = run_cli(
        "github-backup-git",
        "clone",
        "--mirror",
        "https://ghp_token:x-oauth-basic@github.com/smores56/alpha.git",
        "--origin",
        "https://oauth2:ghp_token@github.com/smores56/beta.git",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "clone",
        "--mirror",
        "https://github.com/smores56/alpha.git",
        "--origin",
        "https://github.com/smores56/beta.git",
    ]
    assert "ghp_token" not in log.read_text(encoding="utf-8")

    result = run_cli(
        "github-backup-git",
        "remote",
        "set-url",
        "origin",
        "https://x-access-token:github_pat_secret@github.com/smores56/alpha.git",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        "remote",
        "set-url",
        "origin",
        "https://github.com/smores56/alpha.git",
    ]


def test_git_shim_leaves_clean_urls_scp_remotes_and_args_alone(tmp_path: Path) -> None:
    stub = record_git(tmp_path)
    log = tmp_path / "git-argv"
    result = run_cli(
        "github-backup-git",
        "--git-dir=/tmp/x",
        "rev-parse",
        "ls-remote",
        "git@github.com:smores56/alpha.git",
        "https://github.com/smores56/clean.git",
        env={"GIT_REAL": str(stub)},
    )
    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        "--git-dir=/tmp/x",
        "rev-parse",
        "ls-remote",
        "git@github.com:smores56/alpha.git",
        "https://github.com/smores56/clean.git",
    ]


def test_git_shim_reports_missing_real_git(tmp_path: Path) -> None:
    result = run_cli(
        "github-backup-git",
        "status",
        env={"GIT_REAL": str(tmp_path / "missing-git")},
    )
    assert result.returncode == 127
    assert "missing-git" in result.stderr


def test_askpass_answers_username_and_password_prompts(tmp_path: Path) -> None:
    creds = tmp_path / "creds"
    creds.mkdir()
    token = "ghp_testtoken"
    (creds / "github-token").write_text(token + "\n", encoding="utf-8")
    username = run_cli(
        "github-backup-askpass",
        "Username for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(creds)},
    )
    assert username.returncode == 0
    assert username.stdout == "x-access-token\n"
    assert username.stderr == ""

    lower = run_cli(
        "github-backup-askpass",
        "username for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(creds)},
    )
    assert lower.returncode == 0 and lower.stdout == "x-access-token\n"

    password = run_cli(
        "github-backup-askpass",
        "Password for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(creds)},
    )
    assert password.returncode == 0
    assert password.stdout == token + "\n"
    assert password.stderr == ""


def test_askpass_accepts_first_line_without_newline(tmp_path: Path) -> None:
    creds = tmp_path / "creds"
    creds.mkdir()
    (creds / "github-token").write_text("token-first\nsecond-line\n", encoding="utf-8")
    result = run_cli(
        "github-backup-askpass",
        "Password for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(creds)},
    )
    assert result.returncode == 0
    assert result.stdout == "token-first\n"

    (creds / "github-token").write_text("no-newline", encoding="utf-8")
    result = run_cli(
        "github-backup-askpass",
        "Password for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(creds)},
    )
    assert result.returncode == 0
    assert result.stdout == "no-newline\n"


def test_askpass_unreadable_or_empty_token_fails_closed(tmp_path: Path) -> None:
    missing = tmp_path / "missing-creds"
    result = run_cli(
        "github-backup-askpass",
        "Password for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(missing)},
    )
    assert result.returncode == 1
    assert "is unreadable; the unit's LoadCredential did not run" in result.stderr
    assert result.stdout == ""

    empty = tmp_path / "empty-creds"
    empty.mkdir()
    (empty / "github-token").write_text("", encoding="utf-8")
    result = run_cli(
        "github-backup-askpass",
        "Password for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(empty)},
    )
    assert result.returncode == 1
    assert "is empty" in result.stderr
    assert result.stdout == ""

    (empty / "github-token").write_text("\n", encoding="utf-8")
    result = run_cli(
        "github-backup-askpass",
        "Password for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(empty)},
    )
    assert result.returncode == 1
    assert "is empty" in result.stderr


def test_username_prompt_does_not_require_the_token_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing-creds"
    result = run_cli(
        "github-backup-askpass",
        "Username for 'https://github.com': ",
        env={"CREDENTIALS_DIRECTORY": str(missing)},
    )
    assert result.returncode == 0
    assert result.stdout == "x-access-token\n"
