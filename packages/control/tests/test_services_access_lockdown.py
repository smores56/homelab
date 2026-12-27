"""Behavior tests for the access-lockdown server command."""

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


def make_stubs(tmp_path: Path) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    write_stub(
        bin_dir / "nmcli",
        f"""#!/bin/sh
printf 'nmcli %s\\n' "$*" >> "{log}"
case "$1" in
  -t)
    case " $* " in
      *' connection show '*)
        [ "${{FAKE_NMCLI_FAIL:-}}" = show ] && exit 5
        printf 'uuid-eth:802-3-ethernet\\nuuid-wifi:802-11-wireless\\n' ;;
      *' device status '*)
        printf 'eth0:ethernet:connected\\nwlan0:wifi:connected\\n' ;;
    esac ;;
  connection)
    [ "${{FAKE_NMCLI_FAIL:-}}" = modify ] && exit 4 ;;
  device)
    [ "${{FAKE_NMCLI_FAIL:-}}" = reapply ] && exit 3 ;;
esac
exit 0
""",
    )
    write_stub(
        bin_dir / "firewall-cmd",
        f"""#!/bin/sh
printf 'firewall-cmd %s\\n' "$*" >> "{log}"
[ "${{FAKE_FIREWALL_FAIL:-}}" = 1 ] && exit 1
exit 0
""",
    )
    return bin_dir, log


def env_for(bin_dir: Path, log: Path, **extra: str) -> dict[str, str]:
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "STUB_LOG": str(log),
    }
    env.update(extra)
    return env


def test_wired_interface_returns_to_drop_zone_and_wifi_stays_untouched(tmp_path: Path) -> None:
    bin_dir, log = make_stubs(tmp_path)
    result = run_cli("access-lockdown", env=env_for(bin_dir, log))
    assert result.returncode == 0
    assert result.stdout.strip() == "access-lockdown: wired interfaces are back in the drop zone"
    calls = log.read_text(encoding="utf-8").splitlines()
    assert "nmcli connection modify uuid-eth connection.zone drop" in calls
    assert "nmcli connection modify uuid-wifi connection.zone drop" not in calls
    assert "nmcli device reapply eth0" in calls
    assert "nmcli device reapply wlan0" not in calls
    assert calls[-1] == "firewall-cmd --reload"


def test_refused_zone_change_exits_before_reload_and_success_line(tmp_path: Path) -> None:
    bin_dir, log = make_stubs(tmp_path)
    result = run_cli(
        "access-lockdown",
        env=env_for(bin_dir, log, FAKE_NMCLI_FAIL="modify"),
    )
    assert result.returncode == 4
    assert "access-lockdown:" not in result.stdout
    calls = log.read_text(encoding="utf-8").splitlines()
    assert "firewall-cmd --reload" not in calls


def test_refused_connection_listing_exits_failed(tmp_path: Path) -> None:
    bin_dir, log = make_stubs(tmp_path)
    result = run_cli(
        "access-lockdown",
        env=env_for(bin_dir, log, FAKE_NMCLI_FAIL="show"),
    )
    assert result.returncode == 5
    assert "access-lockdown:" not in result.stdout
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls == [line for line in calls if line.startswith("nmcli -t -f UUID,TYPE")]
    assert not any("connection modify" in line for line in calls)


def test_reapply_failure_is_ignored_and_firewall_still_reloads(tmp_path: Path) -> None:
    bin_dir, log = make_stubs(tmp_path)
    result = run_cli(
        "access-lockdown",
        env=env_for(bin_dir, log, FAKE_NMCLI_FAIL="reapply"),
    )
    assert result.returncode == 0
    calls = log.read_text(encoding="utf-8").splitlines()
    assert "firewall-cmd --reload" in calls
    assert result.stdout.strip() == "access-lockdown: wired interfaces are back in the drop zone"


def test_refused_firewall_reload_does_not_claim_window_closed(tmp_path: Path) -> None:
    bin_dir, log = make_stubs(tmp_path)
    result = run_cli(
        "access-lockdown",
        env=env_for(bin_dir, log, FAKE_FIREWALL_FAIL="1"),
    )
    assert result.returncode == 1
    assert "access-lockdown:" not in result.stdout
