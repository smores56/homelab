"""Agent egress bridge behavior and policy invariants."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

POLICY = "units/materia/state/components/agent/agent-egress.nft"
RENDERER = "units/materia/state/components/agent/agent-egress.sh"
DROPIN = "units/hosts/server/state/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf"
BLOCKED = (
    "100.64.0.0/10",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "127.0.0.0/8",
)


def _setup_tools(
    tmp_path: Path,
    network: object,
    make_executable: Callable[[Path, str], Path],
) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    log = tmp_path / "nft.log"
    stdin_file = tmp_path / "nft.stdin"
    network_file = tmp_path / "network.json"
    network_file.write_text(json.dumps(network), encoding="utf-8")
    make_executable(bin_dir / "python3", f'#!/bin/sh\nexec {sys.executable} "$@"\n')
    make_executable(
        bin_dir / "podman",
        '#!/usr/bin/env bash\n[[ ${PODMAN_FAIL:-0} == 1 ]] && exit 1\ncat "${PODMAN_JSON:?}"\n',
    )
    make_executable(
        bin_dir / "nft",
        "#!/usr/bin/env bash\n"
        "{\n"
        "  printf 'args:'\n"
        '  printf " %s" "$@"\n'
        "  printf '\\n'\n"
        '} >>"${NFT_LOG:?}"\n'
        'if [[ ${1:-} == -f ]]; then cat >"${NFT_STDIN:?}"; exit 0; fi\n'
        'if [[ ${1:-} == list ]]; then exit "${NFT_LIST_STATUS:-1}"; fi\n',
    )
    return {
        "log": log,
        "stdin": stdin_file,
        "network": network_file,
        "bin": bin_dir,
    }


def _run(
    repo_root: Path,
    tools: dict[str, Path],
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{tools['bin']}{os.pathsep}{env.get('PATH', '')}",
            "PODMAN_BIN": str(tools["bin"] / "podman"),
            "NFT_BIN": str(tools["bin"] / "nft"),
            "NFT_LOG": str(tools["log"]),
            "NFT_STDIN": str(tools["stdin"]),
            "PODMAN_JSON": str(tools["network"]),
            "AGENT_EGRESS_POLICY": str(repo_root / POLICY),
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(repo_root / RENDERER), *args],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_apply_renders_ipv4_and_replaces_existing_table(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    tools = _setup_tools(
        tmp_path,
        [
            {
                "name": "systemd-agent-egress",
                "subnets": [
                    {"subnet": "fd00::/64", "gateway": "fd00::1"},
                    {"subnet": "10.89.5.0/24", "gateway": "10.89.5.1"},
                ],
            }
        ],
        make_executable,
    )
    completed = _run(repo_root, tools, "apply", extra_env={"NFT_LIST_STATUS": "0"})
    assert completed.returncode == 0, completed.stderr
    assert "agent-egress: applied to 10.89.5.0/24 (DNS at 10.89.5.1)" in completed.stdout
    log = tools["log"].read_text(encoding="utf-8").splitlines()
    assert log[0] == "args: list table inet agent_egress"
    assert "args: delete table inet agent_egress" in log
    assert log[-1] == "args: -f -"
    rules = tools["stdin"].read_text(encoding="utf-8")
    assert "@AGENT_EGRESS_" not in rules
    assert "table inet agent_egress {" in rules
    assert "elements = { 10.89.5.0/24 }" in rules
    assert "10.89.5.1 udp dport 53 accept" in rules
    assert rules.count("hook forward priority -10; policy accept;") == 1
    assert rules.count("hook input priority -10; policy accept;") == 1
    for blocked in BLOCKED:
        assert blocked in rules
    assert "0.0.0.0/0" not in rules
    for needle in (
        "ip saddr @agent_egress_subnets ip daddr @agent_egress_subnets accept",
        "udp dport 53 accept",
        "tcp dport 53 accept",
        "ct state established,related accept",
    ):
        assert needle in rules
    assert rules.index("udp dport 53 accept") < rules.index('comment "host destinations"')
    assert rules.index("tcp dport 53 accept") < rules.index('comment "host destinations"')
    assert rules.index("ct state established,related accept") < rules.index(
        'comment "host destinations"'
    )
    assert "agent-local" not in rules
    assert "iifname" not in rules and "oifname" not in rules


def test_apply_fails_closed_without_ipv4_or_podman(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    missing_v4 = _setup_tools(
        tmp_path / "v6",
        [{"subnets": [{"subnet": "fd00::/64", "gateway": "fd00::1"}]}],
        make_executable,
    )
    completed = _run(repo_root, missing_v4, "apply")
    assert completed.returncode != 0
    assert "cannot read the IPv4 subnet" in completed.stderr
    assert not missing_v4["log"].exists()

    broken = _setup_tools(
        tmp_path / "broken",
        [{"subnets": [{"subnet": "10.89.5.0/24", "gateway": "10.89.5.1"}]}],
        make_executable,
    )
    failed = _run(repo_root, broken, "apply", extra_env={"PODMAN_FAIL": "1"})
    assert failed.returncode != 0
    assert "cannot read the IPv4 subnet" in failed.stderr
    assert not broken["stdin"].exists()


def test_flush_is_idempotent_and_rules_is_read_only(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    tools = _setup_tools(
        tmp_path,
        [{"subnets": [{"subnet": "10.89.5.0/24", "gateway": "10.89.5.1"}]}],
        make_executable,
    )
    flushed = _run(repo_root, tools, "flush", extra_env={"NFT_LIST_STATUS": "0"})
    assert flushed.returncode == 0
    assert "agent-egress: table inet agent_egress removed" in flushed.stdout
    assert "args: delete table inet agent_egress" in tools["log"].read_text(encoding="utf-8")

    tools2 = _setup_tools(
        tmp_path / "again",
        [{"subnets": [{"subnet": "10.89.5.0/24", "gateway": "10.89.5.1"}]}],
        make_executable,
    )
    again = _run(repo_root, tools2, "flush", extra_env={"NFT_LIST_STATUS": "1"})
    assert again.returncode == 0
    assert "removed" not in again.stdout
    assert "delete" not in tools2["log"].read_text(encoding="utf-8")

    rules = _run(repo_root, tools2, "rules")
    assert rules.returncode == 0
    assert "10.89.5.0/24" in rules.stdout
    assert "@AGENT_EGRESS_" not in rules.stdout
    usage = _run(repo_root, tools2, "bogus")
    assert usage.returncode == 2


def test_egress_static_contract(repo_root: Path) -> None:
    dropin = (repo_root / DROPIN).read_text(encoding="utf-8")
    assert "ExecStartPost=/var/lib/materia/scripts/agent-egress.sh apply" in dropin
    assert "ExecStopPost=-/var/lib/materia/scripts/agent-egress.sh flush" in dropin
    assert "ExecStartPre=" not in dropin
    assert "ExecStart=" not in dropin
    assert not any(line.startswith("-ExecStartPost=") for line in dropin.splitlines())
    policy = (repo_root / POLICY).read_text(encoding="utf-8")
    renderer = (repo_root / RENDERER).read_text(encoding="utf-8")
    assert "table inet agent_egress {" in policy
    assert "iifname" not in policy and "oifname" not in policy
    assert "iifname" not in renderer and "agent-browser" not in renderer
    assert "@AGENT_EGRESS_SUBNET@" in policy
    assert "@AGENT_EGRESS_GATEWAY@" in policy
    assert "0.0.0.0/0" not in policy
    assert policy.count("policy accept") == 2
    assert "agent-local" not in policy
    for unit in (
        "agentgateway-egress.container",
        "agentgateway-agents-egress.container",
    ):
        assert "Network=agent-egress.network" in (
            repo_root / f"units/materia/state/components/agent/{unit}"
        ).read_text(encoding="utf-8")
    assert not (repo_root / "units/materia/state/components/agent/agent-jmap.container").exists()
    assert 'network inspect "$network"' in renderer
    assert "/var/lib/materia/components/agent/agent-egress.nft" in renderer
