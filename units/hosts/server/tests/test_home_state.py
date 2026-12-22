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


def test_capture_program_reads_the_class_not_literal_paths(repo_root: Path) -> None:
    program = _text(repo_root, f"{HOST_JOBS}/home-state-snapshot.sh")
    assert "/var/home/smores" not in program
    assert "/var/lib/state/home/" not in program
    assert "home_state_sources" in program
    assert "home_state_capture_for" in program


def test_capture_copies_every_row_and_deletes_stale_targets(
    repo_root: Path, tmp_path: Path, tooling_env: dict[str, str]
) -> None:
    home = tmp_path / "home"
    capture = tmp_path / "capture"
    bin_dir = tmp_path / "bin"
    (home / ".cache/zellij").mkdir(parents=True)
    (home / ".local/share/zellij").mkdir(parents=True)
    (home / ".cache/zellij/snapshot").write_text("session\n", encoding="utf-8")
    (home / ".local/share/zellij/tokens.db").write_text("tokens\n", encoding="utf-8")
    bin_dir.mkdir()
    rsync = _write_exe(
        bin_dir / "rsync",
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "source=${@: -2:1}\n"
        "target=${@: -1}\n"
        'find "$target" -mindepth 1 -maxdepth 1 -exec rm -rf {} +\n'
        'cp -a "$source." "$target/"\n',
    )
    layout = _write_exe(
        bin_dir / "storage-layout",
        f"#!/bin/sh\n"
        f"PYTHONPATH={repo_root / 'units/tooling/src'}:{repo_root / 'units/platform/src'} "
        f'exec {sys.executable} -m homelab.tooling.cli storage-layout "$@"\n',
    )
    env = {
        **os.environ,
        **tooling_env,
        "HOME_STATE_ROOT": str(home),
        "HOME_STATE_CAPTURE_ROOT": str(capture),
        "RSYNC_BIN": str(rsync),
        "STORAGE_LAYOUT": str(layout),
    }
    script = repo_root / HOST_JOBS / "home-state-snapshot.sh"
    first = subprocess.run(
        ["bash", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert first.returncode == 0, first.stderr
    assert (capture / "zellij-cache/snapshot").read_text(encoding="utf-8") == "session\n"
    assert (capture / "zellij-tokens/tokens.db").read_text(encoding="utf-8") == "tokens\n"

    (home / ".cache/zellij/snapshot").unlink()
    (capture / "zellij-cache/stale").write_text("stale\n", encoding="utf-8")
    second = subprocess.run(
        ["bash", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert second.returncode == 0, second.stderr
    assert not (capture / "zellij-cache/stale").exists()
    assert (capture / "zellij-tokens/tokens.db").is_file()


def test_capture_unit_timer_and_manifest(repo_root: Path) -> None:
    service = _text(repo_root, f"{HOST_JOBS}/home-state-snapshot.service")
    assert "ExecStart=/var/lib/materia/scripts/home-state-snapshot.sh" in service
    assert "user@1000.service" in service
    assert "Requires=zfs-ready@state.service" in service
    timer = _text(repo_root, f"{HOST_JOBS}/home-state-snapshot.timer")
    assert "Unit=home-state-snapshot.service" in timer
    assert "Persistent=false" in timer
    manifest = _text(repo_root, f"{HOST_JOBS}/MANIFEST.toml")
    assert 'Service = "home-state-snapshot.timer"' in manifest
    assert (
        'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]'
        in manifest
    )
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert "home-state-snapshot.timer - - - -" not in tmpfiles
