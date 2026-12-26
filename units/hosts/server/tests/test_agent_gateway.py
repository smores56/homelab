"""Single agentgateway MCP broker, secret-free egress proxy and sealed networks."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from homelab.tooling._catalog import APP_IMAGES, app_image_ref

MATERIA = "components"
AGENT = f"{MATERIA}/agent/resources"
GATEWAY = f"{AGENT}/gateway"
BROKER = f"{GATEWAY}/config.yaml"
EGRESS = f"{GATEWAY}/egress.yaml"
IMMICH_SCHEMA = f"{GATEWAY}/immich.openapi.json"
POLICY = "units/platform/state/containers/policy.json"
ASSISTANT_CONFIG = "components/agent/resources/templates/opencode.json"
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
DEDICATED_NETWORKS = {
    "agent-gateway.network": "10.89.75.0/24",
    "agent-immich.network": "10.89.76.0/24",
}
ALLOWED_CONNECT_HOSTS = {
    "agent.tinyfish.ai",
    "api.tinyfish.ai",
    "github.com",
    "api.github.com",
    "codeload.github.com",
    "raw.githubusercontent.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "apk.cgr.dev",
    "9236a389bd48b984df91adc1bc924620.r2.cloudflarestorage.com",
    "mise-versions.jdx.dev",
    "tuf-repo.github.com",
    "tuf-repo-cdn.sigstore.dev",
    "accounts.firefox.com",
    "api.accounts.firefox.com",
    "oauth.accounts.firefox.com",
    "profile.accounts.firefox.com",
    "token.services.mozilla.com",
    "sync-1.services.mozilla.com",
    "firefox.settings.services.mozilla.com",
    "content-signature-2.cdn.mozilla.net",
    "opencode.ai",
    "models.opencode.ai",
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


def _allow_rules(segment: str) -> list[str]:
    return re.findall(r'- allow: \'mcp\.tool\.name == "([a-z_]+)"\'', segment)


def test_broker_config_serves_both_reviewed_endpoints_from_one_process() -> None:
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
        "  endpoints:\n"
    ) in broker
    assert broker.count("  - path:") == 2
    assert "  - path: /assistant/mcp\n" in broker
    assert "  - path: /coding/mcp\n" in broker
    assert broker.count("  - name:") == 4
    assert broker.count("backendAuth:") == 4
    assert broker.count("requestHeaderModifier:") == 1
    assert "value:" not in broker
    assert "deny:" not in broker
    assert "connect:" not in broker
    assert "mode: tunnel" not in broker
    assert "frontendPolicies:" not in broker
    assert "binds:" not in broker
    assert "routes:" not in broker
    assert "http://" in broker and "https://" not in broker
    assert "18012" not in broker
    assert "agent-proxy" not in broker
    assert "agent-tools" not in broker
    assert "fastmail" not in broker.lower()
    assert "jmap" not in broker.lower()
    assert broker.count("file: /run/secrets/agent-immich-api-key") == 1
    assert broker.count("file: /run/secrets/agent-coding-github-token") == 1
    assert broker.count("file: /run/secrets/agent-tinyfish-api-key") == 2
    assert re.findall(r"^\s*host:\s*(\S+)$", broker, re.MULTILINE) == [
        "10.89.76.3:2283",
        "http://10.89.75.4:18017/mcp",
        "http://10.89.75.4:18016/mcp",
        "http://10.89.75.4:18017/mcp",
    ]
    assert (
        "        backendAuth:\n"
        "          credentials:\n"
        "          - location:\n"
        "              header:\n"
        "                name: x-api-key\n"
        '                prefix: ""\n'
        "            key:\n"
        "              file: /run/secrets/agent-immich-api-key\n"
        "        requestHeaderModifier:\n"
        "          set:\n"
        "            Host: immich-server:2283\n"
    ) in broker
    assert broker.index("file: /run/secrets/agent-immich-api-key") < broker.index(
        "      requestHeaderModifier:"
    )
    assistant = broker.split("- path: /assistant/mcp", 1)[1].split("- path: /coding/mcp", 1)[0]
    coding = broker.split("- path: /coding/mcp", 1)[1]
    assert _allow_rules(assistant) == [*IMMICH_TOOLS, "search"]
    assert _allow_rules(coding) == [*GITHUB_TOOLS, "search"]
    assert assistant.count("- allow:") == 8
    assert coding.count("- allow:") == 34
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
    assert "/api/assets" not in immich_schema["paths"]


def test_egress_config_is_one_secret_free_connect_and_mcp_forwarder() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    egress = _active(_text(repo_root, EGRESS)).rstrip("\n")
    assert _top_level_keys(egress) == ["config", "gateways", "frontendPolicies", "routes"]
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
        "    bindAddress: 10.89.75.4\n"
        "  github:\n"
        "    port: 18016\n"
        "    bindAddress: 10.89.75.4\n"
        "  tinyfish:\n"
        "    port: 18017\n"
        "    bindAddress: 10.89.75.4\n"
        "frontendPolicies:\n"
        "  connect:\n"
        "    mode: route\n"
        "routes:\n"
    ) in egress
    assert re.findall(r"^\s*(?:- )?port:\s*(\d+)$", egress, re.MULTILINE) == [
        "18012",
        "18016",
        "18017",
    ]
    assert re.findall(r"^\s*bindAddress:\s*(\S+)$", egress, re.MULTILINE) == [
        "10.89.75.4",
        "10.89.75.4",
        "10.89.75.4",
    ]
    assert egress.count("- gateways: [egress]") == len(ALLOWED_CONNECT_HOSTS)
    connect_hosts = re.findall(r"^  hostnames: \[([a-z0-9.-]+)\]$", egress, re.MULTILINE)
    assert len(connect_hosts) == len(ALLOWED_CONNECT_HOSTS)
    assert set(connect_hosts) == ALLOWED_CONNECT_HOSTS
    for host in ALLOWED_CONNECT_HOSTS:
        assert (
            f"- gateways: [egress]\n  hostnames: [{host}]\n  backends:\n  - host: {host}:443\n"
        ) in egress
    assert "binds:" not in egress
    assert "mode: tunnel" not in egress
    assert "mode: internal" not in egress
    assert "tcpRoutes:" not in egress
    assert 'hostname: "*"' not in egress
    assert egress.endswith(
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
    assert "0.0.0.0" not in egress
    assert "dynamic" not in egress.lower()


def test_broker_and_egress_quadlets_are_split_digest_pinned_and_passwordless() -> None:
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
        "materia-agent-coding-github-token,type=mount,"
        "target=/run/secrets/agent-coding-github-token,uid=65532,gid=65532,mode=0400",
        "materia-agent-tinyfish-api-key,type=mount,target=/run/secrets/agent-tinyfish-api-key,"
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
        "agent-gateway.network:ip=10.89.75.4",
        "agent-egress.network",
    ]
    assert _directive(proxy_text, "User") == ["65532:65532"]
    assert _directive(proxy_text, "Exec") == ["--file /etc/agentgateway/egress.yaml"]
    assert _directive(proxy_text, "Volume") == [
        "/var/lib/materia/components/agent/gateway:/etc/agentgateway:ro,z"
    ]
    for name in ("Secret", "PublishPort", "Environment", "Entrypoint"):
        assert _directive(proxy_text, name) == [], name
    assert _directive(proxy_text, "Tmpfs") == ["/tmp:rw,size=64m"]
    assert _directive(proxy_text, "ReadOnly") == ["true"]
    assert _directive(proxy_text, "NoNewPrivileges") == ["true"]
    assert _directive(proxy_text, "DropCapability") == ["ALL"]
    assert _tokens(proxy_text, "Requires") == {
        "agent-gateway-network.service",
        "agent-egress-network.service",
    }
    assert _tokens(proxy_text, "After") == {
        "network-online.target",
        "agent-gateway-network.service",
        "agent-egress-network.service",
    }
    assert "/run/secrets" not in _active(proxy_text)

    manifest = tomllib.loads(_text(repo_root, "components/agent/component.toml"))
    assert manifest["Secrets"] == [
        "agent-assistant-password",
        "agent-coding-github-token",
        "agent-coding-password",
        "agent-immich-api-key",
        "agent-tinyfish-api-key",
    ]
    rows = {row["Service"]: row for row in manifest["Services"]}
    assert rows["agentgateway.service"]["RestartedBy"] == [
        "agentgateway.container",
        "gateway/config.yaml",
        "gateway/immich.openapi.json",
        "agent-gateway.network",
        "agent-immich.network",
    ]
    assert rows["agentgateway-egress.service"]["RestartedBy"] == [
        "agentgateway-egress.container",
        "gateway/egress.yaml",
        "agent-gateway.network",
        "agent-egress.network",
    ]
    assert "agentgateway-agents.service" not in rows
    assert "agentgateway-agents-egress.service" not in rows
    assert "agent-config.service" not in rows


def test_old_adapters_guards_and_jmap_are_absent() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    assert app_image_ref("agent-jmap") is None
    assert not any("agent-jmap" in row for row in APP_IMAGES)
    assert not any("agent-egress" in row for row in APP_IMAGES)
    for relative in (
        f"{AGENT}/agent-jmap.container",
        f"{AGENT}/agent-jmap.network",
        f"{GATEWAY}/fastmail.openapi.json",
        f"{AGENT}/agentgateway-agents.container",
        f"{AGENT}/agentgateway-agents-egress.container",
        f"{GATEWAY}/agents.yaml",
        f"{GATEWAY}/agents-egress.yaml",
        f"{AGENT}/agent-gateway-guard.sh",
        f"{AGENT}/agent-gateway-guard.nft",
        f"{AGENT}/agent-proxy-guard.nft",
        f"{AGENT}/agent-tools-guard.nft",
        f"{AGENT}/agent-proxy.network",
        f"{AGENT}/agent-tools.network",
        f"{AGENT}/agent-tools-egress.network",
        f"{AGENT}/agent-config.container",
        f"{AGENT}/assistant-opencode-update.sh",
        f"{AGENT}/assistant-opencode-update.service",
        f"{AGENT}/assistant-opencode-update.timer",
        "units/hosts/server/state/rootfs/etc/systemd/system/"
        "agent-gateway-network.service.d/10-guard.conf",
        "units/hosts/server/state/rootfs/etc/systemd/system/"
        "agent-proxy-network.service.d/10-guard.conf",
        "units/hosts/server/state/rootfs/etc/systemd/system/"
        "agent-tools-network.service.d/10-guard.conf",
    ):
        assert not (repo_root / relative).exists(), relative
    namespace_mounts = sorted(
        path.relative_to(repo_root).as_posix()
        for path in (repo_root / MATERIA).glob("*/resources/*.container")
        if "agent-fastmail-api-token" in path.read_text(encoding="utf-8")
    )
    assert namespace_mounts == []
    serve = _text(repo_root, "components/host-jobs/resources/tailscale-serve.sh")
    assert "svc:agent-tools" not in serve
    declared = re.search(r"^declared_services=\((.*)\)$", serve, re.MULTILINE)
    assert declared is not None
    assert "svc:wallpapers" in declared.group(1).split()


def test_networks_keep_bridge_shape_and_fixed_ipv4_addresses() -> None:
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
    local_network = _text(repo_root, f"{AGENT}/agent-local.network")
    assert _directive(local_network, "Options") == ["no_default_route=true"]
    assert _directive(local_network, "Internal") == []

    expected = {
        "agent/resources/agent-local.container": {
            "agent-local.network": None,
            "agent-gateway.network": "10.89.75.3",
        },
        "agent/resources/agentgateway.container": {
            "agent-gateway.network": "10.89.75.2",
            "agent-immich.network": "10.89.76.2",
        },
        "agent/resources/agentgateway-egress.container": {
            "agent-gateway.network": "10.89.75.4",
        },
        "immich/resources/immich-server.container": {
            "agent-immich.network": "10.89.76.3",
        },
    }
    for relative, assignments in expected.items():
        networks = _directive(_text(repo_root, f"{MATERIA}/{relative}"), "Network")
        for network, address in assignments.items():
            if address is None:
                assert network in networks, (relative, network, networks)
            else:
                assert f"{network}:ip={address}" in networks, (relative, network, networks)

    containers = sorted((repo_root / MATERIA).glob("*/resources/*.container"))
    for path in containers:
        text = path.read_text(encoding="utf-8")
        for value in _directive(text, "Network"):
            base = value.split(":", 1)[0]
            if base in DEDICATED_NETWORKS:
                assert re.fullmatch(rf"{re.escape(base)}:ip=10\.89\.[0-9]+\.[0-9]+", value), (
                    path,
                    value,
                )


def test_assistant_template_names_gateway_endpoint_and_no_direct_key() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    config_text = _text(repo_root, ASSISTANT_CONFIG)
    config: dict[str, Any] = json.loads(config_text)
    servers = config["mcp"]["servers"]
    assert servers == {
        "gateway": {
            "type": "remote",
            "url": "http://10.89.75.2:18011/assistant/mcp",
            "oauth": False,
        }
    }
    assert "websearch" not in config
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
    assert "TINYFISH" not in config_text.upper()
    assert config_text.count('"type": "remote"') == 1


def test_assistant_container_has_no_tinyfish_env_or_direct_key() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    local_text = _text(repo_root, f"{AGENT}/agent-local.container")
    assert _directive(local_text, "Network") == [
        "agent-local.network",
        "agent-gateway.network:ip=10.89.75.3",
    ]
    assert _directive(local_text, "Secret") == [
        "materia-agent-assistant-password,type=env,target=OPENCODE_SERVER_PASSWORD"
    ]
    environments = _directive(local_text, "Environment")
    assert "HTTPS_PROXY=http://10.89.75.4:18012" in environments
    assert (
        "NO_PROXY=agent-model,agentgateway,agentgateway-egress,localhost,127.0.0.1,::1,10.89.75.2,10.89.75.4"
        in environments
    )
    for path in (
        f"{AGENT}/agent-local.container",
        ASSISTANT_CONFIG,
        f"{AGENT}/agentgateway.container",
        f"{AGENT}/agentgateway-egress.container",
    ):
        text = _text(repo_root, path)
        assert "TINYFISH_API_KEY" not in text, path
    for path in (
        ASSISTANT_CONFIG,
        f"{AGENT}/agent-local.container",
        f"{AGENT}/agentgateway-egress.container",
    ):
        assert "agent-tinyfish-api-key" not in _text(repo_root, path), path
    assert "agent-tinyfish-api-key" in _text(repo_root, f"{AGENT}/agentgateway.container")
