"""Contracts for the rootful agent entrypoint, config templates and browser."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

AGENT = Path("units/materia/state/components/agent")
LAPTOP = Path("units/materia/state/components/agent-laptop")
SHARED = Path("units/materia/state/components/agent-config")
COMMON = Path("units/dotfiles/common/state/home/.config")
ENGINE = Path("units/dotfiles/engine/state/global")

PLUGIN_FILES = (
    "plugin.toml",
    "index.ts",
    "init.ts",
    "rpc.ts",
    "lib/activity.ts",
    "lib/context.ts",
    "lib/relay.ts",
    "lib/runtime.ts",
    "lib/state.ts",
    "lib/tools.ts",
)


def _read(repo_root: Path, relative: Path) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def _template(repo_root: Path, component: Path, relative: str) -> str:
    return _read(repo_root, component / "templates/coding" / relative)


def test_shared_coding_templates_match_dotfiles_sources(repo_root: Path) -> None:
    common_agents = _read(repo_root, COMMON / "opencode/AGENTS.md")
    common_shell = _read(repo_root, COMMON / "shell/opencode/bash")
    common_plugin = repo_root / COMMON / "opencode/plugins/one-coordinator"
    plugin_files = sorted(
        path.relative_to(common_plugin).as_posix()
        for path in common_plugin.rglob("*")
        if path.is_file()
    )
    assert set(plugin_files) == set(PLUGIN_FILES)
    mise_profile = _read(repo_root, ENGINE / "mise.agent.toml")

    assert _template(repo_root, SHARED, "AGENTS.md") == common_agents
    assert _template(repo_root, SHARED, "shell/opencode/bash") == common_shell
    assert _template(repo_root, SHARED, "mise-agent.toml") == mise_profile
    template_plugin = repo_root / SHARED / "templates/coding/plugins/one-coordinator"
    actual = sorted(
        path.relative_to(template_plugin).as_posix()
        for path in template_plugin.rglob("*")
        if path.is_file()
    )
    assert set(actual) == set(PLUGIN_FILES)
    for relative in PLUGIN_FILES:
        assert (template_plugin / relative).read_text(encoding="utf-8") == (
            common_plugin / relative
        ).read_text(encoding="utf-8")
    for component in (AGENT, LAPTOP):
        assert not (repo_root / component / "templates/coding/AGENTS.md").exists()
        assert not (repo_root / component / "templates/coding/opencode.json").exists()
        assert not (repo_root / component / "agent-entrypoint.sh").exists()

    assert _read(repo_root, AGENT / "templates/mise-agent.toml") == mise_profile
    assert _read(repo_root, AGENT / "templates/shell/opencode/bash") == common_shell
    assert (repo_root / SHARED / "agent-entrypoint.sh").is_file()
    profile = tomllib.loads(mise_profile)
    assert profile["min_version"] == "2026.12.13"
    assert profile["tools"]["github:sst/opencode"]["version"] == "2.6.6"
    assert profile["tools"]["github:vercel-labs/agent-browser"]["version"] == "0.45.0"
    assert "bootstrap" not in profile
    shell = common_shell
    assert "exec bash -c" in shell
    assert "/bin/bash" not in shell
    assert "AGENT_BROWSER_CDP=http://127.0.0.1:9222" in shell


def test_coding_opencode_configs_use_only_the_local_key_free_broker(repo_root: Path) -> None:
    url = "http://10.89.75.2:18011/coding/mcp"
    text = _template(repo_root, SHARED, "opencode.json")
    config: dict[str, Any] = json.loads(text)
    assert config["shell"] == "{env:HOME}/.config/shell/opencode/bash"
    assert config["compaction"] == {"buffer": "60%"}
    assert config["experimental"] == {"home_memory": True}
    assert "websearch" not in config
    assert "providers" not in config
    assert set(config["mcp"]["servers"]) == {"agent-tools"}
    server = config["mcp"]["servers"]["agent-tools"]
    assert server == {
        "type": "remote",
        "url": url,
        "oauth": False,
        "codemode": False,
    }
    assert "ENC[" not in text
    assert "TINYFISH" not in text.upper()
    assert "ghp_" not in text


@pytest.mark.parametrize(
    ("component", "secret"),
    [(AGENT, "agent-coding-password"), (LAPTOP, "agent-laptop-coding-password")],
)
def test_coding_quadlets_are_rootful_numeric_and_read_only_config(
    repo_root: Path, component: Path, secret: str
) -> None:
    text = _read(repo_root, component / "agent-coding.container")
    for directive in (
        "Image=cgr.dev/chainguard/wolfi-base:latest",
        "ContainerName=agent-coding",
        "AutoUpdate=registry",
        "Network=host",
        "User=1000:1000",
        "RunInit=true",
        "ReadOnly=true",
        "Volume=/var/lib/state/agent/coding:/var/lib/state/agent/coding:z",
        "Volume=/var/home/smores/Documents:/var/home/smores/Documents:rw",
        "Volume=/var/lib/materia/components/agent-config/agent-entrypoint.sh:/opt/agent-entrypoint.sh:ro,z",
        "Volume=/var/lib/materia/components/agent-config/templates/coding:/opt/agent-config:ro,z",
        f"Secret=materia-{secret},type=env,target=OPENCODE_SERVER_PASSWORD",
        "Entrypoint=/opt/agent-entrypoint.sh",
        "Exec=serve --hostname 127.0.0.1 --port 49374",
        "Environment=HOME=/var/lib/state/agent/coding",
        "Environment=AGENT_CONFIG_DIR=/opt/agent-config",
        "Environment=HTTPS_PROXY=http://10.89.75.4:18012",
        "Environment=NO_PROXY=agent-model,agentgateway,agentgateway-egress,localhost,127.0.0.1,::1,10.89.75.2,10.89.75.4",
        "WorkingDir=/var/lib/state/agent/coding",
        "NoNewPrivileges=true",
        "DropCapability=ALL",
    ):
        assert directive in text.splitlines(), (component, directive)
    assert "UserNS=" not in text
    assert "keep-id" not in text
    assert "Network=pasta" not in text
    assert "enable-linger" not in text
    assert "Tmpfs=/run/secrets" not in text
    assert "/var/home/agent" not in text
    assert "/var/lib/state/agent/local" not in text
    assert "/srv" not in text
    assert "/var/home/smores/Repos" not in text
    assert "/var/home/smores/Sync" not in text
    if component == AGENT:
        assert "Environment=AGENT_BROWSER_CDP=http://127.0.0.1:9222" in text.splitlines()
        assert (
            "Volume=/var/lib/materia/components/agent/templates/coding/ssh-config.txt:"
            "/opt/agent-ssh-config:ro,z"
        ) in text.splitlines()
        assert "Environment=AGENT_SSH_CONFIG=/opt/agent-ssh-config" in text.splitlines()
    else:
        assert "AGENT_BROWSER_CDP" not in text
        assert "AGENT_SSH_CONFIG" not in text
        assert "ssh-config" not in text


def test_server_warpgate_template_maps_only_reviewed_targets(repo_root: Path) -> None:
    text = _read(repo_root, AGENT / "templates/coding/ssh-config.txt")
    assert "Host smortress smoresnet smorespro" in text
    for line in (
        "    HostName access.stonecat-jazz.ts.net",
        "    Port 2222",
        "    User agent:%n",
        "    IdentityFile ~/.ssh/id_ed25519_warpgate",
        "    IdentitiesOnly yes",
        "    StrictHostKeyChecking yes",
        "    UserKnownHostsFile ~/.ssh/known_hosts",
    ):
        assert line in text.splitlines()
    assert not (repo_root / LAPTOP / "templates/coding/ssh-config.txt").exists()
    assert not (repo_root / SHARED / "templates/coding/ssh-config.txt").exists()


def test_agent_entrypoint_pins_tools_and_bootstraps_through_proxy(repo_root: Path) -> None:
    text = _read(repo_root, SHARED / "agent-entrypoint.sh")
    assert "mise_version=2026.12.14" in text
    assert "opencode_version=2.6.6" in text
    assert "agent_browser_version=0.45.0" in text
    assert "todo_version=2.14.0" in text
    assert (
        "todo_tarball_sha256=71a703ecbf79a163f1aa9b831e7ea0e6036cdbb06fdfc6b5c3502b627efb873d"
        in text
    )
    assert "todo_sha256=f19f37d94cacede0461ec59dbad6f2023d8e151af1cfaa07cc7f138d1d88e82c" in text
    assert "mise_sha256=84f22ab67d913ff12e98d6275c0a5aa4d11bcfa6cd2e55deda364982575c336a" in text
    assert (
        "agent_browser_sha256=5eff2baaabb337ec728e4571ccfb228ad1fb6babce529fcaf7a6062fcdec6087"
        in text
    )
    assert "state=${HOME:?HOME must name the agent state directory}" in text
    assert '"$state/.ssh"' in text
    assert 'if [ -n "${AGENT_SSH_CONFIG:-}" ]; then' in text
    assert 'apk --root "$tools_root" --initdb --no-chown --no-scripts --no-cache' in text
    assert "add curl bash git openssh-client ripgrep jq" in text
    assert (
        "fetch -fsSL --proto '=https' --tlsv1.2 \\\n"
        '    "https://github.com/jdx/mise/releases/download/v${mise_version}/mise-v${mise_version}-linux-x64"'
        in text
    )
    assert 'HTTPS_PROXY="${HTTPS_PROXY:-}" https_proxy="${https_proxy:-${HTTPS_PROXY:-}}"' in text
    assert "SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt" in text
    assert "printf '%s  %s\\n' \"$mise_sha256\"" in text
    assert "printf '%s  %s\\n' \"$agent_browser_sha256\"" in text
    assert 'rm -rf -- "$destination"' in text
    assert 'ln -s -- "$source" "$destination"' in text
    assert 'export SHELL="$state/.local/bin/bash"' in text
    assert 'exec "$state/.local/bin/opencode" "$@"' in text
    assert 'rm -f -- "$state/.config/opencode/service.json"' in text
    assert text.count("service.json") == 1
    for forbidden in (
        "install-agent-account",
        "agent-config.py",
        "dev.mise.opencode-update",
        "ssh-keygen",
        "principals",
        "/var/home/agent",
        "TINYFISH_API_KEY",
        "OPENCODE_SERVER_PASSWORD",
    ):
        assert forbidden not in text, forbidden
    for line in text.splitlines():
        if re.search(r"\b(password|secret)\b", line, re.IGNORECASE):
            assert not re.search(
                r"\b(curl|podman|systemctl|ssh-keygen)\b[^\n]*\$(?:\{)?password\b",
                line,
                re.IGNORECASE,
            ), line


def test_assistant_todo_cli_is_bootstrapped_from_pinned_upstream(repo_root: Path) -> None:
    todo_cfg = _read(repo_root, AGENT / "templates/todo.conf")
    assert "export TODO_DIR=/srv/files/todos" in todo_cfg
    assert "TODOTXT_PLAIN=1" in todo_cfg
    assert "TODOTXT_VERBOSE=0" in todo_cfg
    assert "TODOTXT_AUTO_ARCHIVE=0" in todo_cfg
    assert not (repo_root / LAPTOP / "templates/todo.conf").exists()
    text = _read(repo_root, SHARED / "agent-entrypoint.sh")
    assert 'if [ -r "$config_dir/todo.conf" ]; then' in text
    assert 'link_readonly "$config_dir/todo.conf" "$state/.config/todo/config"' in text
    assert "flock -x 9" in text
    assert 'exec "$state/.local/bin/bash" "$state/.local/share/todo/todo.sh"' in text


def test_browser_uses_upstream_cdp_image_and_old_socket_proxy_is_gone(
    repo_root: Path, state_root: Path
) -> None:
    browser = _read(repo_root, AGENT / "browser.container")
    assert "Image=docker.io/zenika/alpine-chrome:latest" in browser
    assert "AutoUpdate=registry" in browser
    assert "PublishPort=127.0.0.1:9222:9222" in browser
    assert "ShmSize=1g" in browser
    assert "--remote-debugging-address=0.0.0.0 --remote-debugging-port=9222" in browser
    assert "--no-sandbox" in browser
    assert "--user-data-dir=/tmp/chromium" in browser
    for removed in ("browser-cdp-proxy.socket", "browser-cdp-proxy.service"):
        assert not (repo_root / AGENT / removed).exists()
    manifest = tomllib.loads(_read(repo_root, state_root / "components/agent/MANIFEST.toml"))
    rows = {row["Service"]: row for row in manifest["Services"]}
    assert "browser-cdp-proxy.socket" not in rows
    assert "browser-cdp-proxy.service" not in rows
    assert "browser.container" in manifest["Scripts"] or rows["browser.service"] == {
        "Service": "browser.service",
        "RestartedBy": ["browser.container"],
    }


def test_retired_installer_updater_guard_and_adapter_are_absent(
    repo_root: Path, state_root: Path
) -> None:
    for relative in (
        "units/dotfiles/engine/state/scripts/install-agent-account.sh",
        "units/dotfiles/engine/state/scripts/agent-config.py",
        "units/materia/state/components/agent/agent-config.container",
        "units/materia/state/components/agent/agent-gateway-guard.sh",
        "units/materia/state/components/agent/agent-gateway-guard.nft",
        "units/materia/state/components/agent/agent-proxy-guard.nft",
        "units/materia/state/components/agent/agent-tools-guard.nft",
        "units/materia/state/components/agent/agent-proxy.network",
        "units/materia/state/components/agent/agent-tools.network",
        "units/materia/state/components/agent/agent-tools-egress.network",
        "units/materia/state/components/agent/agentgateway-agents.container",
        "units/materia/state/components/agent/agentgateway-agents-egress.container",
        "units/materia/state/components/agent/gateway/agents.yaml",
        "units/materia/state/components/agent/gateway/agents-egress.yaml",
        "units/materia/state/components/agent/assistant-opencode-update.sh",
        "units/materia/state/components/agent/assistant-opencode-update.service",
        "units/materia/state/components/agent/assistant-opencode-update.timer",
        "units/materia/state/components/agent/agent-opencode-update.sh",
        "units/materia/state/components/agent/agent-home-seed.sh",
        "units/materia/state/components/agent/agent-home-seed.service",
        "units/materia/state/components/agent-laptop/agent-laptop-setup.sh",
        "units/materia/state/components/agent-laptop/agent-laptop-setup.service",
        "units/materia/state/components/agent-laptop/agent-coding.container.txt",
        "units/materia/state/components/agent-laptop/agent-entrypoint.sh.tmp",
        "units/materia/state/components/agent-laptop/agent-entrypoint.sh",
        "units/materia/state/components/agent/agent-entrypoint.sh",
        "units/materia/state/components/agent/templates/coding/AGENTS.md",
        "units/materia/state/components/agent/templates/coding/mise-agent.toml",
        "units/materia/state/components/agent/templates/coding/opencode.json",
        "units/materia/state/components/agent/templates/coding/entrypoint.sh",
        "units/materia/state/components/agent-laptop/templates",
        "units/materia/state/components/agent-config/templates/coding/ssh-config.txt",
        "units/materia/state/components/agent-laptop/agent-laptop-tools.network",
        "units/materia/state/components/agent-laptop/agent-laptop-tools-egress.network",
        "units/materia/state/components/principals",
        "units/materia/state/components/agent/agent-jmap.container",
        "units/materia/state/components/agent/agent-jmap.network",
        "units/materia/state/components/agent/gateway/fastmail.openapi.json",
        "units/materia/state/components/agent-laptop/agent-coding/agent-coding.container.gotmpl",
        "units/materia/state/components/agent-laptop/agent-coding/opencode.json",
        "units/agents/agent-runtime/image/Containerfile",
        "units/agents/assistant/image/Containerfile",
        "units/agents/browser/image/Containerfile",
    ):
        assert not (repo_root / relative).exists(), relative
    agent_manifest = _read(repo_root, state_root / "components/agent/MANIFEST.toml")
    assert "agent-opencode-update" not in agent_manifest
    assert "agent-config.service" not in agent_manifest
    assert "agent-config.container" not in agent_manifest
    assert "assistant-opencode-update" not in agent_manifest
    laptop_manifest = _read(repo_root, state_root / "components/agent-laptop/MANIFEST.toml")
    assert "agent-coding/agent-coding.container.gotmpl" not in laptop_manifest
    assert "agent-coding/opencode.json" not in laptop_manifest
