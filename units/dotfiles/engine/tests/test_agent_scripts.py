"""Behavior and static contracts for the root agent account and boundary scripts."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

from conftest import write_executable


def _script(repo_root: Path, name: str) -> Path:
    return repo_root / "units/dotfiles/engine/state/scripts" / name


def _stub_bin(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    write_executable(
        bin_dir / "homelab-tooling",
        """#!/bin/sh
printf '%s\\n' "$*" >>"${TOOLING_LOG:-/dev/null}"
if [ "$1" = home-layout ] && [ "$2" = check ]; then
  if [ -n "${DRIFT:-}" ]; then
    printf 'FAIL %s expected=%s actual=%s\\n' "$3" "$EXPECTED_HOME" "$OWNER_PASSWD_HOME"
    printf 'home-layout: 1 of 1 user home(s) differ from the shared root\\n' >&2
    exit 1
  fi
  printf 'ok %s %s\\n' "$3" "$EXPECTED_HOME"
  exit 0
fi
if [ "$1" = home-layout ] && [ "$2" = path ]; then
  case "$3" in
    smores) printf '%s\\n' "$EXPECTED_HOME" ;;
    agent) printf '%s\\n' "$AGENT_HOME" ;;
    *) exit 2 ;;
  esac
  exit 0
fi
exit 2
""",
    )
    write_executable(
        bin_dir / "getent",
        """#!/bin/sh
if [ "$1" = passwd ] && [ "$2" = smores ]; then
  printf 'smores:x:1000:1000::%s:/bin/bash\\n' "$OWNER_PASSWD_HOME"
  exit 0
fi
if [ "$1" = passwd ] && [ "$2" = agent ] && [ -n "${AGENT_PASSWD_HOME:-}" ]; then
  printf 'agent:x:968:968::%s:/usr/sbin/nologin\\n' "$AGENT_PASSWD_HOME"
  exit 0
fi
exit 2
""",
    )
    write_executable(
        bin_dir / "id",
        """#!/bin/sh
case "$*" in
  "-u") printf '0\\n' ;;
  "-u agent") printf '968\\n' ;;
  "-gn agent") printf 'agent\\n' ;;
  "-nG agent") printf 'agent\\n' ;;
  *) exec /usr/bin/id "$@" ;;
