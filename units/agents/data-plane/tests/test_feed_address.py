"""The content-addressed mode: one blob per message, named by its bytes.

A mailbox's folders are ledgers over one page root, and the same message may be
named by two of them. The store is therefore not allowed to delete a blob because
one ledger stopped naming it, and a message that moves from one folder to another
is a ledger row and nothing else: the bytes are already at their address.

Identity and address stay separate on purpose. The row is keyed by the provider's
own id, so two identical bodies in one folder are two objects, and the address is
derived from the bytes, so those two objects are one file.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

import pytest
from homelab.data_plane.collectors.state import FeedState
from homelab.data_plane.errors import ValidationError

STAMP = "2026-12-01T00:00:00+00:00"
SOURCE = "thundermail.mail"


def policy(key: str, metadata: Mapping[str, Any], digest: str) -> str:
    """Two hex characters of fan-out, then the digest: the test's naming rule."""

    return f"{digest[:2]}/{digest}.eml"


def added(root, **kwargs):
    return FeedState(root, source_id=SOURCE, address=policy, **kwargs)


def ledger(state_root):
    import json

    return json.loads((state_root / "state.json").read_text(encoding="utf-8"))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_two_folders_share_one_blob(tmp_path):
    pages, inbox_root, archive_root = tmp_path / "pages", tmp_path / "inbox", tmp_path / "archive"

    with added(pages, state_root=inbox_root) as inbox:
        inbox.put("1", b"same", {"folder": "INBOX"})
        assert inbox.commit(complete=True, captured_at=STAMP).written == 1

    with added(pages, state_root=archive_root) as archive:
        archive.put("2", b"same", {"folder": "Archive"})
        stats = archive.commit(complete=True, captured_at=STAMP)

    assert stats.written == 0, "the bytes were already at their address"
    assert [path.name for path in pages.rglob("*.eml")] == [f"{digest(b'same')}.eml"]
    assert archive.read("2") == b"same"


def test_a_refile_leaves_the_blob_exactly_as_it_was(tmp_path):
    pages, inbox_root, archive_root = tmp_path / "pages", tmp_path / "inbox", tmp_path / "archive"
    with added(pages, state_root=inbox_root) as inbox:
        inbox.put("1", b"hello", {"folder": "INBOX"})
        inbox.commit(complete=True, captured_at=STAMP)
    blob = next(pages.rglob("*.eml"))
    before = (blob.stat().st_ino, blob.stat().st_mtime_ns)

    with added(pages, state_root=archive_root) as archive:
        archive.put("9", b"hello", {"folder": "Archive"})
        archive.commit(complete=True, captured_at=STAMP)

    assert (blob.stat().st_ino, blob.stat().st_mtime_ns) == before


def test_a_tombstone_does_not_take_the_blob_from_its_other_holder(tmp_path):
    pages, inbox_root, archive_root = tmp_path / "pages", tmp_path / "inbox", tmp_path / "archive"
    with added(pages, state_root=archive_root) as archive:
        archive.put("2", b"same", {"folder": "Archive"})
        archive.commit(complete=True, captured_at=STAMP)

    with added(pages, state_root=inbox_root) as inbox:
        inbox.put("1", b"same", {"folder": "INBOX"})
        inbox.commit(complete=True, captured_at=STAMP)
        inbox.tombstone("1", "provider expunge")
        inbox.commit(complete=True, captured_at=STAMP)

    assert len(list(pages.rglob("*.eml"))) == 1
    with added(pages, state_root=archive_root, read_only=True) as reader:
        assert reader.read("2") == b"same"


def test_identical_bodies_in_one_folder_are_two_rows_and_one_file(tmp_path):
    pages, root = tmp_path / "pages", tmp_path / "mail"

    with added(pages, state_root=root) as state:
        state.put("1", b"same", {"folder": "INBOX"})
        state.put("2", b"same", {"folder": "INBOX"})
        stats = state.commit(complete=True, captured_at=STAMP)

    assert stats.objects == 2
    assert stats.written == 1
    assert sorted(ledger(root)["pages"]) == ["1", "2"]
    assert len(list(pages.rglob("*.eml"))) == 1


