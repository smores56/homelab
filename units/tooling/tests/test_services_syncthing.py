"""Behavior tests for the syncthing-hostcheck boot helper."""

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
    source = str(REPO / "units" / "tooling" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def write_stub(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fixture(tmp_path: Path) -> dict[str, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "curl.log"
    log.write_text("", encoding="utf-8")
    config = tmp_path / "config.xml"
    config.write_text(
        '<configuration version="37">\n'
        '    <gui enabled="true">\n'
        "        <apikey>sekrit-key</apikey>\n"
        "    </gui>\n"
        "</configuration>\n",
        encoding="utf-8",
    )
    write_stub(
        bin_dir / "curl",
        """#!/bin/sh
printf '%s\\n' "$*" >> "$CURL_LOG"
url=
for arg in "$@"; do url=$arg; done
case "$url" in
  */rest/noauth/health) exit "${CURL_HEALTH_RC:-0}" ;;
  */rest/config/gui)
    case " $* " in
      *" -X PATCH "*) exit "${CURL_PATCH_RC:-0}" ;;
    esac
    printf '{"insecureSkipHostcheck": %s}\\n' "${CURL_STATE:-false}"
    exit 0
    ;;
esac
exit 0
""",
    )
    return {
        "tmp": tmp_path,
        "bin": bin_dir,
        "log": log,
        "config": config,
    }


def check_env(fixture: dict[str, Path], **extra: str) -> dict[str, str]:
    env = {
        "PATH": f"{fixture['bin']}:{os.environ.get('PATH', '')}",
        "CURL_LOG": str(fixture["log"]),
        "SYNCTHING_CONFIG": str(fixture["config"]),
        "SYNCTHING_GUI": "http://127.0.0.1:8384",
        "SYNCTHING_ATTEMPTS": "2",
        "SYNCTHING_PAUSE": "0",
    }
    env.update(extra)
    return env


def test_patch_turns_off_the_bypass_and_reads_back_false(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    result = run_cli("syncthing-hostcheck", env=check_env(fixture))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "syncthing-hostcheck: the GUI's host check is on"
    log = fixture["log"].read_text(encoding="utf-8")
    assert "-X PATCH" in log
    assert '{"insecureSkipHostcheck": false}' in log
    assert "http://127.0.0.1:8384/rest/config/gui" in log


def test_api_key_comes_from_config_and_never_reaches_output(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    result = run_cli("syncthing-hostcheck", env=check_env(fixture))
    assert result.returncode == 0, result.stderr
    assert "sekrit-key" not in result.stdout + result.stderr
    assert "X-API-Key: sekrit-key" in fixture["log"].read_text(encoding="utf-8")


def test_false_setting_is_patched_again_as_the_noop(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    result = run_cli("syncthing-hostcheck", env=check_env(fixture, CURL_STATE="false"))
    assert result.returncode == 0
    assert fixture["log"].read_text(encoding="utf-8").count("X PATCH") == 1


def test_missing_apikey_fails_without_patching(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    fixture["config"].write_text("<configuration/>\n", encoding="utf-8")
    result = run_cli("syncthing-hostcheck", env=check_env(fixture))
    assert result.returncode == 1
    assert "no <apikey>" in result.stderr
    assert "X PATCH" not in fixture["log"].read_text(encoding="utf-8")


def test_config_is_read_only_after_the_gui_answers(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    fixture["config"].unlink()
    result = run_cli(
        "syncthing-hostcheck",
        env=check_env(fixture, CURL_HEALTH_RC="7"),
    )
    assert result.returncode == 1
    assert "never answered" in result.stderr
    assert "no <apikey>" not in result.stderr


def test_health_check_is_retried_before_giving_up(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    result = run_cli(
        "syncthing-hostcheck",
        env=check_env(fixture, CURL_HEALTH_RC="7", SYNCTHING_ATTEMPTS="3"),
    )
    assert result.returncode == 1
    assert "never answered" in result.stderr
    assert fixture["log"].read_text(encoding="utf-8").count("/rest/noauth/health") == 3
    assert "X PATCH" not in fixture["log"].read_text(encoding="utf-8")


def test_refused_patch_fails_the_unit(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    result = run_cli(
        "syncthing-hostcheck",
        env=check_env(fixture, CURL_PATCH_RC="22"),
    )
    assert result.returncode == 1
    assert "refused the PATCH" in result.stderr


def test_read_back_true_or_missing_keeps_the_unit_failed(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    result = run_cli("syncthing-hostcheck", env=check_env(fixture, CURL_STATE="true"))
    assert result.returncode == 1
    assert "still reports insecureSkipHostcheck=true" in result.stderr
    assert "sekrit-key" not in result.stderr

    missing_fixture = make_fixture(tmp_path / "missing")
    write_stub(
        missing_fixture["bin"] / "curl",
        (missing_fixture["bin"] / "curl")
        .read_text(encoding="utf-8")
        .replace(
            'printf \'{"insecureSkipHostcheck": %s}\\n\' "${CURL_STATE:-false}"',
            "printf '{}\\n'",
        ),
    )
    result = run_cli("syncthing-hostcheck", env=check_env(missing_fixture))
    assert result.returncode == 1
    assert "still reports insecureSkipHostcheck=null" in result.stderr


def test_invalid_json_readback_fails_closed(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    write_stub(
        fixture["bin"] / "curl",
        (fixture["bin"] / "curl")
        .read_text(encoding="utf-8")
        .replace(
            'printf \'{"insecureSkipHostcheck": %s}\\n\' "${CURL_STATE:-false}"',
            "printf 'not-json\\n'",
        ),
    )
    result = run_cli("syncthing-hostcheck", env=check_env(fixture))
    assert result.returncode == 1
    assert "read-back was not JSON" in result.stderr
