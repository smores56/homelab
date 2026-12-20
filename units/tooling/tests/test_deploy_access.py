"""The access-window bootstrap sets the wired zone on the connection, then reloads."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def run_cli(args: list[str], *, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged["PYTHONPATH"] = str(REPO / "units/tooling/src")
    merged.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "access-bootstrap", *args],
        cwd=REPO,
        env=merged,
        capture_output=True,
        text=True,
        check=False,
    )


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def stubs(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls"
    log.write_text("", encoding="utf-8")
    write_executable(
        bin_dir / "nmcli",
        """#!/usr/bin/env bash
printf 'nmcli %s\\n' "$*" >>"$STUB_LOG"
case ${1-} in
  -t)
    case " $* " in
      *' connection show '*) printf 'uuid-eth:802-3-ethernet\\nuuid-wifi:802-11-wireless\\n' ;;
      *' device status '*) printf 'eth0:ethernet:connected\\nwlan0:wifi:connected\\n' ;;
    esac ;;
  connection)
    [[ ${FAKE_NMCLI_FAIL:-} == modify ]] && exit 4
    ;;
  device)
    [[ ${FAKE_NMCLI_FAIL:-} == reapply ]] && exit 3
    ;;
esac
exit 0
""",
    )
    write_executable(
        bin_dir / "firewall-cmd",
        """#!/usr/bin/env bash
printf 'firewall-cmd %s\\n' "$*" >>"$STUB_LOG"
[[ ${FAKE_FIREWALL_FAIL:-} == 1 ]] && exit 1
exit 0
""",
    )
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
    }
    return bin_dir, log, env


def test_bootstrap_sets_wired_connection_zone_and_reloads(tmp_path: Path) -> None:
    _bin, log, env = stubs(tmp_path)
    proc = run_cli([], env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (
        proc.stdout.strip()
        == "access-bootstrap: wired interfaces in the bootstrap zone until enrollment"
    )
    lines = log.read_text(encoding="utf-8").splitlines()
    assert "nmcli connection modify uuid-eth connection.zone bootstrap" in lines
    assert "nmcli connection modify uuid-wifi connection.zone bootstrap" not in lines
    assert "nmcli device reapply eth0" in lines
    assert "nmcli device reapply wlan0" not in lines
    assert "firewall-cmd --reload" in lines


def test_refused_zone_change_keeps_window_unclaimed(tmp_path: Path) -> None:
    _bin, log, env = stubs(tmp_path)
    proc = run_cli([], env={**env, "FAKE_NMCLI_FAIL": "modify"})
    assert proc.returncode == 4
    assert "access-bootstrap:" not in proc.stdout + proc.stderr
    lines = log.read_text(encoding="utf-8").splitlines()
    assert "firewall-cmd --reload" not in lines


def test_refused_reload_keeps_window_unclaimed(tmp_path: Path) -> None:
    _bin, log, env = stubs(tmp_path)
    proc = run_cli([], env={**env, "FAKE_FIREWALL_FAIL": "1"})
    assert proc.returncode == 1
    assert "access-bootstrap:" not in proc.stdout + proc.stderr


def test_failed_reapply_does_not_stop_window_opening(tmp_path: Path) -> None:
    _bin, log, env = stubs(tmp_path)
    proc = run_cli([], env={**env, "FAKE_NMCLI_FAIL": "reapply"})
    assert proc.returncode == 0
    assert (
        proc.stdout.strip()
        == "access-bootstrap: wired interfaces in the bootstrap zone until enrollment"
    )
    assert "firewall-cmd --reload" in log.read_text(encoding="utf-8").splitlines()
