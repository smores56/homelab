"""Server image, boot, ignition, access and host-policy invariants."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.server import ssh_agent_sock
from homelab.server.check import Context
from homelab.tooling.home_layout import home

CF = "units/server/image/Containerfile"


def _text(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def test_containerfile_uses_shared_python_runtime_and_locked_venv(repo_root: Path) -> None:
    text = _text(repo_root, CF)
    required = [
        "ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest",
        "FROM ${PYTHON_BASE_IMAGE} AS python-runtime",
        "uv sync --locked --all-packages --no-dev --no-editable",
        "UV_PROJECT_ENVIRONMENT=/usr/libexec/homelab/venv",
        "--python /opt/homelab-python/current/bin/python3.14",
        "COPY --from=python-runtime /opt/homelab-python /opt/homelab-python",
        "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv",
        "ENV PATH=/usr/libexec/homelab/venv/bin:/opt/homelab-python/current/bin",
        "/usr/libexec/homelab/venv/bin/python -m homelab.platform.render_units",
        "exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli",
    ]
    for needle in required:
        assert needle in text, needle
    assert "/usr/lib/homelab/tooling-src" not in text
    assert "PYTHONPATH=" not in text
    assert "hosts/server" not in text
    assert "apps/materia" not in text
    assert not re.search(r"\b(?:dnf5?|apt-get).*install[^\n]*\bpython3\b", text)


def test_containerfile_retains_image_guards_and_helpers(repo_root: Path) -> None:
    text = _text(repo_root, CF)
    needles = [
        "ARG BASE_DIGEST",
        'org.opencontainers.image.base.name="${BASE_IMAGE}"',
        'org.opencontainers.image.base.digest="${BASE_DIGEST}"',
        "BASE_IMAGE must be a stream tag, not :latest",
        "BASE_IMAGE must be a stream tag, not a digest",
        "AS sudo-build",
        "rev-parse HEAD^{commit}",
        "cargo build --release --locked",
        "test -f /usr/lib64/security/libpam_rssh.so",
        "! test -f /usr/lib64/security/pam_oath.so",
        "rm -f /etc/sudoers.d/coreos-sudo-group",
        "visudo -cf /etc/sudoers.d/10-human-gate",
        "sshd -t -o HostKey=",
        "semodule -N -X 400 -i /usr/share/selinux/homelab/homelab.cil",
        "semodule -N --refresh",
        "install -m 0644 /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg /usr/share/homelab/boot-counter.cfg",
        "rm -f /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg",
        "bootc-fetch-apply-updates.timer",
        "--set-default-zone=drop",
        'install -m 0755 "$f" "/usr/libexec/$(basename "${f%.sh}")"',
        "COPY units/server/state/rootfs/ /",
        "COPY units/server/state/systemd/ /usr/lib/systemd/system/",
    ]
    for needle in needles:
        assert needle in text, needle
    assert "systemctl enable" in text
    assert "image-update.timer" in text
    assert "zfs-ready@raw-files.service" in text
    assert "greenboot-set-rollback-trigger.service" in text
    assert "boot-counter-arm.service" in text


def test_containerfile_copy_sources_exist(repo_root: Path) -> None:
    context = Context(repo_root)
    missing = [
        source for source in context.copy_sources() if not context.copy_source_exists(source)
    ]
    assert missing == []


def test_no_old_paths_in_server_state_or_image(repo_root: Path) -> None:
    offenders: list[str] = []
    for relative in ("units/server/image", "units/server/state"):
        root = repo_root / relative
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if "hosts/server" in text or "apps/materia" in text:
                offenders.append(str(path.relative_to(repo_root)))
    assert offenders == []


def test_materia_controller_subpath_and_environment(repo_root: Path) -> None:
    unit = _text(repo_root, "units/server/state/systemd/materia-update.service")
    assert "--env MATERIA_SOURCE_SUBPATH=units/materia/state" in unit
    assert "--env MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts" in unit
    assert "--env MATERIA_ATTRIBUTES=sops" in unit
    assert "--env MATERIA_SOPS__BASE_DIR=secrets" in unit
    assert "--env MATERIA_SOPS__VAULTS=vault.yml" in unit
    assert "ExecStart=/usr/bin/env podman run" in unit
    assert "--env MATERIA_SOURCE__KIND=git" in unit
    assert "--env MATERIA_ROLLBACK__KIND=service" in unit


def test_state_scripts_are_thin_venv_shims(repo_root: Path) -> None:
    expected = {
        "boot-counter.sh": "boot-counter-install",
        "access-bootstrap.sh": "access-bootstrap",
        "update-restart.sh": "update-restart",
    }
    for name, command in expected.items():
        path = repo_root / "units/server/state/scripts" / name
        text = path.read_text(encoding="utf-8")
        assert path.stat().st_mode & 0o111
        assert text.startswith("#!/bin/sh\n")
        assert (
            f'exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli {command} "$@"'
            in text
        )
        assert "PYTHONPATH" not in text
        assert len(text.splitlines()) <= 4


def test_ssh_agent_sock_shim_and_module(repo_root: Path) -> None:
    shim = repo_root / "units/server/state/rootfs/usr/libexec/ssh-agent-sock"
    text = shim.read_text(encoding="utf-8")
    assert shim.stat().st_mode & 0o111
    assert text.splitlines() == [
        "#!/bin/sh",
        "# Thin shim: the forwarded-agent publisher lives in homelab.server.ssh_agent_sock.",
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.server.ssh_agent_sock "$@"',
    ]
    service = _text(
        repo_root, "units/server/state/rootfs/usr/lib/systemd/user/ssh-agent-sock.service"
    )
    path_unit = _text(
        repo_root, "units/server/state/rootfs/usr/lib/systemd/user/ssh-agent-sock.path"
    )
    assert "Environment=AGENT_DIR=%h/.ssh/agent" in service
    assert "PathChanged=%h/.ssh/agent" in path_unit
    assert "XDG_RUNTIME_DIR" in (
        repo_root / "units/server/src/homelab/server/ssh_agent_sock.py"
    ).read_text(encoding="utf-8")


def test_ssh_agent_sock_publishes_first_live_forwarded_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_dir = tmp_path / "agent"
    runtime_dir = tmp_path / "runtime"
    agent_dir.mkdir()
    runtime_dir.mkdir()
    (agent_dir / "s.a").write_text("", encoding="utf-8")
    (agent_dir / "s.b").write_text("", encoding="utf-8")
    (agent_dir / "other").write_text("", encoding="utf-8")
    live = {"s.a": False, "s.b": True}
    monkeypatch.setattr(
        ssh_agent_sock,
        "_answers",
        lambda path: live.get(Path(path).name, False),
    )
    link = runtime_dir / "agent-forwarded"
    link.symlink_to(tmp_path / "stale")
    ssh_agent_sock.publish(agent_dir, runtime_dir)
    assert link.is_symlink()
    assert link.resolve() == (agent_dir / "s.b").resolve()
    live["s.b"] = False
    ssh_agent_sock.publish(agent_dir, runtime_dir)
    assert not link.exists() and not link.is_symlink()


def test_ssh_agent_sock_probes_with_ssh_add_liveness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_dir = tmp_path / "agent"
    agent_dir.mkdir()
    (agent_dir / "s.dead").write_text("", encoding="utf-8")
    (agent_dir / "s.live").write_text("", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ssh-add"
    fake.write_text(
        '#!/bin/sh\ncase "$SSH_AUTH_SOCK" in\n  *s.dead) exit 2 ;;\n  *) exit 0 ;;\nesac\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(ssh_agent_sock, "Path", Path)
    assert not ssh_agent_sock._answers(str(agent_dir / "s.dead"))
    assert ssh_agent_sock._answers(str(agent_dir / "s.live"))


def test_ssh_agent_sock_main_requires_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("AGENT_DIR", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    assert ssh_agent_sock.main([]) == 1
    assert "AGENT_DIR" in capsys.readouterr().err
    monkeypatch.setenv("AGENT_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert ssh_agent_sock.main([]) == 0


def test_ignition_boundary_and_data_formatting(repo_root: Path) -> None:
    ignition = _text(repo_root, "units/server/state/ignition/smortress.bu")
    assert ignition.count("@DERIVED_IMAGE@") >= 2
    assert "ostree-unverified-registry:@DERIVED_IMAGE@" in ignition
    assert "ostree-image-signed:docker://@DERIVED_IMAGE@" in ignition
    assert "threshold: 2" in ignition
    assert "tpm2: true" in ignition
    assert "url: '@TANG_URL@'" in ignition
    assert "thumbprint: '@TANG_THUMBPRINT@'" in ignition
    assert "label: luks-root" in ignition
    assert "- label: luks-data" in ignition
    for forbidden in (
        "key_file:",
        "ROOT_RECOVERY_PASSPHRASE",
        "DATA_RECOVERY_PASSPHRASE",
        "device: /dev/disk/by-partlabel/luks-data",
        "git clone",
        "git pull",
    ):
        assert forbidden not in ignition
    assert "/etc/containers/policy.json" in ignition
    assert "/etc/ucore-autorebase" in ignition
    assert re.search(r"^\s*size_mib: 307200$", ignition, re.MULTILINE)
    assert re.search(r"^\s*resize: true$", ignition, re.MULTILINE)
    assert re.search(r"^\s*size_mib: 0$", ignition, re.MULTILINE)
    assert not re.search(r"^\s*- name: data$", ignition, re.MULTILINE)
    assert "@SMORES_PASSWORD_HASH@" in ignition
    assert "home_dir: '@SMORES_HOME@'" in ignition
    passwd_users = ignition.split("passwd:", 1)[1].split("storage:", 1)[0]
    assert home("smores") not in passwd_users
    # Negative fixture: the template must not bake in the installer default.
    assert "/home/smores" not in passwd_users
    renderer = _text(repo_root, "units/tooling/src/homelab/tooling/render_ignition.py")
    assert renderer.count('"--decrypt"') == 1
    assert "units/secrets/state/boot.json" in renderer
    for stale in (
        "root-recovery-passphrase",
        "data-recovery-passphrase",
        "@ROOT_RECOVERY_PASSPHRASE@",
        "@DATA_RECOVERY_PASSPHRASE@",
    ):
        assert stale not in renderer

    storage_luks = _text(repo_root, "units/tooling/src/homelab/tooling/storage_luks.py")
    assert '"luksFormat"' in storage_luks
    assert "os.urandom(64)" in storage_luks
    assert "x-initrd.attach" not in storage_luks
    assert "luks,discard,nofail" in storage_luks
    data_init = _text(repo_root, "units/server/state/systemd/data-init.service")
    assert "ExecStart=/usr/libexec/init-data-luks" in data_init
    assert "Before=zpool.service" in data_init
    zpool = _text(repo_root, "units/server/state/systemd/zpool.service")
    assert "Requires=data-init.service" in zpool
    assert "After=systemd-cryptsetup@data.service" in zpool


def test_sshd_pam_sudoers_and_firewall_policy(repo_root: Path) -> None:
    dropin = _text(repo_root, "units/server/state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf")
    directive_lines = [
        line.strip()
        for line in dropin.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    directives = "\n".join(directive_lines)
    for expected in (
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/smores",
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin no",
        "AllowUsers smores",
        "AllowTcpForwarding no",
        "AllowStreamLocalForwarding no",
        "AllowAgentForwarding yes",
        "PermitUserRC no",
        "MaxAuthTries 10",
        "LoginGraceTime 60",
        "AcceptEnv LANG LC_*",
    ):
        assert expected in directives
    assert "ListenAddress" not in directives
    assert "PasswordAuthentication yes" not in directives
    assert "verify-required" not in directives
    assert "touch-required" not in directives
    assert "/var/lib/homelab" not in directives
    assert directive_lines[-2:] == [
        "Match Address 127.0.0.1,::1",
        "PasswordAuthentication no",
    ]

    pam = _text(repo_root, "units/server/state/rootfs/etc/pam.d/sudo")
    rows = [
        re.sub(r"\s+", " ", line).strip()
        for line in pam.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert rows == [
        "auth required pam_faillock.so preauth deny=5 unlock_time=300",
        "auth [success=2 default=ignore] libpam_rssh.so auth_key_file=/etc/ssh/sudo_authorized_keys cue",
        "auth [success=1 default=ignore] pam_unix.so try_first_pass",
        "auth [default=die] pam_faillock.so authfail deny=5 unlock_time=300",
        "auth sufficient pam_faillock.so authsucc deny=5 unlock_time=300",
        "account include system-auth",
        "password include system-auth",
        "session optional pam_keyinit.so revoke",
        "session required pam_limits.so",
        "session include system-auth",
    ]
    sudoers = (
        _text(repo_root, "units/platform/state/sudoers/10-human-gate"),
        _text(repo_root, "units/platform/state/sudoers/11-agent-socket"),
    )
    defaults = [
        line for content in sudoers for line in content.splitlines() if line.startswith("Defaults ")
    ]
    assert defaults == [
        "Defaults timestamp_timeout=30",
        "Defaults timestamp_type=tty",
        "Defaults log_subcmds",
        'Defaults env_keep += "SSH_AUTH_SOCK"',
    ]
    zone = _text(repo_root, "units/server/state/rootfs/etc/firewalld/zones/tailscale.xml")
    assert '<interface name="tailscale0"/>' in zone
    assert '<service name="ssh"/>' in zone
    assert re.findall(r'<port port="[0-9]+" protocol="[a-z]+"/>', zone) == [
        '<port port="22000" protocol="tcp"/>',
        '<port port="22000" protocol="udp"/>',
    ]


def test_tmpfiles_watchdog_and_boot_verdict(repo_root: Path) -> None:
    tmpfiles = _text(repo_root, "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    for expected in (
        "d /var/lib/homelab 0711 root root -",
        "d /var/lib/materia/scripts 0755 root root -",
        "Z /var/lib/materia/scripts - - - -",
        f"d {home('agent')} 0700 agent agent -",
        "f /var/lib/systemd/linger/agent 0644 root root -",
        "f /var/lib/systemd/linger/smores 0644 root root -",
        "L /etc/systemd/user/timers.target.wants/agent-image-update.timer",
        "d /var/lib/cache/zot 0750 root root -",
        "d /var/lib/cache/mbx-cache 0750 65532 65532 -",
        "d /var/lib/cache/mbx-cache/blobs 0750 65532 65532 aA:30d -",
    ):
        assert expected in tmpfiles
    assert "/var/lib/homelab/sudo" not in tmpfiles
    assert "systemd/user" not in tmpfiles or "zellij-" not in tmpfiles
    assert not (repo_root / "units/server/state/rootfs/etc/sysctl.d/10-panic.conf").exists()
    watchdog = _text(
        repo_root,
        "units/server/state/rootfs/etc/systemd/system.conf.d/10-watchdog.conf",
    )
    assert "RuntimeWatchdogSec=1min" in watchdog
    assert not (repo_root / "units/server/state/rootfs/usr/lib/bootupd").exists()

    green = [
        line.strip()
        for line in _text(
            repo_root, "units/server/state/rootfs/usr/share/homelab/greenboot-units.txt"
        ).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    deploy = [
        line.strip()
        for line in _text(
            repo_root, "units/server/state/rootfs/usr/share/homelab/deploy-units.txt"
        ).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert set(green) <= set(deploy)
    assert set(deploy) - set(green) == {
        "sops-decrypt.service",
        "crypttab-fix.service",
        "data-init.service",
        "zpool.service",
        "zfs-ready@state.service",
        "user-password.service",
    }
    assert "zfs-ready@state-apps" not in deploy
    assert "image-update.timer" not in deploy
    assert "sops-decrypt.service" in deploy
    assert "zpool.service" in deploy
    budget = re.search(
        r"GREENBOOT_SERVER_BUDGET:-([0-9]+)",
        _text(
            repo_root,
            "units/platform/state/greenboot/assertions.d/server/10-health.sh",
        ),
    )
    timeout = re.search(
        r"TimeoutStartSec=([0-9]+)",
        _text(
            repo_root,
            "units/server/state/systemd/greenboot-healthcheck.service.d/10-timeout.conf",
        ),
    )
    assert budget and timeout and int(budget.group(1)) < int(timeout.group(1))


def test_no_wildcard_listener_in_server_state(repo_root: Path) -> None:
    for relative in ("units/server/state/systemd", "units/server/state/rootfs"):
        for path in sorted((repo_root / relative).rglob("*")):
            if not path.is_file():
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                continue
            for line in lines:
                if not re.search(r"\b0\.0\.0\.0\b|\[::\]", line):
                    continue
                assert "PublishPort=127.0.0.1" in line


def test_image_enables_and_verifies_deploy_triggers(repo_root: Path) -> None:
    containerfile = _text(repo_root, "units/server/image/Containerfile")
    assert re.search(r"^\s+image-update\.timer\s+\\$", containerfile, re.MULTILINE)
    assert "test -e /etc/systemd/system/timers.target.wants/image-update.timer" in containerfile
    assert (
        "test -e /etc/systemd/system/ostree-finalize-staged.service.requires/greenboot-set-rollback-trigger.service"
        in containerfile
    )


def test_syncthing_gui_proxy_is_loopback_only_with_host_rewrite(
    repo_root: Path,
) -> None:
    caddyfile = _text(
        repo_root,
        "units/server/state/rootfs/usr/share/homelab/syncthing-gui.Caddyfile",
    )
    assert "http://:8385" in caddyfile
    assert "bind 127.0.0.1" in caddyfile
    assert "reverse_proxy 127.0.0.1:8384" in caddyfile
    assert "header_up Host 127.0.0.1:8384" in caddyfile
    assert "admin off" in caddyfile
    assert "auto_https off" in caddyfile
    service = _text(
        repo_root,
        "units/materia/state/components/syncthing/syncthing-gui-proxy.service",
    )
    assert (
        "ExecStartPre=/usr/bin/caddy validate --config /usr/share/homelab/syncthing-gui.Caddyfile --adapter caddyfile"
        in service
    )
    assert (
        "ExecStart=/usr/bin/caddy run --config /usr/share/homelab/syncthing-gui.Caddyfile --adapter caddyfile"
        in service
    )
    assert "User=caddy" in service
    assert "CapabilityBoundingSet=" in service
    serve = _text(
        repo_root,
        "units/materia/state/components/host-jobs/tailscale-serve.sh",
    )
    assert "http://127.0.0.1:8385" in serve
    assert "http://127.0.0.1:8384" not in serve


def test_ignition_render_check_and_no_secret_placeholders(
    repo_root: Path, tooling_env: dict[str, str], tmp_path: Path
) -> None:
    if shutil.which("butane") is None:
        pytest.skip("butane is not installed")
    for extra in (["--synthetic", "--check"], ["--synthetic", "--stock", "--check"]):
        completed = subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "render-ignition", *extra],
            cwd=repo_root,
            env=tooling_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
    output = tmp_path / "smortress.ign"
    rendered = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "render-ignition",
            "--synthetic",
            "--output",
            str(output),
        ],
        cwd=repo_root,
        env=tooling_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    text = output.read_text(encoding="utf-8")
    for secret in (
        "@ROOT_RECOVERY_PASSPHRASE@",
        "@DATA_RECOVERY_PASSPHRASE@",
        "@SMORES_PASSWORD_HASH@",
        "@SMORES_HOME@",
        "key_file:",
    ):
        assert secret not in text
    assert "luks-root" in text
    assert "tpm2" in text
    users = json.loads(text)["passwd"]["users"]
    smores = next(user for user in users if user.get("name") == "smores")
    assert smores["homeDir"] == home("smores")


def test_runbook_documents_owner_home_render_and_live_layout(repo_root: Path) -> None:
    runbook = _text(repo_root, "units/server/runbook.md")
    owner_home = home("smores")
    assert """jq -r '.passwd.users[] | select(.name == "smores") | .homeDir'""" in runbook
    assert "home-layout path smores" in runbook
    assert owner_home in runbook
    assert "homelab-tooling home-layout check smores agent assistant" in runbook
    assert f"sudo usermod --home {owner_home} smores" in runbook
    assert re.search(r"\busermod\b[^\n]*\s(?:-m|--move-home)(?=\s|$)", runbook) is None
    assert "getent passwd smores | cut -d: -f6" in runbook
    assert 'echo "$HOME"' in runbook
    assert "systemctl --user show-environment | grep '^HOME='" in runbook
    assert "sudo systemctl reboot" in runbook
    assert "mise bootstrap --prune-dotfiles --yes" in runbook
    assert "find \"$HOME\" -type l -lname '/home/smores/*' -print" in runbook
    assert "No boot-time unit mutates accounts." in runbook


def test_native_principal_home_declarations_match_shared_layout(repo_root: Path) -> None:
    assert f'u agent 968:968 "Coding agent" {home("agent")} /usr/sbin/nologin' in _text(
        repo_root, "units/server/state/rootfs/etc/sysusers.d/agent.conf"
    )
    assert (
        f'u assistant 967:967 "Personal assistant" {home("assistant")} /usr/sbin/nologin'
        in _text(repo_root, "units/server/state/rootfs/etc/sysusers.d/assistant.conf")
    )
    tmpfiles = _text(repo_root, "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert f"d {home('agent')} 0700 agent agent -" in tmpfiles
    assert f"d {home('assistant')} 0750 assistant smores -" in tmpfiles
