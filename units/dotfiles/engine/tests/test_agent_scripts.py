"""Behavior and static contracts for the root agent account and boundary scripts."""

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
    lines = (tmp_path / "tooling.log").read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["home-layout check smores", "home-layout path agent"]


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