def test_the_row_carries_the_address_the_policy_chose(tmp_path):
    pages, root = tmp_path / "pages", tmp_path / "mail"

    with added(pages, state_root=root) as state:
        state.put("7", b"body", {"folder": "INBOX"})
        state.commit(complete=True, captured_at=STAMP)

    row = ledger(root)["pages"]["7"]
    assert row["address"] == policy("7", {"folder": "INBOX"}, digest(b"body"))
    assert (pages / row["address"]).read_bytes() == b"body"
    with added(pages, state_root=root, read_only=True) as reader:
        assert reader.live_rows()[0]["address"] == row["address"]


def test_a_ledger_never_sweeps_another_ledgers_blob(tmp_path):
    pages, inbox_root, archive_root = tmp_path / "pages", tmp_path / "inbox", tmp_path / "archive"
    with added(pages, state_root=inbox_root) as inbox:
        inbox.put("1", b"keep me", {"folder": "INBOX"})
        inbox.commit(complete=True, captured_at=STAMP)

    with added(pages, state_root=archive_root) as archive:
        archive.put("1", b"other", {"folder": "Archive"})
        archive.commit(complete=True, captured_at=STAMP)

    assert len(list(pages.rglob("*.eml"))) == 2


def test_the_policy_sees_the_key_metadata_and_digest(tmp_path):
    seen = {}

    def recording(key, metadata, sha):
        seen.update(key=key, metadata=dict(metadata), sha=sha)
        return f"{sha[:2]}/{sha}.eml"

    with FeedState(
        tmp_path / "pages", state_root=tmp_path / "mail", source_id=SOURCE, address=recording
    ) as state:
        state.put("42", b"body", {"folder": "INBOX", "date": "2021-07-21T20:52:16Z"})
        state.commit(complete=True, captured_at=STAMP)

    assert seen == {
        "key": "42",
        "metadata": {"folder": "INBOX", "date": "2021-07-21T20:52:16Z"},
        "sha": digest(b"body"),
    }


def test_an_address_outside_the_page_root_is_refused(tmp_path):
    def escaping(key, metadata, sha):
        return f"../{sha}.eml"

    with FeedState(
        tmp_path / "pages", state_root=tmp_path / "mail", source_id=SOURCE, address=escaping
    ) as state:
        with pytest.raises(ValidationError, match="not a path inside the feed"):
            state.put("1", b"body", {})


def test_a_key_is_an_id_and_never_a_path(tmp_path):
    with added(tmp_path / "pages", state_root=tmp_path / "mail") as state:
        with pytest.raises(ValidationError):
            state.put("INBOX/cur/1.eml", b"body", {})


def test_seen_carries_the_address_and_records_a_metadata_change(tmp_path):
    pages, root = tmp_path / "pages", tmp_path / "mail"
    with added(pages, state_root=root) as state:
        state.put("1", b"body", {"flags": []})
        state.commit(complete=True, captured_at=STAMP)

    with added(pages, state_root=root) as state:
        state.seen(state.live_rows()[0], {"flags": ["\\Seen"]})
        stats = state.commit(complete=True, captured_at=STAMP)

    assert stats.written == 0
    row = ledger(root)["pages"]["1"]
    assert row["metadata"] == {"flags": ["\\Seen"]}
    assert row["address"] == policy("1", {"flags": ["\\Seen"]}, digest(b"body"))


def test_a_row_whose_blob_is_gone_is_refused(tmp_path):
    from homelab.data_plane.errors import ManifestError

    pages, root = tmp_path / "pages", tmp_path / "mail"
    with added(pages, state_root=root) as state:
        state.put("1", b"body", {})
        state.commit(complete=True, captured_at=STAMP)
    next(pages.rglob("*.eml")).unlink()

    with added(pages, state_root=root) as state:
        with pytest.raises(ManifestError, match="no page file"):
            state.seen(state.live_rows()[0])
        with pytest.raises(ManifestError, match="no page file"):
            state.read("1")
