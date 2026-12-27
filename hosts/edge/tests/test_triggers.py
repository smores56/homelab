"""Behavior tests for the edge's deploy triggers and firewall/join boundary."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path


def _repo_text(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def test_daily_image_update_ships_and_is_enabled(
    repo_root: Path, render_plane: Callable[[Path], None], tmp_path: Path
) -> None:
    out = tmp_path / "plane"
    render_plane(out)
    service = out / "image-update.service"
    timer = out / "image-update.timer"
    assert service.is_file()
    assert timer.is_file()
    service_lines = service.read_text(encoding="utf-8").splitlines()
    assert "ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto" in service_lines
    assert re.search(r"skopeo|bootc switch", "\n".join(service_lines)) is None
    assert "OnFailure=deploy-page@%n.service" in service_lines
    assert "SuccessExitStatus=SIGTERM" in service_lines
    assert (
        "OnCalendar=*-*-* 03:30:00 America/New_York"
        in timer.read_text(encoding="utf-8").splitlines()
    )
    assert "Unit=image-update.service" in timer.read_text(encoding="utf-8").splitlines()
    containerfile = _repo_text(repo_root, "hosts/edge/image/Containerfile")
    assert "image-update.timer" in containerfile


def test_edge_renders_page_unit_its_update_fails_into(
    repo_root: Path, render_plane: Callable[[Path], None], tmp_path: Path
) -> None:
    out = tmp_path / "units"
    render_plane(out)
    page = out / "deploy-page@.service"
    assert page.is_file(), f"{page} is not rendered"
    lines = page.read_text(encoding="utf-8").splitlines()
    assert "ExecStart=/usr/libexec/deploy-page %i" in lines
    assert "Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml" in lines
    assert "ReadOnlyPaths=-/etc/homelab" in lines
    assert "/etc/homelab/notifications.yaml" in _repo_text(repo_root, "hosts/edge/runbook.md")


def test_page_reads_key_edge_runbook_stages(
    repo_root: Path, render_plane: Callable[[Path], None], tmp_path: Path
) -> None:
    out = tmp_path / "key"
    render_plane(out)
    page = (out / "deploy-page@.service").read_text(encoding="utf-8")
    match = re.search(r"^Environment=DEPLOY_PING_KEY=(.+)$", page, re.MULTILINE)
    assert match is not None
    key = match.group(1)
    assert key
    steps = _repo_text(repo_root, "hosts/edge/runbook.md")
    assert (
        re.search(rf'^[ \t]*(printf|echo) "{re.escape(key)}: ', steps, re.MULTILINE)
        or f'"{key}: ' in steps
    )


def test_quiet_night_answers_check(render_plane: Callable[[Path], None], tmp_path: Path) -> None:
    out = tmp_path / "quiet"
    render_plane(out)
    lines = (out / "image-update.service").read_text(encoding="utf-8").splitlines()
    assert "ExecStartPost=-/usr/libexec/deploy-page --ok %n" in lines
    assert "Environment=DEPLOY_PING_KEY=smoresnet-boot" in lines
    assert "Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml" in lines
    assert "ReadOnlyPaths=-/etc/homelab" in lines


def test_no_poll_queue_drain_or_boot_gate_units(repo_root: Path) -> None:
    rootfs = repo_root / "hosts/edge/boot/rootfs"
    units = rootfs / "usr/lib/systemd/system"
    for relative in (
        "usr/lib/systemd/system/deploy-poll.service",
        "usr/lib/systemd/system/deploy-poll.timer",
        "usr/lib/systemd/system/deploy.path",
        "usr/lib/systemd/system/deploy.service",
        "usr/lib/systemd/system/edge-boot-gate.service",
        "usr/libexec/deploy-poll",
        "usr/libexec/deploy-drain-edge",
        "usr/libexec/edge-boot-gate",
    ):
        assert not (rootfs / relative).exists()
    assert not (units / "deploy-forward.service").exists()
    assert not (units / "deploy-listener.service").exists()
    containerfile = _repo_text(repo_root, "hosts/edge/image/Containerfile")
    assert re.search(r"^[ \t]+deploy-(forward|listener)", containerfile, re.MULTILINE) is None
    assert not (rootfs / "usr/libexec/deploy-receiver.py").exists()
    assert "deploy-receiver" not in containerfile


def test_materia_controller_ships_enabled_and_replaces_edge_sysext(
    repo_root: Path, render_plane: Callable[[Path], None], tmp_path: Path
) -> None:
    service_path = repo_root / "hosts/edge/boot/systemd/gateway-update.service"
    timer_path = repo_root / "hosts/edge/boot/systemd/gateway-update.timer"
    assert service_path.is_file()
    assert timer_path.is_file()
    service = service_path.read_text(encoding="utf-8")
    for needle in (
        "MATERIA_HOSTNAME=smoresnet",
        "MATERIA_GIT__BRANCH=state",
        "MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts",
        "MATERIA_ATTRIBUTES=sops",
        "MATERIA_SOPS__BASE_DIR=secrets",
        "MATERIA_SOPS__VAULTS=vault.yml",
        "SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt",
        "--volume /var/lib/homelab/age:/run/materia-age:ro",
        "OnFailure=deploy-page@%n.service",
        "Requires=podman.socket",
        "ExecStartPre=/usr/bin/bash -c 'test -f /var/lib/materia/source/MANIFEST.toml",
        "--entrypoint /usr/bin/git ghcr.io/stryan/materia:stable clone --branch state https://github.com/smores56/homelab /var/lib/materia/source",
        "--volume /var/lib/materia:/var/lib/materia",
        "ExecStartPre=/usr/bin/touch /var/lib/materia/first-sync.complete",
        "ghcr.io/stryan/materia:stable server",
        "MATERIA_SERVER__UPDATE_INTERVAL=30",
        "MATERIA_SERVER__URL=localhost:6284",
        "MATERIA_SERVER__UPDATE_WEBHOOK=true",
        "Type=simple",
        "Restart=always",
        "RestartSec=15",
        "WantedBy=multi-user.target",
    ):
        assert needle in service
    assert "MATERIA_SOURCE_SUBPATH" not in service
    timer = timer_path.read_text(encoding="utf-8").splitlines()
    assert "Unit=gateway-update-backstop.service" in timer
    assert "OnCalendar=*-*-* 04:30:00 America/New_York" in timer
    backstop = (repo_root / "hosts/edge/boot/systemd/gateway-update-backstop.service").read_text(
        encoding="utf-8"
    )
    assert "ExecStart=/usr/bin/systemctl --no-block restart gateway-update.service" in backstop

    containerfile = _repo_text(repo_root, "hosts/edge/image/Containerfile")
    assert re.search(r"^[ \t]+gateway-update\.service \\$", containerfile, re.MULTILINE)
    assert re.search(r"^[ \t]+gateway-update\.timer \\$", containerfile, re.MULTILINE)
    assert re.search(r"^[ \t]+podman\.socket \\$", containerfile, re.MULTILINE)
    assert "COPY hosts/edge/boot/systemd/ /usr/lib/systemd/system/" in containerfile
    assert "/usr/bin/git clone" not in service
    assert "install caddy copyparty" not in containerfile
    assert "test ! -e /usr/bin/git" in containerfile

    assert not (repo_root / "hosts/edge/boot/sysext").exists()
    for name in (
        "sysext-update.service",
        "sysext-boot.service",
        "sysext-first-boot.service",
        "sysext-update.timer",
    ):
        assert name not in containerfile, name

    tmpfiles = (
        (repo_root / "hosts/edge/boot/rootfs/etc/tmpfiles.d/homelab.conf")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert "d /var/lib/materia 0755 root root -" in tmpfiles
    assert "d /var/lib/materia/scripts 0755 root root -" in tmpfiles
    assert "Z /var/lib/materia/scripts - - - -" in tmpfiles
    assert "d /var/lib/homelab/age 0700 root root -" in tmpfiles


def test_acl_grants_no_port_to_tagged_deploy_node(repo_root: Path) -> None:
    acl = _repo_text(repo_root, "tofu/state/tailscale.tf")
    assert ":8484" not in acl
    assert "tag:deploy" not in acl


def test_no_unit_or_tofu_file_joins_retired_deploy_tag(repo_root: Path) -> None:
    # Root workflow files are owned by the shared platform lane; this test
    # scans the files this unit owns plus the tofu state it depends on.
    needle = "tag:" + "deploy"
    for directory in (repo_root / "hosts/edge", repo_root / "tofu/state"):
        for path in sorted(directory.rglob("*")):
            if "tests" in path.relative_to(directory).parts:
                continue
            if not path.is_file() or path.suffix in {
                ".pyc",
                ".png",
                ".jpg",
                ".ico",
                ".woff2",
            }:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            assert needle not in text, f"{path} still joins the retired deploy tag"


def test_prejoin_window_ships_runs_helper_and_marker_decides(repo_root: Path) -> None:
    rootfs = repo_root / "hosts/edge/boot/rootfs"
    unit = (rootfs / "usr/lib/systemd/system/firewall-prejoin.service").read_text(encoding="utf-8")
    helper = rootfs / "usr/libexec/firewall-prejoin"
    assert helper.is_file()
    assert os.access(helper, os.X_OK)
    assert "ExecStart=/usr/libexec/firewall-prejoin" in unit.splitlines()
    containerfile = _repo_text(repo_root, "hosts/edge/image/Containerfile")
    assert "      firewall-prejoin.service \\" in containerfile
    assert re.search(r"^ConditionPathExists", unit, re.MULTILINE) is None
    firewall = _repo_text(repo_root, "packages/boot/src/homelab/boot/firewall.py")
    assert "/var/lib/homelab/tailscale-enrolled" in firewall
    assert "homelab.boot.cli firewall prejoin" in helper.read_text(encoding="utf-8")


def test_prejoin_helper_opens_and_closes_runtime_ssh_only(repo_root: Path) -> None:
    firewall = _repo_text(repo_root, "packages/boot/src/homelab/boot/firewall.py")
    assert "--add-service=ssh" in firewall
    assert "--remove-service=ssh" in firewall
    assert "--permanent" not in firewall


def test_prejoin_window_is_only_place_22_reaches_public_zone(repo_root: Path) -> None:
    rootfs = repo_root / "hosts/edge/boot/rootfs"
    public = (rootfs / "usr/share/homelab/firewalld/zones/public.xml").read_text(encoding="utf-8")
    tailnet = (rootfs / "usr/share/homelab/firewalld/zones/tailscale.xml").read_text(
        encoding="utf-8"
    )
    assert re.search(r'<service name="ssh"/>|<port port="22"', public) is None
    assert '  <port port="22" protocol="tcp"/>' in tailnet.splitlines()


def test_removed_shell_helpers_are_gone(repo_root: Path) -> None:
    root = repo_root / "hosts" / "edge"
    assert not (root / "state").exists()
    for retired in ("firewall-bind.sh", "firewall-prejoin.sh", "firewall-zones.sh"):
        assert not (root / "boot/rootfs/usr/libexec" / retired).exists(), retired
