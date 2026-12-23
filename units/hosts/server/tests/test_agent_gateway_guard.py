"""Fixed-listener host/routed-peer guard behavior and static invariants."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

AGENT = "units/materia/state/components/agent"
SCRIPT = f"{AGENT}/agent-gateway-guard.sh"
GATEWAY_POLICY = f"{AGENT}/agent-gateway-guard.nft"
PROXY_POLICY = f"{AGENT}/agent-proxy-guard.nft"
TOOLS_POLICY = f"{AGENT}/agent-tools-guard.nft"
GATEWAY_DROPIN = "units/hosts/server/state/rootfs/etc/systemd/system/agent-gateway-network.service.d/10-guard.conf"
PROXY_DROPIN = (
    "units/hosts/server/state/rootfs/etc/systemd/system/agent-proxy-network.service.d/10-guard.conf"
)
TOOLS_DROPIN = (
    "units/hosts/server/state/rootfs/etc/systemd/system/agent-tools-network.service.d/10-guard.conf"
)


def _setup_tools(
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    log = tmp_path / "nft.log"
    state_dir = tmp_path / "tables"
    state_dir.mkdir()
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    make_executable(
        bin_dir / "nft",
        "#!/usr/bin/env bash\n"
        "{\n"
        "  printf 'args:'\n"
        '  printf " %s" "$@"\n'
        "  printf '\\n'\n"
        '} >>"${NFT_LOG:?}"\n'
        "case ${1:-} in\n"
        "  list)\n"
        "    table=${4:-}\n"
        "    [[ -f ${NFT_STATE_DIR:?}/$table ]] || exit 1\n"
        "    exit 0\n"
        "    ;;\n"
        "  delete)\n"
        "    table=${4:-}\n"
        '    rm -f "${NFT_STATE_DIR:?}/$table"\n'
        "    exit 0\n"
        "    ;;\n"
        "  -f)\n"
        "    if [[ ${NFT_FAIL_LOAD:-0} == 1 ]]; then exit 1; fi\n"
        "    policy=${2:-}\n"
        "    table=$(awk '/^table inet / {print $3; exit}' \"$policy\")\n"
        "    if [[ -n $table && ${NFT_SKIP_LOAD_TABLE:-0} != 1 ]]; then\n"
        '      : >"${NFT_STATE_DIR:?}/$table"\n'
        "    fi\n"
        "    exit 0\n"
        "    ;;\n"
        "esac\n"
        "exit 0\n",
    )
    # The real policy files are copied beside the fake nft so the script takes
    # its production filenames without reading the checkout's fixed paths.
    for path in (GATEWAY_POLICY, PROXY_POLICY, TOOLS_POLICY):
        (policy_dir / Path(path).name).write_text(
            (Path(__file__).resolve().parents[4] / path).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    return {
        "log": log,
        "bin": bin_dir,
        "policy_dir": policy_dir,
        "state": state_dir,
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
            "NFT_BIN": str(tools["bin"] / "nft"),
            "NFT_LOG": str(tools["log"]),
            "NFT_STATE_DIR": str(tools["state"]),
            "AGENT_GATEWAY_GUARD_POLICY_DIR": str(tools["policy_dir"]),
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(repo_root / SCRIPT), *args],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_apply_loads_each_table_and_replaces_an_existing_one(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    gateway = _setup_tools(tmp_path / "gateway", make_executable)
    fresh = _run(repo_root, gateway, "apply", "gateway")
    assert fresh.returncode == 0, fresh.stderr
    assert "agent-gateway-guard: applied gateway (agent_gateway_guard)" in fresh.stdout
    assert gateway["log"].read_text(encoding="utf-8").splitlines() == [
        "args: list table inet agent_gateway_guard",
        f"args: -f {gateway['policy_dir']}/agent-gateway-guard.nft",
        "args: list table inet agent_gateway_guard",
    ]
    assert (gateway["state"] / "agent_gateway_guard").exists()

    proxy = _setup_tools(tmp_path / "proxy", make_executable)
    (proxy["state"] / "agent_proxy_guard").write_text("", encoding="utf-8")
    replaced = _run(repo_root, proxy, "apply", "proxy")
    assert replaced.returncode == 0, replaced.stderr
    assert "agent-gateway-guard: applied proxy (agent_proxy_guard)" in replaced.stdout
    assert proxy["log"].read_text(encoding="utf-8").splitlines() == [
        "args: list table inet agent_proxy_guard",
        "args: delete table inet agent_proxy_guard",
        f"args: -f {proxy['policy_dir']}/agent-proxy-guard.nft",
        "args: list table inet agent_proxy_guard",
    ]
    assert (proxy["state"] / "agent_proxy_guard").exists()

    tools = _setup_tools(tmp_path / "tools", make_executable)
    applied_tools = _run(repo_root, tools, "apply", "tools")
    assert applied_tools.returncode == 0, applied_tools.stderr
    assert "agent-gateway-guard: applied tools (agent_tools_guard)" in applied_tools.stdout
    assert tools["log"].read_text(encoding="utf-8").splitlines() == [
        "args: list table inet agent_tools_guard",
        f"args: -f {tools['policy_dir']}/agent-tools-guard.nft",
        "args: list table inet agent_tools_guard",
    ]
    assert (tools["state"] / "agent_tools_guard").exists()


def test_apply_rejects_malformed_agent_tools_policy(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    tools = _setup_tools(tmp_path / "tools-bad", make_executable)
    policy = tools["policy_dir"] / "agent-tools-guard.nft"
    body = policy.read_text(encoding="utf-8").replace(
        "meta skuid 0 ip daddr 10.89.79.2 tcp dport 18015 accept",
        "meta skuid 1000 ip daddr 10.89.79.2 tcp dport 18015 accept",
    )
    policy.write_text(body, encoding="utf-8")
    (tools["state"] / "agent_tools_guard").write_text("", encoding="utf-8")
    rejected = _run(repo_root, tools, "apply", "tools")
    assert rejected.returncode != 0
    assert "output chain has no Serve accept" in rejected.stderr
    assert not tools["log"].exists()
    assert (tools["state"] / "agent_tools_guard").exists()


def test_flush_rules_and_usage(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    tools = _setup_tools(tmp_path, make_executable)
    (tools["state"] / "agent_gateway_guard").write_text("", encoding="utf-8")
    flushed = _run(repo_root, tools, "flush", "gateway")
    assert flushed.returncode == 0, flushed.stderr
    assert "agent-gateway-guard: table inet agent_gateway_guard removed" in flushed.stdout
    assert tools["log"].read_text(encoding="utf-8").splitlines() == [
        "args: list table inet agent_gateway_guard",
        "args: delete table inet agent_gateway_guard",
    ]
    assert not (tools["state"] / "agent_gateway_guard").exists()

    missing = _setup_tools(tmp_path / "absent", make_executable)
    absent = _run(repo_root, missing, "flush", "proxy")
    assert absent.returncode == 0, absent.stderr
    assert "removed" not in absent.stdout
    assert missing["log"].read_text(encoding="utf-8").splitlines() == [
        "args: list table inet agent_proxy_guard",
    ]

    printed = _setup_tools(tmp_path / "rules", make_executable)
    rules = _run(repo_root, printed, "rules", "proxy")
    assert rules.returncode == 0, rules.stderr
    assert rules.stdout == (repo_root / PROXY_POLICY).read_text(encoding="utf-8")
    assert not printed["log"].exists()

    for bad in (("apply",), ("apply", "egress"), ("bogus", "gateway")):
        usage = _run(repo_root, printed, *bad)
        assert usage.returncode == 2, bad
        assert "usage:" in usage.stderr


def test_apply_rejects_missing_malformed_or_unloaded_policies(
    repo_root: Path,
    tmp_path: Path,
    make_executable: Callable[[Path, str], Path],
) -> None:
    missing = _setup_tools(tmp_path / "missing", make_executable)
    (missing["policy_dir"] / "agent-gateway-guard.nft").unlink()
    (missing["state"] / "agent_gateway_guard").write_text("", encoding="utf-8")
    failed = _run(repo_root, missing, "apply", "gateway")
    assert failed.returncode != 0
    assert "policy file" in failed.stderr and "not readable" in failed.stderr
    assert not missing["log"].exists()
    assert (missing["state"] / "agent_gateway_guard").exists()

    for label, body, message in (
        ("comments", "# only comments\n", "does not define table inet agent_gateway_guard"),
        (
            "empty-table",
            "table inet agent_gateway_guard {}\n",
            "has no output chain",
        ),
    ):
        tools = _setup_tools(tmp_path / label, make_executable)
        (tools["state"] / "agent_gateway_guard").write_text("", encoding="utf-8")
        (tools["policy_dir"] / "agent-gateway-guard.nft").write_text(body, encoding="utf-8")
        rejected = _run(repo_root, tools, "apply", "gateway")
        assert rejected.returncode != 0, label
        assert message in rejected.stderr, label
        assert not tools["log"].exists(), label
        assert (tools["state"] / "agent_gateway_guard").exists(), label

    load_failed = _setup_tools(tmp_path / "load-failed", make_executable)
    failed_load = _run(
        repo_root,
        load_failed,
        "apply",
        "gateway",
        extra_env={"NFT_FAIL_LOAD": "1"},
    )
    assert failed_load.returncode != 0
    assert "cannot load table inet agent_gateway_guard" in failed_load.stderr
    assert not (load_failed["state"] / "agent_gateway_guard").exists()

    silent_load = _setup_tools(tmp_path / "silent-load", make_executable)
    unloaded = _run(
        repo_root,
        silent_load,
        "apply",
        "gateway",
        extra_env={"NFT_SKIP_LOAD_TABLE": "1"},
    )
    assert unloaded.returncode != 0
    assert "table inet agent_gateway_guard did not load" in unloaded.stderr


def test_guard_static_contract(repo_root: Path) -> None:
    dropins = {
        GATEWAY_DROPIN: (
            "ExecStartPost=/var/lib/materia/scripts/agent-gateway-guard.sh apply gateway",
            "ExecStopPost=-/var/lib/materia/scripts/agent-gateway-guard.sh flush gateway",
        ),
        PROXY_DROPIN: (
            "ExecStartPost=/var/lib/materia/scripts/agent-gateway-guard.sh apply proxy",
            "ExecStopPost=-/var/lib/materia/scripts/agent-gateway-guard.sh flush proxy",
        ),
        TOOLS_DROPIN: (
            "ExecStartPost=/var/lib/materia/scripts/agent-gateway-guard.sh apply tools",
            "ExecStopPost=-/var/lib/materia/scripts/agent-gateway-guard.sh flush tools",
        ),
    }
    for path, (start, stop) in dropins.items():
        text = (repo_root / path).read_text(encoding="utf-8")
        assert start in text
        assert stop in text
        assert "ExecStartPre=" not in text
        assert "ExecStart=" not in text
        assert not any(line.startswith("-ExecStartPost=") for line in text.splitlines())

    gateway = (repo_root / GATEWAY_POLICY).read_text(encoding="utf-8")
    proxy = (repo_root / PROXY_POLICY).read_text(encoding="utf-8")
    for text, table, destination, port, assistant in (
        (gateway, "agent_gateway_guard", "10.89.75.2", "18011", "10.89.75.3"),
        (proxy, "agent_proxy_guard", "10.89.78.2", "18012", "10.89.78.3"),
    ):
        assert f"table inet {table} {{" in text
        assert "hook output priority -10; policy accept;" in text
        assert "hook forward priority -10; policy accept;" in text
        assert f"ip saddr {assistant} ip daddr {destination} tcp dport {port} accept" in text
        assert text.count("policy accept") == 2
        assert "0.0.0.0/0" not in text
        assert "iifname" not in text and "oifname" not in text
        output = text.split("chain output {", 1)[1].split("chain forward {", 1)[0]
        assert f"ip daddr {destination} tcp dport {port} drop" in output
        assert " accept " not in output
        forward = text.split("chain forward {", 1)[1]
        assert forward.index(f"ip saddr {assistant}") < forward.index(
            f"ip daddr {destination} tcp dport {port} drop"
        )

    script = (repo_root / SCRIPT).read_text(encoding="utf-8")
    assert (
        "policy_dir=${AGENT_GATEWAY_GUARD_POLICY_DIR:-/var/lib/materia/components/agent}" in script
    )
    assert "nft_bin=${NFT_BIN:-nft}" in script
    assert '"$nft_bin" list table inet "$table"' in script
    manifest = (repo_root / AGENT / "MANIFEST.toml").read_text(encoding="utf-8")
    assert 'Scripts = ["agent-egress.sh", "agent-gateway-guard.sh"' in manifest
    assert (
        'RestartedBy = ["agent-gateway.network", "agent-gateway-guard.sh", '
        '"agent-gateway-guard.nft"]'
    ) in manifest
    assert (
        'RestartedBy = ["agent-proxy.network", "agent-gateway-guard.sh", "agent-proxy-guard.nft"]'
    ) in manifest
    assert (
        'RestartedBy = ["agent-tools.network", "agent-gateway-guard.sh", "agent-tools-guard.nft"]'
    ) in manifest

    tools_policy = (repo_root / TOOLS_POLICY).read_text(encoding="utf-8")
    assert "table inet agent_tools_guard {" in tools_policy
    assert "hook output priority -10; policy accept;" in tools_policy
    assert "hook forward priority -10; policy accept;" in tools_policy
    assert tools_policy.count("policy accept") == 2
    assert "0.0.0.0/0" not in tools_policy
    assert "iifname" not in tools_policy and "oifname" not in tools_policy
    output = tools_policy.split("chain output {", 1)[1].split("chain forward {", 1)[0]
    forward = tools_policy.split("chain forward {", 1)[1]
    assert (
        "meta skuid 1000 ip daddr 10.89.79.2 tcp dport 18014 accept" in output
        and "ip daddr 10.89.79.2 tcp dport 18014 drop" in output
        and "meta skuid 0 ip daddr 10.89.79.2 tcp dport 18015 accept" in output
        and "ip daddr 10.89.79.2 tcp dport 18015 drop" in output
    )
    assert output.index("meta skuid 1000") < output.index("tcp dport 18014 drop")
    assert output.index("meta skuid 0") < output.index("tcp dport 18015 drop")
    assert " accept " not in forward
    assert "ip daddr 10.89.79.2 tcp dport 18014 drop" in forward
    assert "ip daddr 10.89.79.2 tcp dport 18015 drop" in forward
