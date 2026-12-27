"""Agent MCP tool allowlists, endpoint separation and laptop owner gates."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from homelab.control.inventory.materia_source import OWNER_MIGRATION_SECRETS

MATERIA = "components"
SERVER_BROKER = f"{MATERIA}/agent/resources/gateway/config.yaml"
LAPTOP_BROKER = f"{MATERIA}/agent-laptop/resources/gateway/agents.yaml"
LAPTOP_EGRESS = f"{MATERIA}/agent-laptop/resources/gateway/agents-egress.yaml"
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
IMMICH_TOOLS = [
    "immich_album_list",
    "immich_album_create",
    "immich_album_rename",
    "immich_album_delete",
    "immich_album_add_asset",
    "immich_album_remove_asset",
    "immich_asset_search",
]


def _active(path: Path) -> str:
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )


def _rules(segment: str) -> list[str]:
    return re.findall(r'- allow: \'mcp\.tool\.name == "([a-z_]+)"\'', segment)


def test_server_broker_separates_assistant_and_coding_tool_surfaces(
    repo_root: Path,
) -> None:
    broker = _active(repo_root / SERVER_BROKER)
    assistant = broker.split("- path: /assistant/mcp", 1)[1].split("- path: /coding/mcp", 1)[0]
    coding = broker.split("- path: /coding/mcp", 1)[1]
    assert _rules(assistant) == [*IMMICH_TOOLS, "search"]
    assert _rules(coding) == [*GITHUB_TOOLS, "search"]
    assert broker.count("- path:") == 2
    assert broker.count("backendAuth:") == 4
    assert "remember" not in broker.lower()
    assert "mail" not in broker.lower()
    assert "calendar" not in broker.lower()
    assert "fastmail" not in broker.lower()
    assert "jmap" not in broker.lower()
    assert "fetch_content" not in broker
    assert "run_secret_scanning" not in broker
    assert "create_repository" not in broker
    assert "fork_repository" not in broker


def test_laptop_broker_has_same_coding_tool_surface_and_gated_credentials(
    repo_root: Path,
) -> None:
    broker = _active(repo_root / LAPTOP_BROKER)
    assert broker.count("- path: /coding/mcp") == 1
    assert _rules(broker) == [*GITHUB_TOOLS, "search"]
    assert broker.count("backendAuth:") == 2
    assert broker.count("file: /run/secrets/agent-laptop-github-token") == 1
    assert broker.count("file: /run/secrets/agent-laptop-tinyfish-api-key") == 1
    assert "agent-laptop-tools" not in broker
    assert "agent-proxy" not in broker
    config = tomllib.loads(
        (repo_root / "components/agent-laptop/component.toml").read_text(encoding="utf-8")
    )
    assert "agent-laptop-github-token" not in config["Secrets"]
    assert "agent-laptop-tinyfish-api-key" not in config["Secrets"]
    assert set(OWNER_MIGRATION_SECRETS["agent-laptop"]) == {
        "agent-laptop-github-token",
        "agent-laptop-tinyfish-api-key",
    }
    container = (
        repo_root / f"{MATERIA}/agent-laptop/resources/agent-laptop-agentgateway.container"
    ).read_text()
    assert "materia-agent-laptop-github-token" in container
    assert "materia-agent-laptop-tinyfish-api-key" in container
    broker_text = (repo_root / LAPTOP_BROKER).read_text()
    assert "/run/secrets/agent-laptop-github-token" in broker_text
    assert "/run/secrets/agent-laptop-tinyfish-api-key" in broker_text
    assert _active(repo_root / LAPTOP_EGRESS) == _active(
        repo_root / "components/agent/resources/gateway/egress.yaml"
    )
