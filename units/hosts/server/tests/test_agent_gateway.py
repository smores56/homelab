"""agentgateway broker, egress proxy, split networks and fixed-address invariants."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from homelab.tooling._catalog import APP_IMAGES, app_image_ref

MATERIA = "units/materia/state/components"
AGENT = f"{MATERIA}/agent"
GATEWAY = f"{AGENT}/gateway"
BROKER = f"{GATEWAY}/config.yaml"
EGRESS = f"{GATEWAY}/egress.yaml"
IMMICH_SCHEMA = f"{GATEWAY}/immich.openapi.json"
POLICY = "units/platform/state/containers/policy.json"
ASSISTANT_CONFIG = "units/materia/state/components/agent/templates/opencode.json"
DIGEST_IMAGE = (
    "cr.agentgateway.dev/agentgateway@sha256:"
    "d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695"
)
IMMICH_TOOLS = [
    "immich_album_list",
    "immich_album_create",
    "immich_album_rename",
    "immich_album_delete",
    "immich_album_add_asset",
    "immich_album_remove_asset",
    "immich_asset_search",
]
ALLOWED_TOOLS = [*IMMICH_TOOLS]
DEDICATED_NETWORKS = {
    "agent-gateway.network": "10.89.75.0/24",
    "agent-proxy.network": "10.89.78.0/24",
    "agent-tools.network": "10.89.79.0/24",
    "agent-tools-egress.network": "10.89.80.0/24",
    "agent-immich.network": "10.89.76.0/24",
}


def _active(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    )


def _text(repo_root: Path, relative: str) -> str:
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


def _operations(schema: dict[str, Any]) -> dict[tuple[str, str], str]:
    return {
        (path, method.lower()): operation["operationId"]
        for path, methods in schema["paths"].items()
        for method, operation in methods.items()
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }


def test_broker_config_exposes_only_the_curated_immich_target() -> None:
    repo_root = Path(__file__).resolve().parents[4]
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
        "    port: 18011\n"
        "    bindAddress: 10.89.75.2\n"
        "mcp:\n"
        "  gateways: [mcp]\n"
        "  prefixMode: never\n"
        "  targets:\n"
    ) in broker
    assert (
        "  - name: immich\n"
        "    openapi:\n"
        "      schema:\n"
        "        file: /etc/agentgateway/immich.openapi.json\n"
        "      host: 10.89.76.3:2283\n"
    ) in broker
    assert broker.count("  - name:") == 1
    assert "fastmail" not in broker.lower()
    assert "jmap" not in broker.lower()
    assert "mail_folder" not in broker
    assert "18013" not in broker
    assert "connect:" not in broker
    assert "mode: tunnel" not in broker
    assert "frontendPolicies:" not in broker
    assert "binds:" not in broker
    assert "routes:" not in broker
    assert "http://" not in broker and "https://" not in broker
    assert "18012" not in broker
    assert "agent-proxy" not in broker
    assert re.findall(r"^\s*host:\s*(\S+)$", broker, re.MULTILINE) == [
        "10.89.76.3:2283",
    ]
    assert (
        "    policies:\n"
        "      backendAuth:\n"
        "        credentials:\n"
        "        - location:\n"
        "            header:\n"
        "              name: x-api-key\n"
        '              prefix: ""\n'
        "          key:\n"
        "            file: /run/secrets/agent-immich-api-key\n"
        "      requestHeaderModifier:\n"
        "        set:\n"
        "          Host: immich-server:2283\n"
    ) in broker
    assert broker.count("backendAuth:") == 1
    assert broker.count("requestHeaderModifier:") == 1
    assert broker.index("            file: /run/secrets/agent-immich-api-key\n") < broker.index(
        "      requestHeaderModifier:"
    )
    assert "remove:" not in broker
    assert "value:" not in broker
    assert "deny:" not in broker
    assert "  policies:\n    mcpAuthorization:\n      rules:\n" in broker
    rules = re.findall(
        r'^      - allow: \'mcp\.tool\.name == "([a-z_]+)"\'$',
        broker,
        re.MULTILINE,
    )
    assert rules == IMMICH_TOOLS
    assert broker.count("- allow:") == len(IMMICH_TOOLS) == 7
    assert not (repo_root / f"{GATEWAY}/fastmail.openapi.json").exists()

    immich_schema = json.loads(_text(repo_root, IMMICH_SCHEMA))
    assert immich_schema["openapi"].startswith("3.0")
    immich_operations = _operations(immich_schema)
    assert immich_operations == {
        ("/api/albums", "get"): "immich_album_list",
        ("/api/albums", "post"): "immich_album_create",
        ("/api/albums/{album_id}", "patch"): "immich_album_rename",
        ("/api/albums/{album_id}", "delete"): "immich_album_delete",
        ("/api/albums/{album_id}/assets", "put"): "immich_album_add_asset",
        ("/api/albums/{album_id}/assets", "delete"): "immich_album_remove_asset",
        ("/api/search/metadata", "post"): "immich_asset_search",
    }
    assert sorted(immich_operations.values()) == sorted(IMMICH_TOOLS)
    assert len(immich_operations) == len(set(immich_operations.values())) == 7
    assert "/api/assets" not in immich_schema["paths"]
    assert not any(
        "asset_delete" in name or "delete_asset" in name for name in immich_operations.values()
    )
    assert not any(path.startswith("/api/assets") for path in immich_schema["paths"])


def test_egress_config_is_tunnel_sni_pinned_without_an_os_port_443_socket() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    egress = _active(_text(repo_root, EGRESS)).rstrip("\n")
    assert _top_level_keys(egress) == ["config", "gateways", "frontendPolicies", "binds"]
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
        "  egress:\n"
        "    port: 18012\n"
        "    bindAddress: 10.89.78.2\n"
        "frontendPolicies:\n"
        "  connect:\n"
        "    mode: tunnel\n"
    ) in egress
    assert re.findall(r"^\s*(?:- )?port:\s*(\d+)$", egress, re.MULTILINE) == ["18012", "443"]
    assert re.findall(r"^\s*bindAddress:\s*(\S+)$", egress, re.MULTILINE) == ["10.89.78.2"]
    assert egress.endswith(
        "binds:\n"
        "- mode: internal\n"
        "  port: 443\n"
        "  protocol: TLS\n"
        "  listeners:\n"
        "  - name: sni\n"
        '    hostname: "*"\n'
        "    protocol: TLS\n"
        "    tcpRoutes:\n"
        "    - hostnames:\n"
        "      - agent.tinyfish.ai\n"
        "      backends:\n"
        "      - host: agent.tinyfish.ai:443"
    )
    assert egress.count("mode: internal") == 1
    assert egress.count('hostname: "*"') == 1
    assert egress.count("tcpRoutes:") == 1
    assert egress.count("- host: agent.tinyfish.ai:443") == 1
    assert "mcp" not in egress.lower()
    assert "targets:" not in egress
    assert "/run/secrets" not in egress
    assert "backendAuth" not in egress
    assert "0.0.0.0" not in egress


def test_gateway_catalog_digest_policy_and_quadlets_are_split_and_secret_free_proxy() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    assert app_image_ref("agentgateway") == DIGEST_IMAGE
    assert f"agentgateway|{DIGEST_IMAGE}" in APP_IMAGES
    assert not any("cr.agentgateway.dev/agentgateway:" in row for row in APP_IMAGES)
    policy = json.loads(_text(repo_root, POLICY))
    assert policy == {"default": [{"type": "insecureAcceptAnything"}]}

    broker_text = _text(repo_root, f"{AGENT}/agentgateway.container")
    assert _directive(broker_text, "Image") == [DIGEST_IMAGE]
    assert _directive(broker_text, "AutoUpdate") == []
    assert _directive(broker_text, "ContainerName") == ["agentgateway"]
    assert _directive(broker_text, "Network") == [
        "agent-gateway.network:ip=10.89.75.2",
        "agent-immich.network:ip=10.89.76.2",
    ]
    assert _directive(broker_text, "User") == ["65532:65532"]
    assert _directive(broker_text, "Exec") == ["--file /etc/agentgateway/config.yaml"]
    assert _directive(broker_text, "Volume") == [
        "/var/lib/materia/components/agent/gateway:/etc/agentgateway:ro,z"
    ]
    assert _directive(broker_text, "Secret") == [
        "materia-agent-immich-api-key,type=mount,target=/run/secrets/agent-immich-api-key,"
        "uid=65532,gid=65532,mode=0400",
    ]
    assert _directive(broker_text, "Tmpfs") == [
        "/run/secrets:rw,nosuid,nodev,mode=0755",
        "/tmp:rw,size=64m",
    ]
    assert _directive(broker_text, "ReadOnly") == ["true"]
    assert _directive(broker_text, "NoNewPrivileges") == ["true"]
    assert _directive(broker_text, "DropCapability") == ["ALL"]
    assert _directive(broker_text, "PublishPort") == []
    assert _tokens(broker_text, "Requires") == {
        "agent-gateway-network.service",
        "agent-immich-network.service",
    }
    assert _tokens(broker_text, "After") == {
        "network-online.target",
        "agent-gateway-network.service",
        "agent-immich-network.service",
    }

    proxy_text = _text(repo_root, f"{AGENT}/agentgateway-egress.container")
    assert _directive(proxy_text, "Image") == [DIGEST_IMAGE]
    assert _directive(proxy_text, "AutoUpdate") == []
    assert _directive(proxy_text, "ContainerName") == ["agentgateway-egress"]
    assert _directive(proxy_text, "Network") == [
        "agent-proxy.network:ip=10.89.78.2",
        "agent-egress.network",
    ]
    assert _directive(proxy_text, "User") == ["65532:65532"]
    assert _directive(proxy_text, "Exec") == ["--file /etc/agentgateway/egress.yaml"]
    assert _directive(proxy_text, "Volume") == [
        "/var/lib/materia/components/agent/gateway:/etc/agentgateway:ro,z"
    ]
    assert _directive(proxy_text, "Secret") == []
    assert "x-fastmail-api-token" not in _active(proxy_text)
    assert "x-api-key" not in _active(proxy_text)
    assert "backendAuth" not in _active(proxy_text)
    assert _directive(proxy_text, "ReadOnly") == ["true"]
    assert _directive(proxy_text, "NoNewPrivileges") == ["true"]
    assert _directive(proxy_text, "DropCapability") == ["ALL"]
    assert _directive(proxy_text, "PublishPort") == []
    assert _tokens(proxy_text, "Requires") == {
        "agent-proxy-network.service",
        "agent-egress-network.service",
    }
    assert _tokens(proxy_text, "After") == {
        "network-online.target",
        "agent-proxy-network.service",
        "agent-egress-network.service",
    }
    broker_networks = {value.split(":", 1)[0] for value in _directive(broker_text, "Network")}
    proxy_networks = {value.split(":", 1)[0] for value in _directive(proxy_text, "Network")}
    assert broker_networks.isdisjoint(proxy_networks)
    assert "agent-proxy.network" not in broker_networks
    assert "agent-egress.network" not in broker_networks
    assert "agent-gateway.network" not in proxy_networks


def test_retired_jmap_adapter_and_fastmail_schema_are_absent() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    assert app_image_ref("agent-jmap") is None
    assert not any("agent-jmap" in row for row in APP_IMAGES)
    for relative in (
        f"{AGENT}/agent-jmap.container",
        f"{AGENT}/agent-jmap.network",
        f"{GATEWAY}/fastmail.openapi.json",
    ):
        assert not (repo_root / relative).exists(), relative
    namespace_mounts = sorted(
        path.relative_to(repo_root).as_posix()
        for path in (repo_root / MATERIA).glob("*/*.container")
        if "agent-fastmail-api-token" in path.read_text(encoding="utf-8")
    )
    assert namespace_mounts == []
    assert "fastmail" not in _active(_text(repo_root, BROKER)).lower()
    manifest = tomllib.loads(_text(repo_root, f"{AGENT}/MANIFEST.toml"))
    rows = {row["Service"]: row for row in manifest["Services"]}
    assert "agent-jmap.service" not in rows
    assert rows["agentgateway.service"]["RestartedBy"] == [
        "agentgateway.container",
        "gateway/config.yaml",
        "gateway/immich.openapi.json",
        "agent-gateway.network",
        "agent-immich.network",
    ]


def test_dedicated_networks_and_every_member_have_fixed_ipv4_addresses() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    for filename, subnet in DEDICATED_NETWORKS.items():
        text = _text(repo_root, f"{AGENT}/{filename}")
        assert _directive(text, "Subnet") == [subnet], filename
        assert _directive(text, "Options") == ["no_default_route=true"], filename
        assert _directive(text, "IPv6") == ["false"], filename
        assert _directive(text, "NetworkDeleteOnStop") == ["true"], filename
        assert _directive(text, "Internal") == [], filename
        assert _directive(text, "NetworkName") == [], filename
    egress_network = _text(repo_root, f"{AGENT}/agent-egress.network")
    assert _directive(egress_network, "IPv6") == ["false"]
    assert _directive(egress_network, "NetworkDeleteOnStop") == ["true"]
    assert _directive(egress_network, "Subnet") == []
    assert _directive(egress_network, "Options") == []
    assert _directive(egress_network, "Internal") == []

    expected = {
        "agent/agent-local.container": {
            "agent-gateway.network": "10.89.75.3",
            "agent-proxy.network": "10.89.78.3",
        },
        "agent/agentgateway.container": {
            "agent-gateway.network": "10.89.75.2",
            "agent-immich.network": "10.89.76.2",
        },
        "agent/agentgateway-egress.container": {
            "agent-proxy.network": "10.89.78.2",
        },
        "agent/agentgateway-agents.container": {
            "agent-tools.network": "10.89.79.2",
            "agent-tools-egress.network": "10.89.80.2",
        },
        "agent/agentgateway-agents-egress.container": {
            "agent-tools-egress.network": "10.89.80.3",
        },
        "immich/immich-server.container": {
            "agent-immich.network": "10.89.76.3",
        },
    }
    for relative, assignments in expected.items():
        networks = _directive(_text(repo_root, f"{MATERIA}/{relative}"), "Network")
        for network, address in assignments.items():
            assert f"{network}:ip={address}" in networks, (relative, network, networks)

    containers = sorted((repo_root / MATERIA).glob("*/*.container"))
    for path in containers:
        text = path.read_text(encoding="utf-8")
        for value in _directive(text, "Network"):
            base = value.split(":", 1)[0]
            if base in DEDICATED_NETWORKS:
                assert re.fullmatch(rf"{re.escape(base)}:ip=10\.89\.[0-9]+\.[0-9]+", value), (
                    path,
                    value,
                )


def test_assistant_template_names_only_gateway_mcp_and_enables_builtin_websearch() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    config_text = _text(repo_root, ASSISTANT_CONFIG)
    config: dict[str, Any] = json.loads(config_text)
    servers = config["mcp"]["servers"]
    assert servers == {
        "gateway": {
            "type": "remote",
            "url": "http://10.89.75.2:18011/mcp",
            "oauth": False,
            "codemode": False,
        }
    }
    assert config["websearch"] == {"provider": "tinyfish"}
    policies = config["policies"]
    for policy in (
        {"action": "provider.use", "resource": "*", "effect": "deny"},
        {"action": "provider.use", "resource": "local", "effect": "allow"},
        {"action": "mcp.use", "resource": "*", "effect": "deny"},
        {"action": "mcp.use", "resource": "gateway", "effect": "allow"},
        {"action": "tool.use", "resource": "webfetch:*", "effect": "deny"},
        {"action": "tool.use", "resource": "browser:*", "effect": "deny"},
        {"action": "tool.use", "resource": "rune:*", "effect": "deny"},
        {"action": "tool.use", "resource": "subagent:*", "effect": "deny"},
        {"action": "skill.use", "resource": "*", "effect": "deny"},
    ):
        assert policy in policies
    for removed in (
        {"action": "mcp.use", "resource": "tinyfish", "effect": "allow"},
        {"action": "tool.use", "resource": "websearch:*", "effect": "deny"},
        {"action": "tool.use", "resource": "tinyfish_fetch_content", "effect": "deny"},
    ):
        assert removed not in policies
    assert "http://agentgateway" not in config_text
    assert config_text.count('"type": "remote"') == 1


def test_assistant_container_carries_direct_key_and_proxy_environment() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    local_text = _text(repo_root, f"{AGENT}/agent-local.container")
    assert _directive(local_text, "Network") == [
        "agent-local.network",
        "agent-gateway.network:ip=10.89.75.3",
        "agent-proxy.network:ip=10.89.78.3",
    ]
    assert _directive(local_text, "Secret") == [
        "materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY"
    ]
    environments = _directive(local_text, "Environment")
    assert "HTTPS_PROXY=http://10.89.78.2:18012" in environments
    assert (
        "NO_PROXY=agent-model,localhost,127.0.0.1,::1,"
        "agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2" in environments
    )
    for path in (
        f"{AGENT}/agent-config.container",
        ASSISTANT_CONFIG,
        f"{AGENT}/agentgateway.container",
        f"{AGENT}/agentgateway-egress.container",
    ):
        assert "TINYFISH_API_KEY" not in _text(repo_root, path), path
        assert "agent-tinyfish-api-key" not in _text(repo_root, path), path
