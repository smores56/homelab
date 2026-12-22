"""Behavior of the tang firewall-bind POSIX helper."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
HELPER = REPO / "units/hosts/tang/state/rootfs/usr/libexec/firewall-bind"


def _install_stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)


def _run(
    tmp_path: Path,
    args: list[str],
    *,
    ip_rc: int = 0,
    firewall_rc: dict[str, int] | None = None,
):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "calls"
    _install_stub(
        bin_dir,
        "ip",
        'printf "ip %s\\n" "$*" >>"$CALLS"\n'
        'count=$(cat "$IP_COUNT" 2>/dev/null || echo 0)\n'
        "count=$((count + 1))\n"
        'printf "%s" "$count" >"$IP_COUNT"\n'
        'if [ "$count" -le "${IP_FAILS:-0}" ]; then exit 1; fi\n'
        'exit "${IP_RC:-0}"\n',
    )
    _install_stub(
        bin_dir,
        "firewall-cmd",
        'printf "firewall-cmd %s\\n" "$*" >>"$CALLS"\n'
        'count=$(cat "$FW_COUNT" 2>/dev/null || echo 0)\n'
        "count=$((count + 1))\n"
        'printf "%s" "$count" >"$FW_COUNT"\n'
        'if [ "$count" = "${FW_FAIL_ON:-0}" ]; then exit "${FW_FAIL_RC:-1}"; fi\n'
        "exit 0\n",
    )
    _install_stub(bin_dir, "sleep", 'printf "sleep %s\\n" "$*" >>"$CALLS"\n')
    fail = firewall_rc or {}
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "CALLS": str(calls),
        "IP_COUNT": str(tmp_path / "ip-count"),
        "FW_COUNT": str(tmp_path / "fw-count"),
        "IP_RC": str(ip_rc),
        "FW_FAIL_ON": str(fail.get("fail_on", 0)),
        "FW_FAIL_RC": str(fail.get("rc", 1)),
    }
    result = subprocess.run(
        [str(HELPER), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    logged = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return result, logged


def test_firewall_bind_refuses_unknown_or_missing_zone(tmp_path: Path) -> None:
    for args in ([], ["public"], ["tailscale", "extra"]):
        result, _calls = _run(tmp_path, args)
        assert result.returncode == 2
        assert "usage: firewall-bind tailscale" in result.stderr


def test_wait_for_interface_polls_until_it_appears(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    _install_stub(
        bin_dir,
        "ip",
        'printf "ip %s\\n" "$*" >>"$CALLS"\n'
        'n=$(cat "$C" 2>/dev/null || echo 0); n=$((n + 1)); printf "%s" "$n" >"$C"\n'
        'if [ "$n" -lt 3 ]; then exit 1; fi\n',
    )
    _install_stub(
        bin_dir,
        "firewall-cmd",
        'printf "firewall-cmd %s\\n" "$*" >>"$CALLS"\n',
    )
    _install_stub(bin_dir, "sleep", 'printf "sleep %s\\n" "$*" >>"$CALLS"\n')
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "CALLS": str(calls),
        "C": str(tmp_path / "count"),
    }
    result = subprocess.run([str(HELPER), "tailscale"], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    lines = calls.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "ip link show tailscale0",
        "sleep 2",
        "ip link show tailscale0",
        "sleep 2",
        "ip link show tailscale0",
        "firewall-cmd --zone=tailscale --add-interface=tailscale0",
        "firewall-cmd --permanent --zone=tailscale --add-interface=tailscale0",
    ]


def test_wait_for_interface_fails_when_it_never_appears(tmp_path: Path) -> None:
    result, calls = _run(tmp_path, ["tailscale"], ip_rc=1)
    assert result.returncode == 1
    assert "firewall-bind: tailscale0 did not appear" in result.stderr
    assert sum(1 for line in calls if line.startswith("ip ")) == 60
    assert not any(line.startswith("sleep ") for line in calls[-1:])
    assert not any(line.startswith("firewall-cmd ") for line in calls)


def test_bind_zone_stops_when_runtime_bind_fails(tmp_path: Path) -> None:
    result, calls = _run(tmp_path, ["tailscale"], firewall_rc={"fail_on": 1, "rc": 3})
    assert result.returncode == 3
    assert calls == [
        "ip link show tailscale0",
        "firewall-cmd --zone=tailscale --add-interface=tailscale0",
    ]


def test_bind_zone_stops_when_permanent_bind_fails(tmp_path: Path) -> None:
    result, calls = _run(tmp_path, ["tailscale"], firewall_rc={"fail_on": 2, "rc": 4})
    assert result.returncode == 4
    assert calls == [
        "ip link show tailscale0",
        "firewall-cmd --zone=tailscale --add-interface=tailscale0",
        "firewall-cmd --permanent --zone=tailscale --add-interface=tailscale0",
    ]


def test_rootfs_firewall_bind_is_a_standalone_shell_helper() -> None:
    assert os.access(HELPER, os.X_OK)
    assert stat.S_IMODE(HELPER.stat().st_mode) & stat.S_IXUSR
    text = HELPER.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "#!/bin/sh"
    assert "venv/bin/python" not in text
    assert "homelab.tang.firewall_bind" not in text
