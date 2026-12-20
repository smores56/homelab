"""Tailnet ACL invariants: host ports stay closed and admitted sets are exact."""

from __future__ import annotations

import re
from pathlib import Path

from homelab.tofu import code_text, state_dir


def _code(repo_root: Path) -> str:
    return code_text(state_dir(repo_root))


def test_tailnet_policy_is_an_acl_resource_with_policy_tests(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(r'resource\s+"tailscale_acl"\s+"this"', code)
    assert re.search(r"tests\s*=\s*\[", code)


def test_no_acl_rule_widens_a_host_port(repo_root: Path) -> None:
    code = _code(repo_root)
    assert not re.search(r"tag:smortress:844[67]", code)
    assert ":8484" not in code


def test_probe_test_proves_no_host_port_and_every_admitted_port_reaches_the_owner(
    repo_root: Path,
) -> None:
    code = _code(repo_root)
    deny = (
        '["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", '
        '"tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", '
        '"tag:smortress:22000", "tag:vps:22", "tag:pi:22"]'
    )
    accept = (
        '["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", '
        '"tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", '
        '"tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:opds:443", '
        '"svc:immich:443", "svc:navidrome:443", "svc:assistant:443", '
        '"svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", '
        '"svc:agent-tools:443"]'
    )
    assert re.search(rf"deny\s*=\s*{re.escape(deny)}", code)
    assert re.search(rf"accept\s*=\s*{re.escape(accept)}", code)


def test_edge_has_an_accept_and_deny_test_and_reaches_only_proxied_services(
    repo_root: Path,
) -> None:
    code = _code(repo_root)
    assert len(re.findall(r'src\s*=\s*"tag:vps"', code)) == 2
    untrusted_deny = (
        '["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", '
        '"tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", '
        '"tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:opds:443", '
        '"svc:immich:443", "svc:navidrome:443", "svc:assistant:443", '
        '"svc:sync:443", "svc:terminal:443", "svc:agent:443", '
        '"svc:dashboard:443", "svc:cache:443", "svc:agent-tools:443"]'
    )
    edge_accept = '["svc:opds:443", "svc:immich:443", "svc:cache:443"]'
    assert re.search(rf"deny\s*=\s*{re.escape(untrusted_deny)}", code)
    assert re.search(rf"accept\s*=\s*{re.escape(edge_accept)}", code)


def test_tang_pi_is_owner_only_ssh_and_owned_by_the_owner_group(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(r'dst\s*=\s*\["tag:pi:22"\]', code)
    assert not re.search(r"tag:pi:(443|7654)", code)
    assert re.search(r'"tag:pi"\s*=\s*\["group:owner"\]', code)


def test_lan_reservation_names_the_tang_address(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(r'hostname\s*=\s*"smorespi"', code)
    assert re.search(r'address\s*=\s*"10\.0\.0\.193"', code)


def test_agent_tools_service_is_owner_only_with_an_auto_approver(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(
        r'resource "tailscale_service" "agent_tools".*?name\s*=\s*"svc:agent-tools".*?'
        r'ports\s*=\s*\["tcp:443"\]',
        code,
        re.DOTALL,
    )
    assert re.search(
        r'src\s*=\s*\["group:owner"\]\s*dst\s*=\s*\["svc:agent-tools"\]\s*ip\s*=\s*\["443"\]',
        code,
    )
    assert re.search(r'"svc:agent-tools"\s*=\s*\["tag:smortress"\]', code)
    depends = re.search(r"depends_on\s*=\s*\[(.*?)\]", code, re.DOTALL)
    assert depends and "tailscale_service.agent_tools" in depends.group(1)
