"""Behavioral checks for the laptop sysext layers and shared support."""

from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "hosts" / "laptop"
SYSEXT = UNIT / "state" / "sysext"
SHARED = REPO / "units" / "platform" / "state" / "sysext"
CONTAINERFILE = UNIT / "image" / "Containerfile"

LAYERS = (
    "laptop-desktop-runtime",
    "laptop-session-apps",
    "laptop-credential-apps",
    "laptop-print-runtime",
)

RECIPE_SCRIPTS = (
    "build.sh",
    "check-boundary.sh",
    "label.sh",
    "onepassword-payload.sh",
    "payload-inputs.sh",
    "rpm-payload.sh",
    "stage.sh",
    "terra-pair.sh",
    "zen-payload.sh",
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_sysext_recipe_scripts_are_executable() -> None:
    for name in RECIPE_SCRIPTS:
        path = SHARED / name
        assert path.is_file(), name
        assert os.access(path, os.X_OK), name
        wrapper = SYSEXT / name
        assert wrapper.is_file(), name
        assert os.access(wrapper, os.X_OK), name


def test_laptop_layer_manifests_are_declared() -> None:
    layer_root = SYSEXT / "layers"
    assert sorted(path.parent.name for path in layer_root.glob("*/manifest.toml")) == sorted(LAYERS)
    assert not (layer_root / ("laptop-" + "network")).exists()
    for name in LAYERS:
        manifest = layer_root / name / "manifest.toml"
        assert manifest.is_file(), name
        assert f'name = "{name}"' in manifest.read_text(encoding="utf-8")


def test_default_layers_have_no_extra_tailscale_payload() -> None:
    assert not (SYSEXT / "layers" / ("laptop-" + "network")).exists()
    assert not (SYSEXT / "tailscale-payload.sh").exists()
    assert not any(
        "tailscale" in path.name for path in (SYSEXT / "layers").rglob("*") if path.is_file()
    )


def test_static_layer_config_matches_four_layers_and_extension_metadata() -> None:
    config = tomllib.loads(_text(SYSEXT / "layers.toml"))
    assert config["host"] == "laptop"
    names = [entry["name"] for entry in config["layers"]]
    assert sorted(names) == sorted(LAYERS)
    by_name = {entry["name"]: entry for entry in config["layers"]}
    for name in LAYERS:
        entry = by_name[name]
        assert entry["required"] is True
        assert entry["asset"] == f"{name}.sysext.raw"
        assert entry["release"] == f"sysext-{name}-latest"
        assert entry["extension_release"] == f"extension-release.{name}"
    assert names.index("laptop-desktop-runtime") < names.index("laptop-session-apps")
    assert names.index("laptop-desktop-runtime") < names.index("laptop-credential-apps")
    assert names.index("laptop-desktop-runtime") < names.index("laptop-print-runtime")
    assert by_name["laptop-desktop-runtime"]["closure"] is True
    assert by_name["laptop-desktop-runtime"]["sysusers"] is True
    assert by_name["laptop-desktop-runtime"]["tmpfiles"] is True
    assert by_name["laptop-desktop-runtime"]["udev_reload"] is True
    assert by_name["laptop-session-apps"]["requires"] == ["laptop-desktop-runtime"]
    assert by_name["laptop-credential-apps"]["requires"] == ["laptop-desktop-runtime"]
    assert by_name["laptop-print-runtime"]["requires"] == ["laptop-desktop-runtime"]
    assert by_name["laptop-print-runtime"]["capability"] == "/usr/bin/cupsd"
    assert by_name["laptop-print-runtime"]["enable_units"] == [
        "sockets.target:cups.socket",
        "multi-user.target:cups.path",
    ]
    assert by_name["laptop-print-runtime"]["reload_or_restart_units"] == ["cups.service"]
    assert by_name["laptop-print-runtime"]["tmpfiles"] is True
    assert by_name["laptop-print-runtime"]["udev_reload"] is True


def test_laptop_image_keeps_four_unsigned_static_support_contracts() -> None:
    text = _text(CONTAINERFILE)
    assert (
        "COPY units/hosts/laptop/state/sysext/layers.toml /usr/share/homelab/sysext/layers.toml"
        in text
    )
    assert "COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update" in text
    for absent in (
        "units/platform/state/containers/" + "sysext-" + "verity.pem",
        "units/platform/state/sysext/" + "10-" + "signed.conf",
        "units/platform/state/containers/" + "cosign" + ".pub",
        "units/platform/state/containers/" + "registries.d",
    ):
        assert absent not in text, absent
    assert "/etc/pki/containers/homelab.pub" not in text
    assert "COPY units/platform/state/containers/policy.json /etc/containers/policy.json" in text


def test_laptop_static_units_cover_unsigned_updater() -> None:
    boot = _text(UNIT / "state/systemd/sysext-boot.service")
    update = _text(UNIT / "state/systemd/sysext-update.service")
    timer = _text(UNIT / "state/systemd/sysext-update.timer")
    first = _text(UNIT / "state/systemd/sysext-first-boot.service")
    assert "ExecStart=/usr/libexec/sysext-update --boot" in boot
    assert "ExecStart=/usr/libexec/sysext-update" in update
    directives = "\n".join(
        line
        for text in (boot, update, first, timer)
        for line in text.splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "systemd-sysext refresh" not in directives
    assert "image-policy" not in directives
    assert "OnCalendar=*-*-* 04:00:00" in timer
    assert "Persistent=false" in timer
    assert (
        "ExecStart=/usr/bin/timeout --kill-after=30 300 /usr/libexec/sysext-update --first-boot"
        in first
    )
    assert "ExecStartPost=/usr/bin/test -e /usr/bin/start-umbriel" in first
    assert "ConditionPathExists=!/usr/bin/pipewire" in first
    shim = _text(UNIT / "state/scripts/sysext-update.sh")
    assert shim.splitlines()[-1] == (
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"'
    )


def test_shared_updater_refreshes_unsigned_layers_without_image_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from homelab.boot_helper import sysext_update

    source = (REPO / "units/boot-helper/src/homelab/boot_helper/sysext_update.py").read_text(
        encoding="utf-8"
    )
    assert "image-policy" not in source
    assert "root=signed" not in source
    assert "MERGE_POLICY" not in source

    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), dict(kwargs)))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(sysext_update, "run", fake_run)
    assert sysext_update._merge_now() is True
    assert calls == [(["systemd-sysext", "refresh"], {"capture": False})]


