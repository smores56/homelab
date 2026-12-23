"""The update window records whether its restart was soft, full or none."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
STAMP = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def run_recorder(env: dict[str, str], mode: str | None = None) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged["PYTHONPATH"] = str(REPO / "units/tooling/src")
    merged.update(env)
    args = [sys.executable, "-m", "homelab.tooling.cli", "update-restart"]
    if mode is not None:
        args.append(mode)
    return subprocess.run(
        args,
        cwd=REPO,
        env=merged,
        capture_output=True,
        text=True,
        check=False,
    )


def setup_recorder(
    tmp_path: Path,
    *,
    soft: str = "0",
    systemctl_body: str | None = None,
) -> tuple[Path, Path, dict[str, str]]:
    state = tmp_path / "state"
    boot = tmp_path / "boot_id"
    bin_dir = tmp_path / "bin"
    state.mkdir()
    bin_dir.mkdir()
    boot.write_text("a1b2c3d4-0000-4000-8000-000000000001\n", encoding="utf-8")
    systemctl = bin_dir / "systemctl"
    write_executable(
        systemctl,
        systemctl_body or '#!/bin/sh\nprintf "%s\\n" "${SOFT:-0}"\n',
    )
    env = {
        "UPDATE_RESTART_STATE": str(state),
        "UPDATE_RESTART_BOOT_ID": str(boot),
        "UPDATE_RESTART_SYSTEMCTL": str(systemctl),
        "SOFT": soft,
    }
    return state, boot, env


def test_first_run_records_what_it_started_in_and_labels_nothing(tmp_path: Path) -> None:
    state, _boot, env = setup_recorder(tmp_path)
    proc = run_recorder(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not (state / "restarts.tsv").exists()
    attempt = (state / "attempt").read_text(encoding="utf-8")
    assert re.match(
        f"{STAMP} a1b2c3d4-0000-4000-8000-000000000001 0$",
        attempt.strip(),
    )


def test_soft_reboot_is_same_boot_with_one_more_soft_reboot(tmp_path: Path) -> None:
    state, _boot, env = setup_recorder(tmp_path)
    assert run_recorder(env).returncode == 0
    env["SOFT"] = "1"
    proc = run_recorder(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    line = (state / "restarts.tsv").read_text(encoding="utf-8").strip()
    assert re.match(f"{STAMP}\tsoft$", line)


def test_different_boot_id_is_a_full_reboot(tmp_path: Path) -> None:
    state, boot, env = setup_recorder(tmp_path)
    assert run_recorder(env).returncode == 0
    boot.write_text("a1b2c3d4-0000-4000-8000-000000000002\n", encoding="utf-8")
    proc = run_recorder(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    line = (state / "restarts.tsv").read_text(encoding="utf-8").strip()
    assert re.match(f"{STAMP}\tfull$", line)


def test_killed_run_without_restart_restarted_nothing(tmp_path: Path) -> None:
    state, _boot, env = setup_recorder(tmp_path)
    assert run_recorder(env).returncode == 0
    proc = run_recorder(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    line = (state / "restarts.tsv").read_text(encoding="utf-8").strip()
    assert re.match(f"{STAMP}\tnone$", line)


def test_finished_window_is_not_charged_with_a_later_reboot(tmp_path: Path) -> None:
    state, boot, env = setup_recorder(tmp_path)
    assert run_recorder(env).returncode == 0
    assert run_recorder(env, "after").returncode == 0
    env["SOFT"] = "2"
    boot.write_text("a1b2c3d4-0000-4000-8000-000000000002\n", encoding="utf-8")
    proc = run_recorder(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    line = (state / "restarts.tsv").read_text(encoding="utf-8").strip()
    assert re.match(f"{STAMP}\tnone$", line)


def test_torn_or_corrupt_record_is_dropped_and_healed(tmp_path: Path) -> None:
    state, _boot, env = setup_recorder(tmp_path)
    (state / "attempt").write_text(
        "2026-13-40T00:00:00Z a1b2c3d4-0000-4000-8000-000000000001 jelly\n",
        encoding="utf-8",
    )
    proc = run_recorder(env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not (state / "restarts.tsv").exists()
    healed = (state / "attempt").read_text(encoding="utf-8")
    assert re.match(f"{STAMP} a1b2c3d4-0000-4000-8000-000000000001 0", healed.strip())


def test_unreadable_count_is_refused_rather_than_guessed(tmp_path: Path) -> None:
    state, _boot, env = setup_recorder(
        tmp_path,
        systemctl_body='#!/bin/sh\nprintf "many\\n"\n',
    )
    proc = run_recorder(env)
    assert proc.returncode != 0
    assert "SoftRebootsCount is not a number" in proc.stdout + proc.stderr
    assert not (state / "restarts.tsv").exists()


def test_unknown_mode_is_refused(tmp_path: Path) -> None:
    _state, _boot, env = setup_recorder(tmp_path)
    proc = run_recorder(env, "during")
    assert proc.returncode != 0
    assert "unknown mode: during" in proc.stdout + proc.stderr


def test_both_images_install_recorder_shims_and_unit_marks_its_end() -> None:
    for host in ("server", "edge"):
        containerfile = (REPO / f"units/hosts/{host}/image/Containerfile").read_text(
            encoding="utf-8"
        )
        assert f"units/hosts/{host}/state/scripts/update-restart.sh" in containerfile
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
            in containerfile
        )
        shim = REPO / f"units/hosts/{host}/state/scripts/update-restart.sh"
        assert os.access(shim, os.X_OK)
        shim_text = shim.read_text(encoding="utf-8")
        assert shim_text.startswith("#!/bin/sh\n")
        assert "homelab.tooling.cli update-restart" not in shim_text
        assert "SoftRebootsCount" in shim_text
    for host in ("server", "edge"):
        unit = (REPO / f"units/hosts/{host}/state/systemd/image-update.service").read_text(
            encoding="utf-8"
        )
        assert "ExecStartPost=-/usr/libexec/update-restart after" in unit
        assert "SuccessExitStatus=SIGTERM" in unit
