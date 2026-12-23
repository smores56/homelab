"""Home-state class, capture program, checker findings and host-jobs units."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from homelab.server import check_home_state
from homelab.server.check import Context, Report

HOST_JOBS = "units/materia/state/components/host-jobs"


def _text(repo_root: Path, relative: str) -> str:
    if relative == "units/hosts/server/image/Containerfile":
        from homelab.tooling.modules import render_host_text

        return render_host_text(repo_root, "server")
    return (repo_root / relative).read_text(encoding="utf-8")


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_home_state_class_bounds_and_capture_directories(layout) -> None:
    assert layout("home_state_bound_for", "/var/home/smores/.cache/zellij") == "2G"
    assert (
        layout("home_state_capture_for", "/var/home/smores/.cache/zellij")
        == "/var/lib/state/home/zellij-cache"
    )
    assert layout("home_state_bound_for", "/var/home/smores/.local/share/zellij") == "256M"
    assert (
        layout("home_state_capture_for", "/var/home/smores/.local/share/zellij")
        == "/var/lib/state/home/zellij-tokens"
    )
    sources = [line for line in layout("home_state_sources").splitlines() if line]
    assert sources
    for source in sources:
        assert layout("home_state_capture_for", source).startswith("/var/lib/state/home/")
    assert layout("home_state_finding", "/var/home/smores/.cache/zellij", "1G") == ""
    assert layout("home_state_finding", "/var/lib/state/home/zellij-cache", "1T") == ""
    assert "out of scope" in layout("home_state_finding", "/var/home/smores/.ssh", "1K")
    assert (
        subprocess.run(
            [
                sys.executable,
                "-m",
                "homelab.tooling.cli",
                "storage-layout",
                "home_state_row_for",
                "/var/home/smores/.ssh",
            ],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ},
        ).returncode
        != 0
    )


def test_checker_reports_unlisted_derived_and_out_of_scope_paths(
    repo_root: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    units = tmp_path / "units"
    units.mkdir()
    (units / "rogue.service").write_text(
        "[Service]\nEnvironment=XDG_CACHE_HOME=%h/.cache/rogue\n", encoding="utf-8"
    )
    (units / "derived.service").write_text(
        "[Service]\nEnvironment=XDG_CACHE_HOME=%h/.local/bin\n", encoding="utf-8"
    )
    (units / "mise.service").write_text(
        "[Service]\nEnvironment=XDG_DATA_HOME=%h/.local/share/mise/shims\n",
        encoding="utf-8",
    )
    (units / "repos.service").write_text(
        "[Service]\nEnvironment=XDG_CACHE_HOME=%h/Repos\n", encoding="utf-8"
    )
    monkeypatch.setenv("HOME_STATE_UNITS_DIR", str(units))
    monkeypatch.setenv("HOME_STATE_ROOT", str(tmp_path / "home"))
    report = Report()
    check_home_state.run(Context(repo_root), report)
    output = capsys.readouterr().out
    assert ".cache/rogue is not a declared home_state path" in output
    assert ".local/bin is derived from the toolchain" in output
    assert ".local/share/mise/shims is derived from the toolchain" in output
    assert "Repos is out of scope: the clone root is remote-backed" in output
    assert report.failures >= 4


def test_checker_reports_declared_path_over_its_bound(
    repo_root: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    home = tmp_path / "home"
    zellij = home / ".cache/zellij"
    zellij.mkdir(parents=True)
    with (zellij / "scrollback").open("wb") as handle:
        handle.truncate(3 * 1024**3)
    units = tmp_path / "empty-units"
    units.mkdir()
    monkeypatch.setenv("HOME_STATE_ROOT", str(home))
    monkeypatch.setenv("HOME_STATE_UNITS_DIR", str(units))
    report = Report()
    check_home_state.run(Context(repo_root), report)
    output = capsys.readouterr().out
    assert f"{home}/.cache/zellij is " in output
    assert "over its 2G bound" in output
    assert report.failures >= 1


def test_home_state_snapshot_jobs_are_removed(repo_root: Path) -> None:
    component = repo_root / HOST_JOBS
    for name in (
        "home-state-snapshot.sh",
        "home-state-snapshot.service",
        "home-state-snapshot.timer",
        "state-snapshot.sh",
        "state-snapshot.service",
        "state-snapshot.timer",
    ):
        assert not (component / name).exists(), name
    manifest = (component / "MANIFEST.toml").read_text(encoding="utf-8")
    assert "home-state-snapshot" not in manifest
    assert "state-snapshot" not in manifest
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert "home-state-snapshot.timer - - - -" not in tmpfiles
