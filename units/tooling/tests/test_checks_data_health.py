"""The data-health probe pages once when the data plane is not serving."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

ZPOOL_STUB = """\
#!/usr/bin/env bash
[[ ${STUB_ZPOOL_EXIT:-0} == 1 ]] && exit 1
printf '%s\\n' "${STUB_POOL:-ONLINE}"
"""

CRYPTSETUP_STUB = """\
#!/usr/bin/env bash
exit "${STUB_LUKS_EXIT:-0}"
"""

SYSTEMCTL_STUB = """\
#!/usr/bin/env bash
for argument; do last=$argument; done
[[ " ${STUB_INACTIVE:-} " == *" $last "* ]] && exit 3
exit 0
"""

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


def write_stub(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def setup_work(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    work = tmp_path / "work"
    bin_dir = work / "bin"
    bin_dir.mkdir(parents=True)
    write_stub(bin_dir / "zpool", ZPOOL_STUB)
    write_stub(bin_dir / "cryptsetup", CRYPTSETUP_STUB)
    write_stub(bin_dir / "systemctl", SYSTEMCTL_STUB)
    write_stub(bin_dir / "curl", CURL_STUB)
    doc = work / "notifications.yaml"
    doc.write_text("smortress-data: http://example.invalid/data\n")
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "DEPLOY_PING_SECRET": str(doc),
            "DEPLOY_CURL_BIN": str(bin_dir / "curl"),
            "STUB_DIR": str(work),
        }
    )
    for key in ("STUB_POOL", "STUB_ZPOOL_EXIT", "STUB_LUKS_EXIT", "STUB_INACTIVE"):
        env.pop(key, None)
    return work, env


def probe(env: dict[str, str], **overrides: str) -> subprocess.CompletedProcess[str]:
    run_env = dict(env)
    run_env.update(overrides)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "data-health"],
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_a_serving_host_pings_success(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = probe(env)
    assert proc.returncode == 0, combined(proc)
    assert (work / "curl.config").read_text() == 'url = "http://example.invalid/data"\n'
    assert not (work / "curl.body").exists()


def test_a_degraded_pool_pages_the_failure_with_the_problem_detail(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = probe(env, STUB_POOL="DEGRADED")
    assert proc.returncode != 0
    assert (work / "curl.config").read_text() == ('url = "http://example.invalid/data/fail"\n')
    assert "zpool tank is DEGRADED" in (work / "curl.body").read_text()
    assert "data-health: zpool tank is DEGRADED" in combined(proc)


def test_a_data_unit_that_is_down_is_named(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = probe(env, STUB_INACTIVE="sops-decrypt.service")
    assert proc.returncode != 0
    body = (work / "curl.body").read_text()
    assert "sops-decrypt.service is not active" in body
    assert "data-health: sops-decrypt.service is not active" in combined(proc)


def test_luks_not_open_is_named(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = probe(env, STUB_LUKS_EXIT="1")
    assert proc.returncode != 0
    assert "LUKS mapper data is not active" in (work / "curl.body").read_text()


def test_an_unreadable_pool_is_named(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = probe(env, STUB_ZPOOL_EXIT="1")
    assert proc.returncode != 0
    assert "zpool tank is unreadable" in (work / "curl.body").read_text()


def test_every_problem_is_written_to_the_body_and_stderr(tmp_path: Path):
    work, env = setup_work(tmp_path)
    proc = probe(env, STUB_POOL="DEGRADED", STUB_INACTIVE="zpool.service")
    assert proc.returncode != 0
    body = (work / "curl.body").read_text().splitlines()
    assert body == ["zpool tank is DEGRADED", "zpool.service is not active"]
    output = combined(proc)
    assert "data-health: zpool tank is DEGRADED" in output
    assert "data-health: zpool.service is not active" in output
