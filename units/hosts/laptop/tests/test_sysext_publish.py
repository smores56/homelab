"""Behavioral checks for the laptop sysext layers and shared support."""

from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "hosts" / "laptop"
SYSEXT = UNIT / "state" / "sysext"
SHARED = REPO / "units" / "platform" / "state" / "sysext"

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
    names = (
        "laptop-desktop-runtime",
        "laptop-session-apps",
        "laptop-credential-apps",
    )
    for name in names:
        manifest = SYSEXT / "layers" / name / "manifest.toml"
        assert manifest.is_file(), name
        assert f'name = "{name}"' in manifest.read_text(encoding="utf-8")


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
