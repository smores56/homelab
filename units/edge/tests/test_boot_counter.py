"""Behavior tests for the edge's greenboot GRUB boot counter installer."""

from __future__ import annotations

import os
import stat
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

SNIPPET_TEXT = 'if [ -n "${boot_counter}" ]; then decrement boot_counter; fi'
ToolingCall = Callable[..., subprocess.CompletedProcess[str]]


@dataclass
class CounterEnv:
    root: Path
    snippet: Path
    target: Path
    mount: Path
    log: Path


@pytest.fixture
def counter_env(tmp_path: Path) -> CounterEnv:
    root = tmp_path / "root"
    snippet = root / "usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg"
    snippet.parent.mkdir(parents=True)
    snippet.write_text(SNIPPET_TEXT + "\n", encoding="utf-8")
    (root / "boot/grub2").mkdir(parents=True)
    mount = tmp_path / "mount"
    mount.write_text(
        """#!/bin/sh
printf '%s\\n' "$*" >> "$MOUNT_LOG"
for argument in "$@"; do last=$argument; done
chmod u+w "$last"
exit "${STUB_MOUNT_EXIT:-0}"
""",
        encoding="utf-8",
    )
    mount.chmod(0o755)
    return CounterEnv(
        root=root,
        snippet=snippet,
        target=root / "boot/grub2/custom.cfg",
        mount=mount,
        log=tmp_path / "mount-calls",
    )


def _run_installer(
    counter_env: CounterEnv,
    run_tooling: ToolingCall,
    *,
    mount_exit: int | None = None,
) -> subprocess.CompletedProcess[str]:
    counter_env.log.write_text("", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "BOOT_COUNTER_SNIPPET": str(counter_env.snippet),
            "BOOT_COUNTER_BOOT_DIR": str(counter_env.root / "boot"),
            "MOUNT_BIN": str(counter_env.mount),
            "MOUNT_LOG": str(counter_env.log),
        }
    )
    if mount_exit is not None:
        env["STUB_MOUNT_EXIT"] = str(mount_exit)
    return run_tooling(["boot-counter-install"], env=env)


def test_snippet_installed_where_grub_cfg_sources_it(
    counter_env: CounterEnv, run_tooling: ToolingCall
) -> None:
    proc = _run_installer(counter_env, run_tooling)
    assert proc.returncode == 0, proc.stderr
    assert counter_env.target.read_text(encoding="utf-8") == counter_env.snippet.read_text(
        encoding="utf-8"
    )
    assert counter_env.log.read_text(encoding="utf-8") == ""


def test_installed_counter_left_alone_without_remount(
    counter_env: CounterEnv, run_tooling: ToolingCall
) -> None:
    assert _run_installer(counter_env, run_tooling).returncode == 0
    second = _run_installer(counter_env, run_tooling)
    assert second.returncode == 0, second.stderr
    assert counter_env.log.read_text(encoding="utf-8") == ""
    assert "already installed" in second.stdout


def test_missing_snippet_fails_instead_of_booting_blind(
    counter_env: CounterEnv, run_tooling: ToolingCall
) -> None:
    counter_env.snippet.unlink()
    proc = _run_installer(counter_env, run_tooling)
    assert proc.returncode == 1
    assert "the image's boot counter snippet was not installed" in proc.stderr
    assert not counter_env.target.exists()


def test_read_only_boot_remounted_before_install(
    counter_env: CounterEnv, run_tooling: ToolingCall
) -> None:
    boot = counter_env.root / "boot"
    boot.chmod(0o555)
    try:
        proc = _run_installer(counter_env, run_tooling)
        assert proc.returncode == 0, proc.stderr
        assert "remount,rw" in counter_env.log.read_text(encoding="utf-8")
        assert counter_env.target.read_text(encoding="utf-8") == counter_env.snippet.read_text(
            encoding="utf-8"
        )
    finally:
        boot.chmod(stat.S_IRWXU)


def test_unremountable_boot_is_an_error(counter_env: CounterEnv, run_tooling: ToolingCall) -> None:
    boot = counter_env.root / "boot"
    boot.chmod(0o555)
    try:
        proc = _run_installer(counter_env, run_tooling, mount_exit=32)
        assert proc.returncode == 1
        assert "cannot make" in proc.stderr
    finally:
        boot.chmod(stat.S_IRWXU)


def test_green_boot_pings_the_edge_check(
    render_plane: Callable[[Path], None], tmp_path: Path
) -> None:
    out = tmp_path / "plane"
    render_plane(out)
    arm = (out / "boot-counter-arm.service").read_text(encoding="utf-8")
    lines = arm.splitlines()
    assert "ExecStartPost=/usr/libexec/deploy-page --ok %n" in lines
    assert "Environment=DEPLOY_PING_KEY=smoresnet-boot" in lines
    assert "Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml" in lines
    assert "ReadOnlyPaths=-/etc/homelab" in lines
    exec_posts = [line for line in lines if line.startswith("ExecStartPost=")]
    assert exec_posts[-1] == "ExecStartPost=/usr/libexec/deploy-page --ok %n"


def test_installer_ordered_before_healthcheck(
    render_plane: Callable[[Path], None], tmp_path: Path
) -> None:
    out = tmp_path / "plane"
    render_plane(out)
    installer = (out / "boot-counter.service").read_text(encoding="utf-8").splitlines()
    rw = (out / "boot-rw.service").read_text(encoding="utf-8").splitlines()
    assert "Before=greenboot-healthcheck.service" in installer
    assert "Requires=boot-rw.service" in installer
    assert "ExecStart=/usr/libexec/boot-counter" in installer
    assert "Before=greenboot-healthcheck.service boot-counter.service" in rw
