"""What one mail pass writes and what it refuses to re-read."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from homelab.data_plane.collectors.state import FeedState
from homelab.data_plane.collectors.stream import imap, imap_collect
from homelab.data_plane.errors import EpochError, PublishError


class Stub(imap.Mailbox):
    def __init__(self, uids, epoch: int = 7, flags=None, names=None) -> None:
        self.uids = list(uids)
        self.epoch = epoch
        self.flags = flags
        self.names = list(names or ["Archive"])
        self.fetched = 0

    def folders(self) -> list[str]:
        return list(self.names)

    def select(self, folder: str) -> int:
        return self.epoch

    def uid_search_all(self) -> list[str]:
        return list(self.uids)

    def uid_fetch(self, uid: str) -> bytes:
        self.fetched += 1
        return f"From: someone\r\nSubject: {uid}\r\n\r\nbody {uid}\r\n".encode()

    def uid_flags(self):
        return self.flags or {uid: ("\\Seen",) for uid in self.uids}

    def close(self) -> None:
        pass


class Dated(Stub):
    """Every message dates itself, a day apart, so a newest-first order is provable."""

    def uid_fetch(self, uid: str) -> bytes:
        self.fetched += 1
        return (
            f"From: Sender {uid} <sender{uid}@example.test>\r\n"
            f"To: Reader <reader@example.test>\r\n"
            f"Subject: message {uid}\r\n"
            f"Date: Fri, {int(uid):02d} Nov 2026 09:00:00 +0000\r\n"
            f"Message-ID: <{uid}@example.test>\r\n"
            f"\r\nbody {uid}\r\n"
        ).encode()


def seed(root: Path, uids, stamp: str = "2026-11-27T00:00:00+00:00", mailbox=Stub, **kwargs):
    return imap.collect_mailbox(mailbox(uids, **kwargs), root, stamp)


def mailbox_ledger(root: Path) -> dict:
    return json.loads((root / "state.json").read_text(encoding="utf-8"))


def folder_ledger(root: Path, folder: str) -> dict:
    return json.loads((root / imap.folder_key(folder) / "state.json").read_text(encoding="utf-8"))


def recent_index(root: Path) -> list[dict]:
    path = root / "recent.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def live(root: Path, folder: str = "Archive") -> int:
    state = FeedState(root / imap.folder_key(folder), read_only=True)
    try:
        return len(state.live_rows())
    finally:
        state.close()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "feeds" / "mail"


def test_a_folder_that_lists_nothing_refuses_instead_of_tombstoning_the_mailbox(
    root: Path,
) -> None:
    seed(root, ["1", "2", "3"])
    assert live(root) == 3, live(root)

    with pytest.raises(PublishError) as excinfo:
        imap.collect_mailbox(Stub([]), root, "2026-11-27T01:00:00+00:00")
    text = str(excinfo.value)
    assert "Archive" in text, text
    assert "3 messages" in text, text
    assert "--allow-empty-folder" in text, text

    # Refused, so nothing was committed: the feed is exactly as it was.
    assert live(root) == 3, live(root)


def test_an_operator_can_record_a_folder_that_really_was_emptied(root: Path) -> None:
    seed(root, ["1", "2", "3"])
    run = imap.collect_mailbox(
        Stub([]),
        root,
        "2026-11-27T01:00:00+00:00",
        allow_empty_folders=frozenset({"Archive"}),
    )
    assert run.deleted == 3, run
    assert live(root) == 0, live(root)


def test_a_folder_that_shrank_is_still_an_expunge(root: Path) -> None:
    seed(root, ["1", "2", "3"])
    run = imap.collect_mailbox(Stub(["1", "2"]), root, "2026-11-27T01:00:00+00:00")
    assert run.deleted == 1, run
    assert live(root) == 2, live(root)


def test_one_pass_writes_the_feed_a_page_per_message_and_a_ledger_naming_the_epoch(
    root: Path,
) -> None:
    # The directory does not exist before the first pass: reading it first would be
    # reading a feed nobody has written.
    assert not root.exists(), root
    seed(root, ["2", "3", "10"])

    feed = root / imap.folder_key("Archive")
    pages = sorted(path.relative_to(root).as_posix() for path in root.rglob("*.eml"))
    assert len(pages) == 3, pages
    # The address is the message's own date and bytes: the stub dates itself
    # nowhere, so all three are bucketed before every dated message rather than
    # stamped with the pass, which another pass could change.
    assert all(re.fullmatch(r"0000/00000000T000000Z-[0-9a-f]{16}\.eml", name) for name in pages), (
        pages
    )
    assert any((root / name).read_bytes().endswith(b"body 10\r\n") for name in pages)

    ledger = json.loads((feed / "state.json").read_text(encoding="utf-8"))
    assert ledger["source_id"] == "thundermail.mail", ledger
    assert ledger["watermark"] == {"uidvalidity": 7, "uid": 10}, ledger["watermark"]
    assert ledger["counts"] == {"objects": 3, "written": 3, "carried": 0, "deleted": 0}, ledger
    assert ledger["run_at"] == "2026-11-27T00:00:00+00:00", ledger
    assert ledger["pages"]["10"]["present"] is True
    assert ledger["pages"]["10"]["metadata"]["key"] == "10"
    # A page the ledger names is the page the message is: nothing else is written
    # beside the ledger, because the pages live in the shared tree.
    assert sorted(path.name for path in feed.iterdir()) == [".pass.lock", "state.json"]


def test_a_steady_pass_re_fetches_nothing_and_moves_no_page(root: Path) -> None:
    seed(root, ["1", "2", "3"])
    stub_mailbox = Stub(["1", "2", "3"])
    run = imap.collect_mailbox(stub_mailbox, root, "2026-11-27T02:00:00+00:00")
    # Every message was enlisted and every body was already in the feed: the ledger
    # is the record, so a pass over a steady mailbox is metadata only.
    assert stub_mailbox.fetched == 0, stub_mailbox.fetched
    assert (run.objects, run.written, run.deleted) == (3, 0, 0), run


def test_a_flag_change_is_a_metadata_update_not_a_re_download(root: Path) -> None:
    seed(root, ["1", "2"])
    stub_mailbox = Stub(["1", "2"], flags={"1": ("\\Seen", "\\Flagged"), "2": ()})
    imap.collect_mailbox(stub_mailbox, root, "2026-11-27T02:00:00+00:00")

    assert stub_mailbox.fetched == 0, stub_mailbox.fetched
    ledger = json.loads(
        (root / imap.folder_key("Archive") / "state.json").read_text(encoding="utf-8")
    )
    flags = ledger["pages"]["1"]["metadata"]["flags"]
    # Flags are recorded sorted and deduplicated, so reading a message is visible
    # without a re-fetch.
    assert flags == ["\\Flagged", "\\Seen"], flags
    assert ledger["pages"]["2"]["metadata"]["flags"] == [], ledger
    # The bytes did not move, so the ledger still names the page it named before.
    assert ledger["pages"]["1"]["sha256"], ledger


def test_a_uidvalidity_change_raises_instead_of_re_reading_the_mailbox(root: Path) -> None:
    seed(root, ["1", "2", "3"])
    # A mailbox that was rebuilt: same folder, same messages, every UID renumbered.
    stub_mailbox = Stub(["41"], epoch=8)
    with pytest.raises(EpochError) as excinfo:
        imap.collect_mailbox(stub_mailbox, root, "2026-11-27T02:00:00+00:00")
    text = str(excinfo.value)
    assert "7 -> 8" in text, text
    assert "new epoch" in text, text
    # Refused before a single body was fetched, and the feed still holds the old epoch.
    assert stub_mailbox.fetched == 0, stub_mailbox.fetched
    assert live(root) == 3, live(root)


def test_the_stream_takes_the_escape_hatch_from_its_command_line() -> None:
    base = [
        "--host",
        "h",
        "--user",
        "u",
        "--password-file",
        "/dev/null",
        "--root",
        "/tmp/none",
    ]
    # The pinned CA and its flag are gone with the local bridge: a peer is verified
    # by name against the system trust store, so a --ca-file is a typo, not a
    # narrower trust. Refused at the command line rather than ignored.
    assert "--ca-file" not in imap._parser().format_help()
    with pytest.raises(SystemExit):
        imap._parser().parse_args([*base, "--ca-file", "/dev/null"])
    args = imap._parser().parse_args(base)
    assert args.allow_empty_folder == [], args
    args = imap._parser().parse_args([*base, "--allow-empty-folder", "Archive"])
    assert args.allow_empty_folder == ["Archive"], args
    # A vanished folder's hatch is spelled the same way: the operator names the
    # folder, and the feed records the absence instead of refusing every pass.
    assert args.allow_missing_folder == [], args
    args = imap._parser().parse_args([*base, "--allow-missing-folder", "Archive"])
    assert args.allow_missing_folder == ["Archive"], args


def test_one_pass_leaves_a_mailbox_document_covering_every_folder(root: Path) -> None:
    stamp = "2026-11-27T00:00:00+00:00"
    seed(root, ["1", "2", "3"], names=["INBOX", "Archive"], stamp=stamp)
    # One document for the mailbox, and the folder ledgers beside it unchanged: the
    # mailbox fact (did the pass finish, is every folder there) has a home now.
    folder = {"uidvalidity": 7, "uid": 3, "objects": 3, "run_at": stamp}
    document = mailbox_ledger(root)
    assert document == {
        "run_at": stamp,
        "ok": True,
        "folders": {"Archive": folder, "INBOX": folder},
        "absent_folders": {},
    }, document
    assert (root / "INBOX/state.json").is_file() and (root / "Archive/state.json").is_file()
    assert (root / "state.json").stat().st_size < 4096, (root / "state.json").stat().st_size


def test_a_partial_pass_leaves_a_fresh_folder_run_at_beside_the_older_mailbox_run_at(
    root: Path,
) -> None:
    seed(
        root,
        ["1", "2"],
        names=["INBOX", "Archive"],
        stamp="2026-11-27T00:00:00+00:00",
    )

    class Refusing(Stub):
        """INBOX commits, then Archive refuses: a pass that died mid-loop."""

        def select(self, folder: str) -> int:
            if folder == "Archive":
                raise PublishError(f"folder {folder}: the provider refused the listing")
            return 7

    with pytest.raises(PublishError):
        imap.collect_mailbox(
            Refusing(["1", "2"], names=["INBOX", "Archive"]),
            root,
            "2026-11-27T02:00:00+00:00",
        )
    # The mailbox document is written after the folder loop and nowhere else, so the
    # folder that already committed is newer than the document that speaks for the
    # mailbox. That asymmetry is the partial-pass signal a reader polls for.
    document = mailbox_ledger(root)
    assert document["run_at"] == "2026-11-27T00:00:00+00:00", document
    assert folder_ledger(root, "INBOX")["run_at"] == "2026-11-27T02:00:00+00:00"
    assert folder_ledger(root, "Archive")["run_at"] == "2026-11-27T00:00:00+00:00"


def test_a_folder_the_provider_stopped_listing_refuses_instead_of_disappearing(
    root: Path,
) -> None:
    seed(root, ["1", "2", "3"], names=["INBOX", "Archive"])
    before = (root / "Archive/state.json").read_bytes()

    with pytest.raises(PublishError) as excinfo:
        imap.collect_mailbox(Stub(["9"], names=["INBOX"]), root, "2026-11-28T00:00:00+00:00")
    text = str(excinfo.value)
    assert "Archive" in text, text
    assert "--allow-missing-folder" in text, text
    # Refused, so nothing is committed and the orphan folder keeps its pages: an
    # orphan directory is not evidence that a mailbox lost 73,517 messages.
    assert (root / "Archive/state.json").read_bytes() == before
    assert live(root, "Archive") == 3, live(root, "Archive")
    assert mailbox_ledger(root)["run_at"] == "2026-11-27T00:00:00+00:00"


def test_an_operator_can_record_a_folder_the_provider_really_dropped(root: Path) -> None:
    seed(root, ["1", "2"], names=["INBOX", "Archive"])
    kept = (root / "Archive/state.json").read_bytes()
    permit = frozenset({"Archive"})

    imap.collect_mailbox(
        Stub(["1"], names=["INBOX"]),
        root,
        "2026-11-28T00:00:00+00:00",
        allow_missing_folders=permit,
    )
    document = mailbox_ledger(root)
    # The index covers the folders the provider listed: an absent folder keeps its
    # pages, and the mailbox document is where its absence is read.
    assert [line["mailbox"] for line in recent_index(root)] == ["INBOX"], recent_index(root)
    # The pass finished, so the top-level run_at is this pass's; the mailbox it
    # describes is not whole, and ok is how a reader says so.
    assert document["ok"] is False, document
    assert document["absent_folders"] == {
        "Archive": {
            "absent_since": "2026-11-28T00:00:00+00:00",
            "reason": imap.ABSENT_FOLDER_REASON,
        }
    }, document["absent_folders"]
    assert sorted(document["folders"]) == ["INBOX"], document["folders"]
    # The deliberate path records the absence; it does not tombstone the folder. Its
    # pages and its ledger are exactly as the last collected pass left them.
    assert (root / "Archive/state.json").read_bytes() == kept
    assert live(root, "Archive") == 2, live(root, "Archive")

    # A second pass while the folder is still gone does not move the date it went.
    imap.collect_mailbox(
        Stub(["1"], names=["INBOX"]),
        root,
        "2026-11-29T00:00:00+00:00",
        allow_missing_folders=permit,
    )
    assert mailbox_ledger(root)["absent_folders"]["Archive"]["absent_since"] == (
        "2026-11-28T00:00:00+00:00"
    ), mailbox_ledger(root)

    # And it goes as soon as the provider lists the folder again: no flag needed.
    imap.collect_mailbox(
        Stub(["1", "2"], names=["INBOX", "Archive"]), root, "2026-11-30T00:00:00+00:00"
    )
    document = mailbox_ledger(root)
    assert document["ok"] is True and document["absent_folders"] == {}, document
    assert document["folders"]["Archive"]["run_at"] == "2026-11-30T00:00:00+00:00", document
    assert folder_ledger(root, "Archive")["run_at"] == "2026-11-30T00:00:00+00:00"


def test_a_page_keeps_the_messages_fields_and_not_the_folders_constants(root: Path) -> None:
    seed(root, ["1", "2"])
    document = folder_ledger(root, "Archive")
    page = document["pages"]["1"]
    # The page names the message: key, flags, headers, capture time. What the folder
    # is, which source wrote it and which epoch numbered it are the ledger's and the
    # watermark's, and `size` is the page entry's; none of them is repeated per page.
    assert sorted(page["metadata"]) == [
        "captured_at",
        "date",
        "flags",
        "key",
        "message_id",
    ], page["metadata"]
    assert page["size"] == (root / page["address"]).stat().st_size, page
    assert document["source_id"] == "thundermail.mail", document
    assert document["watermark"] == {"uidvalidity": 7, "uid": 2}, document["watermark"]


def test_an_older_ledgers_per_page_constants_are_dropped_as_the_feed_is_carried(
    root: Path,
) -> None:
    # A page as the pass before this one wrote it: every per-document constant and
    # `size` on each entry. A steady pass rewrites the ledger anyway, so the
    # constants go without fetching a single body.
    with FeedState(
        root,
        state_root=root / imap.folder_key("Archive"),
        source_id="thundermail.mail",
        address=imap.mail_page,
    ) as state:
        state.put(
            "1",
            b"old bytes",
            {
                "source_id": "thundermail.mail",
                "folder": "Archive",
                "key": "1",
                "flags": ["\\Seen"],
                "uidvalidity": 7,
                "size": 9,
                "message_id": "<one@example.com>",
                "date": "Tue, 03 Jun 2025 10:00:00 +0200",
                "captured_at": "2026-11-27T00:00:00+00:00",
            },
        )
        state.commit(
            complete=True,
            captured_at="2026-11-27T00:00:00+00:00",
            watermark={"uidvalidity": 7, "uid": 1},
        )

    stub_mailbox = Stub(["1"])
    imap.collect_mailbox(stub_mailbox, root, "2026-11-28T00:00:00+00:00")

    assert stub_mailbox.fetched == 0, stub_mailbox.fetched
    page = folder_ledger(root, "Archive")["pages"]["1"]
    assert sorted(page["metadata"]) == [
        "captured_at",
        "date",
        "flags",
        "key",
        "message_id",
    ], page["metadata"]
    assert page["metadata"]["flags"] == ["\\Seen"], page["metadata"]
    assert (root / page["address"]).read_bytes() == b"old bytes"


def test_a_folder_that_would_take_the_mailbox_documents_name_is_refused(root: Path) -> None:
    # Two files beside the folder feeds are the mailbox's -- its document and its
    # index -- so a folder whose own directory would take either name is named
    # rather than written over.
    for name in ("state.json", "recent.jsonl"):
        with pytest.raises(PublishError) as excinfo:
            imap.collect_mailbox(Stub(["1"], names=[name]), root, "2026-11-27T00:00:00+00:00")
        assert name in str(excinfo.value), str(excinfo.value)
        assert not (root / name).exists()


def test_one_pass_writes_the_newest_messages_as_one_line_each_newest_first(root: Path) -> None:
    class TwoFolders(Dated):
        """UIDs differ per folder, so the order across folders is the dates'."""

        def __init__(self) -> None:
            super().__init__([], names=["INBOX", "Archive"])
            self.selected = "INBOX"

        def select(self, folder: str) -> int:
            self.selected = folder
            return self.epoch

        def uid_search_all(self) -> list[str]:
            return ["1"] if self.selected == "INBOX" else ["2", "3"]

    imap.collect_mailbox(TwoFolders(), root, "2026-11-27T00:00:00+00:00")

    lines = recent_index(root)
    # One line per message, newest first across the whole mailbox rather than per
    # folder: UID 3 is Archive's, and 2 follows it before INBOX's 1.
    assert [line["path"].split("-")[0] for line in lines] == [
        "2026/20261103T090000Z",
        "2026/20261102T090000Z",
        "2026/20261101T090000Z",
    ], lines
    # The name sorts in time order, and it is a path into the tree the reader has.
    assert all((root / line["path"]).is_file() for line in lines), lines
    assert [line["date"] for line in lines] == [
        "2026-11-03T09:00:00Z",
        "2026-11-02T09:00:00Z",
        "2026-11-01T09:00:00Z",
    ], lines
    assert lines[0] == {
        "mailbox": "Archive",
        "path": lines[0]["path"],
        "date": "2026-11-03T09:00:00Z",
        "from": "Sender 3 <sender3@example.test>",
        "to": "Reader <reader@example.test>",
        "subject": "message 3",
        "size": (root / lines[0]["path"]).stat().st_size,
    }, lines[0]
    # Feed-relative, never the writer's own mount: the reader prefixes the mount it
    # has, and a host path baked in here would name a tree the agent cannot open.
    assert all(not line["path"].startswith("/") for line in lines), lines


