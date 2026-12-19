"""The OnFailure page names the unit, carries its status, and keeps the URL off argv."""

from __future__ import annotations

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
        --config) cat >"$STUB_DIR/curl.config"; shift 2 ;;
        --data-binary) cp -- "${2#@}" "$STUB_DIR/curl.body"; shift 2 ;;
        *) shift ;;
    esac
done
"""

SYSTEMCTL_STUB = """\
#!/usr/bin/env bash
printf 'unit %s is failed\\n' "${*: -1}"
"""


def write_stub(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def setup_work(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    work = tmp_path / "work"
    bin_dir = work / "bin"
    bin_dir.mkdir(parents=True)
    write_stub(bin_dir / "curl", CURL_STUB)
    write_stub(bin_dir / "systemctl", SYSTEMCTL_STUB)
    doc = work / "notifications.yaml"
    doc.write_text(
        """\
smortress-deploy: https://hc.invalid/ping/abc
smoresnet-boot: https://hc.invalid/ping/edge
"""
    )
    env = dict(os.environ)
    env.update(
        {
            "DEPLOY_PING_SECRET": str(doc),
            "DEPLOY_PING_KEY": "smortress-deploy",
            "DEPLOY_CURL_BIN": str(bin_dir / "curl"),
            "DEPLOY_SYSTEMCTL_BIN": str(bin_dir / "systemctl"),
            "STUB_DIR": str(work),
        }
    )
    return work, env


def page(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "deploy-page", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_the_page_posts_the_failure_to_the_check_and_names_the_unit(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = page(["example.service"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == ('url = "https://hc.invalid/ping/abc/fail"\n')
    body = (work / "curl.body").read_text().splitlines()
    assert body[0] == "example.service failed"
    assert any("unit example.service is failed" in line for line in body)


def test_ok_reports_the_success_to_the_same_check(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = page(["--ok", "example.service"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == 'url = "https://hc.invalid/ping/abc"\n'
    assert (work / "curl.body").read_text().splitlines()[0] == "example.service ok"


def test_a_host_pages_the_key_it_owns_not_another_hosts(tmp_path: Path):
    work, env = setup_work(tmp_path)
    env["DEPLOY_PING_KEY"] = "smoresnet-boot"
    proc = page(["image-update.service"], env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == ('url = "https://hc.invalid/ping/edge/fail"\n')


def test_a_host_with_no_ping_url_pages_nothing(tmp_path: Path):
    work, env = setup_work(tmp_path)
    env["DEPLOY_PING_SECRET"] = str(tmp_path / "missing.yaml")
    proc = page(["example.service"], env)
    assert proc.returncode == 0
    assert not (work / "curl.args").exists()
    assert "not paging" in combined(proc)


def test_an_empty_ping_url_pages_nothing(tmp_path: Path):
    work, env = setup_work(tmp_path)
    (work / "notifications.yaml").write_text("smortress-deploy:\n")
    proc = page(["example.service"], env)
    assert proc.returncode == 0
    assert not (work / "curl.args").exists()


def test_a_unit_with_no_check_key_pages_nothing(tmp_path: Path):
    work, env = setup_work(tmp_path)
    env.pop("DEPLOY_PING_KEY", None)
    proc = page(["example.service"], env)
    assert proc.returncode == 0
    assert not (work / "curl.args").exists()
    assert "no DEPLOY_PING_KEY" in combined(proc)


def test_the_unit_argument_is_required(tmp_path: Path):
    _work, env = setup_work(tmp_path)
    proc = page([], env)
    assert proc.returncode != 0
    assert "usage" in combined(proc)
