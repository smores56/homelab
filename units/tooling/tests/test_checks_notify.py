"""The one notify sender: key document, URL off argv, and body through a file."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

from homelab.boot_helper.notify import notify_url

CURL_STUB = """\
#!/usr/bin/env bash
printf '%s\\n' "$*" >"$STUB_DIR/curl.args"
while (($#)); do
    case $1 in
        --config) cat >"$STUB_DIR/curl.config"; shift 2 ;;
        --data-binary) cp -- "${2#@}" "$STUB_DIR/curl.body"; shift 2 ;;
        *) shift ;;
    esac
done
exit "${STUB_CURL_EXIT:-0}"
"""


def write_stub(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def setup_work(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    work = tmp_path / "work"
    bin_dir = work / "bin"
    bin_dir.mkdir(parents=True)
    curl = bin_dir / "curl"
    write_stub(curl, CURL_STUB)
    doc = work / "notifications.yaml"
    doc.write_text(
        """\
# The operator's map of check urls.
smortress-deploy: https://hc.invalid/ping/deploy
smortress-data: "https://hc.invalid/ping/data"
smoresnet-boot: 'https://hc.invalid/ping/edge'
"""
    )
    env = dict(os.environ)
    env.update(
        {
            "DEPLOY_PING_SECRET": str(doc),
            "DEPLOY_CURL_BIN": str(curl),
            "STUB_DIR": str(work),
        }
    )
    env.pop("STUB_CURL_EXIT", None)
    return work, env


def ping(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "notify-ping", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_a_check_posts_to_its_own_url_and_nobody_elses(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = ping(["smortress-deploy", "success"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == 'url = "https://hc.invalid/ping/deploy"\n'

    proc = ping(["smoresnet-boot", "success"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == 'url = "https://hc.invalid/ping/edge"\n'


def test_quoted_and_bare_values_read_the_same(tmp_path: Path, monkeypatch):
    work, _env = setup_work(tmp_path)
    monkeypatch.setenv("DEPLOY_PING_SECRET", str(work / "notifications.yaml"))
    assert notify_url("smortress-data") == "https://hc.invalid/ping/data"
    assert notify_url("smoresnet-boot") == "https://hc.invalid/ping/edge"


def test_trailing_comment_and_whitespace_are_stripped(tmp_path: Path, monkeypatch):
    doc = tmp_path / "doc.yaml"
    doc.write_text("check: https://hc.invalid/ping/thing   # a typo comment\n")
    monkeypatch.setenv("DEPLOY_PING_SECRET", str(doc))
    assert notify_url("check") == "https://hc.invalid/ping/thing"


def test_fail_and_start_are_suffixes_on_the_checks_own_url(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = ping(["smortress-deploy", "fail"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == ('url = "https://hc.invalid/ping/deploy/fail"\n')

    proc = ping(["smortress-deploy", "start"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == ('url = "https://hc.invalid/ping/deploy/start"\n')


def test_a_body_travels_as_a_file_never_as_argv(tmp_path: Path):
    work, env = setup_work(tmp_path)
    body = work / "body"
    body.write_text("example.service failed\n")
    proc = ping(["smortress-deploy", "fail", "--body", str(body)], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.body").read_text().splitlines()[0] == "example.service failed"
    assert "example.service failed" not in (work / "curl.args").read_text()


def test_the_url_is_never_on_argv(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = ping(["smortress-deploy", "success"], env)
    assert proc.returncode == 0, combined(proc)
    assert "hc.invalid" not in (work / "curl.args").read_text()


def test_an_absent_key_warns_instead_of_paging_and_does_not_fail_the_caller(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = ping(["nope", "success"], env)
    assert proc.returncode == 0
    assert "no 'nope' url" in combined(proc)
    assert not (work / "curl.args").exists()


def test_require_turns_a_missing_url_into_a_failure(tmp_path: Path):
    _work, env = setup_work(tmp_path)
    proc = ping(["nope", "success", "--require"], env)
    assert proc.returncode != 0


def test_require_turns_a_failed_ping_into_a_failure(tmp_path: Path):
    _work, env = setup_work(tmp_path)
    env["STUB_CURL_EXIT"] = "22"
    proc = ping(["smortress-deploy", "success", "--require"], env)
    assert proc.returncode != 0
    assert "could not notify" in combined(proc)


def test_a_failed_ping_without_require_leaves_the_caller_alone(tmp_path: Path):
    _work, env = setup_work(tmp_path)
    env["STUB_CURL_EXIT"] = "22"
    proc = ping(["smortress-deploy", "success"], env)
    assert proc.returncode == 0


def test_a_document_that_is_absent_at_all_warns_instead_of_paging(tmp_path: Path):
    _work, env = setup_work(tmp_path)
    env["DEPLOY_PING_SECRET"] = str(tmp_path / "missing.yaml")
    proc = ping(["smortress-deploy", "success"], env)
    assert proc.returncode == 0
    assert "no 'smortress-deploy' url" in combined(proc)
