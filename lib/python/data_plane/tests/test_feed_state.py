"""Characterization: the feed writer's invariants, pinned around the split.

The split moved staging, the ledger and reading into their own modules; this
pins the refusal that had no test before it: a symlinked destination is refused
rather than followed.
"""

from __future__ import annotations

import pytest
from data_plane.collectors.state import FeedState
from data_plane.errors import PublishError

STAMP = "2026-12-01T00:00:00+00:00"
SOURCE = "thundermail.mail"


def feed(root, **kwargs):
    return FeedState(root, source_id=kwargs.pop("source_id", SOURCE), **kwargs)


def test_a_symlinked_page_is_refused_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.write_bytes(b"evidence")
    (tmp_path / "a").symlink_to(outside)

    with feed(tmp_path) as state:
        with pytest.raises(PublishError, match="symlink"):
            state.put("a", b"two", {})

    assert outside.read_bytes() == b"evidence"
