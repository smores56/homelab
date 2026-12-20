"""The agent's mail feed: provider bytes in a time-ordered tree with folder ledgers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from homelab.data_plane.collectors.stream.imap import Mailbox, collect_mailbox

MESSAGES = {
    ("INBOX", "3"): (
        b"From: Alice <alice@example.com>\r\n"
        b"To: me@example.com\r\n"
        b"Subject: =?ISO-8859-1?Q?Caf=E9_au_lait?=\r\n"
        b"Date: Tue, 03 Jun 2025 10:00:00 +0200\r\n"
        b"Message-ID: <one@example.com>\r\n"
        b"\r\n"
        b"first body\r\n"
    ),
    ("INBOX", "11"): (
        b"From: Ren\xe9 <rene@example.com>\r\n"
        b"To: me@example.com\r\n"
        b"Subject: =?iso-8859-1?B?Q2Fm6Q==?=\r\n"
        b"Date: Tue, 03 Jun 2025 12:00:00 +0000\r\n"
        b"Content-Type: text/plain; charset=iso-8859-1\r\n"
        b"Content-Transfer-Encoding: 8bit\r\n"
        b"Message-ID: <two@example.com>\r\n"
        b"\r\n"
        b"caf\xe9 au lait\r\n"
    ),
    ("Archive", "7"): (
        b"From: Bob <bob@example.com>\r\n"
        b"To: them@example.com\r\n"
        b"Subject: Sent message\r\n"
        b"Date: Wed, 04 Jun 2025 08:00:00 +0000\r\n"
        b"Message-ID: <five@example.com>\r\n"
        b"\r\n"
        b"fifth body\r\n"
    ),
}


class Stub(Mailbox):
    """One folder selected at a time, exactly as the bridge answers.

    ``drop`` is a message the provider expunged: the folder still lists the
    others, so the pass reads the absence as deletion evidence.
    """

    def __init__(self, drop: tuple[str, str] | None = None) -> None:
        self._selected: str | None = None
        self._drop = drop

    def folders(self) -> list[str]:
        return ["INBOX", "Archive"]

    def select(self, folder: str) -> int:
        self._selected = folder
        return 7

    def listed(self) -> list[str]:
        return [
            uid
            for folder, uid in sorted(MESSAGES)
            if folder == self._selected and (folder, uid) != self._drop
        ]

    def uid_search_all(self) -> list[str]:
        return self.listed()

    def uid_fetch(self, uid: str) -> bytes:
        assert self._selected is not None
        return MESSAGES[(self._selected, uid)]

    def uid_flags(self) -> dict[str, tuple[str, ...]]:
        return {uid: ("\\Seen",) for uid in self.listed()}

    def close(self) -> None:
        pass


def collect(
    root: Path, drop: tuple[str, str] | None = None, stamp: str = "2025-06-06T00:00:00+00:00"
):
    return collect_mailbox(Stub(drop), root, stamp)


@pytest.fixture
def feed(tmp_path: Path) -> Path:
    root = tmp_path / "feed"
    collect(root)
    return root


def test_the_feed_is_a_time_ordered_tree_with_one_eml_per_message(feed: Path) -> None:
    pages = sorted(path.relative_to(feed).as_posix() for path in feed.rglob("*.eml"))
    # One file per message, named by the message's own UTC date and its bytes: a
    # shell reads the tree in time order without opening a page, and the name does
    # not move when the provider re-files the message.
    assert [name.split("/")[0] for name in pages] == ["2025", "2025", "2025"], pages
    assert [name.split("/")[1].split("-")[0] for name in pages] == [
        "20250603T080000Z",
        "20250603T120000Z",
        "20250604T080000Z",
    ], pages
    # Nothing else is in the tree: no replica and no second copy of a message. The
    # two files beside the folder ledgers are the mailbox's, not a folder's -- its
    # document and the bounded newest-messages index.
    assert sorted(path.name for path in feed.iterdir()) == [
        ".pass.lock",
        "2025",
        "Archive",
        "INBOX",
        "recent.jsonl",
        "state.json",
    ], sorted(path.name for path in feed.iterdir())
    for folder in ("Archive", "INBOX"):
        names = sorted(path.name for path in (feed / folder).iterdir())
        assert names == [".pass.lock", "state.json"], names


def test_every_message_is_the_providers_own_bytes_unmodified(feed: Path) -> None:
    ledger = json.loads((feed / "INBOX/state.json").read_text(encoding="utf-8"))
    raw = (feed / ledger["pages"]["11"]["address"]).read_bytes()
    # A feed is not a re-encoding: the body keeps the charset it declared and the
    # subject keeps its RFC 2047 encoding, so a reader decodes what the sender sent.
    assert b"caf\xe9 au lait\r\n" in raw, raw
    assert b"=?iso-8859-1?B?Q2Fm6Q==?=" in raw, raw


def test_the_ledger_names_the_run_the_counts_and_the_folders_watermark(feed: Path) -> None:
    state = json.loads((feed / "INBOX/state.json").read_text(encoding="utf-8"))
    assert state["source_id"] == "thundermail.mail", state
    assert state["run_at"] == "2025-06-06T00:00:00+00:00", state
    assert state["watermark"] == {"uidvalidity": 7, "uid": 11}, state["watermark"]
    assert state["counts"] == {"objects": 2, "written": 2, "carried": 0, "deleted": 0}, state
    assert sorted(state["pages"]) == ["11", "3"], sorted(state["pages"])
    entry = state["pages"]["11"]
    assert entry["present"] is True and entry["absent_since"] is None, entry
    assert entry["metadata"]["key"] == "11", entry
    assert entry["metadata"]["message_id"] == "<two@example.com>", entry
    assert entry["size"] == (feed / entry["address"]).stat().st_size, entry
    # The folder is the ledger's, not every page's.
    assert "folder" not in entry["metadata"], entry


def test_a_second_pass_over_an_unchanged_mailbox_moves_nothing_but_the_run(feed: Path) -> None:
    before = {path: path.read_bytes() for path in sorted(feed.rglob("*.eml"))}
    ledgers = {
        folder: json.loads((feed / folder / "state.json").read_text(encoding="utf-8"))
        for folder in ("Archive", "INBOX")
    }

    collect(feed, stamp="2025-06-06T01:00:00+00:00")

    assert {path: path.read_bytes() for path in sorted(feed.rglob("*.eml"))} == before
    for folder, document in ledgers.items():
        after = json.loads((feed / folder / "state.json").read_text(encoding="utf-8"))
        assert after.pop("run_at") == "2025-06-06T01:00:00+00:00", after
        document.pop("run_at")
        # A pass over an unchanged mailbox rewrites no page, so its run count is 0.
        assert document["counts"]["written"] > 0
        assert after["counts"]["written"] == 0, after
        document["counts"]["written"] = 0
        assert after == document, (after, document)


def test_an_expunged_message_is_tombstoned_and_yields_its_blob_to_the_mailbox_pass(
    feed: Path,
) -> None:
    run = collect(feed, drop=("INBOX", "3"), stamp="2025-06-07T00:00:00+00:00")

    state = json.loads((feed / "INBOX/state.json").read_text(encoding="utf-8"))
    assert state["pages"]["3"]["present"] is False, state["pages"]["3"]
    assert state["pages"]["3"]["absence_reason"] == "provider expunge", state
    # The blob is no longer this ledger's to delete: another folder may name it, so
    # the row drops the address and the mailbox pass reclaims it once no ledger does.
    assert state["pages"]["3"]["address"] is None, state["pages"]["3"]
    assert len(list(feed.rglob("*.eml"))) == 2, sorted(p.name for p in feed.rglob("*.eml"))
    assert state["counts"] == {"objects": 1, "written": 0, "carried": 0, "deleted": 1}, state
    # The folder that did not change still describes the same message.
    archive = json.loads((feed / "Archive/state.json").read_text(encoding="utf-8"))
    assert (feed / archive["pages"]["7"]["address"]).is_file()
    assert run.deleted == 1, run


def test_an_unbroken_pass_leaves_no_temporary_file_behind(feed: Path) -> None:
    leftovers = [
        path
        for path in feed.rglob("*")
        if path.is_file()
        and path.name not in {"state.json", "recent.jsonl", ".pass.lock"}
        and path.suffix != ".eml"
    ]
    assert leftovers == []
