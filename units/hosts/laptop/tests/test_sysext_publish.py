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
    "tailscale-payload.sh",
    "terra-pair.sh",
    "zen-payload.sh",
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _rendered(host: str) -> str:
    from homelab.tooling.modules import render_host_text

    return render_host_text(REPO, host)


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
        "laptop-network",
    )
    for name in names:
        manifest = SYSEXT / "layers" / name / "manifest.toml"
        assert manifest.is_file(), name
        assert f'name = "{name}"' in manifest.read_text(encoding="utf-8")


def test_shared_support_ships_trust_anchor_policy_and_updater_on_every_host() -> None:
    cert = _text(REPO / "units/platform/state/containers/sysext-verity.pem")
    dropin = _text(SHARED / "10-signed.conf")
    shim = _text(SHARED / "sysext-update.sh")
    assert "BEGIN CERTIFICATE" in cert
    assert "ExecStart=/usr/bin/systemd-sysext refresh --image-policy=root=signed" in dropin
    assert (
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"'
        in shim
    )
    for host in ("server", "edge", "laptop", "tang"):
        text = _rendered(host)
        for needle in (
            "COPY units/platform/state/containers/sysext-verity.pem "
            "/usr/lib/verity.d/homelab-sysext.crt",
            "COPY units/platform/state/sysext/10-signed.conf "
            "/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf",
            "COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update",
            "COPY .rendered/sysext/layers.toml /usr/share/homelab/sysext/layers.toml",
        ):
            assert needle in text, (host, needle)
        facts = _text(REPO / f"units/platform/state/hosts.d/{host}.env")
        for key in ("SYSEXT_ID=", "SYSEXT_REPO=", "SYSEXT_REQUIRED=", "SYSEXT_ONCALENDAR="):
            assert key in facts, (host, key)


def test_publish_does_not_stage_the_retired_zellij_payload() -> None:
    workflow = _text(REPO / ".github/workflows/publish-sysext.yml")

    assert "zellij-payload.sh" not in workflow
    assert "zellij.env" not in workflow
    assert not (SYSEXT / "zellij-payload.sh").exists()
    assert not (SYSEXT / "layers/laptop-session-apps/zellij.env").exists()
    assert not (SHARED / "zellij-payload.sh").exists()


def test_browser_image_bakes_cjk_fonts_instead_of_mounting_host_fonts() -> None:
    quadlet = _text(REPO / "units/materia/state/components/agent/browser.container")
    assert "Volume=/usr/share/fonts" not in quadlet
    assert "Image=ghcr.io/smores56/homelab/browser:latest" in quadlet
    image = _text(REPO / "units/agents/browser/image/Containerfile")
    assert "FROM ${BROWSER_BASE_IMAGE}" in image
    assert "fonts-noto-cjk" in image
    assert "fc-cache -f" in image
    assert "fc-list :lang=zh" in image
    server = _rendered("server")
    assert "google-noto-sans-cjk-vf-fonts" not in server
    assert "chromedp/headless-shell" not in server
