"""The account assertion compares the Healthchecks API with checks.tsv."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

CURL_STUB = """\
#!/usr/bin/env bash
printf '%s\\n' "$*" >"$STUB_DIR/curl.args"
while (($#)); do
    case $1 in
        --config) cp "$2" "$STUB_DIR/curl.config"; shift 2 ;;
        *) shift ;;
    esac
done
cat "$STUB_DIR/account.json"
"""

DEFAULT_ACCOUNT = {
    "checks": [
        {"slug": "smortress-deploy", "name": "smortress-deploy", "timeout": 300, "grace": 900},
        {"slug": "smoresnet-fleet", "name": "smoresnet-fleet", "timeout": 86400, "grace": 21600},
        {"slug": "smoresnet-boot", "name": "smoresnet-boot", "timeout": 86400, "grace": 21600},
        {"slug": "smortress-data", "name": "smortress-data", "timeout": 900, "grace": 2700},
    ]
}


def write_stub(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def setup_work(tmp_path: Path, repo_root: Path) -> tuple[Path, dict[str, str]]:
    work = tmp_path / "work"
    bin_dir = work / "bin"
    repo = work / "repo/units/platform/state/notify"
    repo.mkdir(parents=True)
    declaration = repo_root / "units/platform/state/notify/checks.tsv"
    (repo / "checks.tsv").write_text(declaration.read_text())
    bin_dir.mkdir(parents=True)
    write_stub(bin_dir / "curl", CURL_STUB)
    (work / "account.json").write_text(json.dumps(DEFAULT_ACCOUNT))
    env = dict(os.environ)
    env.update(
        {
            "HEALTHCHECKS_API_KEY": "read-only-key",
            "HEALTHCHECKS_URL": "https://healthchecks.invalid",
            "CURL_BIN": str(bin_dir / "curl"),
            "STUB_DIR": str(work),
        }
    )
    return work, env


def run_assert(work: Path, env: dict[str, str], *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "notify-sync",
            "--assert",
            "--repo",
            str(work / "repo"),
            *extra,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def update_account(work: Path, mutate) -> None:
    account = json.loads((work / "account.json").read_text())
    mutate(account)
    (work / "account.json").write_text(json.dumps(account))


def test_a_matching_account_passes(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    proc = run_assert(work, env)
    assert proc.returncode == 0, combined(proc)
    assert "the account matches" in combined(proc)
    assert "0 problems" in combined(proc)


def test_the_key_travels_in_the_curl_config_never_in_argv(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    proc = run_assert(work, env)
    assert proc.returncode == 0, combined(proc)
    assert "read-only-key" not in (work / "curl.args").read_text()
    assert 'header = "X-Api-Key: read-only-key"' in (work / "curl.config").read_text()


def test_a_declared_check_the_account_does_not_have_fails(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    update_account(
        work,
        lambda account: account.update(
            {"checks": [c for c in account["checks"] if c["slug"] != "smoresnet-boot"]}
        ),
    )
    proc = run_assert(work, env)
    assert proc.returncode != 0
    assert "smoresnet-boot is in the account" in combined(proc)


def test_an_older_api_that_answers_with_period_is_read_the_same(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)

    def mutate(account: dict) -> None:
        first = account["checks"][0]
        first.pop("timeout")
        first["period"] = 300

    update_account(work, mutate)
    proc = run_assert(work, env)
    assert proc.returncode == 0, combined(proc)


def test_a_period_that_drifted_fails(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    update_account(work, lambda account: account["checks"][1].update({"timeout": 1800}))
    proc = run_assert(work, env)
    assert proc.returncode != 0
    output = combined(proc)
    assert "smoresnet-fleet has its declared period" in output
    assert "declared 1d (86400s), account has 1800s" in output


def test_a_grace_that_drifted_fails(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    update_account(work, lambda account: account["checks"][0].update({"grace": 60}))
    proc = run_assert(work, env)
    assert proc.returncode != 0
    assert "smortress-deploy has its declared grace" in combined(proc)


def test_an_undeclared_check_in_the_account_is_a_note_not_a_failure(
    tmp_path: Path, repo_root: Path
):
    work, env = setup_work(tmp_path, repo_root)
    update_account(
        work,
        lambda account: account["checks"].append(
            {"slug": "old-watchdog", "name": "retired-watchdog", "timeout": 300, "grace": 600}
        ),
    )
    proc = run_assert(work, env)
    assert proc.returncode == 0, combined(proc)
    assert "note old-watchdog" in combined(proc)


def test_strict_turns_an_undeclared_check_into_a_failure(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    update_account(
        work,
        lambda account: account["checks"].append(
            {"slug": "old-watchdog", "name": "retired-watchdog", "timeout": 300, "grace": 600}
        ),
    )
    proc = run_assert(work, env, "--strict")
    assert proc.returncode != 0
    assert "the account has no undeclared check" in combined(proc)


def test_an_unset_key_fails_instead_of_passing_silently(tmp_path: Path, repo_root: Path):
    work, env = setup_work(tmp_path, repo_root)
    env.pop("HEALTHCHECKS_API_KEY", None)
    proc = run_assert(work, env)
    assert proc.returncode != 0
    assert "HEALTHCHECKS_API_KEY is unset" in combined(proc)


def test_an_api_that_answers_nothing_fails_instead_of_passing_silently(
    tmp_path: Path, repo_root: Path
):
    work, env = setup_work(tmp_path, repo_root)
    (work / "account.json").write_text('{"checks":[]}\n')
    proc = run_assert(work, env)
    assert proc.returncode != 0
    assert "returned no checks" in combined(proc)
