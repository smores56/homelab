"""Behavior tests for edge runtime Python modules and their rootfs shims."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.edge import firewall, recovery

SHIMS = {
    "units/edge/state/rootfs/usr/libexec/firewall-bind": ("homelab.edge.firewall bind"),
    "units/edge/state/rootfs/usr/libexec/firewall-prejoin": ("homelab.edge.firewall prejoin"),
    "units/edge/state/rootfs/usr/libexec/firewall-zones": ("homelab.edge.firewall zones"),
    "units/edge/state/rootfs/usr/libexec/recovery": "homelab.edge.recovery",
    "units/edge/state/scripts/boot-counter.sh": ("homelab.tooling.cli boot-counter-install"),
    "units/edge/state/scripts/update-restart.sh": ("homelab.tooling.cli update-restart"),
}


def test_every_shell_file_is_a_documented_thin_shim(repo_root: Path) -> None:
    discovered = {
        path.relative_to(repo_root).as_posix()
        for path in (repo_root / "units/edge").rglob("*")
        if path.is_file() and (path.suffix == ".sh" or "/usr/libexec/" in path.as_posix())
    }
    assert discovered == set(SHIMS)
    readme = (repo_root / "units/edge/README.md").read_text(encoding="utf-8")
    for relative, module in SHIMS.items():
        path = repo_root / relative
        assert os.access(path, os.X_OK), relative
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert lines[0] == "#!/bin/sh"
        assert any(
            line.startswith("exec /usr/libexec/homelab/venv/bin/python -m ") and module in line
            for line in lines
        )
        assert "PYTHONPATH" not in text
        assert "/usr/lib/homelab/tooling-src" not in text
        readme_name = relative.removeprefix("units/edge/")
        assert readme_name in readme, f"{readme_name} is not documented in README.md"


class FakeRunner:
    def __init__(
        self,
        responses: dict[tuple[str, ...], tuple[int, str]] | None = None,
        *,
        default: tuple[int, str] = (0, ""),
    ) -> None:
        self.responses = responses or {}
        self.default = default
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        returncode, stdout = self.responses.get(tuple(argv), self.default)
        return subprocess.CompletedProcess(argv, returncode, stdout, "")


def _runtime(
    tmp_path: Path,
    *,
    runner: FakeRunner | None = None,
    net_dir: Path | None = None,
    **kwargs,
) -> tuple[firewall.FirewallRuntime, io.StringIO, io.StringIO]:
    out = io.StringIO()
    err = io.StringIO()
    runtime = firewall.FirewallRuntime(
        prog="firewall-test",
        runner=runner,
        sleeper=lambda _seconds: None,
        net_dir=net_dir or tmp_path / "net",
        zones_dir=kwargs.pop("zones_dir", tmp_path / "shipped-zones"),
        target_zones_dir=kwargs.pop("target_zones_dir", tmp_path / "etc/zones"),
        firewall_conf=kwargs.pop("firewall_conf", tmp_path / "etc/firewalld.conf"),
        stdout=out,
        stderr=err,
    )
    return runtime, out, err


def test_firewall_bind_interface_existing_skips_add(tmp_path: Path) -> None:
    runner = FakeRunner(
        {
            ("firewall-cmd", "--zone=public", "--query-interface=eth0"): (0, "yes\n"),
        }
    )
    runtime, _out, _err = _runtime(tmp_path, runner=runner)
    runtime.bind_interface("public", "eth0")
    assert runner.calls == [["firewall-cmd", "--zone=public", "--query-interface=eth0"]]


def test_firewall_bind_interface_adds_when_missing(tmp_path: Path) -> None:
    runner = FakeRunner(
        {
            ("firewall-cmd", "--zone=public", "--query-interface=eth0"): (1, "no\n"),
            ("firewall-cmd", "--zone=public", "--add-interface=eth0"): (0, ""),
        }
    )
    runtime, _out, _err = _runtime(tmp_path, runner=runner)
    runtime.bind_interface("public", "eth0")
    assert runner.calls[-1] == [
        "firewall-cmd",
        "--zone=public",
        "--add-interface=eth0",
    ]


def test_firewall_bind_interface_failure_raises(tmp_path: Path) -> None:
    runner = FakeRunner(default=(1, ""))
    runtime, _out, _err = _runtime(tmp_path, runner=runner)
    with pytest.raises(firewall.FirewallError, match="cannot bind eth0"):
        runtime.bind_interface("public", "eth0")


def test_bind_public_sets_connection_zone_and_binds_ethernet_only(
    tmp_path: Path,
) -> None:
    net = tmp_path / "net"
    net.mkdir()
    for name in ("lo", "eth0", "tailscale0", "veth123"):
        (net / name).mkdir()

    connections = "uuid-eth:802-3-ethernet\nuuid-wifi:802-11-wireless\n"
    devices = "eth0:ethernet\nlo:loopback\n"
    runner = FakeRunner(
        {
            ("nmcli", "-t", "-f", "UUID,TYPE", "connection", "show"): (0, connections),
            (
                "nmcli",
                "connection",
                "modify",
                "uuid-eth",
                "connection.zone",
                "public",
            ): (0, ""),
            ("nmcli", "-t", "-f", "DEVICE,TYPE", "device", "status"): (0, devices),
            ("nmcli", "device", "reapply", "eth0"): (0, ""),
            ("firewall-cmd", "--reload"): (0, ""),
            ("firewall-cmd", "--zone=public", "--query-interface=eth0"): (1, "no\n"),
            ("firewall-cmd", "--zone=public", "--add-interface=eth0"): (0, ""),
        }
    )
    runtime, _out, _err = _runtime(tmp_path, runner=runner, net_dir=net)
    runtime.bind_public()
    calls = runner.calls
    assert [
        "nmcli",
        "connection",
        "modify",
        "uuid-eth",
        "connection.zone",
        "public",
    ] in calls
    assert not any("uuid-wifi" in call for call in calls)
    assert ["nmcli", "device", "reapply", "eth0"] in calls
    assert ["firewall-cmd", "--reload"] in calls
    assert [
        "firewall-cmd",
        "--zone=public",
        "--add-interface=eth0",
    ] in calls
    assert not any("tailscale0" in call for call in calls[0:] if call[0] == "firewall-cmd")
    assert not any("lo" in call and "--add-interface" in " ".join(call) for call in calls)


def test_bind_public_fails_on_modify_and_reload(tmp_path: Path) -> None:
    connections = "uuid-eth:802-3-ethernet\n"
    devnull = tmp_path / "empty-net"
    devnull.mkdir()
    failing_modify = FakeRunner(
        {
            ("nmcli", "-t", "-f", "UUID,TYPE", "connection", "show"): (0, connections),
        },
        default=(1, ""),
    )
    runtime, _out, _err = _runtime(tmp_path, runner=failing_modify, net_dir=devnull)
    with pytest.raises(firewall.FirewallError, match="cannot set connection.zone"):
        runtime.bind_public()

    failing_reload = FakeRunner(
        {
            ("nmcli", "-t", "-f", "UUID,TYPE", "connection", "show"): (0, connections),
            (
                "nmcli",
                "connection",
                "modify",
                "uuid-eth",
                "connection.zone",
                "public",
            ): (0, ""),
            ("nmcli", "-t", "-f", "DEVICE,TYPE", "device", "status"): (0, ""),
        },
        default=(1, ""),
    )
    runtime, _out, _err = _runtime(tmp_path, runner=failing_reload, net_dir=devnull)
    with pytest.raises(firewall.FirewallError, match="reload"):
        runtime.bind_public()


def test_bind_tailscale_waits_for_interface_then_binds(tmp_path: Path) -> None:
    net = tmp_path / "net"
    net.mkdir()
    sleeps: list[float] = []

    def sleeper(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            (net / "tailscale0").mkdir()

    runner = FakeRunner(
        {
            ("firewall-cmd", "--zone=tailscale", "--query-interface=tailscale0"): (
                1,
                "no\n",
            ),
            (
                "firewall-cmd",
                "--zone=tailscale",
                "--add-interface=tailscale0",
            ): (0, ""),
        }
    )
    runtime = firewall.FirewallRuntime(
        prog="firewall-bind",
        runner=runner,
        sleeper=sleeper,
        net_dir=net,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    runtime.bind_tailscale()
    assert sleeps == [2, 2, 2]
    assert [
        "firewall-cmd",
        "--zone=tailscale",
        "--add-interface=tailscale0",
    ] in runner.calls


def test_bind_tailscale_times_out_with_actionable_error(tmp_path: Path) -> None:
    sleeps: list[float] = []
    runner = FakeRunner()
    runtime = firewall.FirewallRuntime(
        prog="firewall-bind",
        runner=runner,
        sleeper=sleeps.append,
        net_dir=tmp_path / "missing-net",
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    with pytest.raises(firewall.FirewallError, match="tailscale0 did not appear"):
        runtime.bind_tailscale()
    assert sleeps == [2] * 60
    assert runner.calls == []


def test_prejoin_opens_ssh_when_no_marker(tmp_path: Path) -> None:
    marker = tmp_path / "tailscale-enrolled"
    runner = FakeRunner(
        {
            (
                "firewall-cmd",
                "--zone=public",
                "--query-service=ssh",
            ): (1, "no\n"),
            ("firewall-cmd", "--zone=public", "--add-service=ssh"): (0, ""),
        }
    )
    runtime, _out, err = _runtime(tmp_path, runner=runner)
    runtime.prejoin(marker=marker)
    assert ["firewall-cmd", "--zone=public", "--add-service=ssh"] in runner.calls
    assert str(marker) in err.getvalue()


def test_prejoin_already_open_before_marker_does_not_duplicate(tmp_path: Path) -> None:
    marker = tmp_path / "tailscale-enrolled"
    runner = FakeRunner(
        {
            (
                "firewall-cmd",
                "--zone=public",
                "--query-service=ssh",
            ): (0, "yes\n"),
        }
    )
    runtime, _out, _err = _runtime(tmp_path, runner=runner)
    runtime.prejoin(marker=marker)
    assert runner.calls == [["firewall-cmd", "--zone=public", "--query-service=ssh"]]


def test_prejoin_add_failure_raises(tmp_path: Path) -> None:
    marker = tmp_path / "tailscale-enrolled"
    runner = FakeRunner(default=(1, ""))
    runtime, _out, _err = _runtime(tmp_path, runner=runner)
    with pytest.raises(firewall.FirewallError, match="cannot open ssh on public"):
        runtime.prejoin(marker=marker)


def test_prejoin_closes_ssh_after_marker(tmp_path: Path) -> None:
    marker = tmp_path / "tailscale-enrolled"
    marker.write_text("", encoding="utf-8")
    runner = FakeRunner(
        {
            (
                "firewall-cmd",
                "--zone=public",
                "--query-service=ssh",
            ): (0, "yes\n"),
            ("firewall-cmd", "--zone=public", "--remove-service=ssh"): (0, ""),
        }
    )
    runtime, out, _err = _runtime(tmp_path, runner=runner)
    runtime.prejoin(marker=marker)
    assert ["firewall-cmd", "--zone=public", "--remove-service=ssh"] in runner.calls
    assert "closed the public ssh window" in out.getvalue()


def test_prejoin_closed_after_marker_is_noop(tmp_path: Path) -> None:
    marker = tmp_path / "tailscale-enrolled"
    marker.write_text("", encoding="utf-8")
    runner = FakeRunner(default=(1, ""))
    runtime, out, _err = _runtime(tmp_path, runner=runner)
    runtime.prejoin(marker=marker)
    assert runner.calls == [["firewall-cmd", "--zone=public", "--query-service=ssh"]]
    assert "public ssh is closed" in out.getvalue()


def test_prejoin_remove_failure_raises_loudly(tmp_path: Path) -> None:
    marker = tmp_path / "tailscale-enrolled"
    marker.write_text("", encoding="utf-8")
    runner = FakeRunner(
        {
            (
                "firewall-cmd",
                "--zone=public",
                "--query-service=ssh",
            ): (0, "yes\n"),
            ("firewall-cmd", "--zone=public", "--remove-service=ssh"): (1, ""),
        }
    )
    runtime, _out, _err = _runtime(tmp_path, runner=runner)
    with pytest.raises(firewall.FirewallError, match="reachable from the internet"):
        runtime.prejoin(marker=marker)


def test_install_zones_copies_zones_and_sets_default_zone(tmp_path: Path) -> None:
    zones = tmp_path / "shipped-zones"
    zones.mkdir()
    (zones / "public.xml").write_text("<zone>public</zone>\n", encoding="utf-8")
    (zones / "tailscale.xml").write_text("<zone>tailscale</zone>\n", encoding="utf-8")
    conf = tmp_path / "etc/firewalld.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("[Firewall]\nDefaultZone=home\nCleanupOnExit=yes\n", encoding="utf-8")
    runtime, _out, _err = _runtime(
        tmp_path,
        zones_dir=zones,
        firewall_conf=conf,
    )
    runtime.install_zones()
    public = tmp_path / "etc/zones/public.xml"
    tailscale = tmp_path / "etc/zones/tailscale.xml"
    assert public.read_text(encoding="utf-8") == "<zone>public</zone>\n"
    assert tailscale.read_text(encoding="utf-8") == "<zone>tailscale</zone>\n"
    assert oct(public.stat().st_mode & 0o777) == "0o644"
    assert oct(tailscale.stat().st_mode & 0o777) == "0o644"
    assert conf.read_text(encoding="utf-8") == ("[Firewall]\nDefaultZone=drop\nCleanupOnExit=yes\n")


def test_install_zones_appends_default_zone_when_absent(tmp_path: Path) -> None:
    zones = tmp_path / "shipped-zones"
    zones.mkdir()
    (zones / "public.xml").write_text("<zone/>", encoding="utf-8")
    (zones / "tailscale.xml").write_text("<zone/>", encoding="utf-8")
    conf = tmp_path / "etc/firewalld.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("[Firewall]\nCleanupOnExit=yes", encoding="utf-8")
    runtime, _out, _err = _runtime(tmp_path, zones_dir=zones, firewall_conf=conf)
    runtime.install_zones()
    assert conf.read_text(encoding="utf-8") == ("[Firewall]\nCleanupOnExit=yes\nDefaultZone=drop\n")


def test_install_zones_creates_conf_and_rejects_missing_zone(tmp_path: Path) -> None:
    zones = tmp_path / "shipped-zones"
    zones.mkdir()
    runtime, _out, _err = _runtime(tmp_path, zones_dir=zones)
    with pytest.raises(firewall.FirewallError, match="shipped public zone is missing"):
        runtime.install_zones()

    (zones / "public.xml").write_text("<zone/>", encoding="utf-8")
    (zones / "tailscale.xml").write_text("<zone/>", encoding="utf-8")
    runtime.install_zones()
    conf = tmp_path / "etc/firewalld.conf"
    assert conf.read_text(encoding="utf-8") == "DefaultZone=drop\n"
    assert oct(conf.stat().st_mode & 0o777) == "0o644"


def test_firewall_cli_usage_errors() -> None:
    assert firewall.main([]) == 2
    assert firewall.main(["bind"]) == 2
    assert firewall.main(["bind", "nonsense"]) == 2
    assert firewall.main(["nonsense"]) == 2


def test_recovery_run_loads_carried_server_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "python"
    server = root / "recovery/server.py"
    server.parent.mkdir(parents=True)
    server.write_text(
        "def main(argv=None):\n    print('recovery', list(argv or []))\n    return 7\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        recovery,
        "DEFAULT_RECOVERY_ROOT",
        str(root),
    )
    for name in [
        name for name in sys.modules if name == "recovery" or name.startswith("recovery.")
    ]:
        sys.modules.pop(name, None)
    isolated = [
        entry for entry in sys.path if not (Path(entry or ".") / "recovery/server.py").is_file()
    ]
    monkeypatch.setattr(sys, "path", isolated)
    try:
        code = recovery.run(root, ["--listen", "127.0.0.1"])
    finally:
        for name in [
            name for name in list(sys.modules) if name == "recovery" or name.startswith("recovery.")
        ]:
            sys.modules.pop(name, None)
    assert code == 7
    assert "recovery ['--listen', '127.0.0.1']" in capsys.readouterr().out
    assert str(root) in sys.path


def test_recovery_main_delegates_with_default_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str | Path, list[str] | None]] = []

    def fake_run(root: str | Path = recovery.DEFAULT_RECOVERY_ROOT, argv=None) -> int:
        calls.append((root, argv))
        return 3

    monkeypatch.setattr(recovery, "run", fake_run)
    assert recovery.main(["--port", "9898"]) == 3
    assert calls == [(recovery.DEFAULT_RECOVERY_ROOT, ["--port", "9898"])]


def test_rootfs_shims_pass_arguments_to_venv_module(repo_root: Path) -> None:
    for relative, module in SHIMS.items():
        if "state/scripts/" in relative:
            continue
        text = (repo_root / relative).read_text(encoding="utf-8")
        assert f'-m {module} "$@"' in text
