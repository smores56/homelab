"""Broad behavior and unit-tree invariants for the laptop host unit."""

from __future__ import annotations

import ast
import os
import re
import stat
import tomllib
from pathlib import Path

from homelab.laptop.check import directives, has_line, parse_shell_env

UNIT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (UNIT / rel).read_text(encoding="utf-8")


def _env(rel: str) -> dict[str, str]:
    parsed = parse_shell_env(_read(rel))
    assert parsed is not None, rel
    return parsed


def _copied_rows() -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for line in _read("state/sysext/payload.tsv").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("\t")
        assert len(fields) == 2, line
        rows.append((fields[0], fields[1]))
    return rows


def test_unit_metadata_and_workspace_contract() -> None:
    unit = tomllib.loads(_read("unit.toml"))
    assert unit == {"kind": "host", "scope": "machine", "role": "laptop"}

    project = tomllib.loads(_read("pyproject.toml"))
    assert project["project"]["name"] == "homelab-laptop"
    assert project["project"]["requires-python"] == ">=3.14"
    assert set(project["project"]["dependencies"]) == {"homelab-platform", "homelab-tooling"}
    assert project["dependency-groups"]["dev"] == ["homelab-core"]
    backend = project["tool"]["uv"]["build-backend"]
    assert backend == {"module-name": "homelab.laptop", "namespace": True}

    mise = tomllib.loads(_read("mise.toml"))
    test_task = mise["tasks"]["test"]
    assert test_task["description"]
    assert "../../../.github/workflows/publish-sysext.yml" in test_task["sources"]
    assert "../../../.github/workflows/publish-laptop-sysext.yml" in test_task["sources"]
    assert "../../../.github/workflows/publish-bootc.yml" in test_task["sources"]

    package = UNIT / "src/homelab/laptop"
    assert (package / "__init__.py").is_file()
    assert any((UNIT / "tests").glob("test_*.py"))
    allowed_cross_unit = {"homelab.platform", "homelab.tooling"}
    for path in sorted(package.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module]
            for module in modules:
                if not module.startswith("homelab."):
                    continue
                owner = ".".join(module.split(".")[:2])
                assert owner == "homelab.laptop" or owner in allowed_cross_unit, (
                    path,
                    module,
                )


def test_containerfile_consumes_shared_python_base_and_builds_workspace_venv() -> None:
    text = _read("image/Containerfile")
    lines = text.splitlines()
    assert "PYTHON_BASE_IMAGE" in text
    assert "python-base" in text
    assert has_line(
        text,
        "ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest",
    )
    froms = [line for line in lines if line.startswith("FROM ")]
    assert froms == [
        "FROM ${PYTHON_BASE_IMAGE} AS python-runtime",
        "FROM ${BASE_IMAGE}",
    ]
    assert "uv sync --frozen --package homelab-laptop --no-dev --no-editable" in text
    assert "UV_PROJECT_ENVIRONMENT=/usr/libexec/homelab/venv" in text
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python" in text
    )
    assert "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv" in text
    assert re.search(
        r"^ENV PATH=.*usr/libexec/homelab/venv/bin.*usr/libexec/homelab/python/current/bin",
        text,
        re.MULTILINE,
    )
    assert "/usr/lib/homelab/tooling-src" not in text
    assert "PYTHONPATH=" not in text
    assert (
        "COPY units/hosts/laptop/state/sysext/packages.txt /run/build/packages.txt" in text
        and "COPY units/hosts/laptop/state/rootfs/ /" in text
        and "COPY units/hosts/laptop/state/scripts/sysext-update.sh /usr/libexec/sysext-update"
        in text
    )
    assert "/usr/libexec/homelab/venv/bin/python /run/build/units/render_units.py" in text
    assert "test -x /usr/libexec/homelab/venv/bin/python" in text
    assert "test -x /usr/bin/homelab-tooling" in text
    assert "import homelab.laptop.check, homelab.platform.render_units, homelab.tooling.cli" in text
    assert "bootc container lint" in text
    assert not re.search(r"(^|[^/-])dnf\s", text, re.MULTILINE)
    assert not re.search(r"curl .*\|\s*(ba)?sh", text)
    # Build assertions preserved from the shell-documented image contract.
    assert "test -x /usr/bin/start-session" in text
    assert "test -x /usr/bin/notify-send" in text
    assert "test -x /usr/bin/systemd-dissect" in text
    assert "test -x /usr/libexec/sysext-update" in text
    assert "test -x /usr/bin/dbus-update-activation-environment" in text
    assert "test ! -e /usr/bin/kitty" in text
    assert "test ! -e /usr/bin/niri" in text
    assert "test ! -e /usr/bin/niri-session" in text
    assert "test ! -e /usr/bin/1password" in text
    assert "test ! -e /opt/1Password" in text
    assert "test -x /usr/bin/flatpak" in text
    assert "test -x /usr/bin/wl-copy" in text
    assert "test -x /usr/bin/wl-paste" in text
    assert "test -x /usr/bin/xwayland-satellite" in text
    assert "test -x /usr/bin/Xwayland" in text
    assert "test -f /usr/lib64/libwlroots-0.20.so" in text
    assert "test -f /usr/lib64/dri/iHD_drv_video.so" in text
    assert "test -f /usr/lib64/libva.so.2" in text
    assert "test -f /usr/lib64/libspeechd.so.2" in text
    assert "test -f /usr/lib64/libgtk4-layer-shell.so.0" in text
    assert "test -f /usr/lib64/libfuse.so.2" in text
    assert "test -f /usr/lib64/security/pam_u2f.so" in text
    assert "systemctl set-default graphical.target" in text
    assert "systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer" in text
    assert "flatpak-system-helper.service" in text
    assert "rm -f /usr/share/polkit-1/rules.d/org.freedesktop.Flatpak.rules" in text


