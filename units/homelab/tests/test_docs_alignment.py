"""Final architecture documentation alignment and absence guards."""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path("docs")
RUNBOOKS = (
    Path("units/hosts/server/runbook.md"),
    Path("units/hosts/edge/runbook.md"),
    Path("units/hosts/laptop/runbook.md"),
    Path("units/hosts/tang/runbook.md"),
)


def _text(repo_root: Path, relative: Path) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def test_docs_index_names_every_cross_cutting_page(repo_root: Path) -> None:
    index = _text(repo_root, DOCS / "README.md")
    for name in (
        "conventions.md",
        "datasets.md",
        "recovery-kit.md",
        "collectors.md",
        "secrets.md",
    ):
        assert (repo_root / DOCS / name).is_file(), name
        assert name in index, name
    for runbook in RUNBOOKS:
        assert (repo_root / runbook).is_file(), runbook


def test_no_stale_dropped_mechanism_references_in_docs_or_runbooks(repo_root: Path) -> None:
    allowed_pending = {
        # Pending owner SOPS cleanup leaves are documented until re-encrypted.
        DOCS / "secrets.md": {"build-cache"},
        # Warpgate stays documented while the timed-SSH proof gates removal.
        Path("units/hosts/server/runbook.md"): {"warpgate"},
    }
    forbidden = (
        "cache.sammohr.dev",
        "mbx-cache",
        "build-cache",
        "verify-fleet",
        "render-policy.sh",
        "render-units",
        "svc:terminal",
        "svc:cache",
        "zellij web",
        "nanobot",
        "Glance",
        "check-agent-boundary.sh",
    )
    paths = sorted((repo_root / DOCS).glob("*.md")) + [repo_root / runbook for runbook in RUNBOOKS]
    for path in paths:
        relative = path.resolve().relative_to(repo_root.resolve())
        text = path.read_text(encoding="utf-8").lower()
        for token in forbidden:
            if token in allowed_pending.get(relative, set()):
                continue
            assert token.lower() not in text, f"{relative} names {token}"


def test_final_architecture_facts_are_documented(repo_root: Path) -> None:
    conventions = _text(repo_root, DOCS / "conventions.md")
    for needle in (
        "units/hosts/{server,edge,laptop,tang}",
        "units/ffsclient",
        "sdlc/",
        "build-check",
        "unsigned",
    ):
        assert needle in conventions, needle

    collectors = _text(repo_root, DOCS / "collectors.md")
    assert "agent-gateway.network" in collectors
    assert "10.89.75.4:18012" in collectors

    secrets = _text(repo_root, DOCS / "secrets.md")
    assert "components.build-cache.build-cache-db-password" in secrets
    assert "owner/operator SOPS migration" in secrets
    assert secrets.count("BEGIN GENERATED: secrets table") == 1

    server = _text(repo_root, Path("units/hosts/server/runbook.md"))
    for heading in (
        "### 5.28 Shared-network recovery",
        "## 6. Recover",
        "## 7. Tailnet and access",
    ):
        assert heading in server, heading
    edge = _text(repo_root, Path("units/hosts/edge/runbook.md"))
    for heading in ("## Install the edge from the live ISO", "## Bootstrap the fresh edge"):
        assert heading in edge, heading
    laptop = _text(repo_root, Path("units/hosts/laptop/runbook.md"))
    assert not re.search(r"glance|sysext-support module", laptop, re.IGNORECASE)
