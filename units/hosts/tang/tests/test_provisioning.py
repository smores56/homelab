"""The provisioning command verifies the pinned image before it writes a card."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
from pathlib import Path

import pytest
from homelab.tooling import tang_scripts

TANG = Path("units/hosts/tang")


def make_tang_host(
    repo_root: Path,
    root: Path,
    *,
    content: bytes,
    sha: str | None = None,
) -> Path:
    host = root / "host"
    (host / "ignition").mkdir(parents=True)
    (host / "pins.env").write_text(
        "FEDORA_IOT_RAW_URL=https://download.example/Fedora-IoT-raw-1-20260101.0.aarch64.raw.xz\n"
        f"FEDORA_IOT_RAW_SHA256={sha if sha is not None else hashlib.sha256(content).hexdigest()}\n",
        encoding="utf-8",
    )
    shutil.copy2(repo_root / TANG / "state/ignition/tang.bu", host / "ignition/tang.bu")
    operator = host / "ignition/operator"
    operator.mkdir()
    (operator / "piv-9a-key").write_text(
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOne homelab-fixture-one\n",
        encoding="utf-8",
    )
    (operator / "wifi-psk").write_text("synthetic-smoresnet-psk\n", encoding="utf-8")
    (operator / "password-hash").write_text("$6$synthetic$" + ("a" * 86) + "\n", encoding="utf-8")
    return host


def test_provision_sd_refuses_bad_checksum_before_writing(
    repo_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = make_tang_host(
        repo_root, tmp_path / "fixture", content=b"the pinned bytes", sha="0" * 64
    )
    bad_image = tmp_path / "bad.raw.xz"
    bad_image.write_bytes(b"not the pinned image\n")
    marker = tmp_path / "installer-called"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    installer = bin_dir / "arm-image-installer"
    installer.write_text(f'#!/bin/sh\n: >"{marker}"\n', encoding="utf-8")
    installer.chmod(installer.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(tang_scripts, "_is_block_device", lambda path: True)

    result = tang_scripts.provision_sd(
        ["--image", str(bad_image), "--media", str(tmp_path / "device")],
        host_dir=host,
    )
    captured = capsys.readouterr()
    assert result == 1
    assert "refusing to write" in captured.err
    assert "does not match the pinned sha256" in captured.err
    assert not marker.exists()


def test_provision_sd_verifies_pinned_image_without_media(
    repo_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    content = b"the pinned bytes"
    host = make_tang_host(repo_root, tmp_path / "fixture", content=content)
    image = tmp_path / "pinned.raw.xz"
    image.write_bytes(content)
    result = tang_scripts.provision_sd(["--image", str(image)], host_dir=host)
    captured = capsys.readouterr()
    assert result == 0
    assert f"verified {image}" in captured.err
    assert "verification only" in captured.err
