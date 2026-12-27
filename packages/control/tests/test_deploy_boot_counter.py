"""The boot-counter installer copies greenboot's GRUB snippet where grub.cfg reads it."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SNIPPET = 'if [ -n "${boot_counter}" ]; then decrement boot_counter; fi\n'


def run_cli(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged["PYTHONPATH"] = str(REPO / "packages/control/src")
    merged.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.control.cli", "boot-counter-install"],
        cwd=REPO,
        env=merged,
        capture_output=True,
        text=True,
        check=False,
    )


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def fixture(tmp_path: Path) -> tuple[Path, Path, Path, dict[str, str]]:
    root = tmp_path / "root"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "mount-calls"
    log.write_text("", encoding="utf-8")
    mount = bin_dir / "mount"
    write_executable(
        mount,
        """#!/usr/bin/env bash
printf '%s\\n' "$*" >>"$MOUNT_LOG"
for argument; do last=$argument; done
rm -f "$last"
mkdir -p "$last/grub2"
chmod u+w "$last"
exit "${STUB_MOUNT_EXIT:-0}"
""",
    )
    snippet = root / "usr/share/homelab/boot-counter.cfg"
    snippet.parent.mkdir(parents=True, exist_ok=True)
    snippet.write_text(SNIPPET, encoding="utf-8")
    boot = root / "boot"
    (boot / "grub2").mkdir(parents=True)
    env = {
        "BOOT_COUNTER_SNIPPET": str(snippet),
        "BOOT_COUNTER_BOOT_DIR": str(boot),
        "MOUNT_BIN": str(mount),
        "MOUNT_LOG": str(log),
    }
    return root, snippet, log, env


def test_snippet_is_installed_where_grub_cfg_sources_it(tmp_path: Path) -> None:
    root, snippet, log, env = fixture(tmp_path)
    proc = run_cli(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    target = root / "boot/grub2/custom.cfg"
    assert target.read_bytes() == snippet.read_bytes()
    assert log.read_text(encoding="utf-8") == ""


def test_installed_counter_is_left_alone_and_never_remounts_boot(tmp_path: Path) -> None:
    root, _snippet, log, env = fixture(tmp_path)
    assert run_cli(env).returncode == 0
    log.write_text("", encoding="utf-8")
    proc = run_cli(env)
    assert proc.returncode == 0
    assert log.read_text(encoding="utf-8") == ""
    assert "already installed" in proc.stdout


def test_missing_snippet_fails_instead_of_booting_blind(tmp_path: Path) -> None:
    root, snippet, _log, env = fixture(tmp_path)
    snippet.unlink()
    proc = run_cli(env)
    assert proc.returncode == 1
    assert "the image's boot counter snippet was not installed" in proc.stdout + proc.stderr
    assert not (root / "boot/grub2/custom.cfg").exists()


def test_unwritable_boot_is_remounted_before_install(tmp_path: Path) -> None:
    root, snippet, log, env = fixture(tmp_path)
    # A file where /boot belongs makes the write probe fail for any uid, and the
    # stub replace it with a real directory the way a remount makes /boot usable.
    boot = Path(env["BOOT_COUNTER_BOOT_DIR"])
    shutil.rmtree(boot)
    boot.write_text("read-only placeholder", encoding="utf-8")
    proc = run_cli(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "remount,rw" in log.read_text(encoding="utf-8")
    assert (root / "boot/grub2/custom.cfg").read_bytes() == snippet.read_bytes()


def test_boot_that_cannot_be_remounted_is_an_error(tmp_path: Path) -> None:
    _root, _snippet, _log, env = fixture(tmp_path)
    boot = Path(env["BOOT_COUNTER_BOOT_DIR"])
    shutil.rmtree(boot)
    boot.write_text("read-only placeholder", encoding="utf-8")
    proc = run_cli({**env, "STUB_MOUNT_EXIT": "32"})
    assert proc.returncode == 1
    assert "cannot make" in proc.stdout + proc.stderr


def test_snippet_without_boot_counter_is_refused(tmp_path: Path) -> None:
    root, snippet, _log, env = fixture(tmp_path)
    snippet.write_text("echo nothing to see\n", encoding="utf-8")
    proc = run_cli(env)
    assert proc.returncode == 1
    assert "does not read boot_counter" in proc.stdout + proc.stderr
    assert (root / "boot/grub2/custom.cfg").exists()
