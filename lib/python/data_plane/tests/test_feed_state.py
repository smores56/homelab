"""Characterization: the feed writer's invariants, pinned around the split.

These are the behaviours the facade must keep now that staging, the ledger and
reading live in their own modules: one lock per feed, the lock beside the ledger
in a split tree, a symlinked destination refused rather than followed, and a
tombstone carrying the provider's evidence.
"""

from __future__ import annotations

import json

import pytest
from data_plane.collectors.state import FeedState
from data_plane.errors import PublishError

STAMP = "2026-12-01T00:00:00+00:00"
SOURCE = "thundermail.mail"


def feed(root, **kwargs):
    return FeedState(root, source_id=kwargs.pop("source_id", SOURCE), **kwargs)


def test_the_lock_lives_beside_the_ledger_not_the_pages(tmp_path):
    pages = tmp_path / "pages"
    state_dir = tmp_path / "state"
    with feed(pages, state_root=state_dir):
        assert (state_dir / ".pass.lock").exists()
        assert not (pages / ".pass.lock").exists()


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
        state.commit(complete=True, absence_reason=None, captured_at=STAMP)
        state.tombstone("a", "maildir expunge")
        state.commit(complete=True, absence_reason=None, captured_at=STAMP)

    document = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert document["pages"]["a"]["present"] is False
    assert document["pages"]["a"]["absence_reason"] == "maildir expunge"
