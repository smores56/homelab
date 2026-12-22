"""Behavior tests for init-data-luks, open-hdd and fix-crypttab."""

from __future__ import annotations

import base64
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from homelab.boot_helper import storage_crypttab, storage_luks

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLING_SRC = REPO_ROOT / "units/tooling/src"
HELPER_SRC = REPO_ROOT / "units/boot-helper/src"


def write_script(path: Path, body: str) -> Path:
    path.write_text(textwrap.dedent(body).lstrip("\n"))
    path.chmod(0o755)
    return path


def run_cli(command: str, args: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = (
        str(TOOLING_SRC) + os.pathsep + str(HELPER_SRC) + os.pathsep + env.get("PYTHONPATH", "")
    )
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *(args or [])],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def luks_stubs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    log.write_text("")
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("LUKS_LOG", str(log))
    monkeypatch.setenv("LUKS_STATE", str(state))
    write_script(
        bin_dir / "install",
        """
        #!/usr/bin/env bash
        set -euo pipefail
        printf 'install %s\\n' "$*" >>"$LUKS_LOG"
        mode=755
        prev=
        last=
        for arg in "$@"; do
          if [[ $prev == -m ]]; then mode=$arg; fi
          prev=$arg
          last=$arg
        done
        mkdir -p "$last"
        chmod "$mode" "$last"
        """,
    )
    write_script(
        bin_dir / "cryptsetup",
        """
        #!/usr/bin/env bash
        set -euo pipefail
        printf 'cryptsetup %s\\n' "$*" >>"$LUKS_LOG"
        case $1 in
          isLuks)
            [[ -f "$LUKS_STATE/formatted" ]] && exit 0
            exit 1
            ;;
          luksFormat)
            if [[ -n ${CRYPTSETUP_FORMAT_FAIL:-} ]]; then
              exit "$CRYPTSETUP_FORMAT_FAIL"
            fi
            touch "$LUKS_STATE/formatted"
            exit 0
            ;;
          open)
            if [[ -n ${CRYPTSETUP_OPEN_FAIL:-} ]]; then
              exit "$CRYPTSETUP_OPEN_FAIL"
            fi
            exit 0
            ;;
          *) exit 2 ;;
        esac
        """,
    )
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log, state


def test_init_data_luks_cli_plan_and_usage() -> None:
    plan = run_cli("init-data-luks", ["--print-plan"])
    assert plan.returncode == 0
    assert plan.stdout == "data /dev/disk/by-partlabel/luks-data /etc/luks/data\n"
    usage = run_cli("init-data-luks", ["--bogus"])
    assert usage.returncode == 2
    assert "usage: init-data-luks [--print-plan]" in usage.stderr


def test_init_data_luks_first_boot_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log, _state = luks_stubs(tmp_path, monkeypatch)
    device = tmp_path / "device"
    device.touch()
    keydir = tmp_path / "luks"
    crypttab = tmp_path / "crypttab"
    mapper = tmp_path / "mapper"

    result = storage_luks.init_data_luks(
        device=str(device),
        mapper=str(mapper),
        keydir=str(keydir),
        crypttab=str(crypttab),
        sleep=lambda _: None,
    )
    captured = capsys.readouterr()
    assert result == 0
    keyfile = keydir / "data"
    assert captured.out.splitlines() == [
        f"init-data-luks: generated {keyfile} from the kernel RNG",
        f"init-data-luks: formatted {device} with {keyfile}",
        f"init-data-luks: wrote the data entry to {crypttab}",
        f"init-data-luks: opened {mapper}",
    ]
    assert stat.S_IMODE(keydir.stat().st_mode) == 0o700
    assert stat.S_IMODE(keyfile.stat().st_mode) == 0o400
    assert len(base64.b64decode(keyfile.read_bytes())) == 64
    assert not (keydir / "data.new").exists()
    assert crypttab.read_text() == f"data {device} {keyfile} luks,discard,nofail\n"
    lines = log.read_text().splitlines()
    assert f"install -d -m 0700 -o root -g root {keydir}" in lines
    assert f"cryptsetup isLuks {device}" in lines
    format_lines = [line for line in lines if line.startswith("cryptsetup luksFormat")]
    assert format_lines == [
        "cryptsetup luksFormat --batch-mode --type luks2 --label luks-data "
        f"--key-file {keyfile} {device}"
    ]
    assert "--allow-discards" not in format_lines[0]
    open_lines = [line for line in lines if line.startswith("cryptsetup open")]
    assert open_lines == [
        f"cryptsetup open --allow-discards --persistent --key-file {keyfile} {device} data"
    ]
    assert lines.index(f"cryptsetup isLuks {device}") < lines.index(format_lines[0])
    assert lines.index(format_lines[0]) < lines.index(open_lines[0])

    # Second boot: the key is kept, the already-formatted device is not
    # reformatted, crypttab is not duplicated, and an open mapper is left alone.
    original_key = keyfile.read_bytes()
    mapper.touch()
    keyfile.chmod(0o644)
    log.write_text("")
    second = storage_luks.init_data_luks(
        device=str(device),
        mapper=str(mapper),
        keydir=str(keydir),
        crypttab=str(crypttab),
        sleep=lambda _: None,
    )
    captured = capsys.readouterr()
    assert second == 0
    assert captured.out == f"init-data-luks: {mapper} is already open\n"
    assert captured.err == ""
    assert keyfile.read_bytes() == original_key
    assert stat.S_IMODE(keyfile.stat().st_mode) == 0o400
    assert crypttab.read_text() == f"data {device} {keyfile} luks,discard,nofail\n"
    lines = log.read_text().splitlines()
    assert lines == [
        f"install -d -m 0700 -o root -g root {keydir}",
        f"cryptsetup isLuks {device}",
    ]


