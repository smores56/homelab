"""Contracts for the rootful coding-agent config and tooling templates."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

AGENT = Path("units/materia/state/components/agent")
LAPTOP = Path("units/materia/state/components/agent-laptop")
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

    for component in (AGENT, LAPTOP):
        assert _template(repo_root, component, "AGENTS.md") == common_agents
        assert _template(repo_root, component, "shell/opencode/bash") == common_shell
        assert _template(repo_root, component, "mise-agent.toml") == mise_profile
        template_plugin = repo_root / component / "templates/coding/plugins/one-coordinator"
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

    assert _template(repo_root, AGENT, "entrypoint.sh") == _template(
        repo_root, LAPTOP, "entrypoint.sh"
    )
    profile = tomllib.loads(mise_profile)
    assert profile["min_version"] == "2026.12.13"
    assert profile["tools"]["github:sst/opencode"]["version"] == "2.6.6"
    assert profile["tools"]["github:vercel-labs/agent-browser"]["version"] == "0.45.0"
    assert "bootstrap" not in profile


def test_coding_opencode_configs_are_host_specific_and_key_free(repo_root: Path) -> None:
    expected = {
        AGENT: "http://10.89.79.2:18014/mcp",
        LAPTOP: "https://agent-tools.stonecat-jazz.ts.net/mcp",
    }
    for component, url in expected.items():
        text = _template(repo_root, component, "opencode.json")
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
        "Image=ghcr.io/smores56/homelab/agent-runtime:latest",
        "ContainerName=agent-coding",
        "AutoUpdate=registry",
        "Network=host",
        "User=1000:1000",
        "RunInit=true",
        "ReadOnly=true",
        "Volume=/var/lib/state/agent/coding:/var/lib/state/agent/coding:z",
        "Volume=/var/home/smores/Documents:/var/home/smores/Documents:rw",
        f"Volume=/var/lib/materia/components/{component.name}/templates/coding:/opt/agent-config:ro,z",
        f"Secret=materia-{secret},type=mount,target=/run/secrets/agent-coding-password,uid=1000,gid=1000,mode=0400",
        "Entrypoint=/opt/agent-config/entrypoint.sh",
        "Exec=serve --service --hostname 127.0.0.1",
        "Environment=HOME=/var/lib/state/agent/coding",
        "Environment=SHELL=/bin/bash",
        "WorkingDir=/var/lib/state/agent/coding",
        "NoNewPrivileges=true",
        "DropCapability=ALL",
    ):
        assert directive in text.splitlines(), (component, directive)
    assert "UserNS=" not in text
    assert "keep-id" not in text
    assert "Network=pasta" not in text
    assert "enable-linger" not in text
    assert "/var/home/agent" not in text
    assert "/var/lib/state/agent/local" not in text
    assert "/srv" not in text
    assert "/var/home/smores/Repos" not in text
    assert "/var/home/smores/Sync" not in text
    if component == AGENT:
        assert "Environment=AGENT_BROWSER_CDP=http://10.88.0.1:9223" in text.splitlines()
    else:
        assert ".ssh" not in text
        assert "AGENT_BROWSER_CDP" not in text


def test_server_warpgate_template_maps_only_reviewed_targets(repo_root: Path) -> None:
    text = _template(repo_root, AGENT, "ssh-config.txt")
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


@pytest.mark.parametrize("component", [AGENT, LAPTOP])
def test_coding_entrypoint_pins_tools_and_keeps_secrets_out_of_argv(
    repo_root: Path, component: Path
) -> None:
    text = _template(repo_root, component, "entrypoint.sh")
    assert "mise_version=2026.12.14" in text
    assert "opencode_version=2.6.6" in text
    assert "agent_browser_version=0.45.0" in text
    assert "mise_sha256=84f22ab67d913ff12e98d6275c0a5aa4d11bcfa6cd2e55deda364982575c336a" in text
    assert (
        "agent_browser_sha256=5eff2baaabb337ec728e4571ccfb228ad1fb6babce529fcaf7a6062fcdec6087"
        in text
    )
    assert "secret_file=${AGENT_CODING_PASSWORD_FILE:-/run/secrets/agent-coding-password}" in text
    assert "os.chmod(tmp, 0o600)" in text
    assert "os.replace(tmp, output)" in text
    assert "set -x" not in text
    assert 'ln -s -- "$source" "$destination"' in text
    assert 'rm -rf -- "$destination"' in text
    assert "state=${HOME:?HOME must name the coding state directory}" in text
    for forbidden in (
        "install-agent-account",
        "agent-config.py",
        "dev.mise.opencode-update",
        "ssh-keygen",
        "principals",
        "/var/home/agent",
    ):
        assert forbidden not in text
    for line in text.splitlines():
        if re.search(r"\b(password|secret)\b", line, re.IGNORECASE):
            assert not re.search(
                r"\b(curl|podman|systemctl|ssh-keygen)\b[^\n]*\$(?:\{)?password\b",
                line,
                re.IGNORECASE,
            ), line


def test_browser_cdp_gateway_is_system_units_and_old_personal_units_are_gone(
    repo_root: Path, state_root: Path
) -> None:
    socket = _read(repo_root, AGENT / "browser-cdp-proxy.socket")
    service = _read(repo_root, AGENT / "browser-cdp-proxy.service")
    assert "ListenStream=10.88.0.1:9223" in socket
    assert "WantedBy=sockets.target" in socket
    assert "Requires=browser-cdp-proxy.socket" in service
    assert "After=browser-cdp-proxy.socket browser.service" in service
    assert (
        'ExecStart=/bin/sh -c "exec /usr/lib/systemd/systemd-socket-proxyd 127.0.0.1:9222"'
        in service
    )

    manifest = tomllib.loads(_read(repo_root, state_root / "components/agent/MANIFEST.toml"))
    rows = {row["Service"]: row for row in manifest["Services"]}
    assert rows["browser-cdp-proxy.socket"] == {
        "Service": "browser-cdp-proxy.socket",
        "Type": "unit",
        "RestartedBy": ["browser-cdp-proxy.socket", "browser-cdp-proxy.service"],
    }
    assert rows["browser-cdp-proxy.service"]["State"] == "lazy"
    assert rows["browser-cdp-proxy.service"]["Disabled"] is True
    for suffix in ("socket", "service"):
        assert not (
            repo_root
            / "units/dotfiles/personal/state/home/.config/systemd/user"
            / f"browser-cdp-proxy.{suffix}"
        ).exists()


def test_retired_installer_and_updater_are_absent(repo_root: Path, state_root: Path) -> None:
    for relative in (
        "units/dotfiles/engine/state/scripts/install-agent-account.sh",
        "units/dotfiles/engine/state/scripts/agent-config.py",
        "units/materia/state/components/agent/agent-opencode-update.sh",
        "units/materia/state/components/agent/agent-home-seed.sh",
        "units/materia/state/components/agent/agent-home-seed.service",
        "units/materia/state/components/agent-laptop/agent-laptop-setup.sh",
        "units/materia/state/components/agent-laptop/agent-laptop-setup.service",
        "units/materia/state/components/agent-laptop/agent-coding.container.txt",
        "units/materia/state/components/agent/templates/coding/agent-coding.container.txt",
        "units/materia/state/components/agent-laptop/templates/coding/agent-coding.container.txt",
        "units/materia/state/components/principals",
        "units/materia/state/components/agent/agent-jmap.container",
        "units/materia/state/components/agent/agent-jmap.network",
        "units/materia/state/components/agent/gateway/fastmail.openapi.json",
        "units/materia/state/components/agent-laptop/agent-coding/agent-coding.container.gotmpl",
        "units/materia/state/components/agent-laptop/agent-coding/opencode.json",
    ):
        assert not (repo_root / relative).exists(), relative

    agent_manifest = _read(repo_root, state_root / "components/agent/MANIFEST.toml")
    assert "agent-opencode-update" not in agent_manifest
    laptop_manifest = _read(repo_root, state_root / "components/agent-laptop/MANIFEST.toml")
    assert "agent-coding/agent-coding.container.gotmpl" not in laptop_manifest
    assert "agent-coding/opencode.json" not in laptop_manifest

    for path in (
        repo_root / "units/dotfiles/engine/tests/test_one_coordinator.py",
        repo_root / "units/dotfiles/engine/README.md",
        repo_root / "units/hosts/server/runbook.md",
    ):
        text = path.read_text(encoding="utf-8")
        assert "install-agent-account" not in text, path
        assert "agent-config.py" not in text, path
        assert "dev.mise.opencode-update-timer" not in text, path
