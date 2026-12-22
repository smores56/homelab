"""Contracts for the Materia coding-agent seeding components."""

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


@pytest.fixture
def seed_scripts(repo_root: Path) -> dict[str, str]:
    return {
        "agent": _read(repo_root, AGENT / "agent-home-seed.sh"),
        "agent-laptop": _read(repo_root, LAPTOP / "agent-laptop-setup.sh"),
    }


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

    assert "AGENT_BROWSER_CDP" not in _template(repo_root, LAPTOP, "agent-coding.container.txt")


@pytest.mark.parametrize("component", [AGENT, LAPTOP])
def test_rootless_coding_quadlet_shape(repo_root: Path, component: Path) -> None:
    text = _template(repo_root, component, "agent-coding.container.txt")
    for directive in (
        "Image=ghcr.io/smores56/homelab/agent-runtime:latest",
        "ContainerName=agent-coding",
        "AutoUpdate=registry",
        "Network=pasta",
        "PublishPort=127.0.0.1:49374:49374",
        "UserNS=keep-id:uid=1000,gid=1000",
        "User=1000:1000",
        "RunInit=true",
        "Entrypoint=/var/home/agent/.local/bin/opencode",
        "Environment=HOME=/var/home/agent",
        "Environment=SHELL=/bin/bash",
        "Environment=PATH=/var/home/agent/.local/bin:/var/home/agent/.local/share/mise/shims:/usr/local/bin:/usr/bin:/bin",
        "Volume=/var/home/agent:/var/home/agent:rw",
        "Volume=/var/home/smores/Documents:/var/home/smores/Documents:rw",
        "WorkingDir=/var/home/agent",
        "Exec=serve --service --hostname 0.0.0.0",
        "NoNewPrivileges=true",
        "DropCapability=ALL",
    ):
        assert directive in text.splitlines(), (component, directive)
    assert "/var/home/agent/.opencode/bin" not in text
    assert "/srv" not in text
    assert "/var/home/smores/Repos" not in text
    assert "/var/home/smores/Sync" not in text
    if component == AGENT:
        assert "Environment=AGENT_BROWSER_CDP=http://10.88.0.1:9223" in text.splitlines()
        assert "Volume=/var/home/agent/.ssh:/opt/data/.ssh:rw" in text.splitlines()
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


def test_seed_scripts_pin_tools_and_keep_secrets_out_of_argv(
    seed_scripts: dict[str, str],
) -> None:
    for component, text in seed_scripts.items():
        assert "mise_version=2026.12.14" in text, component
        assert "opencode_version=2.6.6" in text, component
        assert "agent_browser_version=0.45.0" in text, component
        assert (
            "mise_sha256=84f22ab67d913ff12e98d6275c0a5aa4d11bcfa6cd2e55deda364982575c336a" in text
        )
        assert (
            "agent_browser_sha256=5eff2baaabb337ec728e4571ccfb228ad1fb6babce529fcaf7a6062fcdec6087"
            in text
        )
        assert (
            "podman secret inspect --showsecret --format '{{.SecretData}}' \"$secret_name\"" in text
        )
        expected_secret = (
            "materia-agent-coding-password"
            if component == "agent"
            else "materia-agent-laptop-coding-password"
        )
        assert f"secret_name={expected_secret}" in text
        assert 'chmod 0600 -- "$service_tmp"' in text
        assert 'mv -f -- "$service_tmp" "$agent_home/.config/opencode/service.json"' in text
        assert "set -x" not in text
        for line in text.splitlines():
            if re.search(r"\b(password|escaped)\b", line):
                assert not re.search(
                    r"\b(curl|podman|systemctl|runuser|ssh-keygen)\b[^\n]*\$(?:\{)?(?:password|escaped)",
                    line,
                ), line
        assert 'remove_regular ".config/gh/token"' in text
        assert 'remove_regular ".config/opencode/.env"' in text
        assert 'remove_regular ".config/shell/env.sh"' in text
        assert 'strip_gh_token_loader ".bashrc"' in text
        assert 'remove_regular ".opencode/bin/opencode"' in text
        assert 'remove_regular ".opencode/bin/opencode.last-good"' in text
        assert 'remove_tree ".local/share/systemd"' in text
        assert "install-agent-account" not in text
        assert "agent-config.py" not in text
        assert "dev.mise.opencode-update" not in text
        assert (
            'install_file "$component_dir/templates/coding/mise-agent.toml" ".config/mise/config.toml" 0644 root root'
            in text
        )
        assert 'install_file "$component_dir/templates/coding/agent-coding.container.txt"' in text
        assert '".config/containers/systemd/agent-coding.container" 0644 root root' in text
        assert 'ln -sfn /dev/null "$agent_home/.config/systemd/user/opencode.service"' in text
        assert "RunInit" not in text
        assert not re.search(r'(?:chown|chmod|install -d)[^\n]*"\$agent_home"\s*$', text, re.M)
        assert "restorecon" in text
        assert "principals-acl.sh" in text
        assert 'systemctl start "user@${agent_uid}.service"' in text
        assert 'podman pull "$image"' in text
        assert "restart agent-coding.service" in text

    agent = seed_scripts["agent"]
    assert "ssh-keygen -q -t ed25519" in agent
    assert "templates/coding/ssh-config.txt" in agent
    assert "warpgate-agent-key.service" in agent
    laptop = seed_scripts["agent-laptop"]
    assert "ssh-keygen" not in laptop
    assert "warpgate" not in laptop
    assert "ssh-config" not in laptop
    assert ".ssh" not in laptop


def test_seed_services_order_after_principals_and_own_their_resources(
    repo_root: Path,
) -> None:
    for component, service, script in (
        (AGENT, "agent-home-seed.service", "agent-home-seed.sh"),
        (LAPTOP, "agent-laptop-setup.service", "agent-laptop-setup.sh"),
    ):
        unit = _read(repo_root, component / service)
        assert "Type=oneshot" in unit
        assert "RemainAfterExit=yes" in unit
        assert "Requires=principals-apply.service" in unit
        assert "After=principals-apply.service network-online.target" in unit
        assert f"ExecStart=/var/lib/materia/scripts/{script}" in unit
        manifest = tomllib.loads(_read(repo_root, component / "MANIFEST.toml"))
        assert script in manifest["Scripts"]
        rows = {row["Service"]: row for row in manifest["Services"]}
        assert rows[service]["Type"] == "unit"
        restarted = set(rows[service]["RestartedBy"])
        assert service in restarted
        assert script in restarted
        assert "templates/coding/opencode.json" in restarted
        assert "templates/coding/mise-agent.toml" in restarted
        assert "templates/coding/agent-coding.container.txt" in restarted
        assert "templates/coding/plugins/one-coordinator/index.ts" in restarted
        assert "templates/coding/shell/opencode/bash" in restarted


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
        repo_root / "units/dotfiles/engine/tests/test_agent_scripts.py",
        repo_root / "units/dotfiles/engine/tests/test_one_coordinator.py",
        repo_root / "units/dotfiles/engine/README.md",
        repo_root / "units/hosts/server/runbook.md",
    ):
        text = path.read_text(encoding="utf-8")
        assert "install-agent-account" not in text, path
        assert "agent-config.py" not in text, path
        assert "dev.mise.opencode-update-timer" not in text, path