def test_init_data_luks_waits_bounded_for_the_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _log, _state = luks_stubs(tmp_path, monkeypatch)
    device = tmp_path / "device"
    keydir = tmp_path / "luks"
    crypttab = tmp_path / "crypttab"
    mapper = tmp_path / "mapper"
    sleeps: list[float] = []

    def appear(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            device.touch()

    result = storage_luks.init_data_luks(
        device=str(device),
        mapper=str(mapper),
        keydir=str(keydir),
        crypttab=str(crypttab),
        sleep=appear,
    )
    assert result == 0
    assert sleeps == [1, 1]
    assert (keydir / "data").is_file()
    capsys.readouterr()

    missing_device = tmp_path / "still-missing"
    missing_keydir = tmp_path / "missing-luks"
    missing_crypttab = tmp_path / "missing-crypttab"
    waits: list[float] = []
    failed = storage_luks.init_data_luks(
        device=str(missing_device),
        mapper=str(tmp_path / "missing-mapper"),
        keydir=str(missing_keydir),
        crypttab=str(missing_crypttab),
        sleep=waits.append,
    )
    captured = capsys.readouterr()
    assert failed == 1
    assert waits == [1] * 30
    assert "is missing; the installer did not create p5" in captured.err
    assert not missing_keydir.exists()
    assert not missing_crypttab.exists()


def test_init_data_luks_format_failure_stops_before_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log, _state = luks_stubs(tmp_path, monkeypatch)
    device = tmp_path / "device"
    device.touch()
    crypttab = tmp_path / "crypttab"
    monkeypatch.setenv("CRYPTSETUP_FORMAT_FAIL", "3")
    result = storage_luks.init_data_luks(
        device=str(device),
        mapper=str(tmp_path / "mapper"),
        keydir=str(tmp_path / "luks"),
        crypttab=str(crypttab),
        sleep=lambda _: None,
    )
    captured = capsys.readouterr()
    assert result == 3
    assert "formatted" not in captured.out
    assert not crypttab.exists()
    lines = log.read_text().splitlines()
    assert any(line.startswith("cryptsetup isLuks") for line in lines)
    assert any(line.startswith("cryptsetup luksFormat") for line in lines)
    assert not any(line.startswith("cryptsetup open") for line in lines)


def hdd_stubs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "hdd-log"
    log.write_text("")
    monkeypatch.setenv("HDD_LOG", str(log))
    write_script(
        bin_dir / "cryptsetup",
        """
        #!/usr/bin/env bash
        printf 'cryptsetup %s\\n' "$*" >>"$HDD_LOG"
        if [[ -n ${CRYPTSETUP_FAIL:-} ]]; then
          exit "$CRYPTSETUP_FAIL"
        fi
        exit 0
        """,
    )
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def test_open_hdd_absent_unconfigured_unplugged_already_open_and_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = hdd_stubs(tmp_path, monkeypatch)
    device_file = tmp_path / "hdd-device"
    key_file = tmp_path / "hdd.key"
    mapper_path = tmp_path / "mapper"
    device = tmp_path / "device"

    # Unconfigured hardware is a normal logged condition.
    result = storage_luks.open_hdd(
        device_file=str(device_file),
        key_file=str(key_file),
        mapper_path=str(mapper_path),
    )
    assert result == 0
    assert capsys.readouterr().out == f"open-hdd: {device_file} is absent; HDD not configured yet\n"
    assert log.read_text() == ""

    device_file.write_text(f"{device}\n")
    result = storage_luks.open_hdd(
        device_file=str(device_file),
        key_file=str(key_file),
        mapper_path=str(mapper_path),
    )
    captured = capsys.readouterr()
    assert result == 1
    assert f"open-hdd: {key_file} is absent; stage it from the recovery kit" in captured.err
    assert log.read_text() == ""

    key_file.write_text("key\n")
    result = storage_luks.open_hdd(
        device_file=str(device_file),
        key_file=str(key_file),
        mapper_path=str(mapper_path),
    )
    captured = capsys.readouterr()
    assert result == 0
    assert f"open-hdd: {device} is absent; HDD unplugged" in captured.out
    assert log.read_text() == ""

    device.touch()
    mapper_path.touch()
    result = storage_luks.open_hdd(
        device_file=str(device_file),
        key_file=str(key_file),
        mapper_path=str(mapper_path),
    )
    assert result == 0
    assert f"open-hdd: {mapper_path} is already open" in capsys.readouterr().out
    assert log.read_text() == ""

    mapper_path.unlink()
    result = storage_luks.open_hdd(
        device_file=str(device_file),
        key_file=str(key_file),
        mapper_path=str(mapper_path),
    )
    assert result == 0
    assert capsys.readouterr().out == f"open-hdd: opened luks-hdd from {device}\n"
    assert log.read_text().splitlines() == [
        f"cryptsetup open --type luks --key-file {key_file} --allow-discards {device} luks-hdd"
    ]

    log.write_text("")
    monkeypatch.setenv("CRYPTSETUP_FAIL", "5")
    result = storage_luks.open_hdd(
        device_file=str(device_file),
        key_file=str(key_file),
        mapper_path=str(mapper_path),
    )
    assert result == 5
    capsys.readouterr()


def test_luks_cli_command_wiring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage_luks, "open_hdd", lambda **kwargs: 7)
    assert storage_luks.open_hdd_command([]) == 7
    assert "init-data-luks" in storage_luks.COMMANDS
    assert "open-hdd" in storage_luks.COMMANDS