def test_shared_support_is_unsigned_and_only_the_laptop_ships_sysext_support() -> None:
    assert not (REPO / "units/platform/state/containers/sysext-verity.pem").exists()
    assert not (REPO / "units/platform/state/sysext/10-signed.conf").exists()
    assert not (REPO / "units/platform/state/hosts.d").exists()
    shim = _text(SHARED / "sysext-update.sh")
    assert (
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"'
        in shim
    )
    for host in ("server", "edge"):
        text = _text(REPO / f"units/hosts/{host}/image/Containerfile")
        assert "sysext-update.sh" not in text, host
        assert "layers.toml" not in text, host
        assert "sysext-verity.pem" not in text, host
    laptop = _text(REPO / "units/hosts/laptop/image/Containerfile")
    assert "COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update" in laptop
    assert (
        "COPY units/hosts/laptop/state/sysext/layers.toml /usr/share/homelab/sysext/layers.toml"
        in laptop
    )
    for host in ("server", "edge", "laptop"):
        text = _text(REPO / f"units/hosts/{host}/image/Containerfile")
        assert "sysext-verity.pem" not in text, host
        assert "10-signed.conf" not in text, host


def test_publish_does_not_stage_the_retired_zellij_payload() -> None:
    workflow = _text(REPO / ".github/workflows/publish-sysext.yml")

    assert "zellij-payload.sh" not in workflow
    assert "zellij.env" not in workflow
    assert not (SYSEXT / "zellij-payload.sh").exists()
    assert not (SYSEXT / "layers/laptop-session-apps/zellij.env").exists()
    assert not (SHARED / "zellij-payload.sh").exists()
