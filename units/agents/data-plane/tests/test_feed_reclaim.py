"""Reclaiming the shared store: what no ledger names stops being the store's.

A mailbox's folders are ledgers over one page root, so a blob is deleted only
when every ledger has stopped naming it. The reading is a union, and a union over
ledgers that cannot all be read is no reading at all.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping
from typing import Any

import pytest
from homelab.data_plane.collectors.state import (
    FeedState,
    mailbox_lock,
    reclaim_orphans,
    write_ledger,
)
from homelab.data_plane.errors import PublishError, ValidationError

STAMP = "2026-12-01T00:00:00+00:00"
SOURCE = "thundermail.mail"


def policy(key: str, metadata: Mapping[str, Any], digest: str) -> str:
    return f"{digest[:2]}/{digest}.eml"


def ledger_at(root, name):
    return root / name / "state.json"


def pass_over(pages, root, name, objects):
    with FeedState(pages, state_root=root / name, source_id=SOURCE, address=policy) as state:
        for key, (data, meta) in objects.items():
            state.put(key, data, meta)
        state.commit(complete=True, captured_at=STAMP)


def older(path, seconds=3600.0):
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))


def test_a_blob_no_ledger_names_is_removed(tmp_path):
    pages, ledgers = tmp_path / "pages", tmp_path / "ledgers"
    pass_over(pages, ledgers, "inbox", {"1": (b"one", {})})
    stray = pages / "1999/19990101T000000Z-0000000000000000.eml"
    stray.parent.mkdir()
    stray.write_bytes(b"stray")
    older(stray)

    removed = reclaim_orphans(pages, [ledger_at(ledgers, "inbox")], older_than=time.time())

    assert removed == 1
    assert not stray.exists()
    assert not stray.parent.exists(), "the year it emptied went with it"
    assert len(list(pages.rglob("*.eml"))) == 1


def test_a_blob_another_ledger_still_names_is_kept(tmp_path):
    pages, ledgers = tmp_path / "pages", tmp_path / "ledgers"
    pass_over(pages, ledgers, "inbox", {"1": (b"same", {})})
    pass_over(pages, ledgers, "archive", {"2": (b"same", {})})
    with FeedState(pages, state_root=ledgers / "inbox", source_id=SOURCE, address=policy) as state:
        state.tombstone("1", "provider expunge")
        state.commit(complete=True, captured_at=STAMP)

    removed = reclaim_orphans(
        pages,
        [ledger_at(ledgers, "inbox"), ledger_at(ledgers, "archive")],
        older_than=time.time(),
    )

    assert removed == 0
    assert len(list(pages.rglob("*.eml"))) == 1


def test_a_blob_written_after_the_pass_began_is_kept(tmp_path):
    pages, ledgers = tmp_path / "pages", tmp_path / "ledgers"
    pass_over(pages, ledgers, "inbox", {"1": (b"one", {})})
    started = time.time() - 10

    removed = reclaim_orphans(pages, [ledger_at(ledgers, "inbox")], older_than=started)

    assert removed == 0, "a blob newer than the pass is a blob the pass is still writing"


def test_a_damaged_ledger_stops_the_reclaim(tmp_path):
    pages, ledgers = tmp_path / "pages", tmp_path / "ledgers"
    pass_over(pages, ledgers, "inbox", {"1": (b"one", {})})
    broken = ledger_at(ledgers, "archive")
    broken.parent.mkdir()
    broken.write_text("{not json", encoding="utf-8")

    with pytest.raises(PublishError, match="refusing to reclaim"):
        reclaim_orphans(pages, [ledger_at(ledgers, "inbox"), broken], older_than=time.time())

    assert len(list(pages.rglob("*.eml"))) == 1


def test_a_ledger_naming_no_page_still_reclaims_nothing_else(tmp_path):
    with pytest.raises(ValidationError, match="at least one ledger"):
        reclaim_orphans(tmp_path, [], older_than=time.time())


def test_the_operators_dot_directory_is_never_walked(tmp_path):
    pages, ledgers = tmp_path / "pages", tmp_path / "ledgers"
    pass_over(pages, ledgers, "inbox", {"1": (b"one", {})})
    aside = pages / ".stale/2020/20200101T000000Z-0000000000000000.eml"
    aside.parent.mkdir(parents=True)
    aside.write_bytes(b"the way back")
    older(aside)

    reclaim_orphans(pages, [ledger_at(ledgers, "inbox")], older_than=time.time())

    assert aside.is_file()


def test_a_second_pass_is_refused_while_the_mailbox_is_held(tmp_path):
    with mailbox_lock(tmp_path):
        with pytest.raises(PublishError, match="another pass holds"):
            with mailbox_lock(tmp_path, wait=0.0):
                pass


def test_a_ledger_that_names_a_page_without_an_address_is_refused(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "cur").mkdir()
    (pages / "cur/1.eml").write_bytes(b"old layout")
    write_ledger(
        tmp_path / "state.json",
        {"pages": {"cur/1.eml": {"present": True, "sha256": "x", "size": 10}}},
    )

    with pytest.raises(PublishError, match="refusing to reclaim"):
        reclaim_orphans(pages, [tmp_path / "state.json"], older_than=time.time())

    assert (pages / "cur/1.eml").is_file(), "an unreadable picture must not delete anything"


def test_the_union_reads_present_rows_only(tmp_path):
    pages = tmp_path / "pages"
    document = {
        "pages": {
            "1": {"present": True, "address": "1999/a.eml"},
            "2": {"present": False, "address": None},
        }
    }
    write_ledger(tmp_path / "state.json", document)
    (pages / "1999").mkdir(parents=True)
    (pages / "1999/a.eml").write_bytes(b"a")
    gone = pages / "1999/b.eml"
    gone.write_bytes(b"b")
    older(gone)

    assert reclaim_orphans(pages, [tmp_path / "state.json"], older_than=time.time()) == 1
    assert json.loads((tmp_path / "state.json").read_text())["pages"]["1"]["present"] is True
