"""Behavior of the laptop host runtime modules converted from shell scripts."""

from __future__ import annotations

import io
import stat
from pathlib import Path
from typing import Any

import pytest
from homelab.laptop import dp_edid_reprobe, firewall_zones, session

EDID_OK = bytes.fromhex("00ffffffffffff00") + b"\x00" * 8


# --- dp-edid-reprobe ---------------------------------------------------------


def _connector(root: Path, name: str, *, status: str, edid: bytes) -> Path:
    path = root / name
    path.mkdir(parents=True)
    (path / "status").write_text(f"{status}\n", encoding="utf-8")
    (path / "edid").write_bytes(edid)
    return path


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_edid_reads_requires_the_header_and_handles_missing(tmp_path: Path) -> None:
    good = tmp_path / "good"
    good.write_bytes(EDID_OK)
    bad = tmp_path / "bad"
    bad.write_bytes(b"\x00" * 16)
    assert dp_edid_reprobe.edid_reads(good)
    assert not dp_edid_reprobe.edid_reads(bad)
    assert not dp_edid_reprobe.edid_reads(tmp_path / "absent")


def test_connectors_lists_only_top_level_dp_connectors(tmp_path: Path) -> None:
    first = _connector(tmp_path, "card0-DP-1", status="connected", edid=EDID_OK)
    _connector(tmp_path, "card0-DP-1-1", status="connected", edid=b"")
    _connector(tmp_path, "card0-HDMI-A-1", status="connected", edid=EDID_OK)
    assert dp_edid_reprobe.connectors(tmp_path) == [first]


def test_reprobe_leaves_a_connected_connector_with_edid_alone(tmp_path: Path) -> None:
    conn = _connector(tmp_path, "card0-DP-1", status="connected", edid=EDID_OK)
    clock = FakeClock()
    assert dp_edid_reprobe.run(drm_root=tmp_path, clock=clock, sleeper=clock.sleep) == 0
    assert clock.sleeps == []
    assert (conn / "status").read_text(encoding="utf-8") == "connected\n"


def test_reprobe_probes_a_connected_connector_and_fails_after_window(
    tmp_path: Path,
) -> None:
    conn = _connector(tmp_path, "card0-DP-1", status="connected", edid=b"")
    clock = FakeClock()
    stderr = io.StringIO()
    result = dp_edid_reprobe.run(
        drm_root=tmp_path,
        clock=clock,
        sleeper=clock.sleep,
        stderr=stderr,
        window=1,
        fast_for=1,
    )
    assert result == 1
    assert (conn / "status").read_text(encoding="utf-8") == "detect\n"
    assert clock.sleeps
    assert "still has no EDID after 1s" in stderr.getvalue()
    assert "restart greetd to retry" in stderr.getvalue()


def test_reprobe_succeeds_when_edid_appears_after_probe(tmp_path: Path) -> None:
    conn = _connector(tmp_path, "card0-DP-1", status="connected", edid=b"")
    clock = FakeClock()
    wrote = False

    def sleeper(seconds: float) -> None:
        nonlocal wrote
        clock.sleep(seconds)
        if not wrote:
            (conn / "edid").write_bytes(EDID_OK)
            wrote = True

    result = dp_edid_reprobe.run(
        drm_root=tmp_path,
        clock=clock,
        sleeper=sleeper,
        stderr=io.StringIO(),
        window=2,
        fast_for=1,
    )
    assert result == 0
    assert clock.sleeps == [0.25]


def test_reprobe_ignores_an_undocked_connector(tmp_path: Path) -> None:
    conn = _connector(tmp_path, "card0-DP-1", status="disconnected", edid=b"")
    clock = FakeClock()
    result = dp_edid_reprobe.run(drm_root=tmp_path, clock=clock, sleeper=clock.sleep)
    assert result == 0
    assert clock.sleeps == []
    assert (conn / "status").read_text(encoding="utf-8") == "disconnected\n"


def test_reprobe_keeps_a_probed_connector_pending_if_it_drops_disconnected(
    tmp_path: Path,
) -> None:
    conn = _connector(tmp_path, "card0-DP-1", status="connected", edid=b"")
    clock = FakeClock()

    def sleeper(seconds: float) -> None:
        clock.sleep(seconds)
        (conn / "status").write_text("disconnected\n", encoding="utf-8")

    stderr = io.StringIO()
    result = dp_edid_reprobe.run(
        drm_root=tmp_path,
        clock=clock,
        sleeper=sleeper,
        stderr=stderr,
        window=1,
        fast_for=1,
    )
    assert result == 1
    assert "card0-DP-1 still has no EDID" in stderr.getvalue()


def test_reprobe_with_no_connectors_is_a_clean_noop(tmp_path: Path) -> None:
    clock = FakeClock()
    stderr = io.StringIO()
    result = dp_edid_reprobe.run(
        drm_root=tmp_path,
        clock=clock,
        sleeper=clock.sleep,
        stderr=stderr,
        window=1,
        fast_for=1,
    )
    assert result == 0
    assert "no DisplayPort connector appeared in 1s" in stderr.getvalue()
    assert clock.sleeps


def test_reprobe_main_rejects_arguments() -> None:
    assert dp_edid_reprobe.main(["--unexpected"]) == 2


# --- firewall-zones ----------------------------------------------------------


