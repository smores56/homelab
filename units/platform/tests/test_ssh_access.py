"""Host SSH authorized-keys contract: standing Warpgate keys only."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

HOSTS = (
    (
        "server",
        "etc/tmpfiles.d",
        "etc/ssh/sshd_config.d/05-tailnet-ssh.conf",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u",
    ),
    (
        "edge",
        "etc/tmpfiles.d",
        "etc/ssh/sshd_config.d/05-edge-hardening.conf",
        "AuthorizedKeysFile /root/.ssh/authorized_keys /root/.ssh/authorized_keys.d/ignition",
    ),
    (
        "laptop",
        "usr/lib/tmpfiles.d",
        "etc/ssh/sshd_config.d/05-tailnet-ssh.conf",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate",
    ),
)


def test_host_images_authorize_only_standing_keys_and_install_no_grant_helpers() -> None:
    assert not (REPO / "units/platform/state/ssh/ssh-grant").exists()
    assert not (REPO / "units/platform/state/ssh/ssh-grant-shell").exists()
    for host, tmpfiles_dir, dropin, expected in HOSTS:
        container = (REPO / f"units/hosts/{host}/image/Containerfile").read_text(encoding="utf-8")
        assert "ssh-grant" not in container
        assert "ssh-grants" not in container
        tmpfiles = (
            REPO / f"units/hosts/{host}/state/rootfs/{tmpfiles_dir}/homelab.conf"
        ).read_text(encoding="utf-8")
        assert "ssh-grant" not in tmpfiles
        assert "ssh-grants" not in tmpfiles
        sshd = (REPO / f"units/hosts/{host}/state/rootfs/{dropin}").read_text(encoding="utf-8")
        assert expected in sshd
        assert "ssh-grant" not in sshd
        assert "ssh-grants" not in sshd
