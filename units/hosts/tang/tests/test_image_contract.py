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
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from homelab.tang.check import _lan_zone_ok, _read_shell_vars
from homelab.tooling.images import BUILD_HOSTS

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


def test_containerfile_consumes_shared_python_base_and_venv(repo_root: Path) -> None:
    containerfile = (repo_root / TANG / "image/Containerfile").read_text()
    assert "ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest" in containerfile
    assert "FROM ${PYTHON_BASE_IMAGE} AS python-runtime" in containerfile
    assert "uv sync --frozen --package homelab-tang --no-dev --no-editable" in containerfile
    assert "UV_PROJECT_ENVIRONMENT=/usr/libexec/homelab/venv" in containerfile
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python"
        in containerfile
    )
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
        in containerfile
    )
    assert (
        "PATH=/usr/libexec/homelab/venv/bin:/usr/libexec/homelab/python/current/bin"
        in containerfile
    )
    assert re.search(r"uv|python-base", containerfile)
    assert "install tang jq python3" not in containerfile
    assert "dnf5 -y --setopt=install_weak_deps=False install tang;" in containerfile
    assert "jq -e" not in containerfile
    assert "PYTHONPATH=/usr/lib/homelab/tooling-src" not in containerfile
    assert "COPY units/hosts/tang/state/rootfs/ /" in containerfile
    assert (
        "/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli expected-thumbprint"
        in containerfile
    )
    assert "/usr/libexec/homelab/venv/bin/python /run/build/units/render_units.py" in containerfile


def test_remaining_shell_is_only_the_documented_thin_shims(repo_root: Path) -> None:
    unit = repo_root / TANG
    assert sorted(path.relative_to(unit).as_posix() for path in unit.rglob("*.sh")) == []
    libexec = unit / "state/rootfs/usr/libexec"
    assert [path.name for path in libexec.iterdir()] == ["firewall-bind"]
    shim = libexec / "firewall-bind"
    assert os.access(shim, os.X_OK)
    assert shim.read_text() == (
        "#!/bin/sh\n"
        "# Thin boot shim: the binding logic is homelab.tang.firewall_bind, executed from\n"
        "# the image's installed workspace venv after /usr is mounted.\n"
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.tang.firewall_bind "$@"\n'
    )
    containerfile = (unit / "image/Containerfile").read_text()
    assert (
        "'exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli "
        'expected-thumbprint "$@"\'' in containerfile
    )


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
    containerfile = (repo_root / TANG / "image/Containerfile").read_text()
    assert "units/platform/state/containers/policy.json" in containerfile
    assert "units/platform/state/containers/policy.d/tang.json" in containerfile
    assert "/etc/pki/containers/homelab.pub" in containerfile
    assert "/etc/containers/policy.json" in containerfile
    assert 'policy["default"][0]["type"] == "reject"' in containerfile


def test_build_program_knows_the_tang_host_and_arm64_base(repo_root: Path) -> None:
    config = BUILD_HOSTS["tang"]
    assert config.host == "tang"
    assert config.base_var == "BASE_IMAGE"
    assert config.pins_files == ("units/hosts/tang/state/pins.env",)
    assert config.containerfile == "units/hosts/tang/image/Containerfile"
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