def test_firewall_zones_install_copies_content_and_sets_mode(tmp_path: Path) -> None:
    source = tmp_path / "public.xml"
    source.write_text('<zone><port port="22000"/></zone>\n', encoding="utf-8")
    destination = tmp_path / "etc/firewalld/zones/public.xml"
    firewall_zones.install(source, destination)
    assert destination.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert stat.S_IMODE(destination.stat().st_mode) == 0o644
    assert firewall_zones.ZONES == (
        (
            Path("/usr/share/homelab/firewalld/zones/public.xml"),
            Path("/etc/firewalld/zones/public.xml"),
        ),
        (
            Path("/usr/share/homelab/firewalld/zones/tailnet.xml"),
            Path("/etc/firewalld/zones/tailnet.xml"),
        ),
    )
    assert firewall_zones.MODE == 0o644


def test_firewall_zones_install_zones_installs_every_zone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed: list[tuple[Path, Path]] = []
    monkeypatch.setattr(
        firewall_zones,
        "ZONES",
        ((tmp_path / "public.xml", tmp_path / "etc/public.xml"),),
    )
    monkeypatch.setattr(
        firewall_zones,
        "install",
        lambda source, destination: installed.append((source, destination)),
    )
    firewall_zones.install_zones()
    assert installed == [(tmp_path / "public.xml", tmp_path / "etc/public.xml")]


def test_firewall_zones_main_reports_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert firewall_zones.main(["--extra"]) == 2

    def failing(source: Path, destination: Path) -> None:
        raise OSError("read-only")

    monkeypatch.setattr(firewall_zones, "install", failing)
    assert firewall_zones.main([]) == 1


# --- start-session -----------------------------------------------------------


def test_session_data_dirs_include_dotfiles_and_flatpak_exports() -> None:
    assert session.session_data_dirs({"HOME": "/home/smores"}) == (
        "/home/smores/.local/share:"
        "/home/smores/.local/share/flatpak/exports/share:"
        "/var/lib/flatpak/exports/share:"
        "/usr/local/share:/usr/share"
    )
    assert session.session_data_dirs(
        {
            "HOME": "/home/smores",
            "XDG_DATA_HOME": "/custom/data",
            "XDG_DATA_DIRS": "/opt/share",
        }
    ) == (
        "/custom/data:/custom/data/flatpak/exports/share:/var/lib/flatpak/exports/share:/opt/share"
    )
    assert session.session_data_dirs(
        {"HOME": "/home/smores", "XDG_DATA_HOME": "", "XDG_DATA_DIRS": ""}
    ) == session.session_data_dirs({"HOME": "/home/smores"})


def test_session_execs_compositor_with_exported_environment() -> None:
    recorded: list[tuple[str, list[str], dict[str, str]]] = []

    def fake_exec(file: str, argv: list[str], env: Any) -> None:
        recorded.append((file, argv, dict(env)))

    env = {"HOME": "/home/smores", "XDG_DATA_DIRS": "/usr/share"}
    result = session.run(
        ["--flag"],
        env=env,
        executable=lambda path: True,
        exec_fn=fake_exec,
        stderr=io.StringIO(),
    )
    assert result == 0
    assert recorded == [
        (
            session.COMPOSITOR,
            [session.COMPOSITOR, "--flag"],
            {
                "HOME": "/home/smores",
                "XDG_DATA_DIRS": (
                    "/home/smores/.local/share:"
                    "/home/smores/.local/share/flatpak/exports/share:"
                    "/var/lib/flatpak/exports/share:/usr/share"
                ),
            },
        )
    ]
    assert env == {"HOME": "/home/smores", "XDG_DATA_DIRS": "/usr/share"}


def test_session_falls_back_to_login_shell_without_compositor() -> None:
    recorded: list[tuple[str, list[str], dict[str, str]]] = []
    stderr = io.StringIO()

    def fake_exec(file: str, argv: list[str], env: Any) -> None:
        recorded.append((file, argv, dict(env)))

    result = session.run(
        ["ignored"],
        env={"HOME": "/home/smores"},
        executable=lambda path: False,
        exec_fn=fake_exec,
        stderr=stderr,
    )
    assert result == 0
    assert recorded[0][0] == session.FALLBACK_SHELL
    assert recorded[0][1] == [session.FALLBACK_SHELL, "-l"]
    assert "XDG_DATA_DIRS" in recorded[0][2]
    assert "umbriel is not installed; starting a login shell" in stderr.getvalue()


def test_session_reports_exec_failure() -> None:
    def failing(file: str, argv: list[str], env: Any) -> None:
        raise OSError("boom")

    stderr = io.StringIO()
    result = session.run(
        [],
        env={"HOME": "/home/smores"},
        executable=lambda path: True,
        exec_fn=failing,
        stderr=stderr,
    )
    assert result == 127
    assert "start-session: boom" in stderr.getvalue()


def test_session_main_forwards_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> int:
        seen.append(list(argv))
        return 9

    monkeypatch.setattr(session, "run", fake_run)
    assert session.main(["a", "b"]) == 9
    assert seen == [["a", "b"]]


def test_sysext_update_command_is_installed_in_tooling() -> None:
    from homelab.boot_helper import sysext_update

    assert sysext_update.COMMANDS["sysext-update"] is not None
