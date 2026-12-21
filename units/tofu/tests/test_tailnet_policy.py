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
        '"tag:smortress:22000", "tag:vps:22", "tag:pi:22", "smorespro:22", '
        '"svc:access:443", "svc:access:2222", "svc:agent-tools:443"]'
    )
    accept = (
        '["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", '
        '"tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", '
        '"tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:opds:443", '
        '"svc:immich:443", "svc:navidrome:443", "svc:assistant:443", '
        '"svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", '
        '"svc:agent-tools:443", "svc:access:443"]'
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
        '"tag:smortress:22000", "tag:vps:22", "tag:pi:22", "smorespro:22", '
        '"svc:opds:443", "svc:immich:443", "svc:navidrome:443", '
        '"svc:assistant:443", "svc:sync:443", "svc:terminal:443", '
        '"svc:agent:443", "svc:dashboard:443", "svc:access:443", '
        '"svc:access:2222", "svc:cache:443", "svc:agent-tools:443"]'
    )
    edge_accept = '["svc:opds:443", "svc:immich:443", "svc:cache:443"]'
    assert re.search(rf"deny\s*=\s*{re.escape(untrusted_deny)}", code)
    assert re.search(rf"accept\s*=\s*{re.escape(edge_accept)}", code)


def test_warpgate_edge_root_target_grant_is_one_smortress_to_edge_22_rule(
    repo_root: Path,
) -> None:
    code = _code(repo_root)
    assert re.search(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["tag:smortress"\]\s*'
        r'dst\s*=\s*\["tag:vps:22"\]\s*\}',
        code,
    )
    assert len(re.findall(r'dst\s*=\s*\["tag:vps:22"\]', code)) == 2
    assert re.search(
        r'src\s*=\s*"tag:smortress"\s*accept\s*=\s*'
        r'\["svc:access:2222", "tag:vps:22", "smorespro:22"\]',
        code,
    )
    assert not re.search(r'src\s*=\s*\["tag:smortress"\][^}]*dst\s*=\s*\["tag:vps:(?!22"\])', code)
    smortress_deny = re.search(r'src\s*=\s*"tag:smortress"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert smortress_deny is not None
    assert '"tag:vps:22"' not in smortress_deny.group(1)
    assert '"svc:access:443"' in smortress_deny.group(1)
    assert '"svc:access:2222"' not in smortress_deny.group(1)
    assert '"tag:smortress:22"' in smortress_deny.group(1)
    assert re.search(
        r'src\s*=\s*\["group:owner"\]\s*dst\s*=\s*\["tag:vps:22"\]',
        code,
    )
    for tag in ("tag:probe", "tag:untrusted"):
        denies = re.findall(rf'src\s*=\s*"{tag}"\s*deny\s*=\s*(\[[^\]]*\])', code)
        assert denies and all('"tag:vps:22"' in item for item in denies)
    edge_accept = '["svc:opds:443", "svc:immich:443", "svc:cache:443"]'
    assert re.search(rf"accept\s*=\s*{re.escape(edge_accept)}", code)


def test_warpgate_laptop_root_target_grant_is_one_smortress_to_hosts_alias_22_rule(
    repo_root: Path,
) -> None:
    code = _code(repo_root)
    assert re.search(r'hosts\s*=\s*\{\s*smorespro\s*=\s*"100\.66\.148\.78"\s*\}', code)
    assert re.search(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["tag:smortress"\]\s*'
        r'dst\s*=\s*\["smorespro:22"\]\s*\}',
        code,
    )
    assert len(re.findall(r'dst\s*=\s*\["smorespro:22"\]', code)) == 1
    assert not re.search(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["tag:smortress"\]\s*'
        r'dst\s*=\s*\["smorespro:(?!22"\])',
        code,
    )
    assert re.search(
        r'src\s*=\s*"tag:smortress"\s*accept\s*=\s*'
        r'\["svc:access:2222", "tag:vps:22", "smorespro:22"\]',
        code,
    )
    smortress_accept = re.search(r'src\s*=\s*"tag:smortress"\s*accept\s*=\s*(\[[^\]]*\])', code)
    assert smortress_accept is not None
    assert '"smorespro:22"' in smortress_accept.group(1)
    smortress_deny = re.search(r'src\s*=\s*"tag:smortress"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert smortress_deny is not None
    assert '"smorespro:22"' not in smortress_deny.group(1)
    owner_accept = re.search(r"src\s*=\s*var\.tailscale_login\s*accept\s*=\s*(\[[^\]]*\])", code)
    assert owner_accept is not None
    assert '"smorespro:22"' not in owner_accept.group(1)
    assert not re.search(r'src\s*=\s*\["group:owner"\][^}]*dst\s*=\s*\["smorespro:22"\]', code)
    for tag in ("tag:vps", "tag:probe", "tag:untrusted"):
        denies = re.findall(rf'src\s*=\s*"{tag}"\s*deny\s*=\s*(\[[^\]]*\])', code)
        assert denies and all('"smorespro:22"' in item for item in denies), tag
        accepts = re.findall(rf'src\s*=\s*"{tag}"\s*accept\s*=\s*(\[[^\]]*\])', code)
        assert all('"smorespro:22"' not in item for item in accepts), tag
    assert "tag:smorespro" not in code
    assert not re.search(r"tailscale_device_tags[^}]*smorespro", code, re.DOTALL)
    edge_accept = '["svc:opds:443", "svc:immich:443", "svc:cache:443"]'
    assert re.search(rf"accept\s*=\s*{re.escape(edge_accept)}", code)


def test_warpgate_access_service_has_owner_admin_and_agent_broker_ports(repo_root: Path) -> None:
    code = _code(repo_root)
    service = re.search(r'resource\s+"tailscale_service"\s+"access"\s*\{(.*?)\n\}', code, re.DOTALL)
    assert service is not None
    body = service.group(1)
    assert re.search(r'name\s*=\s*"svc:access"', body)
    assert re.search(r'ports\s*=\s*\["tcp:443", "tcp:2222"\]', body)
    assert re.search(r'"svc:access"\s*=\s*\["tag:smortress"\]', code)
    assert re.search(r"depends_on\s*=\s*\[[^\]]*tailscale_service\.access", code)
    assert re.search(
        r'\{\s*src\s*=\s*\["group:owner"\]\s*dst\s*=\s*\["svc:access"\]\s*'
        r'ip\s*=\s*\["443"\]\s*\}',
        code,
    )
    assert re.search(
        r'\{\s*src\s*=\s*\["tag:smortress"\]\s*dst\s*=\s*\["svc:access"\]\s*'
        r'ip\s*=\s*\["2222"\]\s*\}',
        code,
    )
    assert len(re.findall(r'dst\s*=\s*\["svc:access"\]', code)) == 2
    accepts = re.findall(r"accept\s*=\s*(\[[^\]]*\])", code)
    assert sum('"svc:access:443"' in item for item in accepts) == 1
    assert sum('"svc:access:2222"' in item for item in accepts) == 1
    assert re.search(
        r'src\s*=\s*"tag:smortress"\s*accept\s*=\s*'
        r'\["svc:access:2222", "tag:vps:22", "smorespro:22"\]',
        code,
    )
    for tag in ("tag:vps", "tag:probe", "tag:untrusted"):
        assert not re.search(rf'src\s*=\s*\["{tag}"\][^}}]*dst\s*=\s*\["svc:access"\]', code)
        denies = re.findall(rf'src\s*=\s*"{tag}"\s*deny\s*=\s*(\[[^\]]*\])', code)
        assert denies, tag
        assert all('"svc:access:443"' in item for item in denies), tag
        assert all('"svc:access:2222"' in item for item in denies), tag
    smortress_denies = re.findall(r'src\s*=\s*"tag:smortress"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert smortress_denies
    assert all('"svc:access:443"' in item for item in smortress_denies)
    assert all('"svc:access:2222"' not in item for item in smortress_denies)
    assert not re.search(r"tailscale_funnel|funnel\s*=", code, re.IGNORECASE)
    assert "not a network boundary" in (repo_root / "units/tofu/state/tailscale.tf").read_text(
        encoding="utf-8"
    )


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