esac
""",
    )
    write_executable(bin_dir / "uname", "#!/bin/sh\nprintf 'smorespro\\n'\n")
    write_executable(bin_dir / "pgrep", "#!/bin/sh\nexit 1\n")
    return bin_dir


def _run_script(
    repo_root: Path, tmp_path: Path, script: str, *args: str, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(_script(repo_root, script)), *args],
        cwd=tmp_path,
        env={
            "PATH": f"{_stub_bin(tmp_path)}:{os.environ['PATH']}",
            "HOME": str(tmp_path / "home"),
            **env,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def _install_env(tmp_path: Path, *, drift: bool = False) -> tuple[dict[str, str], Path, Path]:
    owner = tmp_path / "var/home/smores"
    agent = tmp_path / "var/home/agent"
    env = {
        "AGENT_OWNER": "smores",
        "AGENT_HOST": "smorespro",
        "TOOLING_LOG": str(tmp_path / "tooling.log"),
        "EXPECTED_HOME": str(owner),
        "OWNER_PASSWD_HOME": "/home/smores" if drift else str(owner),
        "AGENT_HOME": str(agent),
        **({"DRIFT": "1"} if drift else {}),
    }
    return env, owner, agent


def test_install_agent_dry_run_plans_with_canonical_homes(repo_root: Path, tmp_path: Path) -> None:
    env, _owner, agent = _install_env(tmp_path)
    completed = _run_script(repo_root, tmp_path, "install-agent-account.sh", "--dry-run", env=env)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert f"would: useradd --system --gid agent --home-dir {agent}" in completed.stdout
    assert "would: install -d -m 0700 -o agent -g agent " in completed.stdout
    assert (
        f"would: write {agent}/.config/opencode/opencode.json "
        "(agent-tools MCP https://agent-tools.stonecat-jazz.ts.net/mcp)" in completed.stdout
    )
    assert "would: remove legacy agent GitHub/TinyFish credential files" in completed.stdout
    plugin_dest = f"{agent}/.config/opencode/plugins/one-coordinator"
    assert (
        f"would: install -d -m 0755 -o agent -g agent "
        f"{agent}/.config/opencode/plugins {plugin_dest} {plugin_dest}/lib"
    ) in completed.stdout
    plugin_src = (
        _script(repo_root, "install-agent-account.sh").resolve().parents[5]
        / "units/dotfiles/common/state/home/.config/opencode/plugins/one-coordinator"
    )
    for relative in (
        "plugin.toml",
        "init.ts",
        "index.ts",
        "rpc.ts",
        "lib/activity.ts",
        "lib/context.ts",
        "lib/relay.ts",
        "lib/runtime.ts",
        "lib/state.ts",
        "lib/tools.ts",
    ):
        assert (
            f"would: install -m 0644 -o agent -g agent "
            f"{plugin_src / relative} {plugin_dest}/{relative}"
        ) in completed.stdout
    lines = (tmp_path / "tooling.log").read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["home-layout check smores", "home-layout path agent"]
    assert ".ssh/" not in completed.stdout


def test_install_agent_dry_run_plans_ssh_setup_on_smortress(
    repo_root: Path, tmp_path: Path
) -> None:
    env, _owner, agent = _install_env(tmp_path)
    env["AGENT_HOST"] = "smortress"
    completed = _run_script(repo_root, tmp_path, "install-agent-account.sh", "--dry-run", env=env)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert (
        f"would: ensure agent Warpgate SSH key {agent}/.ssh/id_ed25519_warpgate "
        "(ed25519, 0600) and derive .pub"
    ) in completed.stdout
    assert (
        f"would: write {agent}/.ssh/config (Warpgate targets smortress smoresnet smorespro)"
    ) in completed.stdout
    assert (
        "would: start warpgate-agent-key.service to register the agent public key"
    ) in completed.stdout
    assert not (agent / ".ssh").exists()


def test_install_agent_contracts_warpgate_key_and_ssh_config(repo_root: Path) -> None:
    install = _script(repo_root, "install-agent-account.sh").read_text(encoding="utf-8")
    precheck = install.split('for path in "$agent_home"', 1)[1].split(
        'refuse_symlink "$path"\ndone', 1
    )[0]
    for path in (
        '"$agent_home/.ssh"',
        '"$agent_home/.ssh/config"',
        '"$agent_home/.ssh/id_ed25519_warpgate"',
        '"$agent_home/.ssh/id_ed25519_warpgate.pub"',
    ):
        assert path in precheck, path
    assert 'install -d -m 0700 -o agent -g "$agent_group" "$agent_home/.ssh"' in install
    assert "agent_key=$agent_home/.ssh/id_ed25519_warpgate" in install
    assert "agent_pub=${agent_key}.pub" in install
    assert 'if [ ! -e "$agent_key" ]; then' in install
    assert 'if [ -e "$agent_pub" ]; then' in install
    assert 'ssh-keygen -q -t ed25519 -N "" -C warpgate-agent -f "$agent_key"' in install
    assert 'ssh-keygen -y -f "$agent_key"' in install
    assert 'chmod 0600 "$agent_key"' in install
    assert 'agent-config.py" ssh-config' in install
    assert "systemctl start warpgate-agent-key.service" in install
    assert 'if [ "$host" = smortress ]; then' in install
    assert (
        'if [ "$host" = smortress ]; then\n'
        '  agent_ssh_volume="Volume=$agent_home/.ssh:/opt/data/.ssh:rw"\n'
        "fi"
    ) in install
    quadlet = install.split('cat >"$quadlet_tmp" <<EOF', 1)[1].split("\nEOF\n", 1)[0]
    assert "\n$agent_ssh_volume\n" in quadlet
    assert "OpenSSH expands ~ from the image passwd entry (/opt/data)" in quadlet


def test_boundary_script_checks_container_ssh_mount_and_alias(repo_root: Path) -> None:
    boundary = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    assert "the coding container mounts the managed Warpgate SSH directory" in boundary
    assert "the coding container resolves ssh smortress through Warpgate" in boundary
    assert '"$agent_home/.ssh"' in boundary
    assert "ssh -G smortress" in boundary
    assert "userknownhostsfile /opt/data/.ssh/known_hosts" in boundary


def test_install_agent_plugin_symlink_precheck_and_copies(repo_root: Path, tmp_path: Path) -> None:
    install = _script(repo_root, "install-agent-account.sh").read_text(encoding="utf-8")
    precheck = install.split('for path in "$agent_home"', 1)[1].split(
        'refuse_symlink "$path"\ndone', 1
    )[0]
    for path in (
        '"$agent_home/.config/opencode"',
        '"$agent_home/.config/opencode/plugins"',
        '"$agent_home/.config/opencode/plugins/one-coordinator"',
        '"$agent_home/.config/opencode/plugins/one-coordinator/lib"',
    ):
        assert path in precheck, path
    assert "one_coordinator_plugin_files" in install
    assert '"$one_coordinator_plugin_src/$relative"' in install
    assert '"$agent_config/plugins/one-coordinator/$relative"' in install
    assert 'run install -m 0644 -o agent -g "$agent_group"' in install
    assert 'die "missing $one_coordinator_plugin_src/$relative"' in install

    env, _owner, agent = _install_env(tmp_path)
    plugins = agent / ".config/opencode/plugins"
    plugins.parent.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    plugins.symlink_to(outside)
    completed = _run_script(repo_root, tmp_path, "install-agent-account.sh", "--dry-run", env=env)
    assert completed.returncode == 1
    assert f"refusing symlinked path: {plugins}" in completed.stdout + completed.stderr


def test_install_agent_dry_run_refuses_drifted_owner_before_any_plan(
    repo_root: Path, tmp_path: Path
) -> None:
    env, owner, _agent = _install_env(tmp_path, drift=True)
    completed = _run_script(repo_root, tmp_path, "install-agent-account.sh", "--dry-run", env=env)
    output = completed.stdout + completed.stderr
    assert completed.returncode == 1
    assert f"FAIL smores expected={owner} actual=/home/smores" in output
    assert "does not match the shared home layout" in output
    assert "would:" not in output


def test_scripts_have_no_home_fallback_or_owner_repair(repo_root: Path) -> None:
    install = _script(repo_root, "install-agent-account.sh").read_text(encoding="utf-8")
    boundary = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    assert "/home/agent" not in install and "/var/home/*" not in install
    assert "usermod --home" not in install and "usermod -m" not in install
    assert "home-layout path assistant" in boundary


def test_install_agent_quadlet_runs_an_init_to_reap_orphans(repo_root: Path) -> None:
    install = _script(repo_root, "install-agent-account.sh").read_text(encoding="utf-8")
    assert "RunInit=true" in install
    assert "run opencode as PID 1" not in install


def test_boundary_script_proves_the_coding_container_reaps_orphans(repo_root: Path) -> None:
    boundary = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    assert "the coding Quadlet enables Podman's init" in boundary
    assert "RunInit=true" in boundary
    assert "the coding container reaps orphaned children" in boundary
    assert "ps -eo stat= | grep -c" in boundary


def test_agent_config_renders_host_mcp_and_removes_websearch(
    repo_root: Path, tmp_path: Path
) -> None:
    template = tmp_path / "template.json"
    template.write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "websearch": {"provider": "tinyfish"},
                "mcp": {"servers": {"legacy": {"type": "remote", "url": "http://old"}}},
                "compaction": {"buffer": "60%"},
            }
        ),
        encoding="utf-8",
    )
    script = _script(repo_root, "agent-config.py")
    destination = tmp_path / "out" / "opencode.json"
    destination.parent.mkdir()
    for host, endpoint in (
        ("smortress", "http://10.89.79.2:18014/mcp"),
        ("smorespro", "https://agent-tools.stonecat-jazz.ts.net/mcp"),
    ):
        completed = subprocess.run(
            [
                sys.executable,
                str(script),
                "render",
                str(template),
                host,
                str(destination),
                str(os.getuid()),
                str(os.getgid()),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        rendered = json.loads(destination.read_text(encoding="utf-8"))
        assert "websearch" not in rendered
        assert rendered["mcp"]["servers"] == {
            "agent-tools": {
                "type": "remote",
                "url": endpoint,
                "oauth": False,
                "codemode": False,
            }
        }
        assert rendered["compaction"] == {"buffer": "60%"}
        assert stat.S_IMODE(destination.stat().st_mode) == 0o644

    unknown = subprocess.run(
        [
            sys.executable,
            str(script),
            "render",
            str(template),
            "unknown",
            str(destination),
            str(os.getuid()),
            str(os.getgid()),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert unknown.returncode != 0
    assert "unknown agent host" in unknown.stderr


MANAGED_WARPGATE_SSH_CONFIG = """# Managed by homelab install-agent-account.sh; local edits are replaced.
# Each hostname is a Warpgate target; a grant decides whether it opens.
Host smortress smoresnet smorespro
    HostName access.stonecat-jazz.ts.net
    Port 2222
    User agent:%n
    IdentityFile ~/.ssh/id_ed25519_warpgate
    IdentitiesOnly yes
    StrictHostKeyChecking yes
    UserKnownHostsFile ~/.ssh/known_hosts
