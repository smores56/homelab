"""CAA and apex mail DNS policy invariants for the Cloudflare zone."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from homelab.control.inventory.tofu_state import code_text, resource_block, state_dir


def _mail_block(code: str, name: str) -> str:
    block = resource_block(code, f"cloudflare_dns_record.mail_{name}")
    assert block, f"no cloudflare_dns_record.mail_{name} in tofu/state/*.tf"
    return re.sub(r"\s+", " ", block)


def _mail_has(code: str, name: str, value: str) -> None:
    assert value in _mail_block(code, name), f"mail_{name} does not carry {value!r}"


def _mail_lacks(code: str, name: str, value: str) -> None:
    assert value not in _mail_block(code, name), f"mail_{name} unexpectedly carries {value!r}"


@pytest.mark.parametrize("tag", ["issue", "issuewild"])
def test_caa_records_pin_the_ca_without_an_account_pin(repo_root: Path, tag: str) -> None:
    state = state_dir(repo_root)
    code = code_text(state)
    block = resource_block(code, f"cloudflare_dns_record.caa_{tag}")
    assert block, f"no cloudflare_dns_record.caa_{tag} in tofu/state/*.tf"
    assert re.search(rf'tag\s*=\s*"{tag}"', block)
    assert re.search(r'value\s*=\s*"letsencrypt\.org"', block)
    assert re.search(r"flags\s*=\s*0", block)
    assert re.search(r"ttl\s*=\s*3600", block)
    assert re.search(r"name\s*=\s*var\.domain", block)
    assert not re.search(r"count\s*=", block)
    assert "accounturi=" not in block


def test_zone_declares_exactly_two_unpinned_caa_records(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert len(re.findall(r'^\s*type\s*=\s*"CAA"', code, re.MULTILINE)) == 2
    assert "accounturi=" not in code
    assert not re.search(r'variable\s+"acme_account_id"', code)
    assert "acme_account_uri" not in code


def test_apex_mx_set_is_fastmails_two_regional_hosts(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    _mail_has(code, "mx", "for_each = local.mail_mx")
    _mail_has(code, "mx", "name = var.domain")
    _mail_has(code, "mx", 'type = "MX"')
    _mail_has(code, "mx", "content = each.value.host")
    _mail_has(code, "mx", "priority = each.value.priority")
    assert re.search(
        r'us1\s*=\s*\{\s*host\s*=\s*"us1-smtp\.messagingengine\.com",\s*priority\s*=\s*10\s*\}',
        code,
    )
    assert re.search(
        r'us2\s*=\s*\{\s*host\s*=\s*"us2-smtp\.messagingengine\.com",\s*priority\s*=\s*20\s*\}',
        code,
    )


def test_wildcard_mx_set_routes_subdomain_mail_to_fastmail(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    _mail_has(code, "mx_wildcard", "for_each = local.mail_mx")
    _mail_has(code, "mx_wildcard", 'name = "*.${var.domain}"')
    _mail_has(code, "mx_wildcard", 'type = "MX"')
    _mail_has(code, "mx_wildcard", "content = each.value.host")
    _mail_has(code, "mx_wildcard", "priority = each.value.priority")


def test_spf_is_neutral_and_names_fastmail(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    _mail_has(code, "spf", "name = var.domain")
    _mail_has(code, "spf", 'type = "TXT"')
    _mail_has(code, "spf", "v=spf1 include:spf.messagingengine.com ?all")


def test_zone_declares_two_mx_sets_one_spf_and_one_dmarc(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert len(re.findall(r'^\s*type\s*=\s*"MX"', code, re.MULTILINE)) == 2
    assert code.count("v=spf1") == 1
    assert code.count("v=DMARC1") == 1


def test_dmarc_is_relaxed_and_reports_to_postmaster(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    _mail_has(code, "dmarc", 'name = "_dmarc.${var.domain}"')
    _mail_has(code, "dmarc", 'type = "TXT"')
    _mail_has(code, "dmarc", "v=DMARC1; p=none; rua=mailto:postmaster@${var.domain}")


def test_mta_sts_points_at_the_served_policy_version(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    _mail_has(code, "mta_sts", 'name = "_mta-sts.${var.domain}"')
    _mail_has(code, "mta_sts", "v=STSv1; id=${local.mail_mta_sts_id}")
    assert re.search(r'mail_mta_sts_id\s*=\s*"2026121201"', code)
    assert not re.search(r'name\s*=\s*"mta-sts\.', code)


def test_tls_reports_go_to_postmaster_at_the_apex(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    _mail_has(code, "tls_rpt", 'name = "_smtp._tls.${var.domain}"')
    _mail_has(code, "tls_rpt", "v=TLSRPTv1; rua=mailto:postmaster@${var.domain}")


def test_dkim_selectors_are_three_cnames_under_domainkey(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert re.search(r'mail_dkim_selectors\s*=\s*\["fm1", "fm2", "fm3"\]', code)
    _mail_has(code, "dkim", "for_each = toset(local.mail_dkim_selectors)")
    _mail_has(code, "dkim", 'name = "${each.value}._domainkey.${var.domain}"')
    _mail_has(code, "dkim", 'content = "${each.value}.${var.domain}.dkim.fmhosted.com"')
    _mail_has(code, "dkim", "proxied = false")


def test_records_are_not_proxied_and_legacy_provider_names_are_gone(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert not re.search(r"proxied\s*=\s*true", code)
    for name in ("mx", "spf", "dmarc", "mta_sts", "tls_rpt", "srv"):
        _mail_lacks(code, name, "proxied")
    for name in ("mx", "mx_wildcard", "spf", "dmarc", "mta_sts", "tls_rpt", "dkim", "srv"):
        _mail_lacks(code, name, "thundermail")
        _mail_lacks(code, name, "thunderhosted")


@pytest.mark.parametrize(
    ("service", "port", "target"),
    [
        ("_jmap", 443, "api.fastmail.com"),
        ("_caldavs", 443, "caldav.fastmail.com"),
        ("_carddavs", 443, "carddav.fastmail.com"),
        ("_imaps", 993, "imap.fastmail.com"),
        ("_submissions", 465, "smtp.fastmail.com"),
    ],
)
def test_srv_map_covers_every_fastmail_autoconfig_service(
    repo_root: Path, service: str, port: int, target: str
) -> None:
    code = code_text(state_dir(repo_root))
    assert re.search(
        rf'{re.escape(service)}\s*=[^\n]*port\s*=\s*{port}[^\n]*target\s*=\s*"{re.escape(target)}"',
        code,
    )


def test_srv_records_are_services_under_the_domain(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert not re.search(r"_submission\s*=", code)
    _mail_has(code, "srv", "for_each = local.mail_srv")
    _mail_has(code, "srv", 'name = "${each.key}._tcp.${var.domain}"')
    _mail_has(code, "srv", 'type = "SRV"')
    _mail_has(code, "srv", "priority = 0")
    _mail_has(code, "srv", "weight = 1")
    _mail_has(code, "srv", "target = each.value.target")
    _mail_has(code, "srv", "port = each.value.port")
