"""A pass the provider cuts short keeps what it already wrote.

The provider answers a sweep that asks for too many bodies with ``NO [LIMIT] Too
many requests``. The pass used to write its ledger once, at the end, so a limit
halfway through a folder threw away every body it had already fetched and the
retry started the folder from the top -- at 70,000 messages, a limit that
arrives every few minutes means the folder never lands.

A batch commit writes the pages a batch staged, and a partial commit keeps the
pass's seen set so the complete commit at the end of the pass still accounts for
them. The retry then fetches what the limit cut off and nothing else.
"""

from __future__ import annotations

import pytest
from homelab.data_plane.collectors.state import FeedState
from homelab.data_plane.collectors.stream import imap, imap_collect
from homelab.data_plane.errors import PublishError

STAMP = "2026-12-01T00:00:00+00:00"
LATER = "2026-12-02T00:00:00+00:00"
BATCH = 3
PROVIDER_LIMIT = "[LIMIT] Too many requests"


class Provider(imap.Mailbox):
    """A provider-shaped mailbox that refuses a body from ``limit`` on."""

    def __init__(self, uids, epoch=7, limit=None):
        self.uids = [str(uid) for uid in uids]
        self.epoch = epoch
        self.limit = limit
        self.fetched: list[str] = []

    def folders(self):
        return ["INBOX"]

    def select(self, folder):
        return self.epoch

    def uid_search_all(self):
        return list(self.uids)

    def uid_fetch(self, uid):
        if self.limit is not None and int(uid) >= self.limit:
            raise PublishError(PROVIDER_LIMIT)
        self.fetched.append(uid)
        return f"From: someone\r\nSubject: {uid}\r\n\r\nbody {uid}\r\n".encode()

    def uid_flags(self):
        return {uid: ("\\Seen",) for uid in self.uids}


def folder_reader(root):
    return FeedState(imap.folder_feed(root, "INBOX"), read_only=True)


def test_a_provider_limit_keeps_the_batch_the_pass_already_wrote(tmp_path, monkeypatch):
    monkeypatch.setattr(imap_collect, "COMMIT_BATCH", BATCH)
    imap.collect_mailbox(Provider(range(1, 4)), tmp_path, STAMP)

    with pytest.raises(PublishError, match=r"\[LIMIT\]"):
        imap.collect_mailbox(Provider(range(1, 11), limit=7), tmp_path, LATER)

    with folder_reader(tmp_path) as reader:
        pages = [row["object_id"] for row in reader.live_rows()]
        assert pages == [imap.page_for(str(uid)) for uid in range(1, 7)]
        # The batch commit is inside the pass, so the floor an earlier pass set
        # is still the watermark: a commit of None would erase the epoch the
        # next pass refuses a renumbering against.
        assert reader.watermark == {"uidvalidity": 7, "uid": 3}


def test_the_retry_after_a_limit_fetches_only_what_the_limit_cut_off(tmp_path, monkeypatch):
    monkeypatch.setattr(imap_collect, "COMMIT_BATCH", BATCH)
    imap.collect_mailbox(Provider(range(1, 4)), tmp_path, STAMP)
    with pytest.raises(PublishError, match=r"\[LIMIT\]"):
        imap.collect_mailbox(Provider(range(1, 11), limit=7), tmp_path, LATER)

    provider = Provider(range(1, 11))
    run = imap.collect_mailbox(provider, tmp_path, LATER)

    assert provider.fetched == ["7", "8", "9", "10"]
    assert run.objects == 10
    with folder_reader(tmp_path) as reader:
        rows = reader.live_rows()
        assert len(rows) == 10
        assert {row["absence_reason"] for row in rows} == {None}
        assert {row["absent_since"] for row in rows} == {None}


def test_a_clean_batched_pass_marks_nothing_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(imap_collect, "COMMIT_BATCH", BATCH)
    imap.collect_mailbox(Provider(range(1, 4)), tmp_path, STAMP)

    provider = Provider(range(1, 11))
    run = imap.collect_mailbox(provider, tmp_path, LATER)

    # Every page an earlier batch committed is a page this pass saw, so the
    # complete commit at the end of it has no absence to infer.
    assert provider.fetched == ["4", "5", "6", "7", "8", "9", "10"]
    assert run.objects == 10
    with folder_reader(tmp_path) as reader:
        assert {row["absent_since"] for row in reader.live_rows()} == {None}
        assert reader.watermark == {"uidvalidity": 7, "uid": 10}


def test_a_dot_folder_is_refused_before_anything_is_written(tmp_path):
    """A folder key starting with `.` is the feed's own staging, never a page tree."""

    provider = Provider([1])
    provider.folders = lambda: [".hidden"]

    with pytest.raises(PublishError, match="leading"):
        imap.collect_mailbox(provider, tmp_path, STAMP)
    assert not (tmp_path / ".hidden").exists()


def test_a_dated_message_is_addressed_by_its_own_utc_date():
    digest = "9f3c1a7b2d4e5f60"

    address = imap.mail_page("1", {"date": "Tue, 03 Jun 2025 10:00:00 +0200"}, digest)

    assert address == "2025/20250603T080000Z-9f3c1a7b2d4e5f60.eml"


def test_an_undated_message_keeps_one_address_whatever_the_pass():
    # The capture time is this pass's, so a message re-filed into another folder
    # would land at a new address and be written again: an undated message is
    # bucketed before everything instead.
    first = imap.mail_page(
        "1", {"date": "", "captured_at": "2026-12-01T00:00:00+00:00"}, "9f3c1a7b2d4e5f60"
    )
    later = imap.mail_page(
        "9", {"date": "", "captured_at": "2027-01-01T00:00:00+00:00"}, "9f3c1a7b2d4e5f60"
    )

    assert first == later == "0000/00000000T000000Z-9f3c1a7b2d4e5f60.eml"


def test_a_message_the_provider_dates_badly_is_not_dated_by_its_capture():
    first = imap.mail_page(
        "1", {"date": "not a date", "captured_at": "2026-12-01T00:00:00+00:00"}, "ab"
    )
    later = imap.mail_page(
        "2", {"date": "not a date", "captured_at": "2027-01-01T00:00:00+00:00"}, "ab"
    )

    assert first == later