def test_fix_crypttab_removes_initramfs_attach_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    crypttab = tmp_path / "crypttab"
    missing = storage_crypttab.fix_crypttab(crypttab=str(crypttab))
    assert missing == 0
    assert capsys.readouterr().out == ""

    crypttab.write_text(
        "root /dev/mapper/root none luks\n"
        "data /dev/disk/by-partlabel/luks-data /etc/luks/data luks,x-initrd.attach,nofail\n"
        "other /dev/x none luks,x-initrd.attach\n"
    )
    first = storage_crypttab.fix_crypttab(crypttab=str(crypttab))
    captured = capsys.readouterr()
    assert first == 0
    assert captured.out == "fix-crypttab: removed x-initrd.attach from the data entry\n"
    assert crypttab.read_text() == (
        "root /dev/mapper/root none luks\n"
        "data /dev/disk/by-partlabel/luks-data /etc/luks/data luks,nofail\n"
        "other /dev/x none luks,x-initrd.attach\n"
    )
    second = storage_crypttab.fix_crypttab(crypttab=str(crypttab))
    assert second == 0
    assert capsys.readouterr().out == (
        "fix-crypttab: data entry already excluded from the initramfs\n"
    )
    assert crypttab.read_text() == (
        "root /dev/mapper/root none luks\n"
        "data /dev/disk/by-partlabel/luks-data /etc/luks/data luks,nofail\n"
        "other /dev/x none luks,x-initrd.attach\n"
    )


def test_fix_crypttab_cli_wiring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage_crypttab, "fix_crypttab", lambda **kwargs: 4)
    assert storage_crypttab.fix_crypttab_command([]) == 4
    assert "fix-crypttab" in storage_crypttab.COMMANDS


def test_luks_source_keeps_the_access_check_contract() -> None:
    source = (HELPER_SRC / "homelab/boot_helper/storage_luks.py").read_text()
    assert "os.urandom(64)" in source
    assert '"chmod", "0400"' in source
    assert '"luksFormat"' in source
    assert "luks,discard,nofail" in source
    assert "x-initrd.attach" not in source
    crypttab_source = (HELPER_SRC / "homelab/boot_helper/storage_crypttab.py").read_text()
    assert "x-initrd" in crypttab_source
