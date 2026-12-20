"""Behavior and static contracts for the root agent account and boundary scripts."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from conftest import write_executable


def _script(repo_root: Path, name: str) -> Path:
    return repo_root / "units/user/state/scripts" / name


def _fixture_bin(tmp_path: Path) -> tuple[Path, Path, Path]:
    bin_dir = tmp_path / "bin"
    tooling = bin_dir / "homelab-tooling"
    log = tmp_path / "tooling.log"
    write_executable(
        tooling,
        """#!/bin/sh
printf '%s\\n' "$*" >>"$TOOLING_LOG"
if [ "$1" = home-layout ] && [ "$2" = check ]; then
  if [ -n "${FAKE_DRIFT:-}" ]; then
    printf 'FAIL %s expected=%s actual=%s\\n' "$3" "$EXPECTED_HOME" "$OWNER_PASSWD_HOME"
    printf 'home-layout: 1 of 1 user home(s) differ from the shared root\\n' >&2
    exit 1
  fi
  printf 'ok %s %s\\n' "$3" "$EXPECTED_HOME"
  exit 0
fi
if [ "$1" = home-layout ] && [ "$2" = path ] && [ "$3" = agent ]; then
  printf '%s\\n' "$AGENT_HOME"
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
exit 2
""",
    )
    write_executable(
        bin_dir / "id",
        """#!/bin/sh
case "$*" in
  "-u agent") printf '968\\n' ;;
  "-gn agent") printf 'agent\\n' ;;
  "-nG agent") printf 'agent\\n' ;;
  *) exec /usr/bin/id "$@" ;;
esac
""",
    )
    return bin_dir, tooling, log


def _run_install_dry_run(
    repo_root: Path, tmp_path: Path, *, drift: bool = False
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    # The drift fixture keeps the owner's NSS home on the legacy root.
    bin_dir, tooling, log = _fixture_bin(tmp_path)
    home_root = tmp_path / "var/home"
    owner_home = home_root / "smores"
    agent_home = home_root / "agent"
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path / "home"),
        "AGENT_OWNER": "smores",
        "AGENT_HOST": "smorespro",
        "HOMELAB_TOOLING": str(tooling),
        "TOOLING_LOG": str(log),
        "EXPECTED_HOME": str(owner_home),
        "OWNER_PASSWD_HOME": "/home/smores" if drift else str(owner_home),
        "AGENT_HOME": str(agent_home),
        **({"FAKE_DRIFT": "1"} if drift else {}),
    }
    completed = subprocess.run(
        ["sh", str(_script(repo_root, "install-agent-account.sh")), "--dry-run"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return completed, owner_home, agent_home


def test_install_agent_dry_run_plans_with_canonical_homes(repo_root: Path, tmp_path: Path) -> None:
    completed, _owner_home, agent_home = _run_install_dry_run(repo_root, tmp_path)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert f"would: useradd --system --gid agent --home-dir {agent_home}" in completed.stdout
    assert "would: install -d -m 0700 -o agent -g agent " in completed.stdout
    lines = (tmp_path / "tooling.log").read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["home-layout check smores", "home-layout path agent"]


def test_install_agent_dry_run_refuses_drifted_owner_before_any_plan(
    repo_root: Path, tmp_path: Path
) -> None:
    completed, owner_home, _agent_home = _run_install_dry_run(repo_root, tmp_path, drift=True)
    output = completed.stdout + completed.stderr
    assert completed.returncode == 1
    assert f"FAIL smores expected={owner_home} actual=/home/smores" in output
    assert "does not match the shared home layout" in output
    assert "would:" not in output
    lines = (tmp_path / "tooling.log").read_text(encoding="utf-8").splitlines()
    assert lines == ["home-layout check smores"]


def test_install_agent_script_has_no_second_home_root_or_mutating_repair(
    repo_root: Path,
) -> None:
    text = _script(repo_root, "install-agent-account.sh").read_text(encoding="utf-8")
    assert "/home/agent" not in text
    assert "/var/home/*" not in text
    assert "usermod --home" not in text
    assert "usermod -m" not in text
    assert 'home-layout check "$owner"' in text
    assert "home-layout path agent" in text
    assert "HOMELAB_TOOLING" in text
    assert "/usr/libexec/homelab/venv/bin/homelab-tooling" in text


def test_boundary_script_asserts_canonical_homes_for_all_principals(
    repo_root: Path,
) -> None:
    text = _script(repo_root, "check-agent-boundary.sh").read_text(encoding="utf-8")
    assert 'home-layout path "$owner"' in text
    assert "home-layout path agent" in text
    assert "home-layout path assistant" in text
    assert "the owner's home matches the shared layout" in text
    assert "the agent's home matches the shared layout" in text
    assert "the assistant's home matches the shared layout" in text
    assert "HOMELAB_TOOLING" in text
    assert "/usr/libexec/homelab/venv/bin/homelab-tooling" in text


def test_boundary_script_reports_drifted_agent_home(repo_root: Path, tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    write_executable(
        bin_dir / "homelab-tooling",
        """#!/bin/sh
if [ "$1" = home-layout ] && [ "$2" = path ]; then
  case "$3" in
    smores) printf '%s\\n' "$OWNER_HOME" ;;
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
  printf 'smores:x:1000:1000::%s:/bin/bash\\n' "$OWNER_HOME"
  exit 0
fi
if [ "$1" = passwd ] && [ "$2" = agent ]; then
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
  *) printf '1000\\n' ;;
esac
""",
    )
    write_executable(
        bin_dir / "uname",
        """#!/bin/sh
printf 'smorespro\\n'
""",
    )
    write_executable(bin_dir / "pgrep", "#!/bin/sh\nexit 1\n")
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path / "home"),
        "OWNER_HOME": "/var/home/smores",
        "AGENT_HOME": "/var/home/agent",
        # Negative fixture: the live passwd record still names the legacy root.
        "AGENT_PASSWD_HOME": "/home/agent",
    }
    completed = subprocess.run(
        ["sh", str(_script(repo_root, "check-agent-boundary.sh"))],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 1
    assert "ok   the owner's home matches the shared layout" in completed.stdout
    assert "FAIL the agent's home matches the shared layout" in completed.stdout
    assert "check-agent-boundary:" in completed.stderr
    assert "check(s) failed on smorespro" in completed.stderr
