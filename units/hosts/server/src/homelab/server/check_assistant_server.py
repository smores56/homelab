"""Assistant deployment assertions (ported from assistant-server.sh)."""

from __future__ import annotations

import json
import re

from .check import Context, Report

MATERIA_AGENT = "units/materia/state/components/agent"
RUNBOOK = "units/hosts/server/runbook.md"
ASSISTANT_QUADLET = f"{MATERIA_AGENT}/agent-local.container"
ASSISTANT_SEED = "units/boot-helper/src/homelab/boot_helper/server_services.py"
ASSISTANT_SEED_QUADLET = f"{MATERIA_AGENT}/agent-config.container"
ASSISTANT_CONFIG = f"{MATERIA_AGENT}/templates/opencode.json"
ASSISTANT_INSTRUCTIONS = f"{MATERIA_AGENT}/templates/AGENTS.md"
UPDATER_SCRIPT = f"{MATERIA_AGENT}/assistant-opencode-update.sh"


def _has_policy(policies: list[dict[str, object]], action: str, resource: str, effect: str) -> bool:
    return any(
        entry.get("action") == action
        and entry.get("resource") == resource
        and entry.get("effect") == effect
        for entry in policies
    )


def run(ctx: Context, report: Report) -> None:
    report.check(
        "the assistant runs the assistant image",
        ctx.has_line("Image=ghcr.io/smores56/homelab/assistant:latest", ASSISTANT_QUADLET),
    )
    report.check(
        "the assistant serves OpenCode from the entrypoint",
        ctx.has_line("Exec=serve --service --hostname 0.0.0.0", ASSISTANT_QUADLET),
    )
    report.check(
        "the assistant publishes the Serve route's port",
        ctx.has_line("PublishPort=127.0.0.1:49376:49376", ASSISTANT_QUADLET),
    )
    report.check(
        "the assistant joins only the sealed local, gateway and proxy networks",
        sorted(line for line in ctx.lines(ASSISTANT_QUADLET) if line.startswith("Network="))
        == [
            "Network=agent-gateway.network:ip=10.89.75.3",
            "Network=agent-local.network",
            "Network=agent-proxy.network:ip=10.89.78.3",
        ],
    )
    report.check(
        "the assistant carries the direct TinyFish key environment secret and proxy environment",
        ctx.has_line(
            "Secret=materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY",
            ASSISTANT_QUADLET,
        )
        and ctx.has_line("Environment=HTTPS_PROXY=http://10.89.78.2:18012", ASSISTANT_QUADLET)
        and ctx.has_line(
            "Environment=NO_PROXY=agent-model,localhost,127.0.0.1,::1,"
            "agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2",
            ASSISTANT_QUADLET,
        ),
    )
    report.check(
        "the direct key stays out of the config seed and template JSON",
        ctx.lacks("agent-tinyfish-api-key", ASSISTANT_SEED_QUADLET)
        and ctx.lacks("TINYFISH_API_KEY", ASSISTANT_SEED_QUADLET)
        and ctx.lacks("TINYFISH_API_KEY", ASSISTANT_CONFIG)
        and ctx.lacks("TINYFISH_API_KEY", ASSISTANT_SEED),
    )
    report.check(
        "the assistant runs unprivileged with every capability dropped",
        ctx.has_line("User=967:967", ASSISTANT_QUADLET),
    )
    report.check(
        "the assistant keeps no new privileges and drops every capability",
        ctx.has_line("NoNewPrivileges=true", ASSISTANT_QUADLET)
        and ctx.has_line("DropCapability=ALL", ASSISTANT_QUADLET),
    )

    config: dict[str, object] = {}
    if ctx.is_file(ASSISTANT_CONFIG):
        try:
            config = json.loads(ctx.text(ASSISTANT_CONFIG))
        except (ValueError, TypeError):
            config = {}
    permissions = config.get("permissions", [])
    if not isinstance(permissions, list):
        permissions = []
    report.check(
        "the assistant config leaves the mounted data plane allowed",
        not any(
            isinstance(entry, dict)
            and entry.get("action") == "external_directory"
            and entry.get("effect") != "allow"
            for entry in permissions
        ),
    )
    report.check(
        "the assistant mounts the book library read-only",
        ctx.has_line("Volume=/srv/books:/srv/books:ro", ASSISTANT_QUADLET),
    )
    report.check(
        "the assistant keeps the dataset writable at the assistant uid",
        ctx.has_line("Volume=/var/lib/state/agent/local:/opt/data:z", ASSISTANT_QUADLET),
    )
    volume_lines = [
        line.removeprefix("Volume=")
        for line in ctx.lines(ASSISTANT_QUADLET)
        if line.startswith("Volume=")
    ]
    writable_srv = [
        line
        for line in volume_lines
        if re.match(r"^/srv/(files|photos|music|books)", line) and not line.endswith(":ro")
    ]
    report.check(
        "the assistant's only writes are todos, notes and its own home", len(writable_srv) == 2
    )
    report.check(
        "the assistant no longer publishes the retired WebUI", ctx.lacks("18008", ASSISTANT_QUADLET)
    )

    report.check(
        "the config names the local model",
        ctx.has('"model": "local/local-agent"', ASSISTANT_CONFIG),
    )
    report.check(
        "the config points the local provider at the model container",
        ctx.has('"baseURL": "http://agent-model:8080/v1"', ASSISTANT_CONFIG),
    )
    report.check(
        "the config gives the local model tools and text limits",
        ctx.has('"context": 196608', ASSISTANT_CONFIG),
    )
    policies = config.get("policies", [])
    if not isinstance(policies, list):
        policies = []
    policy_list = [entry for entry in policies if isinstance(entry, dict)]
    report.check(
        "the assistant hard-limits providers, MCP servers and skills",
        _has_policy(policy_list, "provider.use", "*", "deny")
        and _has_policy(policy_list, "provider.use", "local", "allow")
        and _has_policy(policy_list, "mcp.use", "*", "deny")
        and _has_policy(policy_list, "mcp.use", "gateway", "allow")
        and not _has_policy(policy_list, "mcp.use", "tinyfish", "allow")
        and _has_policy(policy_list, "skill.use", "*", "deny"),
    )
    report.check(
        "the assistant hard-denies browser, rune, subagent and direct web tools",
        all(
            _has_policy(policy_list, "tool.use", resource, "deny")
            for resource in (
                "browser:*",
                "rune:*",
                "subagent:*",
                "webfetch:*",
            )
        )
        and not any(
            entry.get("action") == "tool.use" and entry.get("resource") == "websearch:*"
            for entry in policy_list
        )
        and not any(
            entry.get("action") == "tool.use" and entry.get("resource") == "tinyfish_fetch_content"
            for entry in policy_list
        ),
    )
    agents = config.get("agents", {})
    agent_map = agents if isinstance(agents, dict) else {}
    report.check(
        "the assistant disables the built-in coding agents",
        all(
            isinstance(agent_map.get(name), dict) and agent_map[name].get("disabled") is True
            for name in ("build", "plan", "general", "explore")
        ),
    )
    mcp = config.get("mcp", {})
    mcp_servers = mcp.get("servers", {}) if isinstance(mcp, dict) else {}
    gateway = mcp_servers.get("gateway", {}) if isinstance(mcp_servers, dict) else {}
    report.check(
        "the config enables built-in TinyFish websearch and names only the gateway remote MCP",
        config.get("websearch") == {"provider": "tinyfish"}
        and isinstance(mcp_servers, dict)
        and sorted(mcp_servers) == ["gateway"]
        and isinstance(gateway, dict)
        and gateway.get("type") == "remote"
        and gateway.get("url") == "http://10.89.75.2:18011/mcp"
        and gateway.get("oauth") is False
        and gateway.get("codemode") is False
        and ctx.text(ASSISTANT_CONFIG).count('"type": "remote"') == 1,
    )
    report.check(
        "the config removes the legacy TinyFish MCP and its policy entries",
        all(
            term not in ctx.text(ASSISTANT_CONFIG)
            for term in ("tinyfish_fetch_content", "websearch:*")
        )
        and not _has_policy(policy_list, "mcp.use", "tinyfish", "allow"),
    )
    report.check("the config never carries a provider key", ctx.lacks("apiKey", ASSISTANT_CONFIG))
    report.check(
        "the assistant instructions name the workspace and the read-only plane",
        ctx.has("/opt/data/workspace", ASSISTANT_INSTRUCTIONS),
    )
    instructions = ctx.text(ASSISTANT_INSTRUCTIONS)
    report.check(
        "the assistant instructions document gateway tools and built-in websearch as the only web path",
        all(
            term in instructions
            for term in (
                "`gateway` MCP",
                "Immich",
                "mail_folder_",
                "provider web UI",
                "not through a gateway tool",
                "Built-in `websearch`",
                "public or general",
                "never put `/srv` content",
                "`webfetch`",
                "remain the source for",
            )
        )
        and "calendar_" not in instructions,
    )

    report.check(
        "the seed reads the assistant password from the mounted Podman secret",
        ctx.has('os.path.join(secrets_dir, "agent-assistant-password")', ASSISTANT_SEED),
    )
    report.check(
        "the seed reads the assistant password in-process",
        ctx.has('with open(password_path, "rb") as handle', ASSISTANT_SEED),
    )
    report.check(
        "the seed renders the server port and SHELL into service.json",
        ctx.has('"port": 49376', ASSISTANT_SEED),
    )
    report.check(
        "the seed gives the server's shell tools a shell",
        ctx.has('"SHELL": "/bin/bash"', ASSISTANT_SEED),
    )
    report.check(
        "the seed keeps the service file owner-only",
        ctx.has("os.chmod(service, 0o600)", ASSISTANT_SEED),
    )
    report.check("the seed installs the templates read-only", ctx.has("0o444", ASSISTANT_SEED))
    report.check(
        "the seed creates the workspace and the OpenCode state",
        ctx.has('os.path.join(home, "workspace")', ASSISTANT_SEED),
    )
    report.check(
        "the seed unit orders the assistant server behind it",
        ctx.has_line("Before=agent-local.service", ASSISTANT_SEED_QUADLET),
    )
    report.check(
        "the seed unit mounts the state and template trees",
        ctx.has_line(
            "Volume=/var/lib/state/agent/local:/var/lib/state/agent/local:rw",
            ASSISTANT_SEED_QUADLET,
        )
        and ctx.has_line(
            "Volume=/var/lib/materia/components/agent/templates:"
            "/var/lib/materia/components/agent/templates:ro",
            ASSISTANT_SEED_QUADLET,
        ),
    )
    report.check(
        "the seed unit mounts the password as a Materia Podman secret",
        ctx.has_line(
            "Secret=materia-agent-assistant-password,type=mount,"
            "target=/run/secrets/agent-assistant-password,uid=0,gid=0,mode=0400",
            ASSISTANT_SEED_QUADLET,
        ),
    )
    report.check(
        "the seed unit provides the /run/secrets tmpfs",
        ctx.has_line("Tmpfs=/run/secrets:rw,nosuid,nodev,mode=0755", ASSISTANT_SEED_QUADLET),
    )
    report.check(
        "the seed unit no longer mounts the boot decrypt directory",
        ctx.lacks("/run/homelab/secrets", ASSISTANT_SEED_QUADLET),
    )

    report.check(
        "the updater verifies the release digest before it swaps",
        ctx.has("sha256sum -c -", UPDATER_SCRIPT),
    )
    report.check(
        "the updater keeps the previous tree as last-good", ctx.has("last_good", UPDATER_SCRIPT)
    )
    report.check(
        "the updater never executes the dataset tree as root",
        ctx.lacks('"$current/opencode"', UPDATER_SCRIPT),
    )
    report.check(
        "the updater proves the candidate inside the container",
        ctx.has("podman exec agent-local", UPDATER_SCRIPT),
    )
    report.check(
        "the updater's lock and scratch live outside the dataset",
        ctx.has("work=/var/lib/homelab/assistant-update", UPDATER_SCRIPT),
    )
    manifest = f"{MATERIA_AGENT}/MANIFEST.toml"
    report.check(
        "the updater rides the agent component with its timer",
        ctx.has('Service = "assistant-opencode-update.timer"', manifest)
        and ctx.has('Service = "assistant-opencode-update.service"', manifest),
    )
    report.check(
        "the updater timer is enabled by its component unit declaration",
        bool(
            re.search(
                r'Service = "assistant-opencode-update\.timer"(?:(?!\n\[\[).)*?Type = "unit"',
                ctx.text(manifest),
                re.DOTALL,
            )
        ),
    )
    report.check(
        "the updater service runs the installed component script",
        ctx.has_line(
            "ExecStart=/var/lib/materia/scripts/assistant-opencode-update.sh",
            f"{MATERIA_AGENT}/assistant-opencode-update.service",
        ),
    )

    runbook = ctx.text(RUNBOOK)
    report.check(
        "the runbook rotates the assistant password writer-before-reader and reloads the direct key",
        all(
            needle in runbook
            for needle in (
                "sudo systemctl restart agent-config.service",
                "sudo systemctl restart agent-local.service",
                "opencode service set env TINYFISH_API_KEY '<value>'",
                "`agentgateway-egress.service` is secret-free and does not restart",
                "sudo systemctl restart agent-config.service\n"
                "  sudo systemctl restart agent-local.service",
            )
        ),
    )
    report.check(
        "the runbook proves gateway MCP, built-in TinyFish websearch, proxy env and key-free service.json",
        all(
            needle in runbook
            for needle in (
                "http://10.89.75.2:18011/mcp",
                '{"provider": "tinyfish"}',
                "webfetch:*",
                "HTTPS_PROXY=http://10.89.78.2:18012",
                "NO_PROXY=agent-model,localhost,127.0.0.1,::1,"
                "agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2",
                "Secret=materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY",
                '.env | keys == ["SHELL"]',
                "X-API-Key",
                "sudo podman logs agent-local",
            )
        ),
    )