"""


def test_agent_ssh_config_renders_managed_host_aliases(repo_root: Path, tmp_path: Path) -> None:
    script = _script(repo_root, "agent-config.py")
    destination = tmp_path / "ssh" / "config"
    destination.parent.mkdir()
    command = [
        sys.executable,
        str(script),
        "ssh-config",
        str(destination),
        str(os.getuid()),
        str(os.getgid()),
    ]
    for _ in range(2):
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        assert completed.returncode == 0, completed.stderr
        assert destination.read_text(encoding="utf-8") == MANAGED_WARPGATE_SSH_CONFIG
        assert stat.S_IMODE(destination.stat().st_mode) == 0o600

    for target in ("smortress", "smoresnet", "smorespro"):
        resolved = subprocess.run(
            ["ssh", "-G", "-F", str(destination), target],
            capture_output=True,
            text=True,
            check=False,
        )
        assert resolved.returncode == 0, resolved.stderr
        lines = set(resolved.stdout.splitlines())
        assert "hostname access.stonecat-jazz.ts.net" in lines
        assert "port 2222" in lines
        assert f"user agent:{target}" in lines
        assert "identityfile ~/.ssh/id_ed25519_warpgate" in lines
        assert "identitiesonly yes" in lines
        assert lines & {"stricthostkeychecking yes", "stricthostkeychecking true"}
        assert any(
            line.startswith("userknownhostsfile ") and line.endswith("/.ssh/known_hosts")
            for line in lines
        )


def test_agent_ssh_config_refuses_symlinked_destination(repo_root: Path, tmp_path: Path) -> None:
    target = tmp_path / "target.conf"
    target.write_text("keep\n", encoding="utf-8")
    destination = tmp_path / "config"
    destination.symlink_to(target)
    completed = subprocess.run(
        [
            sys.executable,
            str(_script(repo_root, "agent-config.py")),
            "ssh-config",
            str(destination),
            str(os.getuid()),
            str(os.getgid()),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "refusing symlinked agent path" in completed.stderr
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_agent_config_refuses_symlinked_destination(repo_root: Path, tmp_path: Path) -> None:
    template = tmp_path / "template.json"
    template.write_text("{}\n", encoding="utf-8")
    target = tmp_path / "target.json"
    target.write_text("keep\n", encoding="utf-8")
    destination = tmp_path / "opencode.json"
    destination.symlink_to(target)
    completed = subprocess.run(
        [
            sys.executable,
            str(_script(repo_root, "agent-config.py")),
            "render",
            str(template),
            "smortress",
            str(destination),
            str(os.getuid()),
            str(os.getgid()),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "refusing symlinked agent path" in completed.stderr
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_agent_config_cleanup_removes_legacy_credentials_and_loader(
    repo_root: Path, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    legacy_files = (
        home / ".config/gh/token",
        home / ".config/opencode/.env",
        home / ".config/shell/env.sh",
    )
    for path in legacy_files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n", encoding="utf-8")
    mise_home = home / ".local/share/mise"
    gh_install = mise_home / "installs/gh/2.107.0"
    gh_download = mise_home / "downloads/gh"
    gh_shim = mise_home / "shims/gh"
    for directory in (gh_install, gh_download, gh_shim.parent):
        directory.mkdir(parents=True, exist_ok=True)
    (gh_install / "bin").write_text("placeholder\n", encoding="utf-8")
    (gh_download / "archive").write_text("placeholder\n", encoding="utf-8")
    gh_shim.symlink_to("/usr/bin/false")
    keep_install = mise_home / "installs/jq/1.7.1"
    keep_shim = mise_home / "shims/jq"
    keep_install.mkdir(parents=True)
    keep_shim.write_text("keep\n", encoding="utf-8")
    bashrc = home / ".bashrc"
    bashrc.write_text(
        "\n".join(
            [
                "export KEEP=1",
                "# Load the agent's GitHub token from ~/.config/gh/token.",
                'if [ -r "$HOME/.config/gh/token" ]; then',
                '  _gh_token_file="$HOME/.config/gh/token"',
                '  GH_TOKEN=$(cat "$_gh_token_file")',
                "  export GH_TOKEN",
                "  unset _gh_token_file",
                "fi",
                "alias ll='ls -l'",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    bashrc.chmod(0o600)
    profile = home / ".bash_profile"
    profile.write_text("export KEEP_PROFILE=1\n", encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            str(_script(repo_root, "agent-config.py")),
            "cleanup",
            str(home),
            str(os.getuid()),
            str(os.getgid()),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    for path in legacy_files:
        assert not path.exists(), path
    assert not gh_install.parent.exists()
    assert not gh_download.exists()
    assert not gh_shim.exists() and not gh_shim.is_symlink()
    assert keep_install.is_dir() and keep_shim.is_file()
    cleaned = bashrc.read_text(encoding="utf-8")
    assert "export KEEP=1" in cleaned
    assert "alias ll='ls -l'" in cleaned
    assert "GH_TOKEN" not in cleaned and "_gh_token_file" not in cleaned
    assert stat.S_IMODE(bashrc.stat().st_mode) == 0o600
    assert profile.read_text(encoding="utf-8") == "export KEEP_PROFILE=1\n"


def test_agent_config_cleanup_refuses_legacy_symlink(repo_root: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    outside = tmp_path / "outside"
    outside.write_text("do not delete\n", encoding="utf-8")
    link = home / ".config/gh/token"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)
    completed = subprocess.run(
        [
            sys.executable,
            str(_script(repo_root, "agent-config.py")),
            "cleanup",
            str(home),
            str(os.getuid()),
            str(os.getgid()),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "refusing symlinked agent path" in completed.stderr
    assert outside.read_text(encoding="utf-8") == "do not delete\n"


def test_agent_config_cleanup_refuses_symlinked_mise_gh_install(
    repo_root: Path, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("do not delete\n", encoding="utf-8")
    link = home / ".local/share/mise/installs/gh"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)
    completed = subprocess.run(
        [
            sys.executable,
            str(_script(repo_root, "agent-config.py")),
            "cleanup",
            str(home),
            str(os.getuid()),
            str(os.getgid()),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "refusing symlinked agent path" in completed.stderr
    assert (outside / "keep").read_text(encoding="utf-8") == "do not delete\n"


def test_boundary_script_checks_agent_tools_mcp_and_guard(repo_root: Path) -> None:
    boundary = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    for needle in (
        "http://10.89.79.2:18014/mcp",
        "https://agent-tools.stonecat-jazz.ts.net/mcp",
        "agent_tools_guard",
        "10.89.79.2:18014",
        "10.89.79.2:18015",
        "command -v gh",
        "test ! -e /run/secrets/agent-coding-github-token",
        "test ! -e /run/secrets/agent-tinyfish-api-key",
        "owner_target_refused",
        "peer_target_refused",
        "config/gh/token",
        "GH_TOKEN",
        "agent-tools",
    ):
        assert needle in boundary, needle


def test_boundary_script_checks_builtin_websearch_and_retired_proxy_absence(
    repo_root: Path,
) -> None:
    boundary = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    assert "18009" not in boundary
    assert "tinyfish_fetch_content" not in boundary
    assert '"websearch": false' not in boundary
    assert "journalctl" not in boundary
    assert '"websearch"' in boundary
    assert '"provider": "tinyfish"' in boundary
    assert "webfetch:" in boundary
    assert "HTTPS_PROXY" in boundary
    assert "http://10.89.78.2:18012" in boundary
    assert "agentgateway-egress" in boundary
    assert "TINYFISH_API_KEY" in boundary
    assert "printenv" not in boundary
    assert 'echo "$TINYFISH_API_KEY"' not in boundary
    assert "materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY" in boundary
    assert "service.json" in boundary
    assert "keys | sort" in boundary
    assert "password" in boundary
    assert "TINYFISH|tinyfish" in boundary
    assert "systemctl cat" in boundary
    assert "podman container exists" in boundary
    assert "-proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443" in boundary
    assert "-servername other.example" in boundary
    assert "https://example.com/" in boundary
    assert "https://agent.tinyfish.ai:8443/" in boundary
    assert "http://example.com/" in boundary
    assert "-L -o /dev/null" in boundary
    assert "https://1.1.1.1/" in boundary
    assert "https://[2606:4700:4700::1111]/" in boundary
    assert "socket.create_connection" in boundary
    assert "Verify return code: 0 (ok)" in boundary
    assert "subject=CN=agent.tinyfish.ai" in boundary
    assert "curl -fsS --max-time 5" in boundary
    assert "the CONNECT proxy admits TLS-SNI agent.tinyfish.ai:443" in boundary
    assert "the assistant has no direct arbitrary egress" in boundary


def test_boundary_script_reports_drifted_agent_home(repo_root: Path, tmp_path: Path) -> None:
    env = {
        "EXPECTED_HOME": "/var/home/smores",
        "AGENT_HOME": "/var/home/agent",
        "OWNER_PASSWD_HOME": "/var/home/smores",
        # Negative fixture: the live passwd record still names the legacy root.
        "AGENT_PASSWD_HOME": "/home/agent",
    }
    completed = _run_script(repo_root, tmp_path, "check-agent-boundary.sh", env=env)
    assert completed.returncode == 1
    assert "ok   the owner's home matches the shared layout" in completed.stdout
    assert "FAIL the agent's home matches the shared layout" in completed.stdout
    assert "check-agent-boundary:" in completed.stderr
    assert "check(s) failed on smorespro" in completed.stderr
