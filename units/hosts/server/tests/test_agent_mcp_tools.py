"""Agent-facing GitHub/TinyFish MCP broker, egress adapter, networks and guard."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

MATERIA = "units/materia/state/components"
AGENT = f"{MATERIA}/agent"
GATEWAY = f"{AGENT}/gateway"
BROKER = f"{GATEWAY}/agents.yaml"
EGRESS = f"{GATEWAY}/agents-egress.yaml"
DIGEST_IMAGE = (
    "cr.agentgateway.dev/agentgateway@sha256:"
    "d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695"
)
GITHUB_TOOLS = [
    "get_me",
    "get_file_contents",
    "search_code",
    "search_commits",
    "search_repositories",
    "search_issues",
    "search_pull_requests",
    "get_commit",
    "list_commits",
    "list_branches",
    "create_branch",
    "push_files",
    "create_or_update_file",
    "delete_file",
    "create_pull_request",
    "update_pull_request",
    "update_pull_request_branch",
    "pull_request_read",
    "list_pull_requests",
    "pull_request_review_write",
    "add_comment_to_pending_review",
    "add_reply_to_pull_request_comment",
    "merge_pull_request",
    "issue_read",
    "issue_write",
    "list_issues",
    "add_issue_comment",
    "update_issue_comment",
    "update_issue_status",
    "sub_issue_write",
    "get_label",
    "list_issue_fields",
    "list_issue_types",
]
ALLOWED_TOOLS = [*GITHUB_TOOLS, "search"]


def _active(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    )


def _text(repo_root: Path, relative: str) -> str:
    if relative == "units/hosts/server/image/Containerfile":
        from homelab.tooling.modules import render_host_text

        return render_host_text(repo_root, "server")
    return (repo_root / relative).read_text(encoding="utf-8")


def _lines(text: str) -> list[str]:
    return [
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]


def _directive(text: str, name: str) -> list[str]:
    prefix = f"{name}="
    return [line[len(prefix) :] for line in _lines(text) if line.startswith(prefix)]


def _tokens(text: str, name: str) -> set[str]:
    return set(" ".join(_directive(text, name)).split())


def _top_level_keys(active: str) -> list[str]:
    return [
        line[:-1]
        for line in active.splitlines()
        if line and not line[0].isspace() and line.endswith(":")
    ]


def test_agent_broker_config_serves_fixed_listeners_with_exact_allowlist(
    repo_root: Path,
) -> None:
    broker = _active(_text(repo_root, BROKER))
    assert _top_level_keys(broker) == ["config", "gateways", "mcp"]
    assert (
        "config:\n"
        '  adminAddr: "off"\n'
        '  readinessAddr: "off"\n'
        '  statsAddr: "off"\n'
        "  storage:\n"
        "    mode: readOnly\n"
        "  session:\n"
        "    key: disabled"
    ) in broker
    assert (
        "gateways:\n"
        "  mcp:\n"
        "    port: 18014\n"
        "    bindAddress: 10.89.79.2\n"
        "  mcp-serve:\n"
        "    port: 18015\n"
        "    bindAddress: 10.89.79.2\n"
    ) in broker
    assert "  gateways: [mcp, mcp-serve]\n  prefixMode: never\n  targets:\n" in broker
    assert broker.count("  - name:") == 2
    assert (
        "  - name: github\n"
        "    mcp:\n"
        "      host: http://10.89.80.3:18016/mcp\n"
        "    policies:\n"
        "      backendAuth:\n"
        "        credentials:\n"
        "        - location:\n"
        "            header:\n"
        "              name: Authorization\n"
        '              prefix: "Bearer "\n'
        "          key:\n"
        "            file: /run/secrets/agent-coding-github-token\n"
    ) in broker
    assert (
        "  - name: tinyfish\n"
        "    mcp:\n"
        "      host: http://10.89.80.3:18017/mcp\n"
        "    policies:\n"
        "      backendAuth:\n"
        "        credentials:\n"
        "        - location:\n"
        "            header:\n"
        "              name: Authorization\n"
        '              prefix: "Bearer "\n'
        "          key:\n"
        "            file: /run/secrets/agent-tinyfish-api-key\n"
    ) in broker
    assert broker.count("backendAuth:") == 2
    assert "value:" not in broker
    assert "deny:" not in broker
    assert "connect:" not in broker and "binds:" not in broker and "routes:" not in broker
    assert re.findall(r"^\s*host:\s*(\S+)$", broker, re.MULTILINE) == [
        "http://10.89.80.3:18016/mcp",
        "http://10.89.80.3:18017/mcp",
    ]
    rules = re.findall(
        r'^      - allow: \'mcp\.tool\.name == "([a-z_]+)"\'$',
        broker,
        re.MULTILINE,
    )
    assert rules == ALLOWED_TOOLS
    assert broker.count("- allow:") == len(ALLOWED_TOOLS) == 34
    for denied in (
        "fetch_content",
        "ui_get",
        "run_secret_scanning",
        "create_repository",
        "fork_repository",
        "get_teams",
        "browser",
        "monitor",
        "dataset",
        "deep_research",
        "wallet",
    ):
        assert f'"{denied}"' not in broker


def test_agent_egress_adapter_is_fixed_secret_free_and_mcp_only(repo_root: Path) -> None:
    egress = _active(_text(repo_root, EGRESS)).rstrip("\n")
    assert _top_level_keys(egress) == ["config", "gateways", "routes"]
    assert (
        "config:\n"
        '  adminAddr: "off"\n'
        '  readinessAddr: "off"\n'
        '  statsAddr: "off"\n'
        "  storage:\n"
        "    mode: readOnly\n"
        "  session:\n"
        "    key: disabled"
    ) in egress
    assert (
        "gateways:\n"
        "  github:\n"
        "    port: 18016\n"
        "    bindAddress: 10.89.80.3\n"
        "  tinyfish:\n"
        "    port: 18017\n"
        "    bindAddress: 10.89.80.3\n"
    ) in egress
    assert re.findall(r"^\s*port:\s*(\d+)$", egress, re.MULTILINE) == ["18016", "18017"]
    assert re.findall(r"^\s*bindAddress:\s*(\S+)$", egress, re.MULTILINE) == [
        "10.89.80.3",
        "10.89.80.3",
    ]
    assert egress.endswith(
        "routes:\n"
        "- gateways: [github]\n"
        "  matches:\n"
        "  - path:\n"
        "      exact: /mcp\n"
        "  backends:\n"
        "  - host: api.githubcopilot.com:443\n"
        "    policies:\n"
        "      backendTLS:\n"
        "        hostname: api.githubcopilot.com\n"
        "      requestHeaderModifier:\n"
        "        set:\n"
        "          Host: api.githubcopilot.com\n"
        "- gateways: [tinyfish]\n"
        "  matches:\n"
        "  - path:\n"
        "      exact: /mcp\n"
        "  backends:\n"
        "  - host: agent.tinyfish.ai:443\n"
        "    policies:\n"
        "      backendTLS:\n"
        "        hostname: agent.tinyfish.ai\n"
        "      requestHeaderModifier:\n"
        "        set:\n"
        "          Host: agent.tinyfish.ai"
    )
    assert egress.count("exact: /mcp") == 2
    assert egress.count("backendTLS:") == 2
    assert egress.count("requestHeaderModifier:") == 2
    assert "targets:" not in egress
    assert "/run/secrets" not in egress
    assert "backendAuth" not in egress
    assert "Authorization" not in egress
    assert "dynamic" not in egress.lower()
    assert "0.0.0.0" not in egress
    assert "https://" not in egress


def test_agent_broker_and_egress_quadlets_are_split_digest_pinned_and_secret_scoped(
    repo_root: Path,
) -> None:
    broker_text = _text(repo_root, f"{AGENT}/agentgateway-agents.container")
    assert _directive(broker_text, "Image") == [DIGEST_IMAGE]
    assert _directive(broker_text, "AutoUpdate") == []
    assert _directive(broker_text, "ContainerName") == ["agentgateway-agents"]
    assert _directive(broker_text, "Network") == [
        "agent-tools.network:ip=10.89.79.2",
        "agent-tools-egress.network:ip=10.89.80.2",
    ]
    assert _directive(broker_text, "User") == ["65532:65532"]
    assert _directive(broker_text, "Exec") == ["--file /etc/agentgateway/agents.yaml"]
    assert _directive(broker_text, "Volume") == [
        "/var/lib/materia/components/agent/gateway:/etc/agentgateway:ro,z"
    ]
    assert _directive(broker_text, "Secret") == [
        "materia-agent-coding-github-token,type=mount,"
        "target=/run/secrets/agent-coding-github-token,"
        "uid=65532,gid=65532,mode=0400",
        "materia-agent-tinyfish-api-key,type=mount,"
        "target=/run/secrets/agent-tinyfish-api-key,"
        "uid=65532,gid=65532,mode=0400",
    ]
    assert _directive(broker_text, "Tmpfs") == ["/run/secrets:rw,nosuid,nodev,mode=0755"]
    assert _directive(broker_text, "ReadOnly") == ["true"]
    assert _directive(broker_text, "NoNewPrivileges") == ["true"]
    assert _directive(broker_text, "DropCapability") == ["ALL"]
    assert _directive(broker_text, "PublishPort") == ["127.0.0.1:18015:18015"]
    assert _tokens(broker_text, "Requires") == {
        "agent-tools-network.service",
        "agent-tools-egress-network.service",
    }
    assert _tokens(broker_text, "After") == {
        "network-online.target",
        "agent-tools-network.service",
        "agent-tools-egress-network.service",
    }

    egress_text = _text(repo_root, f"{AGENT}/agentgateway-agents-egress.container")
    assert _directive(egress_text, "Image") == [DIGEST_IMAGE]
    assert _directive(egress_text, "AutoUpdate") == []
    assert _directive(egress_text, "ContainerName") == ["agentgateway-agents-egress"]
    assert _directive(egress_text, "Network") == [
        "agent-tools-egress.network:ip=10.89.80.3",
        "agent-egress.network",
    ]
    assert _directive(egress_text, "User") == ["65532:65532"]
    assert _directive(egress_text, "Exec") == ["--file /etc/agentgateway/agents-egress.yaml"]
    assert _directive(egress_text, "Volume") == [
        "/var/lib/materia/components/agent/gateway:/etc/agentgateway:ro,z"
    ]
    for name in ("Secret", "PublishPort", "Tmpfs", "Environment", "Entrypoint"):
        assert _directive(egress_text, name) == [], name
    assert _directive(egress_text, "ReadOnly") == ["true"]
    assert _directive(egress_text, "NoNewPrivileges") == ["true"]
    assert _directive(egress_text, "DropCapability") == ["ALL"]
    assert _tokens(egress_text, "Requires") == {
        "agent-tools-egress-network.service",
        "agent-egress-network.service",
    }
    assert _tokens(egress_text, "After") == {
        "network-online.target",
        "agent-tools-egress-network.service",
        "agent-egress-network.service",
    }
    assert "/run/secrets" not in _active(egress_text)

    for filename, subnet in (
        ("agent-tools.network", "10.89.79.0/24"),
        ("agent-tools-egress.network", "10.89.80.0/24"),
    ):
        network = _text(repo_root, f"{AGENT}/{filename}")
        assert _directive(network, "Subnet") == [subnet]
        assert _directive(network, "Options") == ["no_default_route=true"]
        assert _directive(network, "IPv6") == ["false"]
        assert _directive(network, "NetworkDeleteOnStop") == ["true"]
        assert _directive(network, "Internal") == []
        assert _directive(network, "NetworkName") == []

    broker_networks = {value.split(":", 1)[0] for value in _directive(broker_text, "Network")}
    egress_networks = {value.split(":", 1)[0] for value in _directive(egress_text, "Network")}
    assert "agent-egress.network" not in broker_networks
    assert "agent-tools.network" not in egress_networks
    for assistant in ("agent-gateway.network", "agent-proxy.network"):
        assert assistant not in broker_networks
        assert assistant not in egress_networks

    manifest = tomllib.loads(_text(repo_root, f"{AGENT}/MANIFEST.toml"))
    assert "agent-coding-github-token" in manifest["Secrets"]
    assert "agent-tinyfish-api-key" in manifest["Secrets"]
    rows = {row["Service"]: row for row in manifest["Services"]}
    assert rows["agentgateway-agents.service"]["RestartedBy"] == [
        "agentgateway-agents.container",
        "gateway/agents.yaml",
        "agent-tools.network",
        "agent-tools-egress.network",
    ]
    assert rows["agentgateway-agents-egress.service"]["RestartedBy"] == [
        "agentgateway-agents-egress.container",
        "gateway/agents-egress.yaml",
        "agent-tools-egress.network",
        "agent-egress.network",
    ]
    assert rows["agent-tools-network.service"]["RestartedBy"] == [
        "agent-tools.network",
        "agent-gateway-guard.sh",
        "agent-tools-guard.nft",
    ]

    for container in (
        "agentgateway-agents.container",
        "agentgateway-agents-egress.container",
    ):
        assert _directive(_text(repo_root, f"{AGENT}/{container}"), "Image") == [DIGEST_IMAGE]


def test_agent_tools_guard_dropin_and_service_surface(repo_root: Path) -> None:
    dropin = _text(
        repo_root,
        "units/hosts/server/state/rootfs/etc/systemd/system/"
        "agent-tools-network.service.d/10-guard.conf",
    )
    assert "ExecStartPost=/var/lib/materia/scripts/agent-gateway-guard.sh apply tools" in dropin
    assert "ExecStopPost=-/var/lib/materia/scripts/agent-gateway-guard.sh flush tools" in dropin
    assert "ExecStart=" not in dropin
    assert "ExecStartPre=" not in dropin
    assert not any(line.startswith("-ExecStartPost=") for line in dropin.splitlines())

    serve = _text(repo_root, "units/materia/state/components/host-jobs/tailscale-serve.sh")
    assert "serve --bg --service=svc:agent-tools --https=443 http://127.0.0.1:18015" in serve
    declared = re.search(r"^declared_services=\((.*)\)$", serve, re.MULTILINE)
    assert declared is not None
    assert "svc:agent-tools" in declared.group(1).split()
