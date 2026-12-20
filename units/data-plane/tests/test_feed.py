"""The feed writer: one page per object, one ledger written last.

The ledger is the absence policy's home now, so these tests hold both halves: a
pass either proves a page is gone or carries it with a reason, and ``state.json``
is the file a reader trusts to say which of the two happened.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from homelab.data_plane.collectors import state as store
from homelab.data_plane.collectors import state_ledger
from homelab.data_plane.collectors.raw.feed import write_feed
from homelab.data_plane.collectors.state import (
    ABSENCE_NO_TOMBSTONE,
    ABSENCE_PROVIDER_WINDOW,
    FeedState,
)
from homelab.data_plane.errors import ManifestError, PublishError, ValidationError

STAMP = "2026-12-01T00:00:00+00:00"
LATER = "2026-12-02T00:00:00+00:00"
SOURCE = "thundermail.mail"


def feed(root, **kwargs):
    return FeedState(root, source_id=kwargs.pop("source_id", SOURCE), **kwargs)


def ledger(root):
    return json.loads((root / "state.json").read_text(encoding="utf-8"))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def one_pass(root, pages, *, absence_reason=None, watermark=None, stamp=STAMP):
    with feed(root) as state:
        for page, (data, metadata) in pages.items():
            state.put(page, data, metadata)
        return state.commit(
            complete=True,
            absence_reason=absence_reason,
            captured_at=stamp,
            watermark=watermark,
        )


def test_one_page_per_object_and_a_ledger_naming_them(tmp_path):
    stats = one_pass(
        tmp_path,
        {"INBOX/cur/a": (b"one", {"folder": "INBOX"}), "INBOX/cur/b": (b"two", {})},
        watermark={"uidvalidity": {"INBOX": 7}, "uid": 41},
    )

    assert (tmp_path / "INBOX/cur/a").read_bytes() == b"one"
    document = ledger(tmp_path)
    assert document["source_id"] == SOURCE
    assert document["run_at"] == STAMP
    assert document["watermark"] == {"uidvalidity": {"INBOX": 7}, "uid": 41}
    assert document["counts"] == {"objects": 2, "written": 2, "carried": 0, "deleted": 0}
    assert document["pages"]["INBOX/cur/a"] == {
        "sha256": digest(b"one"),
        "size": 3,
        "present": True,
        "absent_since": None,
        "absence_reason": None,
        "metadata": {"folder": "INBOX"},
    }
    assert (stats.objects, stats.written, stats.carried, stats.deleted) == (2, 2, 0, 0)


def test_a_pass_that_never_commits_leaves_the_feed_untouched(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})
    before = (tmp_path / "state.json").read_bytes()

    with feed(tmp_path) as state:
        state.put("a", b"two", {})
        state.put("b", b"new", {})

    assert (tmp_path / "a").read_bytes() == b"one"
    assert not (tmp_path / "b").exists()
    assert (tmp_path / "state.json").read_bytes() == before
    assert sorted(p.name for p in tmp_path.rglob("*.tmp")) == []


def test_a_pass_that_changes_nothing_rewrites_nothing(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {"kind": "message"})})
    before = (tmp_path / "a").stat().st_ino

    stats = one_pass(tmp_path, {"a": (b"one", {"kind": "message"})})

    assert stats.written == 0
    assert (tmp_path / "a").stat().st_ino == before
    assert ledger(tmp_path)["counts"]["objects"] == 1


def test_a_complete_pass_keeps_unseen_bytes_and_marks_them_absent(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {}), "b": (b"two", {})})
    stats = one_pass(tmp_path, {"a": (b"one", {})}, absence_reason=ABSENCE_PROVIDER_WINDOW)

    assert (tmp_path / "b").read_bytes() == b"two"
    page = ledger(tmp_path)["pages"]["b"]
    assert page["present"] is True
    assert page["absent_since"] == STAMP
    assert page["absence_reason"] == ABSENCE_PROVIDER_WINDOW
    assert stats.carried == 1
    with feed(tmp_path, read_only=True) as reader:
        assert reader.read("b") == b"two"


def test_a_complete_pass_without_an_absence_reason_is_refused(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {}), "b": (b"two", {})})
    before = (tmp_path / "state.json").read_bytes()

    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        with pytest.raises(PublishError, match="b"):
            state.commit(complete=True, captured_at=STAMP)

    assert (tmp_path / "state.json").read_bytes() == before


def test_a_tombstone_removes_the_page_and_records_the_evidence(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {}), "b": (b"two", {})})

    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        state.tombstone("b", "provider expunge")
        stats = state.commit(complete=True, captured_at=STAMP)

    assert not (tmp_path / "b").exists()
    page = ledger(tmp_path)["pages"]["b"]
    assert page["present"] is False
    assert page["absence_reason"] == "provider expunge"
    assert stats.deleted == 1


def test_the_ledger_is_written_last(tmp_path, monkeypatch):
    one_pass(tmp_path, {"a": (b"one", {})})
    before = (tmp_path / "state.json").read_bytes()
    original = store.write_atomic

    def refuse_the_ledger(path, data):
        if path.name == "state.json":
            raise PublishError("the ledger cannot be written")
        original(path, data)

    monkeypatch.setattr(state_ledger, "write_atomic", refuse_the_ledger)
    with feed(tmp_path) as state:
        state.put("a", b"two", {})
        with pytest.raises(PublishError):
            state.commit(complete=True, captured_at=STAMP)

    # The pages land before the ledger, so the failed pass is visible on disk;
    # the previous ledger is intact and still describes the pass that made it,
    # so what the failed pass left is never passed off as current.
    assert (tmp_path / "a").read_bytes() == b"two"
    assert (tmp_path / "state.json").read_bytes() == before
    assert ledger(tmp_path)["pages"]["a"]["sha256"] == digest(b"one")


def test_write_ledger_puts_a_whole_document_in_one_step(tmp_path):
    # The one document that describes several feeds (feeds/mail/state.json) is
    # written the way a feed's own ledger is: a temp file beside it, then a
    # rename, so a reader polling it never sees half of one.
    path = tmp_path / "state.json"
    store.write_ledger(path, {"run_at": STAMP, "ok": True})
    assert path.read_bytes() == b'{"ok":true,"run_at":"' + STAMP.encode() + b'"}\n'

    store.write_ledger(path, {"run_at": STAMP, "ok": False})
    assert json.loads(path.read_text(encoding="utf-8")) == {"run_at": STAMP, "ok": False}
    assert [entry.name for entry in tmp_path.iterdir()] == ["state.json"]


def test_a_complete_pass_sweeps_a_page_no_ledger_entry_names(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})
    (tmp_path / "stranger").write_bytes(b"from a pass that never committed")

    one_pass(tmp_path, {"a": (b"one", {})}, absence_reason=ABSENCE_NO_TOMBSTONE)

    assert not (tmp_path / "stranger").exists()


def test_a_second_pass_on_one_feed_is_refused(tmp_path):
    with feed(tmp_path):
        with pytest.raises(PublishError, match="another pass"):
            feed(tmp_path)


def test_a_feed_that_belongs_to_another_source_is_refused(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})

    with pytest.raises(PublishError, match="thundermail.calendar"):
        with feed(tmp_path, source_id="thundermail.calendar") as state:
            state.put("a", b"one", {})


def test_read_verifies_the_recorded_digest(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})
    (tmp_path / "a").write_bytes(b"tampered")

    with feed(tmp_path, read_only=True) as reader:
        with pytest.raises(ManifestError):
            reader.read("a")


def test_a_page_cannot_leave_the_feed(tmp_path):
    with feed(tmp_path) as state:
        with pytest.raises(Exception, match="inside the feed"):
            state.put("../escape", b"x", {})


def test_a_dry_run_writes_nothing(tmp_path):
    with feed(tmp_path, dry_run=True) as state:
        state.put("a", b"one", {})
        run = write_feed(
            state,
            source_id=SOURCE,
            objects=1,
            details={"folders": {"INBOX": 1}},
            captured_at=STAMP,
            watermark=7,
        )

    assert run.objects == 1
    assert list(tmp_path.iterdir()) == []


def test_write_feed_reports_what_the_pass_left(tmp_path):
    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        run = write_feed(
            state,
            source_id=SOURCE,
            objects=1,
            details={"folders": {"INBOX": 1}},
            captured_at=STAMP,
            watermark=7,
        )

    assert (run.source_id, run.objects, run.written, run.carried, run.deleted) == (
        SOURCE,
        1,
        1,
        0,
        0,
    )
    assert (run.run_at, run.watermark, dict(run.details)) == (
        STAMP,
        7,
        {"folders": {"INBOX": 1}},
    )
    assert ledger(tmp_path)["watermark"] == 7


def test_seen_carries_a_page_the_pass_read_without_writing_it(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {"kind": "message"})}, watermark={"uid": 9})
    before = (tmp_path / "a").stat().st_ino

    # A pass that enumerated the whole feed has to account for every page, and a
    # collector whose bytes have not moved reads them for nothing: `seen` is the
    # row it already holds, so a steady pass moves no page and re-reads no body.
    with feed(tmp_path) as state:
        row = state.live_rows()[0]
        state.seen(row)
        stats = state.commit(complete=True, captured_at="2026-12-01T01:00:00+00:00")

    # ``carried`` is the writer's word for a page kept although the pass did not
    # enumerate it; a page the pass did enumerate and did not rewrite is simply
    # unwritten, which is why ``written`` is the number a steady pass reports.
    assert (stats.objects, stats.written, stats.carried, stats.deleted) == (1, 0, 0, 0)
    assert (tmp_path / "a").stat().st_ino == before
    assert ledger(tmp_path)["pages"]["a"]["present"] is True


def test_seen_records_metadata_that_moved_without_restaging_the_bytes(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {"flags": ["\\Seen"]})})

    with feed(tmp_path) as state:
        row = state.live_rows()[0]
        state.seen(row, {"flags": []})
        stats = state.commit(complete=True, captured_at=STAMP)

    assert stats.written == 0
    assert ledger(tmp_path)["pages"]["a"]["metadata"] == {"flags": []}
    with feed(tmp_path, read_only=True) as reader:
        assert reader.read("a") == b"one"


def test_seen_refuses_a_page_the_feed_does_not_hold(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})

    with feed(tmp_path) as state:
        row = dict(state.live_rows()[0], object_id="b")
        with pytest.raises(ManifestError, match="b"):
            state.seen(row)


def test_seen_refuses_a_page_written_in_the_same_pass(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})

    with feed(tmp_path) as state:
        row = state.live_rows()[0]
        state.put("a", b"two", {})
        with pytest.raises(ManifestError, match="written in this pass"):
            state.seen(row)


def test_the_watermark_is_read_back_as_the_last_pass_stored_it(tmp_path):
    assert feed(tmp_path).watermark is None

    one_pass(tmp_path, {"a": (b"one", {})}, watermark={"uidvalidity": 7, "uid": 41})

    with feed(tmp_path, read_only=True) as reader:
        assert reader.watermark == {"uidvalidity": 7, "uid": 41}


def test_pages_and_ledger_can_live_in_separate_trees(tmp_path):
    pages = tmp_path / "pages"
    state_root = tmp_path / "state"

    with FeedState(pages, state_root=state_root, source_id=SOURCE) as state:
        state.put("INBOX/cur/a", b"one", {"folder": "INBOX"})
        state.commit(complete=True, captured_at=STAMP)

    assert (pages / "INBOX/cur/a").read_bytes() == b"one"
    assert (state_root / "state.json").is_file()
    assert (state_root / ".pass.lock").exists()
    assert not (pages / "state.json").exists()

    with FeedState(pages, state_root=state_root, source_id=SOURCE, read_only=True) as reader:
        assert reader.read("INBOX/cur/a") == b"one"
        assert reader.root == pages
        assert reader.state_root == state_root


# A commit inside a pass that has not enumerated the whole source: it publishes
# what the pass has written so far and leaves the absence policy alone.


def test_a_partial_commit_publishes_a_batch_without_inferring_absence(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {}), "b": (b"two", {})})

    with feed(tmp_path) as state:
        state.put("c", b"three", {})
        stats = state.commit(captured_at=LATER, absent=False, watermark={"uidvalidity": 7})

    document = ledger(tmp_path)
    assert (tmp_path / "c").read_bytes() == b"three"
    assert document["watermark"] == {"uidvalidity": 7}
    assert document["counts"] == {"objects": 3, "written": 1, "carried": 0, "deleted": 0}
    # ``b`` was not enumerated by this batch, and one batch is not the source.
    assert document["pages"]["b"]["absent_since"] is None
    assert document["pages"]["b"]["absence_reason"] is None
    assert stats.written == 1


def test_a_partial_commit_keeps_an_absence_an_earlier_pass_recorded(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {}), "b": (b"two", {})})
    one_pass(tmp_path, {"a": (b"one", {})}, absence_reason=ABSENCE_PROVIDER_WINDOW)

    with feed(tmp_path) as state:
        state.put("c", b"three", {})
        state.commit(captured_at=LATER, absent=False)

    page = ledger(tmp_path)["pages"]["b"]
    assert page["absent_since"] == STAMP
    assert page["absence_reason"] == ABSENCE_PROVIDER_WINDOW


def test_a_partial_commit_keeps_the_pages_earlier_batches_saw(tmp_path):
    # The final commit of a batched pass is a complete one: pages committed by an
    # earlier batch of the same pass are pages this pass saw.
    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        state.commit(captured_at=LATER, absent=False)
        state.put("b", b"two", {})

        stats = state.commit(complete=True, captured_at=LATER)

    document = ledger(tmp_path)
    assert stats.objects == 2
    assert document["pages"]["a"]["absent_since"] is None
    assert document["pages"]["b"]["absent_since"] is None


def test_a_complete_pass_keeps_inferring_absence(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {}), "b": (b"two", {})})

    with feed(tmp_path) as state:
        state.put("a", b"one", {})
        stats = state.commit(
            complete=True,
            absence_reason=ABSENCE_NO_TOMBSTONE,
            captured_at=LATER,
            absent=True,
        )

    page = ledger(tmp_path)["pages"]["b"]
    assert page["absent_since"] == LATER
    assert page["absence_reason"] == ABSENCE_NO_TOMBSTONE
    assert stats.carried == 1


def test_a_partial_commit_may_not_infer_absence(tmp_path):
    one_pass(tmp_path, {"a": (b"one", {})})
    before = (tmp_path / "state.json").read_bytes()

    with feed(tmp_path) as state:
        with pytest.raises(ValidationError, match="a partial commit may not infer absence"):
            state.commit(captured_at=LATER, absent=False, absence_reason=ABSENCE_PROVIDER_WINDOW)

    assert (tmp_path / "state.json").read_bytes() == before


def test_absent_is_a_boolean(tmp_path):
    with feed(tmp_path) as state:
        with pytest.raises(ValidationError, match="absent must be a boolean"):
            state.commit(captured_at=LATER, absent="no")


def test_a_complete_pass_leaves_a_dot_directory_alone(tmp_path):
    """A dot directory is the operator's, not a page tree the sweep owns.

    The staged swap sets the previous tree aside in a dot directory inside the
    pages root; a complete commit that descended into it would delete the only
    local way back before the restore point is proven.
    """

    (tmp_path / ".stale").mkdir()
    (tmp_path / ".stale/page.ics").write_bytes(b"rollback")
    one_pass(tmp_path, {"INBOX/cur/a": (b"one", {})})

    assert (tmp_path / ".stale/page.ics").read_bytes() == b"rollback"