def test_base_tag_pins_and_extension_pins_stay_separate() -> None:
    pins = _env("state/pins.env")
    assert pins["FEDORA_VERSION"] == "45"
    assert pins["BASE_IMAGE"] == "quay.io/fedora/fedora-bootc:45"
    assert "@sha256:" not in pins["BASE_IMAGE"]
    assert not pins["BASE_IMAGE"].endswith(":latest")
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", pins["NYM_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", pins["NYM_SHA256_AMD64"])
    assert re.fullmatch(r"[0-9a-f]{64}", pins["NYM_SHA256_ARM64"])
    assert re.fullmatch(r"1\.(10[6-9]|[2-9][0-9])\.[0-9]+", pins["TAILSCALE_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", pins["TAILSCALE_SHA256_AMD64"])
    for forbidden in ("IMAGE_REPO=", "COSIGN_", "ZELLIJ_", "ONEPASSWORD_", "ZEN_"):
        assert forbidden not in _read("state/pins.env")

    zellij = _env("state/sysext/zellij.env")
    assert zellij["ZELLIJ_ASSET"] == "zellij-x86_64-unknown-linux-gnu"
    assert "musl" not in _read("state/sysext/zellij.env")
    assert zellij["ZELLIJ_TAG"].startswith("v")

    onepassword = _env("state/sysext/1password.env")
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", onepassword["ONEPASSWORD_VERSION"])
    assert onepassword["ONEPASSWORD_RPM_URL"].endswith(".x86_64.rpm")
    assert (
        f"1password-{onepassword['ONEPASSWORD_VERSION']}.x86_64.rpm"
        in onepassword["ONEPASSWORD_RPM_URL"]
    )
    assert re.fullmatch(r"[0-9a-f]{64}", onepassword["ONEPASSWORD_SHA256_AMD64"])
    assert onepassword["ONEPASSWORD_KEY_URL"].endswith(".asc")

    zen = _env("state/sysext/zen.env")
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[a-z]?", zen["ZEN_VERSION"])
    assert zen["ZEN_URL"] == (
        "https://github.com/zen-browser/desktop/releases/download/"
        f"{zen['ZEN_VERSION']}/zen.linux-x86_64.tar.xz"
    )
    assert re.fullmatch(r"[0-9a-f]{64}", zen["ZEN_SHA256_AMD64"])


def test_nyvpn_vendoring_and_hardened_unit() -> None:
    containerfile = _read("image/Containerfile")
    assert "nym-vpn-core-v${NYM_VERSION}_linux_${arch}.tar.gz" in containerfile
    assert "sha256sum -c -" in containerfile
    assert "aarch64)" in containerfile
    assert "--location" in containerfile
    assert "--strip-components=1" in containerfile
    assert (
        "install -m 0755 /tmp/nym/nym-vpnd /tmp/nym/nym-vpnc "
        "/tmp/nym/nym-socks5-proxy /usr/bin/" in containerfile
    )
    assert "vendor-manifest" in containerfile
    assert "nym-vpnd.service" in containerfile
    unit = _read("state/rootfs/usr/lib/systemd/system/nym-vpnd.service")
    for expected in (
        "ExecStart=/usr/bin/nym-vpnd run-as-service",
        "NoNewPrivileges=true",
        "ProtectSystem=strict",
        "StateDirectory=nym-vpnd",
        "LimitCORE=0",
        "WantedBy=multi-user.target",
    ):
        assert expected in unit.splitlines()
    assert re.search(r"^After=.*systemd-resolved\.service", unit, re.MULTILINE)
    assert re.search(r"^Wants=.*systemd-resolved\.service", unit, re.MULTILINE)
    assert "NYM_DNS_MODULE" not in unit
    assert "nft delete table inet nym" in unit
    policy = _read("state/rootfs/usr/share/polkit-1/actions/com.nymvpn.vpnd.unix-access.policy")
    assert "com.nymvpn.vpnd.unix-access" in policy
    assert "<allow_active>auth_admin</allow_active>" in policy
    assert "auth_self" not in policy
    sysusers = list((UNIT / "state/rootfs/usr/lib/sysusers.d").glob("*.conf"))
    assert not any(
        re.search(r"^g\s+nym-vpn", path.read_text(encoding="utf-8"), re.MULTILINE)
        for path in sysusers
    )


def test_pam_stacks_sudoers_gate_and_fido2_mapping() -> None:
    sudo = _read("state/rootfs/etc/pam.d/sudo")
    expected_sudo = [
        "auth required                   pam_faillock.so preauth deny=5 unlock_time=300",
        (
            "auth [success=2 default=ignore] pam_u2f.so authfile=/etc/u2f_mappings "
            "cue userpresence=1 pinverification=0"
        ),
        "auth [success=1 default=ignore] pam_unix.so try_first_pass",
        "auth [default=die]              pam_faillock.so authfail deny=5 unlock_time=300",
        "auth sufficient                 pam_faillock.so authsucc deny=5 unlock_time=300",
        "account    include system-auth",
        "password   include system-auth",
        "session    optional pam_keyinit.so revoke",
        "session    required  pam_limits.so",
        "session    include system-auth",
    ]
    assert directives(sudo) == expected_sudo
    assert "pinverification=0" in sudo
    assert "pinverification=1" not in sudo
    assert "nouserok" not in "\n".join(directives(sudo))
    assert not re.search(r"pam_permit|pam_userdb|sudopin|pam_oath", sudo)

    login = _read("state/rootfs/etc/pam.d/login")
    assert len(re.findall(r"pam_u2f\.so", login)) == 1
    assert re.search(
        r"^auth +sufficient +pam_u2f\.so authfile=/etc/u2f_mappings "
        r"cue userpresence=1 pinverification=1$",
        login,
        re.MULTILINE,
    )
    for expected in (
        "account    required     pam_nologin.so",
        "password   include      system-auth",
        "session    required     pam_selinux.so open",
        "session    required     pam_namespace.so",
        "-session   optional     pam_ck_connector.so",
    ):
        assert expected in login.splitlines()

    polkit = _read("state/rootfs/etc/pam.d/polkit-1")
    assert len(re.findall(r"pam_u2f\.so", polkit)) == 1
    assert re.search(
        r"^auth +sufficient +pam_u2f\.so authfile=/etc/u2f_mappings "
        r"cue userpresence=1 pinverification=0$",
        polkit,
        re.MULTILINE,
    )
    lines = polkit.splitlines()
    u2f_line = next(i for i, line in enumerate(lines, 1) if "pam_u2f.so" in line)
    include_line = next(
        i for i, line in enumerate(lines, 1) if re.match(r"^auth +include +system-auth$", line)
    )
    assert u2f_line < include_line
    assert not (UNIT / "state/rootfs/etc/pam.d/greetd").exists()
    assert not (UNIT / "state/rootfs/etc/pam.d/greetd-greeter").exists()

    mapping_path = UNIT / "state/rootfs/etc/u2f_mappings"
    mapping_text = mapping_path.read_text(encoding="utf-8")
    mapping_lines = mapping_text.splitlines()
    assert len(mapping_lines) == 1
    assert mapping_lines[0].startswith("smores:")
    assert "+pin" not in mapping_text
    credentials = mapping_lines[0].removeprefix("smores:").split(":")
    credential = re.compile(r"^[A-Za-z0-9_+/=-]{20,},[A-Za-z0-9_+/=-]{40,}(,[A-Za-z0-9_+-]*){0,3}$")
    assert len(credentials) >= 2
    assert all(credential.fullmatch(item) for item in credentials)
    assert not (stat.S_IMODE(mapping_path.stat().st_mode) & 0o022)

    containerfile = _read("image/Containerfile")
    assert "chmod 0440 /etc/sudoers.d/10-human-gate" in containerfile
    assert "visudo -c" in containerfile
    assert "grep -rqE '^[^#]*NOPASSWD' /etc/sudoers /etc/sudoers.d" in containerfile
    assert "chmod 0440 /etc/sudoers.d/10-human-gate /etc/sudoers.d/20-sops-env" in containerfile
    assert "stat -c %U:%G /etc/u2f_mappings" in containerfile
    assert "! grep -qF '+pin' /etc/u2f_mappings" in containerfile
    assert not re.search(r"^ +(pcsc-lite|pcscd|opensc) ", containerfile, re.MULTILINE)
    # The only NOPASSWD mention in shipped unit files is the build refusal itself.
    shipped = [
        UNIT / "image/Containerfile",
        UNIT / "state/pins.env",
        *sorted((UNIT / "state/rootfs").rglob("*")),
    ]
    nopasswd = [
        path
        for path in shipped
        if path.is_file()
        and any(
            "NOPASSWD" in line and "NOPASSWD' /etc/sudoers" not in line
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()
        )
    ]
    assert nopasswd == []


def test_display_session_and_login_contract() -> None:
    config_link = UNIT / "state/rootfs/etc/umbriel/config.toml"
    assert config_link.is_symlink()
    assert os.readlink(config_link) == "/usr/share/umbriel/config.toml"
    assert (UNIT / "state/sysext/usr/share/umbriel/config.toml").is_file()
    assert not (UNIT / "state/sysext/usr/share/umbriel/config.toml").is_symlink()

    greetd = _read("state/rootfs/etc/greetd/config.toml")
    assert "[initial_session]" in greetd.splitlines()
    assert "[default_session]" in greetd.splitlines()
    assert greetd.splitlines().count('user = "smores"') == 2
    assert greetd.splitlines().count('command = "start-session"') == 2
    assert "agreety" not in greetd
    assert not (UNIT / "state/rootfs/usr/lib/sysusers.d/greeter.conf").exists()

    config = _read("state/sysext/usr/share/umbriel/config.toml")
    assert 'autostart = ["noctalia"]' in config
    assert "/usr/bin/1password --silent" not in config
    for binding in (
        "spawn zellij terminal -c main",
        "spawn zen",
        "spawn luciole",
        "spawn /usr/bin/1password --quick-access",
    ):
        assert binding in config
    assert "wezterm" not in config

    probe_unit = _read("state/rootfs/usr/lib/systemd/system/dp-edid-reprobe.service")
    for expected in (
        "ExecStart=/usr/libexec/dp-edid-reprobe",
        "Type=oneshot",
        "Before=greetd.service",
        "WantedBy=graphical.target",
    ):
        assert expected in probe_unit.splitlines()
    assert not re.search(r"^[A-Za-z]+=.*systemd-udev-settle", probe_unit, re.MULTILINE)
    dropin = _read("state/rootfs/usr/lib/systemd/system/greetd.service.d/10-dp-edid-reprobe.conf")
    assert "Wants=dp-edid-reprobe.service" in dropin.splitlines()
    assert "After=dp-edid-reprobe.service" in dropin.splitlines()

    splash = _read(
        "state/rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf"
    )
    assert directives(splash) == [
        "[Service]",
        "ExecStart=",
        "ExecStart=-/usr/bin/plymouth quit --retain-splash",
    ]
    containerfile = _read("image/Containerfile")
    assert "dp-edid-reprobe.service" in containerfile
    assert "greetd.service" in containerfile
    assert "plymouth-start.service" in containerfile


def test_services_firewall_tailscale_and_update_units() -> None:
    zone = _read("state/rootfs/usr/share/homelab/firewalld/zones/public.xml")
    for expected in (
        '<port port="22000" protocol="tcp"/>',
        '<port port="22000" protocol="udp"/>',
        '<service name="mdns"/>',
        '<service name="dhcpv6-client"/>',
    ):
        assert expected in zone
    assert '<service name="ssh"/>' not in zone
    assert "ssh removed" in zone
    assert 'interface name="tailscale0"' not in zone

    tailnet = _read("state/rootfs/usr/share/homelab/firewalld/zones/tailnet.xml")
    assert tailnet.count("<source ") == 1
    assert '<source address="100.64.0.0/10"/>' in tailnet
    assert tailnet.count("<service ") == 1
    assert '<service name="ssh"/>' in tailnet
    assert "<port " not in tailnet
    assert "<interface " not in tailnet

    operator = _read("state/rootfs/usr/lib/systemd/system/tailscale-operator.service")
    for expected in (
        "Type=oneshot",
        "ExecStart=/usr/bin/tailscale set --operator=smores",
        "ConditionPathExists=/var/lib/tailscale/tailscaled.state",
        "After=tailscaled.service",
        "Wants=tailscaled.service",
        "WantedBy=multi-user.target",
    ):
        assert expected in operator.splitlines()
    assert not re.search(r"^(Restart|PartOf)=", operator, re.MULTILINE)
    assert not (UNIT / "state/rootfs/usr/lib/systemd/system/tailscaled.service").exists()
    assert not (UNIT / "state/rootfs/usr/lib/systemd/system/tailscaled.service.d").exists()

    reminder = _read("state/rootfs/usr/lib/systemd/user/bootc-update-reminder.service")
    assert "Type=oneshot" in reminder.splitlines()
    assert "ExecStart=/usr/libexec/bootc-update-reminder" in reminder.splitlines()
    assert re.search(r"^Description=.*image-update", reminder, re.MULTILINE)
    assert "WantedBy=default.target" in reminder.splitlines()

    containerfile = _read("image/Containerfile")
    assert re.search(r"^ +tailscaled\.service \\$", containerfile, re.MULTILINE)
    assert re.search(r"^ +tailscale-operator\.service \\$", containerfile, re.MULTILINE)
    assert re.search(r"^ +image-update\.timer \\$", containerfile, re.MULTILINE)
    assert re.search(r"^ +sysext-boot\.service \\$", containerfile, re.MULTILINE)
    assert re.search(r"^ +firewall-zones\.service \\$", containerfile, re.MULTILINE)
    assert re.search(r"^ +sshd\.service \\$", containerfile, re.MULTILINE)
    assert "test -e /etc/systemd/system/multi-user.target.wants/sshd.service" in containerfile
    assert "systemctl --global enable syncthing.service" in containerfile
    assert "systemctl --global enable bootc-update-reminder.service" in containerfile
    assert "speech-dispatcher.socket" in containerfile
    assert (
        "test -e /etc/systemd/system/firewalld.service.wants/firewall-zones.service"
        in containerfile
    )
    assert "test -s /usr/share/homelab/firewalld/zones/tailnet.xml" in containerfile
    assert "test ! -e /usr/share/homelab/firewalld/zones/tailscale.xml" in containerfile
    assert "test ! -e /usr/lib/systemd/system/deploy-page@.service" in containerfile


def test_sshd_is_root_key_only_with_shared_warpgate_key_and_build_checks() -> None:
    dropin = _read("state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf")
    active = [
        line.strip()
        for line in dropin.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    for expected in (
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
        "PubkeyAuthentication yes",
        "AllowUsers root",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate",
        "X11Forwarding no",
        "AllowAgentForwarding no",
        "AllowTcpForwarding no",
        "AllowStreamLocalForwarding no",
        "PermitUserRC no",
        "MaxAuthTries 10",
        "LoginGraceTime 60",
    ):
        assert expected in active, expected
    assert active[-5:] == [
        "Match Address 127.0.0.1,::1",
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
    ]
    assert not any(re.match(r"^ListenAddress\b", line, re.IGNORECASE) for line in active)
    assert not any(
        re.match(
            r"^(PasswordAuthentication|KbdInteractiveAuthentication|PermitEmptyPasswords)\s+yes$",
            line,
            re.IGNORECASE,
        )
        for line in active
    )
    assert not any(re.match(r"^PermitRootLogin\s+yes$", line, re.IGNORECASE) for line in active)
    assert [line for line in active if line.lower().startswith("allowusers")] == ["AllowUsers root"]
    assert "05-" in dropin
    assert "first-obtained-value" in dropin
    assert "90-enable-localhost-passwords.conf" in dropin

    repo = UNIT.parents[2]
    key_path = repo / "units/platform/state/ssh/authorized-keys.d/warpgate"
    key = key_path.read_text(encoding="utf-8")
    key_lines = key.splitlines()
    assert len(key_lines) == 1
    assert re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}(\s.*)?", key_lines[0])
    assert "PRIVATE KEY" not in key
    assert "sk-" not in key_lines[0]
    smores = (
        (repo / "units/platform/state/ssh/authorized-keys.d/smores")
        .read_text(encoding="utf-8")
        .strip()
    )
    assert key_lines[0] != smores

    containerfile = _read("image/Containerfile")
    for expected in (
        "git tailscale firewalld openssh-server",
        "COPY units/platform/state/ssh/authorized-keys.d/warpgate /etc/ssh/authorized_keys.d/warpgate",
        "COPY units/platform/state/ssh/authorized-keys.d/warpgate /run/build/warpgate.pub",
        "chown root:root /etc/ssh/authorized_keys.d/warpgate",
        "chmod 0644 /etc/ssh/sshd_config.d/05-tailnet-ssh.conf /etc/ssh/authorized_keys.d/warpgate",
        'sshd -t -o HostKey="$tmp/hostkey"',
        "cmp -s /run/build/warpgate.pub /etc/ssh/authorized_keys.d/warpgate",
        "test -s /etc/ssh/authorized_keys.d/warpgate",
        "! grep -qvE '^ssh-ed25519 [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/warpgate",
        'test "$(wc -l < /etc/ssh/authorized_keys.d/warpgate)" -eq 1',
        "! grep -q 'PRIVATE KEY' /etc/ssh/authorized_keys.d/warpgate",
        "! grep -q 'sk-' /etc/ssh/authorized_keys.d/warpgate",
        "! grep -rqEi '^[[:space:]]*ListenAddress[[:space:]]' /etc/ssh/sshd_config.d",
        "for addr in 203.0.113.7 127.0.0.1",
        'sshd -T -o HostKey="$tmp/hostkey" -C "user=root,host=localhost,addr=$addr"',
        "grep -qxE 'permitrootlogin (prohibit-password|without-password)'",
        "'passwordauthentication no'",
        "'kbdinteractiveauthentication no'",
        "'permitemptypasswords no'",
        "'pubkeyauthentication yes'",
        "'allowusers root'",
        "'authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate'",
        "'x11forwarding no'",
        "'allowagentforwarding no'",
        "'allowtcpforwarding no'",
        "'allowstreamlocalforwarding no'",
        "'permituserrc no'",
        "'maxauthtries 10'",
        "'logingracetime 60'",
        "listeners=$(sshd -T -o HostKey=\"$tmp/hostkey\" | awk '{ print tolower($0) }')",
        "test \"$(printf '%s\\n' \"$listeners\" | grep -c '^listenaddress ')\" -eq 2",
        "printf '%s\\n' \"$listeners\" | grep -qx 'listenaddress \\[::\\]:22'",
        "printf '%s\\n' \"$listeners\" | grep -qx 'listenaddress 0\\.0\\.0\\.0:22'",
    ):
        assert expected in containerfile, expected
    assert containerfile.count("awk '{ print tolower($0) }'") == 2
    assert "authorized-keys.d/smores" not in containerfile
    assert "PermitRootLogin yes" not in dropin


def test_tailscale_vendoring_and_package_order() -> None:
    containerfile = _read("image/Containerfile")
    assert "git tailscale firewalld" in containerfile
    assert "tailscale_${TAILSCALE_VERSION}_${ts_arch}.tgz" in containerfile
    assert "sha256sum -c -" in containerfile
    assert (
        'install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_${ts_arch}/tailscale" '
        "/usr/bin/tailscale" in containerfile
    )
    assert (
        'install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_${ts_arch}/tailscaled" '
        "/usr/bin/tailscaled" in containerfile
    )
    assert 'test "$(/usr/bin/tailscale version | head -n1)" = "$TAILSCALE_VERSION"' in containerfile
    assert (
        'test "$(/usr/bin/tailscaled --version | head -n1)" = "$TAILSCALE_VERSION"' in containerfile
    )
    package_line = next(
        number
        for number, line in enumerate(containerfile.splitlines(), 1)
        if "git tailscale firewalld" in line
    )
    tarball_line = next(
        number
        for number, line in enumerate(containerfile.splitlines(), 1)
        if "tailscale_${TAILSCALE_VERSION}_${ts_arch}.tgz" in line
    )
    assert package_line < tarball_line
    assert not (UNIT / "state/rootfs/usr/lib/systemd/system/tailscaled.service").exists()


def test_sysext_recipe_payload_and_native_app_payload_boundaries() -> None:
    rows = _copied_rows()
    assert rows
    destinations = [destination for _source, destination in rows]
    assert len(destinations) == len(set(destinations))
    for source, destination in rows:
        assert source.startswith("units/hosts/laptop/state/sysext/"), source
        assert (UNIT.parents[2] / source).is_file(), source
        assert destination.startswith("/usr/"), destination
        assert not destination.startswith("/etc/"), destination
    assert len(rows) == 5
    assert "/usr/lib/udev/rules.d/90-hide-loop-volumes.rules" in destinations
    assert "/usr/share/applications/zen.desktop" in destinations

    packages = sorted(
        line.strip()
        for line in _read("state/sysext/packages.txt").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    assert packages == sorted(
        [
            "umbriel-nightly",
            "xdg-desktop-portal-umbriel-nightly",
            "ghostty",
            "ghostty-terminfo",
            "luciole",
            "adw-gtk3-theme",
        ]
    )

    rule = _read("state/sysext/usr/lib/udev/rules.d/90-hide-loop-volumes.rules")
    assert 'KERNEL=="loop*"' in rule
    assert 'ENV{DM_UUID}=="CRYPT-VERITY-*"' in rule
    assert 'ENV{UDISKS_IGNORE}="1"' in rule

    onepassword = _read("state/sysext/1password.env")
    assert "ONEPASSWORD_VERSION=" in onepassword
    assert "ONEPASSWORD_RPM_URL=" in onepassword
    assert "ONEPASSWORD_SHA256_AMD64=" in onepassword
    assert "ONEPASSWORD_KEY_URL=" in onepassword
    assert "ZEN_" in _read("state/sysext/zen.env")
    assert "ZELLIJ_" in _read("state/sysext/zellij.env")

    policies = _read("state/sysext/zen/distribution/policies.json")
    assert '"installation_mode": "force_installed"' in policies
    assert '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' in policies
    assert "https://addons.mozilla.org/" in policies
    manifests = [
        "usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json",
        "usr/lib/mozilla/native-messaging-hosts/com.1password.1password.json",
    ]
    payload_text = _read("state/sysext/payload.tsv")
    for rel in manifests:
        manifest = _read(f"state/sysext/{rel}")
        assert '"path": "/opt/1Password/1Password-BrowserSupport"' in manifest
        assert '"allowed_extensions": ["{d634138d-c276-4fc8-924b-40a0ea21d284}"]' in manifest
        assert f"units/hosts/laptop/state/sysext/{rel}\t/{rel}" in payload_text
    desktop = _read("state/sysext/usr/share/applications/zen.desktop")
    assert "Exec=/usr/bin/zen %u" in desktop.splitlines()
    assert "StartupWMClass=zen" in desktop.splitlines()
    assert "Icon=zen" in desktop.splitlines()
    browsers = _read("state/rootfs/etc/1password/custom_allowed_browsers")
    assert "zen" in browsers.splitlines()
    assert "zen-bin" in browsers.splitlines()
    assert not list((UNIT / "state/rootfs").rglob("com.1password.1password.json"))
    assert not (UNIT / "state/rootfs/opt/zen").exists()
    assert not (UNIT / "state/rootfs/usr/share/applications/zen.desktop").exists()
    assert not (UNIT / "state/sysext/waterfox.env").exists()
    assert not (UNIT / "state/sysext/waterfox-payload.sh").exists()
    assert not (UNIT / "state/sysext/usr/lib64/waterfox").exists()
    containerfile = _read("image/Containerfile")
    code = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    assert not re.search(
        r"ZEN_VERSION|ZEN_URL|ZEN_SHA256|github\.com/zen-browser|/opt/zen|/usr/bin/zen", code
    )
    assert not re.search(r"1password-.*\.x86_64\.rpm|ONEPASSWORD_|dnf5 .*install .*1password", code)
    assert "test ! -e /opt/1Password" in containerfile
    assert "test ! -e /etc/yum.repos.d/1password.repo" in containerfile


def test_only_tiny_documented_shim_shell_files_remain() -> None:
    expected = {
        "state/rootfs/usr/libexec/bootc-update-reminder": ("homelab.laptop.bootc_update_reminder"),
        "state/rootfs/usr/libexec/dp-edid-reprobe": "homelab.laptop.dp_edid_reprobe",
        "state/rootfs/usr/libexec/firewall-zones": "homelab.laptop.firewall_zones",
        "state/rootfs/usr/bin/homelab-tooling": "homelab.tooling.cli",
        "state/rootfs/usr/bin/start-session": "homelab.laptop.session",
        "state/scripts/sysext-update.sh": "homelab.tooling.cli sysext-update",
    }
    discovered: set[str] = set()
    for path in sorted((UNIT / "state").rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(UNIT).as_posix()
        if relative.startswith("state/sysext/"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if text.startswith("#!/bin/sh") or text.startswith("#!/usr/bin/env bash"):
            discovered.add(relative)
    assert discovered == set(expected)
    for relative, module in expected.items():
        path = UNIT / relative
        mode = stat.S_IMODE(path.stat().st_mode)
        assert mode & 0o111, relative
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert lines[0] == "#!/bin/sh", relative
        assert len(lines) <= 4, relative
        assert f'exec /usr/libexec/homelab/venv/bin/python -m {module} "$@"' in lines[-1], relative
        assert not re.search(r"\b(if|then|for|while|case)\b", "\n".join(lines[1:]))


def test_image_package_set_and_flatpak_disable_contract() -> None:
    containerfile = _read("image/Containerfile")
    packages = [
        "noctalia",
        "greetd",
        "dbus-tools",
        "xorg-x11-server-Xwayland",
        "xwayland-satellite",
        "xdg-desktop-portal",
        "xdg-desktop-portal-gtk",
        "xdg-desktop-portal-gnome",
        "pipewire",
        "wireplumber",
        "pipewire-alsa",
        "pipewire-pulseaudio",
        "pipewire-utils",
        "alsa-ucm",
        "rtkit",
        "speech-dispatcher",
        "speech-dispatcher-espeak-ng",
        "speech-dispatcher-utils",
        "mesa-dri-drivers",
        "mesa-vulkan-drivers",
        "mesa-libEGL",
        "mesa-libgbm",
        "libglvnd-egl",
        "libva-intel-media-driver",
        "default-fonts-core-sans",
        "glibc-langpack-en",
        "dconf",
        "gsettings-desktop-schemas",
        "gnome-keyring",
        "libsecret",
        "flatpak",
        "gtk3",
        "nss",
        "alsa-lib",
        "atk",
        "at-spi2-atk",
        "libdrm",
        "gdk-pixbuf2",
        "libuuid",
        "libxshmfence",
        "gtk4-layer-shell",
        "ncurses-term",
        "fuse",
        "fuse-libs",
        "NetworkManager-wifi",
        "NetworkManager-bluetooth",
        "wpa_supplicant",
        "bluez",
        "iwlwifi-mld-firmware",
        "systemd-resolved",
        "nftables",
        "systemd-container",
        "pam-u2f",
        "pamu2fcfg",
        "fprintd",
        "fprintd-pam",
        "power-profiles-daemon",
        "thermald",
        "upower",
        "libinput",
        "xdg-user-dirs",
        "xdg-utils",
        "gvfs",
        "udisks2",
        "plymouth",
        "plymouth-system-theme",
        "ImageMagick",
        "jq",
        "libnotify",
        "git",
        "tailscale",
        "firewalld",
        "openssh-server",
        "syncthing",
        "wl-clipboard",
    ]
    start = containerfile.index(
        "dnf5 -y --setopt=install_weak_deps=False install \\\n      noctalia"
    )
    install_block = containerfile[
        start : containerfile.index("    printf '[Daemon]\\nTheme=bgrt\\n'", start)
    ]
    for package in packages:
        assert re.search(rf"(^|\s){re.escape(package)}(\s|;|\\)", install_block), package
    assert "rm -f /usr/share/polkit-1/rules.d/org.freedesktop.Flatpak.rules" in containerfile
    assert "readlink /etc/systemd/system/flatpak-system-helper.service" in containerfile
    assert 'rm -f /tmp/deps/"$pkg"-[0-9]*.rpm' in containerfile
    assert "d /var/lib/flatpak 0755 root root -" in _read(
        "state/rootfs/usr/lib/tmpfiles.d/homelab.conf"
    )
    forbidden = re.search(
        r"tuned-ppd|playerctl|brightnessctl|grim|slurp|gvfs-mtp|"
        r"iwlwifi-mvm-firmware|rsync|alsa-utils|foot|tuigreet",
        containerfile,
    )
    assert forbidden is None
    assert (
        re.search(
            r"rpmfusion|steam|discord|krita|vlc|transmission|evince|thunderbird|thunar|tumbler",
            "\n".join(
                line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
            ).lower(),
        )
        is None
    )