def test_the_index_is_bounded_the_window_is_the_newest_messages_not_the_mailbox(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A window of two over a folder of three: the file is the newest messages, so a
    # reader's scan is bounded by the window and not by the mailbox.
    monkeypatch.setattr(imap_collect, "RECENT", 2)
    seed(root, ["1", "2", "3"], mailbox=Dated)
    lines = recent_index(root)
    assert [line["path"].split("-")[0] for line in lines] == [
        "2026/20261103T090000Z",
        "2026/20261102T090000Z",
    ], lines


def test_an_existing_feed_gains_the_index_from_its_pages_without_a_re_fetch(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(root, ["1", "2", "3"], mailbox=Dated)
    # A feed collected before the index existed: its pages hold the headers, and the
    # index does not. The backfill reads each page's header block once -- never a
    # body, never the tree -- and the pass itself still fetches nothing.
    (root / "recent.jsonl").unlink()
    reads: list[str] = []
    page_headers = imap_collect._page_headers

    def counted(path: Path):
        reads.append(path.name)
        return page_headers(path)

    monkeypatch.setattr(imap_collect, "_page_headers", counted)
    mailbox = Dated(["1", "2", "3"])
    imap.collect_mailbox(mailbox, root, "2026-11-28T00:00:00+00:00")

    assert mailbox.fetched == 0, mailbox.fetched
    assert len(reads) == 3, reads
    assert sorted(name.split("T")[0] for name in reads) == [
        "20261101",
        "20261102",
        "20261103",
    ], reads
    assert [line["subject"] for line in recent_index(root)] == [
        "message 3",
        "message 2",
        "message 1",
    ], recent_index(root)


def test_a_steady_pass_rewrites_the_index_without_reading_a_page(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(root, ["1", "2"], mailbox=Dated)
    first = (root / "recent.jsonl").read_bytes()

    def refuse(path: Path):
        raise AssertionError(f"a steady pass read {path}")

    monkeypatch.setattr(imap_collect, "_page_headers", refuse)
    mailbox = Dated(["1", "2"])
    imap.collect_mailbox(mailbox, root, "2026-11-28T00:00:00+00:00")

    # A page's bytes never change, so its summary in the index is still true: the
    # next pass carries it rather than re-reading the message.
    assert mailbox.fetched == 0, mailbox.fetched
    assert (root / "recent.jsonl").read_bytes() == first


def test_a_ledger_written_by_the_folder_page_layout_is_refused_by_name(root: Path) -> None:
    # The ledger the deployed stream wrote before pages were stored by content: a
    # page key relative to the folder, and no address.
    with FeedState(root / imap.folder_key("Archive"), source_id="thundermail.mail") as state:
        state.put(
            "cur/1.eml",
            b"old bytes",
            {"key": "1", "date": "Tue, 03 Jun 2025 10:00:00 +0200"},
        )
        state.commit(
            complete=True,
            captured_at="2026-11-27T00:00:00+00:00",
            watermark={"uidvalidity": 7, "uid": 1},
        )

    with pytest.raises(PublishError) as excinfo:
        imap.collect_mailbox(Stub(["1"]), root, "2026-11-28T00:00:00+00:00")
    assert "written before pages were stored by content" in str(excinfo.value), excinfo.value
    assert "re-staged" in str(excinfo.value), excinfo.value
