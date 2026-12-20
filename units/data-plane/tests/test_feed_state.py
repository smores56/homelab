"""Characterization: the feed writer's invariants, pinned around the split.

The split moved staging, the ledger and reading into their own modules. These
tests reach only the public facade, so the same file passes against the
pre-split module and the split one: one lock per feed beside its ledger, the
ledger written after the pages, a symlinked destination refused rather than
followed, a tombstone carrying the provider's reason, and only a complete pass
sweeping what no ledger names.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from homelab.data_plane.collectors.state import ABSENCE_NO_TOMBSTONE, FeedState
from homelab.data_plane.errors import PublishError

STAMP = "2026-12-01T00:00:00+00:00"
SOURCE = "thundermail.mail"


def feed(root, **kwargs):
    return FeedState(root, source_id=kwargs.pop("source_id", SOURCE), **kwargs)


def ledger(root) -> dict:
    return json.loads((root / "state.json").read_text(encoding="utf-8"))


def test_the_lock_lives_beside_the_ledger_and_admits_one_pass(tmp_path):
    pages = tmp_path / "pages"
    state_dir = tmp_path / "state"
    with feed(pages, state_root=state_dir):
        assert (state_dir / ".pass.lock").exists()
        assert not (pages / ".pass.lock").exists()
        with pytest.raises(PublishError, match="another pass"):
            feed(pages, state_root=state_dir)


def test_the_pages_land_before_the_ledger(tmp_path, monkeypatch):
    real_replace = os.replace
    replaced: list[str] = []

    def record(source, destination):
        replaced.append(Path(destination).name)
        return real_replace(source, destination)

    monkeypatch.setattr(os, "replace", record)
    with feed(tmp_path) as state:
        state.put("a", b"two", {})
        state.commit(complete=True, captured_at=STAMP)

    assert replaced.index("state.json") > replaced.index("a")
    assert ledger(tmp_path)["pages"]["a"]["size"] == 3


def test_a_symlinked_page_is_refused_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.write_bytes(b"evidence")
    (tmp_path / "a").symlink_to(outside)

    with feed(tmp_path) as state:
        with pytest.raises(PublishError, match="symlink"):
            state.put("a", b"two", {})

    assert outside.read_bytes() == b"evidence"


def test_a_tombstone_carries_the_provider_evidence(tmp_path):
    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        state.commit(complete=True, captured_at=STAMP)
        state.tombstone("a", "maildir expunge")
        state.commit(complete=True, captured_at=STAMP)

    page = ledger(tmp_path)["pages"]["a"]
    assert page["present"] is False
    assert page["absence_reason"] == "maildir expunge"


def test_only_a_complete_pass_sweeps_an_unledgered_page(tmp_path):
    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        state.commit(complete=True, captured_at=STAMP)
    (tmp_path / "stranger").write_bytes(b"from a pass that never committed")

    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        state.commit(captured_at=STAMP, absent=False)
    assert (tmp_path / "stranger").exists()

    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        state.commit(complete=True, absence_reason=ABSENCE_NO_TOMBSTONE, captured_at=STAMP)
    assert not (tmp_path / "stranger").exists()
