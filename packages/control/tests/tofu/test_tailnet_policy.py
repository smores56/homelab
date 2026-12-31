"""Tailnet ACL and Service invariants: kept Services, grants and Warpgate."""

from __future__ import annotations

import re
from pathlib import Path

from homelab.control.inventory.tofu_state import code_text, state_dir


def _code(repo_root: Path) -> str:
    return code_text(state_dir(repo_root))


def _services(code: str) -> set[str]:
    return set(re.findall(r'name\s*=\s*"(svc:[^"]+)"', code))


def test_tailnet_policy_is_an_acl_resource_with_policy_tests(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(r'resource\s+"tailscale_acl"\s+"this"', code)
    assert re.search(r"tests\s*=\s*\[", code)


def test_tailnet_services_are_the_kept_set_plus_warpgate_access(repo_root: Path) -> None:
    code = _code(repo_root)
    assert _services(code) == {
        "svc:cache",
        "svc:calibre",
        "svc:immich",
        "svc:navidrome",
        "svc:assistant",
        "svc:agent",
        "svc:dashboard",
        "svc:wallpapers",
        "svc:root-access",
        "svc:access",
    }
    for retired in ("svc:opds", "svc:sync", "svc:terminal", "svc:agent-tools"):
        assert retired not in code


def test_probe_tag_and_resources_are_gone(repo_root: Path) -> None:
    code = _code(repo_root)
    assert "tag:probe" not in code
    assert "tag:deploy" not in code
    assert "webtest" not in code.lower()


def test_owner_ssh_and_grants_cover_only_kept_services_and_syncthing(
    repo_root: Path,
) -> None:
    code = _code(repo_root)
    owner_rules = re.findall(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["group:owner"\]\s*'
        r"dst\s*=\s*\[([^\]]*)\]\s*\}",
        code,
    )
    assert owner_rules
    owner_dst = " ".join(owner_rules)
    for destination in ("tag:smortress:22", "tag:vps:22", "tag:pi:22"):
        assert f'"{destination}"' in owner_dst
    for stale in (
        "tag:smortress:443",
        "tag:smortress:8443",
        "tag:smortress:8444",
        "tag:smortress:8445",
        "tag:smortress:8448",
    ):
        assert stale not in owner_dst
    assert "tag:smortress:22000" in owner_dst
    assert not re.search(r"tag:smortress:844[67]", code)
    assert ":8484" not in code

    owner_accept = re.search(r"src\s*=\s*var\.tailscale_login\s*accept\s*=\s*(\[[^\]]*\])", code)
    assert owner_accept is not None
    accepted = owner_accept.group(1)
    for destination in (
        "tag:smortress:22",
        "tag:smortress:22000",
        "tag:vps:22",
        "tag:pi:22",
        "svc:cache:443",
        "svc:calibre:443",
        "svc:immich:443",
        "svc:navidrome:443",
        "svc:assistant:443",
        "svc:agent:443",
        "svc:dashboard:443",
        "svc:wallpapers:443",
        "svc:root-access:443",
        "svc:access:443",
    ):
        assert f'"{destination}"' in accepted, destination
    assert "smorespro:22" not in accepted
    assert "svc:opds:443" not in accepted
    assert "svc:sync:443" not in accepted
    assert "svc:terminal:443" not in accepted
    assert "svc:agent-tools:443" not in accepted


def test_edge_accepts_only_the_four_proxied_services(repo_root: Path) -> None:
    code = _code(repo_root)
    edge_accepts = re.findall(r'src\s*=\s*"tag:vps"\s*accept\s*=\s*(\[[^\]]*\])', code)
    assert edge_accepts == [
        '["svc:cache:443", "svc:calibre:443", "svc:immich:443", "svc:wallpapers:443"]'
    ]
    edge_denies = re.findall(r'src\s*=\s*"tag:vps"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert edge_denies
    for denied in edge_denies:
        assert "tag:smortress:22" in denied
        assert "tag:smortress:22000" in denied
        assert "svc:access:443" in denied
        assert "svc:access:2222" in denied
        assert "svc:root-access:443" in denied
        for allowed in (
            "svc:cache:443",
            "svc:calibre:443",
            "svc:immich:443",
            "svc:wallpapers:443",
        ):
            assert allowed not in denied
        assert "svc:root-access:443" not in edge_accepts[0]
        assert "svc:opds:443" not in edge_accepts[0]
    assert len(re.findall(r'src\s*=\s*"tag:vps"', code)) == 2


def test_auto_approvers_cover_kept_services_and_warpgate_access_only(repo_root: Path) -> None:
    code = _code(repo_root)
    for service in (
        "svc:cache",
        "svc:calibre",
        "svc:immich",
        "svc:navidrome",
        "svc:assistant",
        "svc:agent",
        "svc:dashboard",
        "svc:wallpapers",
        "svc:root-access",
        "svc:access",
    ):
        assert re.search(rf'"{re.escape(service)}"\s*=\s*\["tag:smortress"\]', code), service
    for retired in ("svc:opds", "svc:sync", "svc:terminal", "svc:agent-tools"):
        assert f'"{retired}"' not in code


def test_warpgate_target_access_and_alias_are_explicit(repo_root: Path) -> None:
    code = _code(repo_root)
    text = (state_dir(repo_root) / "tailscale.tf").read_text(encoding="utf-8")
    # Warpgate's component and live target access remain in place.
    assert re.search(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["tag:smortress"\]\s*'
        r'dst\s*=\s*\["tag:vps:22"\]\s*\}',
        code,
    )
    assert re.search(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["tag:smortress"\]\s*'
        r'dst\s*=\s*\["smorespro:22"\]\s*\}',
        code,
    )
    assert re.search(r'hosts\s*=\s*\{\s*smorespro\s*=\s*"100\.104\.206\.4"\s*\}', code)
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
    smortress_accept = re.search(r'src\s*=\s*"tag:smortress"\s*accept\s*=\s*(\[[^\]]*\])', code)
    assert smortress_accept is not None
    assert '["svc:access:2222", "tag:vps:22", "smorespro:22"]' == smortress_accept.group(1)
    smortress_deny = re.search(r'src\s*=\s*"tag:smortress"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert smortress_deny is not None
    assert "svc:access:443" in smortress_deny.group(1)
    assert "svc:root-access:443" in smortress_deny.group(1)
    assert "svc:access:2222" not in smortress_deny.group(1)
    assert "tag:vps:22" not in smortress_deny.group(1)
    assert "smorespro:22" not in smortress_deny.group(1)
    assert "not a network boundary" in text
    assert not re.search(r"tailscale_funnel|funnel\s*=", code, re.IGNORECASE)


def test_tang_pi_is_owner_only_ssh_and_owned_by_the_owner_group(repo_root: Path) -> None:
    code = _code(repo_root)
    owner_rules = re.findall(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["group:owner"\]\s*'
        r"dst\s*=\s*\[([^\]]*)\]\s*\}",
        code,
    )
    assert any('"tag:pi:22"' in rule for rule in owner_rules)
    assert not re.search(r"tag:pi:(443|80)", code)
    assert re.search(r'"tag:pi"\s*=\s*\["group:owner"\]', code)


def test_lan_reservation_names_the_tang_address(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(r'hostname\s*=\s*"smorespi"', code)
    assert re.search(r'address\s*=\s*"10\.0\.0\.193"', code)


def test_ci_cache_writers_reach_only_smortress_ssh(repo_root: Path) -> None:
    code = _code(repo_root)
    assert re.search(r'"tag:ci"\s*=\s*\["group:owner"\]', code)
    assert re.search(
        r'\{\s*action\s*=\s*"accept"\s*src\s*=\s*\["tag:ci"\]\s*'
        r'dst\s*=\s*\["tag:smortress:22"\]\s*\}',
        code,
    )
    accepts = re.findall(r'src\s*=\s*"tag:ci"\s*accept\s*=\s*(\[[^\]]*\])', code)
    assert accepts == ['["tag:smortress:22"]']
    denies = re.findall(r'src\s*=\s*"tag:ci"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert denies
    for destination in (
        "tag:smortress:22000",
        "tag:vps:22",
        "tag:pi:22",
        "smorespro:22",
        "svc:cache:443",
        "svc:calibre:443",
        "svc:immich:443",
        "svc:navidrome:443",
        "svc:assistant:443",
        "svc:agent:443",
        "svc:dashboard:443",
        "svc:wallpapers:443",
        "svc:root-access:443",
        "svc:access:443",
        "svc:access:2222",
    ):
        assert destination in denies[0], destination


def test_untrusted_has_no_accept_and_denies_every_admitted_destination(repo_root: Path) -> None:
    code = _code(repo_root)
    assert not re.search(r'src\s*=\s*"tag:untrusted"\s*accept\s*=', code)
    denies = re.findall(r'src\s*=\s*"tag:untrusted"\s*deny\s*=\s*(\[[^\]]*\])', code)
    assert denies
    for destination in (
        "tag:smortress:22",
        "tag:smortress:22000",
        "tag:vps:22",
        "tag:pi:22",
        "smorespro:22",
        "svc:cache:443",
        "svc:calibre:443",
        "svc:immich:443",
        "svc:navidrome:443",
        "svc:assistant:443",
        "svc:agent:443",
        "svc:dashboard:443",
        "svc:wallpapers:443",
        "svc:root-access:443",
        "svc:access:443",
        "svc:access:2222",
    ):
        assert destination in denies[0], destination


def test_acl_depends_on_every_declared_service(repo_root: Path) -> None:
    code = _code(repo_root)
    depends = re.search(r"depends_on\s*=\s*\[(.*?)\]", code, re.DOTALL)
    assert depends is not None
    for resource in (
        "tailscale_service.cache",
        "tailscale_service.calibre",
        "tailscale_service.immich",
        "tailscale_service.navidrome",
        "tailscale_service.assistant",
        "tailscale_service.agent",
        "tailscale_service.dashboard",
        "tailscale_service.wallpapers",
        "tailscale_service.root_access",
        "tailscale_service.access",
    ):
        assert resource in depends.group(1), resource
    for dropped in (
        "tailscale_service.opds",
        "tailscale_service.sync",
        "tailscale_service.terminal",
        "tailscale_service.agent_tools",
    ):
        assert dropped not in depends.group(1), dropped
