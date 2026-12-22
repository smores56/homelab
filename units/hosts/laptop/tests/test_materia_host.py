"""The laptop is a Materia host: manifest, controller, keys and sync ordering."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

from homelab.tooling.modules import render_host_text

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units/hosts/laptop"
MATERIA = REPO / "units/materia/state"
COMPONENT = MATERIA / "components/agent-laptop"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _unit_lines(path: Path) -> list[str]:
    return [line.strip() for line in _read(path).splitlines() if line.strip()]


def _key_value(lines: list[str], key: str) -> list[str]:
    return [line.split("=", 1)[1] for line in lines if line.startswith(f"{key}=")]


def test_manifest_declares_smorespro_with_laptop_agent_component() -> None:
    manifest = tomllib.loads(_read(MATERIA / "MANIFEST.toml"))
    assert manifest["Hosts"]["smorespro"] == {"Components": ["principals", "agent-laptop"]}
    assert manifest["Hosts"]["smoresnet"] == {"Components": ["gateway"]}
    assert "agent" in manifest["Hosts"]["smortress"]["Components"]

    component = tomllib.loads(_read(COMPONENT / "MANIFEST.toml"))
    assert component["Secrets"] == ["agent-laptop-coding-password"]
    rows = {row["Service"]: row for row in component["Services"]}
    assert repo_resources(rows) >= {
        "agent-laptop-setup.service",
        "agent-laptop-setup.sh",
        "templates/coding/AGENTS.md",
        "templates/coding/agent-coding.container.txt",
        "templates/coding/mise-agent.toml",
        "templates/coding/opencode.json",
        "templates/coding/shell/opencode/bash",
        "gateway/agents.yaml",
        "gateway/agents-egress.yaml",
        "agent-laptop-agentgateway.container",
        "agent-laptop-agentgateway-egress.container",
    }
    resources = {
        path.relative_to(COMPONENT).as_posix() for path in COMPONENT.rglob("*") if path.is_file()
    }
    for forbidden in ("assistant", "llama", "agent-model", "agent-collect", "browser"):
        assert not any(forbidden in name for name in resources), forbidden
    assert "templates/coding/agent-coding.container.txt" in resources

    config = json.loads(_read(COMPONENT / "templates/coding/opencode.json"))
    assert config["mcp"]["servers"]["agent-tools"]["type"] == "remote"
    assert config["mcp"]["servers"]["agent-tools"]["url"] == (
        "https://agent-tools.stonecat-jazz.ts.net/mcp"
    )
    rootless = _read(COMPONENT / "templates/coding/agent-coding.container.txt")
    assert "Network=pasta" in rootless
    assert "PublishPort=127.0.0.1:49374:49374" in rootless
    assert "RunInit=true" in rootless
    assert "Secret=" not in rootless
    assert "/var/home/agent/.local/bin/opencode" in rootless


def repo_resources(rows: dict[str, dict[str, object]]) -> set[str]:
    resources: set[str] = set()
    for row in rows.values():
        restarted = row.get("RestartedBy", [])
        if isinstance(restarted, list):
            resources.update(item for item in restarted if isinstance(item, str))
    return resources


def test_laptop_image_selects_materia_runtime_and_controller_contract() -> None:
    modules = [
        line.strip()
        for line in _read(UNIT / "image/modules.txt").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert "materia-runtime" in modules
    assert "container-policy" in modules
    assert "boot-secrets" not in modules
    assert "tailnet" not in modules

    rendered = render_host_text(REPO, "laptop")
    assert "COPY units/hosts/laptop/state/systemd/ /usr/lib/systemd/system/" in rendered
    for enabled in (
        "podman.socket",
        "materia-update.service",
        "materia-update.timer",
        "tailscale-up.service",
    ):
        assert re.search(rf"^[ \t]+{re.escape(enabled)}(?:[ \t;\\]|$)", rendered, re.MULTILINE)
    assert "policycoreutils podman;" in rendered
    assert "test -x /usr/bin/podman" in rendered
    assert "test -L /etc/systemd/system/sockets.target.wants/podman.socket" in rendered
    assert "test -e /etc/systemd/system/multi-user.target.wants/materia-update.service" in rendered
    assert "test -e /etc/systemd/system/timers.target.wants/materia-update.timer" in rendered
    assert "semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?'" in rendered
    assert "semodule -N --refresh" in rendered
    assert "semanage fcontext -l" in rendered

    tmpfiles = _read(UNIT / "state/rootfs/usr/lib/tmpfiles.d/homelab.conf").splitlines()
    for line in (
        "d /var/lib/materia 0700 root root -",
        "d /var/lib/materia/scripts 0755 root root -",
        "Z /var/lib/materia/scripts - - - -",
        "d /var/lib/homelab 0700 root root -",
        "d /var/lib/homelab/age 0700 root root -",
    ):
        assert line in tmpfiles

    policy_proc = subprocess.run(
        [str(REPO / "units/platform/state/containers/render-policy.sh"), "laptop"],
        capture_output=True,
        text=True,
        check=True,
    )
    policy = json.loads(policy_proc.stdout)["transports"]["docker"]
    assert policy["ghcr.io/stryan/materia"] == [{"type": "insecureAcceptAnything"}]
    assert policy["cr.agentgateway.dev/agentgateway"] == [{"type": "insecureAcceptAnything"}]
    assert policy["ghcr.io/smores56/homelab"][0]["keyPath"] == "/etc/pki/containers/homelab.pub"


def test_controller_orders_after_network_and_never_blocks_local_shell() -> None:
    service = _unit_lines(UNIT / "state/systemd/materia-update.service")
    timer = _unit_lines(UNIT / "state/systemd/materia-update.timer")
    tailscale_up = _unit_lines(UNIT / "state/systemd/tailscale-up.service")

    assert _key_value(service, "Description") == [
        "Materia: apply the laptop runtime state repository"
    ]
    assert "Requires=podman.socket" in service
    after = " ".join(_key_value(service, "After"))
    assert "network-online.target" in after
    assert "podman.socket" in after
    assert "tailscale-up.service" in after
    assert _key_value(service, "Wants") == ["network-online.target"]
    assert _key_value(service, "Type") == ["oneshot"]
    assert _key_value(service, "WantedBy") == ["multi-user.target"]
    assert _key_value(service, "TimeoutStartSec") == ["900"]
    assert _key_value(service, "ExecStartPost") == [
        "/usr/bin/touch /var/lib/materia/first-sync.complete"
    ]
    assert "RemainAfterExit" not in _read(UNIT / "state/systemd/materia-update.service")
    assert not any(line.startswith(("Before=", "After=")) and "greetd" in line for line in service)
    assert not any(
        line.startswith(("OnFailure=", "RequiredBy=", "WantedBy=graphical")) for line in service
    )
    assert not any("deploy-page" in line for line in service)
    service_text = _read(UNIT / "state/systemd/materia-update.service")
    for needle in (
        "MATERIA_HOSTNAME=smorespro",
        "MATERIA_SOURCE_SUBPATH=units/materia/state",
        "MATERIA_SOURCE__URL=https://github.com/smores56/homelab",
        "MATERIA_ATTRIBUTES=sops",
        "MATERIA_SOPS__BASE_DIR=secrets",
        "MATERIA_SOPS__VAULTS=vault.yml",
        "SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt",
        "--volume /var/lib/homelab/age:/run/materia-age:ro",
        "/run/podman/podman.sock:/run/podman/podman.sock",
        "ghcr.io/stryan/materia:stable update",
    ):
        assert needle in service_text
    assert "git clone --branch main https://github.com/smores56/homelab" in " ".join(
        _key_value(service, "ExecStartPre")
    )

    assert "OnCalendar=*-*-* 05:00:00 America/New_York" in timer
    assert "RandomizedDelaySec=300" in timer
    assert "Persistent=true" in timer
    assert "Unit=materia-update.service" in timer
    assert _key_value(timer, "WantedBy") == ["timers.target"]

    assert "ConditionPathExists=/etc/homelab/tailscale-authkey" in tailscale_up
    assert "ConditionPathExists=!/var/lib/homelab/tailscale-enrolled" in tailscale_up
    assert "LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey" in tailscale_up
    assert "Requires=firewalld.service tailscaled.service" in tailscale_up
    assert "sysext-first-boot.service" in " ".join(_key_value(tailscale_up, "After"))
    assert "ExecStartPre=/usr/bin/install -d -m 0700 /var/lib/homelab" in tailscale_up
    assert any(
        "--hostname=smorespro" in value and "--ssh=false" in value
        for value in _key_value(tailscale_up, "ExecStart")
    )
    assert _key_value(tailscale_up, "ExecStartPost") == [
        "/usr/bin/touch /var/lib/homelab/tailscale-enrolled"
    ]


def test_sync_failure_leaves_no_marker_and_no_boot_block() -> None:
    service = UNIT / "state/systemd/materia-update.service"
    lines = _unit_lines(service)
    # ExecStartPost is unprefixed, so systemd skips the marker touch when the
    # podman sync exits non-zero. No other path writes the marker in the image.
    posts = _key_value(lines, "ExecStartPost")
    assert posts == ["/usr/bin/touch /var/lib/materia/first-sync.complete"]
    assert not any("first-sync.complete" in line for line in _key_value(lines, "ExecStopPost"))
    rootfs = UNIT / "state/rootfs"
    assert not any(
        "first-sync.complete" in path.read_text(encoding="utf-8", errors="ignore")
        for path in rootfs.rglob("*")
        if path.is_file()
    )
    tmpfiles = _read(rootfs / "usr/lib/tmpfiles.d/homelab.conf")
    assert "first-sync.complete" not in tmpfiles
    # The unit is not a dependency of the local login path, has no failure
    # page target, and still retries from the persistent timer/manual start.
    assert "Before=greetd.service" not in _read(service)
    assert "OnFailure=" not in _read(service)
    assert "Persistent=true" in _read(UNIT / "state/systemd/materia-update.timer")
    runbook = _read(UNIT / "runbook.md")
    assert "does not block the local shell" in runbook
    assert "sudo systemctl start materia-update.service" in runbook


def test_no_staged_secret_or_key_enters_laptop_image() -> None:
    patterns = re.compile(r"AGE-SECRET-KEY-|tskey-auth-|BEGIN [A-Z ]*PRIVATE KEY|tskey-k")
    roots = (
        UNIT / "state/rootfs",
        UNIT / "state/systemd",
        UNIT / "image/fragments",
        COMPONENT,
    )
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert patterns.search(text) is None, path
    assert not (UNIT / "state/rootfs/var/lib/homelab/age/keys.txt").exists()
    assert not (UNIT / "state/rootfs/etc/homelab/tailscale-authkey").exists()
    rendered = render_host_text(REPO, "laptop")
    assert "test ! -e /var/lib/homelab/age/keys.txt" in rendered
    assert "test ! -e /etc/homelab/tailscale-authkey" in rendered
    assert "test ! -e /var/lib/materia/first-sync.complete" in rendered
    # The component's coding password is its only secret row; no token from
    # another component leaks into agent-laptop.
    component = tomllib.loads(_read(COMPONENT / "MANIFEST.toml"))
    assert component["Secrets"] == ["agent-laptop-coding-password"]
    for path in COMPONENT.rglob("*"):
        if path.is_file():
            tokens = set(re.findall(r"\bmateria-[A-Za-z0-9][A-Za-z0-9_-]*", _read(path)))
            assert tokens <= {"materia-agent-laptop-coding-password"}, (path, tokens)


def test_runbook_and_readme_document_provisioning_health_and_drift() -> None:
    runbook = _read(UNIT / "runbook.md")
    readme = _read(UNIT / "README.md")
    for needle in (
        "Materia host",
        "not an exception",
        "/var/lib/homelab/age/keys.txt",
        "sudo install -d -m 0700 -o root -g root /var/lib/homelab/age",
        "sudo install -m 0600 -o root -g root",
        "/etc/homelab/tailscale-authkey",
        "sudo systemctl restart tailscale-up.service",
        "sudo systemctl start materia-update.service",
        "/var/lib/materia/first-sync.complete",
        "sudo journalctl -b -u materia-update.service --no-pager",
        "sudo git -C /var/lib/materia/source rev-parse HEAD",
        "sudo test -f /var/lib/materia/components/agent-laptop/MANIFEST.toml && echo synced",
        "does not block the local shell",
        "drift",
    ):
        assert needle in runbook, needle
    for needle in (
        "Materia host",
        "no boot-vault",
        "agent-laptop",
        "/var/lib/homelab/age/keys.txt",
        "/etc/homelab/tailscale-authkey",
        "/var/lib/materia/first-sync.complete",
    ):
        assert needle in readme, needle


def test_agent_laptop_mcp_containers_are_secretless_and_no_default_route() -> None:
    policy = json.loads(_read(REPO / "units/platform/state/containers/policy.d/laptop.json"))
    assert policy["ghcr.io/stryan/materia"] == [{"type": "insecureAcceptAnything"}]
    gateway = _read(COMPONENT / "agent-laptop-agentgateway.container")
    relay = _read(COMPONENT / "agent-laptop-agentgateway-egress.container")
    assert "Secret=" not in gateway and "Secret=" not in relay
    assert "Network=agent-laptop-tools.network:ip=10.89.79.2" in gateway
    assert "Network=agent-laptop-tools-egress.network:ip=10.89.80.2" in gateway
    assert "Network=agent-laptop-tools-egress.network:ip=10.89.80.3" in relay
    assert "Network=agent-laptop-egress.network" in relay
    for network in ("agent-laptop-tools.network", "agent-laptop-tools-egress.network"):
        assert "Options=no_default_route=true" in _read(COMPONENT / network)
        assert "IPv6=false" in _read(COMPONENT / network)
