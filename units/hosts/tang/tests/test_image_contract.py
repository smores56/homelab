"""Behavior checks for the tang image, pins, rootfs, update window and trust.

These tests read the real unit files through the shared repository fixture and
exercise the platform renderer and the tooling build table without depending on
root workflow files.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from homelab.tang.check import _lan_zone_ok, _read_shell_vars
from homelab.tooling.images import BUILD_HOSTS
from homelab.tooling.modules import (
    boot_input_files,
    load_boot_allowlist,
    load_selection,
    render_host_text,
    stage_build_context,
)

TANG = Path("units/hosts/tang")
PLATFORM = Path("units/platform")


def test_pins_pin_arm64_iot_base_media_and_tailscale(repo_root: Path) -> None:
    pins = _read_shell_vars(repo_root / TANG / "state/pins.env")
    version = pins["FEDORA_VERSION"]
    base = pins["BASE_IMAGE"]
    assert re.fullmatch(rf"quay\.io/fedora/fedora-iot:{re.escape(version)}-aarch64", base)
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", pins["TAILSCALE_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", pins["TAILSCALE_SHA256_ARM64"])
    raw_url = pins["FEDORA_IOT_RAW_URL"]
    assert re.fullmatch(
        rf"https://download\.fedoraproject\.org/pub/alt/iot/{re.escape(version)}/IoT/aarch64/"
        rf"images/Fedora-IoT-raw-{re.escape(version)}-[0-9.]+\.aarch64\.raw\.xz",
        raw_url,
    )
    assert re.fullmatch(r"[0-9a-f]{64}", pins["FEDORA_IOT_RAW_SHA256"])


def test_rootfs_keeps_tang_listener_allowlists_and_host_contract(repo_root: Path) -> None:
    rootfs = repo_root / TANG / "state/rootfs"
    port = (rootfs / "etc/systemd/system/tangd.socket.d/10-port.conf").read_text()
    assert port.index("ListenStream=\n") < port.index("ListenStream=7654\n")
    for dropin in (
        rootfs / "etc/systemd/system/tangd.socket.d/20-allow.conf",
        rootfs / "etc/systemd/system/tangd@.service.d/20-allow.conf",
    ):
        lines = dropin.read_text().splitlines()
        assert "IPAddressDeny=any" in lines
        assert "IPAddressAllow=127.0.0.1/32 10.0.0.125/32 10.0.0.135/32" in lines

    sshd = {
        line.strip()
        for line in (rootfs / "etc/ssh/sshd_config.d/10-hardening.conf").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert {
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
        "PubkeyAuthentication yes",
        "AllowUsers smores",
    } <= sshd
    assert (rootfs / "etc/hostname").read_text().strip() == "smorespi"
    assert (rootfs / "etc/tmpfiles.d/homelab.conf").is_file()

    zones = rootfs / "etc/firewalld/zones"
    assert _lan_zone_ok(zones / "lan.xml")
    tailscale = (zones / "tailscale.xml").read_text()
    assert "7654" not in tailscale
    assert '<interface name="tailscale0"/>' in tailscale
    assert '<service name="ssh"/>' in tailscale
    layouts = [ET.parse(path).getroot() for path in sorted(zones.glob("*.xml"))]
    assert sum(len(zone.findall("interface")) for zone in layouts) == 1

    tailscaled = (rootfs / "usr/lib/systemd/system/tailscaled.service").read_text()
    assert (
        "ExecStart=/usr/bin/tailscaled --state=/var/lib/tailscale/tailscaled.state " in tailscaled
    )
    assert "--advertise-routes" not in tailscaled
    assert "--ssh" not in tailscaled


def test_image_rootfs_has_no_key_or_secret_material(repo_root: Path) -> None:
    rootfs = repo_root / TANG / "state/rootfs"
    assert not list(rootfs.rglob("*.jwk"))
    assert not [path for path in rootfs.rglob("*") if "authkey" in path.name]
    pattern = re.compile(rb"BEGIN [A-Z ]*PRIVATE KEY|tskey-|AGE-SECRET-KEY")
    offenders = [
        str(path.relative_to(rootfs))
        for path in rootfs.rglob("*")
        if path.is_file() and pattern.search(path.read_bytes())
    ]
    assert offenders == []


def test_ignition_template_carries_operator_placeholders_and_host_facts(repo_root: Path) -> None:
    template = (repo_root / TANG / "state/ignition/tang.bu").read_text()
    for placeholder in ("__SMORES_PIV_9A_KEY__", "__SMORESNET_PSK__", "__SMORES_PASSWORD_HASH__"):
        assert template.count(placeholder) == 1
    assert "variant: fcos" in template
    assert "version: 1.6.0" in template
    assert "- name: smores" in template
    assert "- wheel" in template
    assert "path: /etc/NetworkManager/system-connections/SmoresNet.nmconnection" in template
    assert "zone=lan" in template
    assert "ssid=SmoresNet" in template
    assert "psk=__SMORESNET_PSK__" in template
    assert re.search(r"- name: sshd\.service\n\s+enabled: true", template)
    assert re.search(r"- name: tangd\.socket\n\s+enabled: true", template)


def _render_tang_plane(repo_root: Path, tmp_path: Path) -> Path:
    templates = tmp_path / "templates"
    out = tmp_path / "units"
    templates.mkdir()
    for pattern in (
        "image-update*.in",
        "tailscale-up.service.in",
        "firewall-tailscale.service.in",
    ):
        for source in sorted((repo_root / PLATFORM / "state/systemd/units").glob(pattern)):
            shutil.copy2(source, templates / source.name)
    proc = subprocess.run(
        [
            sys.executable,
            str(repo_root / PLATFORM / "src/homelab/platform/render_units.py"),
            "--facts",
            str(repo_root / PLATFORM / "state/hosts.d/tang.env"),
            "--templates",
            str(templates),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out


def test_rendered_plane_stages_only_and_joins_tailnet_with_operator_key(
    repo_root: Path, tmp_path: Path
) -> None:
    plane = _render_tang_plane(repo_root, tmp_path)

    join_lines = (plane / "tailscale-up.service").read_text().splitlines()
    assert (
        "ExecStart=/usr/bin/tailscale up --hostname=smorespi --accept-routes=false "
        "--ssh=false --auth-key=file:${CREDENTIALS_DIRECTORY}/tailscale-authkey"
    ) in join_lines
    assert "LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey" in join_lines
    assert "ConditionPathExists=!/var/lib/homelab/tailscale-enrolled" in join_lines
    assert "ExecStart=/usr/bin/touch /var/lib/homelab/tailscale-enrolled" in join_lines
    assert not re.search(
        r"(?m)^ExecStart(=|Pre=|Post=).*(--advertise-tags|--operator)",
        "\n".join(join_lines),
    )

    bind_lines = (plane / "firewall-tailscale.service").read_text().splitlines()
    assert "ExecStart=/usr/libexec/firewall-bind tailscale" in bind_lines
    assert "After=firewalld.service tailscaled.service tailscale-up.service" in bind_lines
    assert "ConditionPathExists=/var/lib/homelab/tailscale-enrolled" in bind_lines

    update = (plane / "image-update.service").read_text()
    assert "ExecStart=/usr/bin/bootc upgrade" in update.splitlines()
    assert not re.search(
        r"(?m)^ExecStart(=|Pre=|Post=).*(--apply|--reboot|/usr/bin/reboot|systemctl reboot)",
        update,
    )
    assert "OnFailure=" not in update
    timer = (plane / "image-update.timer").read_text()
    assert "OnCalendar=Sun *-*-* 04:30:00 America/New_York" in timer
    assert "Persistent=true" in timer
    assert "RandomizedDelaySec=15m" in timer


def test_tang_selection_is_the_tiny_module_set_without_python_base(repo_root: Path) -> None:
    selection = [module.name for module in load_selection(repo_root, "tang")]
    assert selection == [
        "core-boot",
        "local-auth",
        "tailnet",
        "firewall",
        "update-plane",
        "container-policy",
        "sysext-support",
    ]
    assert "boot-helper-runtime" not in selection
    allowlist = load_boot_allowlist(repo_root, "tang")
    assert allowlist is not None
    assert "units/python-base/image/Containerfile" not in allowlist.sources
    files = boot_input_files(repo_root, "tang")
    assert not any(path.startswith("units/python-base/") for path in files)
    assert not any(path.startswith("units/hosts/tang/src/") for path in files)
    assert not any(path.startswith("units/boot-helper/") for path in files)


def test_containerfile_ships_rendered_units_and_policy_without_python(repo_root: Path) -> None:
    containerfile = render_host_text(repo_root, "tang")
    non_comment = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    for forbidden in (
        "python-runtime",
        "PYTHON_BASE_IMAGE",
        "uv sync",
        "/usr/libexec/homelab/venv",
        "/usr/libexec/homelab/python",
        "PYTHONPATH",
        "homelab-tooling",
        "homelab.tooling",
        "homelab.boot_helper",
        "jq ",
        "python3",
    ):
        assert forbidden not in non_comment, forbidden
    assert "dnf5 -y --setopt=install_weak_deps=False install tang;" in non_comment
    assert "COPY units/hosts/tang/state/rootfs/ /" in non_comment
    assert "COPY .rendered/systemd/ /usr/lib/systemd/system/" in non_comment
    assert "COPY .rendered/containers/policy.json /etc/containers/policy.json" in non_comment
    assert "COPY .rendered/sysext/layers.toml /usr/share/homelab/sysext/layers.toml" in non_comment
    assert "test ! -e /usr/libexec/homelab;" in non_comment
    assert "render_units.py" not in non_comment
    assert "render-policy.sh" not in non_comment


def test_tang_enables_only_the_boot_units_and_masks_vendor_updaters(repo_root: Path) -> None:
    containerfile = render_host_text(repo_root, "tang")
    non_comment = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    joined = re.sub(r"\\\s*\n\s*", " ", non_comment)
    enable = re.search(r"systemctl enable ([^;]+);", joined)
    assert enable is not None
    assert sorted(enable.group(1).split()) == sorted(
        [
            "tangd.socket",
            "tailscaled.service",
            "tailscale-up.service",
            "firewall-tailscale.service",
            "image-update.timer",
            "firewalld.service",
        ]
    )
    assert "systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer;" in (
        non_comment
    )
    assert "test ! -e /etc/homelab/tailscale-authkey;" in non_comment
    assert "test -z \"$(find /var/db/tang -name '*.jwk' -print -quit)\"" in non_comment
    assert "test -x /usr/libexec/expected-thumbprint" in non_comment
    assert "test -x /usr/libexec/firewall-bind;" in non_comment
    assert "ExecStart=/usr/bin/bootc upgrade" in non_comment
    assert "LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey" in non_comment


def test_sysext_support_ships_trust_and_empty_layers_without_units(
    repo_root: Path, tmp_path: Path
) -> None:
    rendered = render_host_text(repo_root, "tang")
    non_comment = "\n".join(
        line for line in rendered.splitlines() if not line.lstrip().startswith("#")
    )
    for needle in (
        "COPY units/platform/state/containers/sysext-verity.pem "
        "/usr/lib/verity.d/homelab-sysext.crt",
        "COPY units/platform/state/sysext/10-signed.conf "
        "/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf",
        "COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update",
        "COPY .rendered/sysext/layers.toml /usr/share/homelab/sysext/layers.toml",
        "test -e /usr/lib/verity.d/homelab-sysext.crt;",
        "test -e /usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf;",
        "test -x /usr/libexec/sysext-update;",
        "grep -qxF 'layers = []' /usr/share/homelab/sysext/layers.toml;",
        "test ! -e /usr/lib/systemd/system/sysext-update.service;",
        "test ! -e /usr/lib/systemd/system/sysext-update.timer;",
        "test ! -e /usr/lib/systemd/system/sysext-boot.service;",
        "test ! -e /usr/lib/systemd/system/sysext-first-boot.service;",
    ):
        assert needle in non_comment, needle

    layer_script = repo_root / PLATFORM / "state/sysext/layer.py"
    output = tmp_path / "layers.toml"
    proc = subprocess.run(
        [
            sys.executable,
            str(layer_script),
            "config",
            "--repo",
            str(repo_root),
            "--host",
            "tang",
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert tomllib.loads(output.read_text(encoding="utf-8")) == {"host": "tang", "layers": []}

    context = tmp_path / "context"
    stage_build_context(repo_root, "tang", rendered, context)
    staged_units = sorted(path.name for path in (context / ".rendered/systemd").iterdir())
    assert staged_units == [
        "firewall-tailscale.service",
        "image-update.service",
        "image-update.timer",
        "tailscale-up.service",
    ]
    assert (context / ".rendered/sysext/layers.toml").read_text(encoding="utf-8") == (
        output.read_text(encoding="utf-8")
    )


def test_remaining_shell_is_only_documented_static_helpers(repo_root: Path) -> None:
    unit = repo_root / TANG
    assert sorted(path.relative_to(unit).as_posix() for path in unit.rglob("*.sh")) == []
    libexec = unit / "state/rootfs/usr/libexec"
    assert sorted(path.name for path in libexec.iterdir()) == [
        "expected-thumbprint",
        "firewall-bind",
    ]
    for name, needles in {
        "firewall-bind": (
            "ip link show tailscale0",
            "firewall-cmd --zone=tailscale --add-interface=tailscale0",
            "firewall-cmd --permanent --zone=tailscale --add-interface=tailscale0",
        ),
        "expected-thumbprint": (
            "keys_dir=/var/db/tang",
            "expected=/etc/homelab/expected-thumbprint",
            "sha256sum",
        ),
    }.items():
        helper = libexec / name
        assert os.access(helper, os.X_OK)
        text = helper.read_text(encoding="utf-8")
        assert text.startswith("#!/bin/sh\n")
        assert "python" not in text
        assert "homelab.tooling" not in text
        assert "homelab.boot_helper" not in text
        for needle in needles:
            assert needle in text, (name, needle)


def test_policy_rejects_by_default_and_trusts_only_homelab_repositories(repo_root: Path) -> None:
    containers = repo_root / PLATFORM / "state/containers"
    base = json.loads((containers / "policy.json").read_text())
    table = json.loads((containers / "policy.d/tang.json").read_text())
    assert base["default"] == [{"type": "reject"}]
    assert set(table) == {
        "ghcr.io/smores56/homelab",
        "ghcr.io/smores56/homelab-platform",
    }
    for repo in table:
        entry = table[repo][0]
        assert entry["type"] == "sigstoreSigned"
        assert entry["keyPath"] == "/etc/pki/containers/homelab.pub"
        assert entry["signedIdentity"] == {"type": "matchRepository"}
    rendered = {
        **base,
        "transports": {"docker": table, **base["transports"]},
    }
    assert rendered["default"][0]["type"] == "reject"
    assert "" not in rendered["transports"]["docker"]
    containerfile = render_host_text(repo_root, "tang")
    non_comment = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    assert "COPY .rendered/containers/policy.json /etc/containers/policy.json" in non_comment
    assert "COPY units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub" in (
        non_comment
    )
    assert "/etc/containers/policy.json" in non_comment
    assert "policy.d/tang.json" not in non_comment
    assert "render-policy.sh" not in non_comment


def test_build_program_knows_the_tang_host_and_arm64_base(repo_root: Path) -> None:
    config = BUILD_HOSTS["tang"]
    assert config.host == "tang"
    assert config.base_var == "BASE_IMAGE"
    assert config.pins_files == ("units/hosts/tang/state/pins.env",)
    assert not hasattr(config, "containerfile")
    assert config.platform == "linux/arm64"
    assert "TAILSCALE_VERSION" in config.pins
    assert "TAILSCALE_SHA256_ARM64" in config.pins
    pins = _read_shell_vars(repo_root / TANG / "state/pins.env")
    assert re.fullmatch(r"quay\.io/fedora/fedora-iot:[0-9]+-aarch64", pins["BASE_IMAGE"])


def test_pinned_fedora_iot_base_carries_bootc(repo_root: Path) -> None:
    if shutil.which("podman") is None:
        pytest.skip("podman is not installed on this host")
    machine = platform.machine()
    if machine in ("x86_64", "amd64"):
        binfmt = Path("/proc/sys/fs/binfmt_misc/qemu-aarch64")
        if not binfmt.is_file() or "enabled" not in binfmt.read_text(encoding="utf-8"):
            pytest.skip("arm64 emulation is not registered with binfmt_misc")
    elif machine not in ("aarch64", "arm64"):
        pytest.skip(f"this host cannot run the arm64 base ({machine})")
    pins = _read_shell_vars(repo_root / TANG / "state/pins.env")
    base = pins["BASE_IMAGE"]
    exists = subprocess.run(
        ["podman", "image", "exists", base],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if exists.returncode != 0:
        pulled = subprocess.run(
            ["podman", "pull", "--platform", "linux/arm64", base],
            check=False,
            capture_output=True,
            text=True,
        )
        if pulled.returncode != 0:
            pytest.skip("the arm64 base could not be pulled on this host")
    proc = subprocess.run(
        [
            "podman",
            "run",
            "--rm",
            "--platform",
            "linux/arm64",
            base,
            "test",
            "-x",
            "/usr/bin/bootc",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
