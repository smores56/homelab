"""Static and failure-path contracts for the agent boundary check script."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from conftest import write_executable


def _script(repo_root: Path, name: str) -> Path:
    return repo_root / "units/dotfiles/engine/state/scripts" / name


def _stub_bin(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    write_executable(
        bin_dir / "homelab-tooling",
        """#!/bin/sh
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
  printf 'smores:x:1001:1001::%s:/bin/bash\\n' "$EXPECTED_HOME"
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


def _run_boundary(
    repo_root: Path, tmp_path: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(_script(repo_root, "check-agent-boundary.sh"))],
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


def test_boundary_script_checks_private_principals_and_rootless_agent(repo_root: Path) -> None:
    boundary = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    for needle in (
        "the coding Quadlet enables Podman's init",
        "RunInit=true",
        "the coding container reaps orphaned children",
        "ps -eo stat= | grep -c",
        "the assistant's home is private to the assistant",
        'test "$(stat -c %a "$0")" = 700 && test "$(stat -c %G "$0")" = assistant',
        "the owner cannot read the assistant home",
        "the coding Quadlet is root-owned and not a symlink",
        "the coding container mounts the managed Warpgate SSH directory",
        "ssh -G smortress",
        "userknownhostsfile /opt/data/.ssh/known_hosts",
        "the agent user unit directory is root-owned",
        "the agent unit path $path is root-owned and not agent-writable",
    ):
        assert needle in boundary, needle
    assert "0750 assistant smores" not in boundary
    assert '"$agent_home/.local/share/systemd"' not in boundary


def test_boundary_script_reports_drifted_agent_home(repo_root: Path, tmp_path: Path) -> None:
    env = {
        "EXPECTED_HOME": "/var/home/smores",
        "AGENT_HOME": "/var/home/agent",
        "OWNER_PASSWD_HOME": "/var/home/smores",
        # Negative fixture: the live passwd record still names the legacy root.
        "AGENT_PASSWD_HOME": "/home/agent",
    }
    completed = _run_boundary(repo_root, tmp_path, env)
    assert completed.returncode == 1
    assert "ok   the owner's home matches the shared layout" in completed.stdout
    assert "FAIL the agent's home matches the shared layout" in completed.stdout
    assert "check-agent-boundary:" in completed.stderr
    assert "check(s) failed on smorespro" in completed.stderr
