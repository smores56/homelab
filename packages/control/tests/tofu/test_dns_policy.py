"""Edge DNS names and the retired rate-limit ruleset invariants."""

from __future__ import annotations

import re
from pathlib import Path

from homelab.control.inventory.tofu_state import code_text, state_dir


def _code(repo_root: Path) -> str:
    return code_text(state_dir(repo_root))


def test_edge_dns_serves_expected_public_names(repo_root: Path) -> None:
    code = _code(repo_root)
    match = re.search(r"edge_hosts\s*=\s*\[([^\]]*)\]", code)
    assert match is not None
    hosts = re.findall(r'"([^"]+)"', match.group(1))
    assert "wallpapers" in hosts
    assert "cache" in hosts
    assert "calibre" in hosts
    assert "opds" not in hosts
    assert sorted(hosts) == sorted(
        [
            "@",
            "bootstrap",
            "cache",
            "calibre",
            "photos",
            "recovery",
            "mta-sts",
            "resume",
            "keyboards",
            "www",
            "wallpapers",
        ]
    )


def test_cloudflare_rate_limit_ruleset_is_retired(repo_root: Path) -> None:
    code = _code(repo_root)
    assert not re.search(r'resource\s+"cloudflare_ruleset"', code)
    assert "http_ratelimit" not in code
    assert "dav_rate_limit" not in code
    assert not (state_dir(repo_root) / "rate-limit.tf").exists()


def test_edge_only_hosts_stay_a_subset_of_served_names(repo_root: Path) -> None:
    code = _code(repo_root)
    edge_only = re.search(r"edge_only_hosts\s*=\s*\[([^\]]*)\]", code)
    assert edge_only is not None
    assert '"@"' in edge_only.group(1)
    for proxied in ("cache", "calibre", "photos", "wallpapers"):
        assert f'"{proxied}"' not in edge_only.group(1)
