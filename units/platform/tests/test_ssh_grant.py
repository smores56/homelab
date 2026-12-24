"""Timed root SSH grant helper and local CLI contracts."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SHELL_HELPER = REPO / "units/platform/state/ssh/ssh-grant-shell"
CLI = REPO / "units/platform/state/ssh/ssh-grant"


def _write_exec(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def test_forced_command_runs_in_bounded_scope(tmp_path: Path) -> None:
    stub = tmp_path / "systemd-run"
    log = tmp_path / "systemd-run.log"
    _write_exec(
        stub,
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >>"{log}"\n'
        'while [ "$#" -gt 0 ] && [ "$1" != -- ]; do shift; done\n'
        "shift\n"
        'exec "$@"\n',
    )
    proc = subprocess.run(
        ["/bin/sh", str(SHELL_HELPER), "15m"],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "SSH_GRANT_SYSTEMD_RUN_BIN": str(stub),
            "SSH_ORIGINAL_COMMAND": "printf 'ran\\n'",
        },
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "ran\n"
    line = log.read_text(encoding="utf-8")
    assert "--scope" in line
    assert "--collect" in line
    assert "-p RuntimeMaxSec=15m" in line
    assert "--unit=ssh-grant-" in line
    assert "/bin/bash -c printf 'ran\\n'" in line


def test_forced_command_rejects_bad_or_zero_ttl(tmp_path: Path) -> None:
    for ttl in ("0", "0s", "00m", "1w", "15m; rm -rf /"):
        proc = subprocess.run(
            ["/bin/sh", str(SHELL_HELPER), ttl],
            capture_output=True,
            text=True,
            env={**os.environ, "SSH_ORIGINAL_COMMAND": "true"},
            check=False,
        )
        assert proc.returncode == 2, ttl
        assert "invalid ttl" in proc.stderr


def test_cli_grant_status_and_revoke(tmp_path: Path) -> None:
    state = tmp_path / "grants"
    key = tmp_path / "key.pub"
    key.write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey owner@example\n")
    stub = tmp_path / "bin"
    stub.mkdir()
    _write_exec(stub / "id", "#!/bin/sh\nprintf '0\\n'\n")
    _write_exec(
        stub / "install",
        "#!/bin/sh\n"
        'while [ "$#" -gt 0 ]; do\n'
        "  case $1 in\n"
        "    -m) mode=$2; shift 2 ;;\n"
        "    -o|-g) shift 2 ;;\n"
        "    -d) shift ;;\n"
        "    *) path=$1; shift ;;\n"
        "  esac\n"
        "done\n"
        'mkdir -p "$path" && chmod "${mode:-0755}" "$path"\n',
    )
    _write_exec(stub / "chown", "#!/bin/sh\nexit 0\n")
    systemctl_log = tmp_path / "systemctl.log"
    _write_exec(
        stub / "systemctl",
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >>"{systemctl_log}"\n'
        "case $1 in\n"
        '  list-units) printf "ssh-grant-root-1.scope loaded active running timed session\\n" ;;\n'
        "esac\n",
    )
    env = {
        **os.environ,
        "PATH": f"{stub}:{os.environ['PATH']}",
        "SSH_GRANT_DIR": str(state),
        "SSH_GRANT_SHELL": "/usr/libexec/ssh-grant-shell",
        "SSH_GRANT_SYSTEMCTL_BIN": str(stub / "systemctl"),
        "SSH_GRANT_SELINUX_ENFORCE": str(tmp_path / "no-selinux-enforce"),
    }
    proc = subprocess.run(
        ["/bin/sh", str(CLI), "grant", "15m", str(key)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    grant = state / "root"
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    assert stat.S_IMODE(grant.stat().st_mode) == 0o600
    line = grant.read_text(encoding="utf-8")
    assert line.startswith('expiry-time="')
    assert ',command="/usr/libexec/ssh-grant-shell 15m" ssh-ed25519 ' in line
    assert "AAAAC3NzaC1lZDI1NTE5AAAAITestKey owner@example" in line

    status = subprocess.run(
        ["/bin/sh", str(CLI), "status"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert status.returncode == 0, status.stderr
    assert "active root grant expires " in status.stdout
    assert "ssh-ed25519" not in status.stdout
    assert "ssh-grant-root-1.scope" in status.stdout

    revoked = subprocess.run(
        ["/bin/sh", str(CLI), "revoke"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert revoked.returncode == 0, revoked.stderr
    assert not grant.exists()
    log = systemctl_log.read_text(encoding="utf-8")
    assert "stop ssh-grant-root-1.scope" in log

    empty = subprocess.run(
        ["/bin/sh", str(CLI), "status"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert empty.returncode == 0
    assert "no active root grant" in empty.stdout


def test_cli_status_reports_expired_grant(tmp_path: Path) -> None:
    state = tmp_path / "grants"
    state.mkdir(mode=0o700)
    (state / "root").write_text(
        'expiry-time="20200101000000Z",command="/usr/libexec/ssh-grant-shell 1m" '
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey owner@example\n",
        encoding="utf-8",
    )
    stub = tmp_path / "bin"
    stub.mkdir()
    _write_exec(stub / "id", "#!/bin/sh\nprintf '0\\n'\n")
    _write_exec(stub / "systemctl", "#!/bin/sh\nexit 0\n")
    env = {
        **os.environ,
        "PATH": f"{stub}:{os.environ['PATH']}",
        "SSH_GRANT_DIR": str(state),
        "SSH_GRANT_SYSTEMCTL_BIN": str(stub / "systemctl"),
        "SSH_GRANT_SELINUX_ENFORCE": str(tmp_path / "no-selinux-enforce"),
    }
    proc = subprocess.run(
        ["/bin/sh", str(CLI), "status"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "expired root grant (20200101000000Z)\n"
    assert "ssh-ed25519" not in proc.stdout


def test_cli_grant_labels_file_ssh_home_t_under_selinux(tmp_path: Path) -> None:
    state = tmp_path / "grants"
    key = tmp_path / "key.pub"
    key.write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey owner@example\n")
    stub = tmp_path / "bin"
    stub.mkdir()
    _write_exec(stub / "id", "#!/bin/sh\nprintf '0\\n'\n")
    _write_exec(
        stub / "install",
        "#!/bin/sh\n"
        'while [ "$#" -gt 0 ]; do\n'
        "  case $1 in\n"
        "    -m) mode=$2; shift 2 ;;\n"
        "    -o|-g) shift 2 ;;\n"
        "    -d) shift ;;\n"
        "    *) path=$1; shift ;;\n"
        "  esac\n"
        "done\n"
        'mkdir -p "$path" && chmod "${mode:-0755}" "$path"\n',
    )
    _write_exec(stub / "chown", "#!/bin/sh\nexit 0\n")
    _write_exec(stub / "systemctl", "#!/bin/sh\nexit 0\n")
    chcon_log = tmp_path / "chcon.log"
    chcon = stub / "chcon"
    _write_exec(
        chcon,
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >>"{chcon_log}"\n'
        'while [ "$#" -gt 0 ]; do case $1 in -t) shift 2 ;; *) break ;; esac; done\n'
        '[ -f "$1" ]\n',
    )
    enforce = tmp_path / "selinux-enforce"
    enforce.write_text("1\n", encoding="utf-8")
    env = {
        **os.environ,
        "PATH": f"{stub}:{os.environ['PATH']}",
        "SSH_GRANT_DIR": str(state),
        "SSH_GRANT_SHELL": "/usr/libexec/ssh-grant-shell",
        "SSH_GRANT_SYSTEMCTL_BIN": str(stub / "systemctl"),
        "SSH_GRANT_SELINUX_ENFORCE": str(enforce),
        "SSH_GRANT_CHCON_BIN": str(chcon),
    }
    proc = subprocess.run(
        ["/bin/sh", str(CLI), "grant", "15m", str(key)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert (state / "root").is_file()
    assert chcon_log.read_text(encoding="utf-8").startswith("-t ssh_home_t ")

    _write_exec(chcon, "#!/bin/sh\nexit 1\n")
    (state / "root").unlink()
    failed = subprocess.run(
        ["/bin/sh", str(CLI), "grant", "15m", str(key)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert failed.returncode != 0
    assert "could not label" in failed.stderr
    assert not (state / "root").exists()


def test_cli_refuses_malformed_key_and_non_root(tmp_path: Path) -> None:
    stub = tmp_path / "bin"
    stub.mkdir()
    _write_exec(stub / "id", "#!/bin/sh\nprintf '0\\n'\n")
    env = {
        **os.environ,
        "PATH": f"{stub}:{os.environ['PATH']}",
        "SSH_GRANT_DIR": str(tmp_path / "grants"),
    }
    bad = tmp_path / "bad.pub"
    for text in (
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITest\nssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITest\n",
        'command="/bin/sh" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITest\n',
        "not a key\n",
    ):
        bad.write_text(text, encoding="utf-8")
        proc = subprocess.run(
            ["/bin/sh", str(CLI), "grant", "5m", str(bad)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert proc.returncode != 0
        assert not (tmp_path / "grants/root").exists()

    _write_exec(stub / "id", "#!/bin/sh\nprintf '1000\\n'\n")
    denied = subprocess.run(
        ["/bin/sh", str(CLI), "status"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert denied.returncode != 0
    assert "must run as root" in denied.stderr


def test_host_images_install_helpers_and_authorize_tmpfs_grants() -> None:
    hosts = (
        ("server", "etc/tmpfiles.d", "etc/ssh/sshd_config.d/05-tailnet-ssh.conf"),
        ("edge", "etc/tmpfiles.d", "etc/ssh/sshd_config.d/05-edge-hardening.conf"),
        ("laptop", "usr/lib/tmpfiles.d", "etc/ssh/sshd_config.d/05-tailnet-ssh.conf"),
    )
    for host, tmpfiles_dir, dropin in hosts:
        container = (REPO / f"units/hosts/{host}/image/Containerfile").read_text(encoding="utf-8")
        assert "COPY units/platform/state/ssh/ssh-grant /usr/libexec/ssh-grant" in container
        assert (
            "COPY units/platform/state/ssh/ssh-grant-shell /usr/libexec/ssh-grant-shell"
            in container
        )
        tmpfiles = (
            REPO / f"units/hosts/{host}/state/rootfs/{tmpfiles_dir}/homelab.conf"
        ).read_text(encoding="utf-8")
        assert "d /run/homelab/ssh-grants 0700 root root -" in tmpfiles
        assert "r! /run/homelab/ssh-grants/root" in tmpfiles
        sshd = (REPO / f"units/hosts/{host}/state/rootfs/{dropin}").read_text(encoding="utf-8")
        assert "/run/homelab/ssh-grants/%u" in sshd
    edge = (
        REPO / "units/hosts/edge/state/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf"
    ).read_text(encoding="utf-8")
    assert (
        "AuthorizedKeysFile /root/.ssh/authorized_keys "
        "/root/.ssh/authorized_keys.d/ignition /run/homelab/ssh-grants/%u" in edge
    )
