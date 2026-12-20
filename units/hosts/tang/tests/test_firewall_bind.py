"""The Python firewall helper and its thin POSIX boot shim."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from homelab.tang import firewall_bind


def test_firewall_bind_refuses_unknown_or_missing_zone(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for args in ([], ["public"], ["tailscale", "extra"]):
        assert firewall_bind.main(args) == 2
        captured = capsys.readouterr()
        assert "usage: firewall-bind tailscale" in captured.err


def test_wait_for_interface_polls_until_it_appears() -> None:
    calls: list[list[str]] = []
    sleeps: list[float] = []
    responses = iter([1, 1, 0])

    def runner(command: Sequence[str]) -> int:
        calls.append(list(command))
        return next(responses)

    assert firewall_bind.wait_for_interface("tailscale0", run=runner, sleep=sleeps.append)
    assert calls == [["ip", "link", "show", "tailscale0"]] * 3
    assert sleeps == [2.0, 2.0]


def test_wait_for_interface_fails_after_bounded_attempts() -> None:
    calls: list[list[str]] = []
    sleeps: list[float] = []

    def runner(command: Sequence[str]) -> int:
        calls.append(list(command))
        return 1

    assert not firewall_bind.wait_for_interface(
        "tailscale0", run=runner, sleep=sleeps.append, attempts=3
    )
    assert len(calls) == 3
    assert sleeps == [2.0, 2.0]


def test_bind_zone_adds_runtime_and_permanent_interface() -> None:
    commands: list[list[str]] = []

    def runner(command: Sequence[str]) -> int:
        commands.append(list(command))
        return 0

    assert firewall_bind.bind_zone("tailscale0", "tailscale", run=runner) == 0
    assert commands == [
        ["firewall-cmd", "--zone=tailscale", "--add-interface=tailscale0"],
        ["firewall-cmd", "--permanent", "--zone=tailscale", "--add-interface=tailscale0"],
    ]


def test_bind_zone_stops_when_runtime_bind_fails() -> None:
    commands: list[list[str]] = []

    def runner(command: Sequence[str]) -> int:
        commands.append(list(command))
        return 3

    assert firewall_bind.bind_zone("tailscale0", "tailscale", run=runner) == 3
    assert commands == [["firewall-cmd", "--zone=tailscale", "--add-interface=tailscale0"]]


def test_main_binds_the_zone_after_the_interface_appears(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(firewall_bind, "wait_for_interface", lambda interface: True)
    monkeypatch.setattr(
        firewall_bind,
        "bind_zone",
        lambda interface, zone: seen.append((interface, zone)) or 0,
    )
    assert firewall_bind.main(["tailscale"]) == 0
    assert seen == [("tailscale0", "tailscale")]


def test_main_fails_when_the_interface_never_appears(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(firewall_bind, "wait_for_interface", lambda interface: False)
    assert firewall_bind.main(["tailscale"]) == 1
    captured = capsys.readouterr()
    assert "firewall-bind: tailscale0 did not appear" in captured.err


def test_firewall_bind_module_cli_rejects_missing_zone() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "homelab.tang.firewall_bind"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "usage: firewall-bind tailscale" in proc.stderr


def test_rootfs_firewall_bind_is_a_thin_posix_shim(repo_root: Path) -> None:
    shim = repo_root / "units/hosts/tang/state/rootfs/usr/libexec/firewall-bind"
    assert os.access(shim, os.X_OK)
    assert stat.S_IMODE(shim.stat().st_mode) & stat.S_IXUSR
    text = shim.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "#!/bin/sh"
    body = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
    assert body == ['exec /usr/libexec/homelab/venv/bin/python -m homelab.tang.firewall_bind "$@"']
