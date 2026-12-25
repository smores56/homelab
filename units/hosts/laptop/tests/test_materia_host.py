"""The laptop is a Materia host: manifest, controller, keys and sync ordering."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from homelab.tooling import state

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units/hosts/laptop"
COMPONENT = REPO / "components/agent-laptop/resources"
SHARED = REPO / "components/agent-config/resources"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _unit_lines(path: Path) -> list[str]:
    return [line.strip() for line in _read(path).splitlines() if line.strip()]


def _key_value(lines: list[str], key: str) -> list[str]:
    return [line.split("=", 1)[1] for line in lines if line.startswith(f"{key}=")]


def test_manifest_declares_smorespro_with_laptop_agent_component() -> None:
    manifest = tomllib.loads(state.render(REPO).files["MANIFEST.toml"].content.decode("utf-8"))
    assert manifest["Hosts"]["smorespro"] == {
        "Components": [
            "agent-config",
            "agent-laptop",
            "owner-secrets",
            "stremio",
            "syncthing-laptop",
        ]
    }
    assert manifest["Hosts"]["smoresnet"] == {"Components": ["gateway", "websites"]}
    assert "agent" in manifest["Hosts"]["smortress"]["Components"]

    component = tomllib.loads(_read(COMPONENT.parent / "component.toml"))
    assert component["Secrets"] == ["agent-laptop-coding-password"]
    rows = {row["Service"]: row for row in component["Services"]}
    assert repo_resources(rows) >= {
        "agent-coding.container",
        "gateway/agents.yaml",
        "gateway/agents-egress.yaml",
        "agent-laptop-agentgateway.container",
        "agent-laptop-agentgateway-egress.container",
        "agent-laptop-gateway.network",
        "agent-laptop-egress.network",
    }
    resources = {
        path.relative_to(COMPONENT).as_posix() for path in COMPONENT.rglob("*") if path.is_file()
    }
    assert rows["agent-laptop-agentgateway.service"]["State"] == "inert"
    assert rows["agent-laptop-agentgateway.service"]["Disabled"] is True
    assert rows["agent-laptop-agentgateway-egress.service"].get("Disabled") is not True
    for forbidden in ("assistant", "llama", "agent-model", "collectors", "browser"):
        assert not any(forbidden in name for name in resources), forbidden
    assert "agent-coding.container" in resources
    assert not any(name.startswith("templates/") for name in resources)
    assert "agent-laptop-tools.network" not in resources
    assert "agent-laptop-tools-egress.network" not in resources
    shared = tomllib.loads(_read(SHARED.parent / "component.toml"))
    shared_rows = {row["Service"]: row for row in shared["Services"]}
    assert shared["Scripts"] == ["agent-entrypoint.sh"]
    assert len(shared_rows["agent-coding.service"]["RestartedBy"]) > 1
    for relative in (
        "agent-entrypoint.sh",
        "templates/coding/AGENTS.md",
        "templates/coding/mise-agent.toml",
        "templates/coding/opencode.json",
        "templates/coding/shell/opencode/bash",
    ):
        assert (SHARED / relative).is_file(), relative

    config = json.loads(_read(SHARED / "templates/coding/opencode.json"))
    assert config["mcp"]["servers"]["agent-tools"]["type"] == "remote"
    assert config["mcp"]["servers"]["agent-tools"]["url"] == ("http://10.89.75.2:18011/coding/mcp")
    coding = _read(COMPONENT / "agent-coding.container")
    assert "Image=cgr.dev/chainguard/wolfi-base:latest" in coding
    assert "User=1000:1000" in coding
    assert "Network=host" in coding
    assert "Tmpfs=/tmp:rw" in coding
    assert "Volume=/var/lib/state/agent/coding:/var/lib/state/agent/coding:z" in coding
    assert "Volume=/var/home/smores/Documents:/var/home/smores/Documents:rw" in coding
    assert (
        "Volume=/var/lib/materia/components/agent-config/agent-entrypoint.sh:"
        "/opt/agent-entrypoint.sh:ro,z" in coding
    )
    assert (
        "Volume=/var/lib/materia/components/agent-config/templates/coding:/opt/agent-config:ro,z"
        in coding
    )
    assert "AGENT_SSH_CONFIG" not in coding
    assert "ssh-config" not in coding
    assert (
        "Secret=materia-agent-laptop-coding-password,type=env,target=OPENCODE_SERVER_PASSWORD"
        in coding
    )
    assert "Entrypoint=/opt/agent-entrypoint.sh" in coding
    assert "Exec=serve --hostname 127.0.0.1 --port 49374" in coding
    assert "Environment=HTTPS_PROXY=http://10.89.75.4:18012" in coding
    assert "Network=pasta" not in coding and "/var/home/agent" not in coding


def repo_resources(rows: dict[str, dict[str, object]]) -> set[str]:
    resources: set[str] = set()
    for row in rows.values():
        restarted = row.get("RestartedBy", [])
        if isinstance(restarted, list):
            resources.update(item for item in restarted if isinstance(item, str))
    return resources


def test_laptop_image_selects_materia_runtime_and_controller_contract() -> None:
    assert not (UNIT / "image/modules.txt").exists()
    rendered = (REPO / "units/hosts/laptop/image/Containerfile").read_text(encoding="utf-8")
    assert "COPY units/hosts/laptop/state/systemd/ /usr/lib/systemd/system/" in rendered
    for enabled in (
        "podman.socket",
        "materia-update.service",
        "materia-update.timer",
    ):
        assert re.search(rf"^[ \t]+{re.escape(enabled)}(?:[ \t;\\]|$)", rendered, re.MULTILINE)
    assert not re.search(r"^[ \t]+tailscale-up\.service(?:[ \t;\\]|$)", rendered, re.MULTILINE)
    assert "policycoreutils" in rendered and "podman;" in rendered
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
        "d /var/lib/state/agent/coding 0750 1000 1000 -",
        "d /var/lib/state 0755 root root -",
        "d /var/lib/state/syncthing 0755 root root -",
        "d /var/lib/state/syncthing/config 0750 1000 1000 -",
        "d /var/lib/state/syncthing/versions 0750 1000 1000 -",
        "d /var/lib/state/stremio 0750 1000 1000 -",
        "a+ /var/home/smores/Documents - - - - u:1000:rwx,d:u:1000:rwx,d:u:smores:rwx",
    ):
        assert line in tmpfiles

    assert (
        "COPY units/platform/state/containers/policy.json /etc/containers/policy.json" in rendered
    )
    policy = json.loads(_read(REPO / "units/platform/state/containers/policy.json"))
    assert policy == {"default": [{"type": "insecureAcceptAnything"}]}
    assert not (REPO / "units/platform/state/containers/render-policy.sh").exists()


def test_controller_orders_after_network_and_never_blocks_local_shell() -> None:
    service = _unit_lines(UNIT / "state/systemd/materia-update.service")
    timer = _unit_lines(UNIT / "state/systemd/materia-update.timer")
    assert not (UNIT / "state/systemd/tailscale-up.service").exists()

    assert _key_value(service, "Description") == [
        "Materia: reconcile the laptop runtime state repository"
    ]
    assert "Requires=podman.socket" in service
    after = " ".join(_key_value(service, "After"))
    assert "network-online.target" in after
    assert "podman.socket" in after
    assert "tailscale-up.service" not in after
    assert _key_value(service, "Wants") == ["network-online.target"]
    assert _key_value(service, "Type") == ["simple"]
    assert _key_value(service, "WantedBy") == ["multi-user.target"]
    assert _key_value(service, "TimeoutStartSec") == ["900"]
    assert _key_value(service, "Restart") == ["always"]
    assert _key_value(service, "RestartSec") == ["15"]
    assert _key_value(service, "ExecStartPost") == []
    assert "RemainAfterExit" not in _read(UNIT / "state/systemd/materia-update.service")
    assert not any(line.startswith(("Before=", "After=")) and "greetd" in line for line in service)
    assert not any(
        line.startswith(("OnFailure=", "RequiredBy=", "WantedBy=graphical")) for line in service
    )
    assert not any("deploy-page" in line for line in service)
    service_text = _read(UNIT / "state/systemd/materia-update.service")
    for needle in (
        "MATERIA_HOSTNAME=smorespro",
        "MATERIA_GIT__BRANCH=state",
        "MATERIA_SOURCE__URL=https://github.com/smores56/homelab",
        "MATERIA_ATTRIBUTES=sops",
        "MATERIA_SOPS__BASE_DIR=secrets",
        "MATERIA_SOPS__VAULTS=vault.yml",
        "SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt",
        "--volume /var/lib/homelab/age:/run/materia-age:ro",
        "/run/podman/podman.sock:/run/podman/podman.sock",
        "ghcr.io/stryan/materia:stable update",
        "ghcr.io/stryan/materia:stable server",
        "MATERIA_SERVER__UPDATE_INTERVAL=30",
        "MATERIA_SERVER__URL=localhost:6284",
        "MATERIA_SERVER__UPDATE_WEBHOOK=true",
        "ExecStartPre=/usr/bin/touch /var/lib/materia/first-sync.complete",
    ):
        assert needle in service_text
    assert "MATERIA_SOURCE_SUBPATH" not in service_text
    assert "test -f /var/lib/materia/source/MANIFEST.toml" in " ".join(
        _key_value(service, "ExecStartPre")
    )
    assert "git clone --branch state https://github.com/smores56/homelab" in " ".join(
        _key_value(service, "ExecStartPre")
    )
    raw = _read(UNIT / "state/systemd/materia-update.service").splitlines()
    update = next(
        i
        for i, line in enumerate(raw)
        if line.startswith("ExecStartPre=") and "--name materia-sync" in line
    )
    marker = next(
        i
        for i, line in enumerate(raw)
        if line == "ExecStartPre=/usr/bin/touch /var/lib/materia/first-sync.complete"
    )
    assert update < marker

    assert "OnCalendar=*-*-* 05:00:00 America/New_York" in timer
    assert "RandomizedDelaySec=300" in timer
    assert "Persistent=true" in timer
    assert "Unit=materia-update-backstop.service" in timer
    assert _key_value(timer, "WantedBy") == ["timers.target"]
    backstop = _unit_lines(UNIT / "state/systemd/materia-update-backstop.service")
    assert _key_value(backstop, "Type") == ["oneshot"]
    assert _key_value(backstop, "ExecStart") == [
        "/usr/bin/systemctl --no-block restart materia-update.service"
    ]


def test_sync_failure_leaves_no_marker_and_no_boot_block() -> None:
    service = UNIT / "state/systemd/materia-update.service"
    lines = _unit_lines(service)
    # The marker touch is the last ExecStartPre, after the initial podman sync:
    # systemd skips it when that sync exits non-zero, and no other path writes
    # the marker in the image.
    raw = _read(service).splitlines()
    posts = _key_value(lines, "ExecStartPost")
    assert posts == []
    marker = "ExecStartPre=/usr/bin/touch /var/lib/materia/first-sync.complete"
    assert raw.index(marker) > next(
        i
        for i, line in enumerate(raw)
        if line.startswith("ExecStartPre=") and "--name materia-sync" in line
    )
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
    assert "sudo systemctl restart materia-update.service" in runbook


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
    rendered = (REPO / "units/hosts/laptop/image/Containerfile").read_text(encoding="utf-8")
    assert "test ! -e /var/lib/homelab/age/keys.txt" in rendered
    assert "tailscale-authkey" not in rendered
    assert "tailscale-up.service" not in rendered
    assert "test ! -e /var/lib/materia/first-sync.complete" in rendered
    # The component's coding password is its only declared secret; the two
    # local broker credentials are prepared owner-migration gates and must not
    # be declared before the vault migration re-encrypts their leaves.
    component = tomllib.loads(_read(COMPONENT.parent / "component.toml"))
    assert component["Secrets"] == ["agent-laptop-coding-password"]
    allowed = {
        "materia-agent-laptop-coding-password",
        "materia-agent-laptop-github-token",
        "materia-agent-laptop-tinyfish-api-key",
    }
    for path in COMPONENT.rglob("*"):
        if path.is_file():
            tokens = set(re.findall(r"\bmateria-[A-Za-z0-9][A-Za-z0-9_-]*", _read(path)))
            assert tokens <= allowed, (path, tokens)


def test_runbook_and_readme_document_provisioning_health_and_drift() -> None:
    runbook = _read(UNIT / "runbook.md")
    readme = _read(UNIT / "README.md")
    for needle in (
        "Materia host",
        "not an exception",
        "/var/lib/homelab/age/keys.txt",
        "sudo install -d -m 0700 -o root -g root /var/lib/homelab/age",
        "sudo install -m 0600 -o root -g root",
        "sudo tailscale up --ssh=false --operator=smores",
        "sudo systemctl restart materia-update.service",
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
        "/var/lib/materia/first-sync.complete",
    ):
        assert needle in readme, needle


def test_agent_laptop_mcp_broker_and_egress_proxy_topology() -> None:
    policy = json.loads(_read(REPO / "units/platform/state/containers/policy.json"))
    assert policy == {"default": [{"type": "insecureAcceptAnything"}]}
    gateway = _read(COMPONENT / "agent-laptop-agentgateway.container")
    relay = _read(COMPONENT / "agent-laptop-agentgateway-egress.container")
    assert (
        "Secret=materia-agent-laptop-github-token,type=mount,target=/run/secrets/agent-laptop-github-token,uid=65532,gid=65532,mode=0400"
        in gateway
    )
    assert (
        "Secret=materia-agent-laptop-tinyfish-api-key,type=mount,target=/run/secrets/agent-laptop-tinyfish-api-key,uid=65532,gid=65532,mode=0400"
        in gateway
    )
    assert "Secret=" not in relay
    assert "Network=agent-laptop-gateway.network:ip=10.89.75.2" in gateway
    assert "Network=agent-laptop-gateway.network:ip=10.89.75.4" in relay
    assert "Network=agent-laptop-egress.network" in relay
    assert "PublishPort" not in gateway and "PublishPort" not in relay
    gateway_network = _read(COMPONENT / "agent-laptop-gateway.network")
    assert "Subnet=10.89.75.0/24" in gateway_network
    assert "Options=no_default_route=true" in gateway_network
    assert "IPv6=false" in gateway_network
    egress_network = _read(COMPONENT / "agent-laptop-egress.network")
    assert "IPv6=false" in egress_network
    assert "Options=" not in egress_network
    for removed in (
        "agent-laptop-tools.network",
        "agent-laptop-tools-egress.network",
    ):
        assert not (COMPONENT / removed).exists()
