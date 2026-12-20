"""The finance feed: one SimpleFIN AccountSet, one complete pass, one readable tree."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from homelab.data_plane.collectors.state import canonical_json

NOW = 1763510400
CAPTURED = "2025-11-19T00:00:00+00:00"
URL = "https://bridge.example/simplefin/claim/x"


def accountset_document(now: int = NOW) -> dict:
    day = 86400
    accounts = [
        {
            "id": "acct-checking",
            "name": "Checking",
            "currency": "USD",
            "balance": "100.00",
            # SimpleFIN spells this with a hyphen, and the feed carries the provider's
            # spelling rather than a normalized one.
            "balance-date": now - day,
            "extra": {"provider": "schwab"},
            "transactions": [
                # Outside the 90-day window: kept as a page and marked absent, never
                # deleted, because a bounded read is not evidence of a deletion.
                {
                    "id": "txn-old",
                    "amount": "-1.00",
                    "description": "Ancient",
                    "posted": now - 500 * day,
                },
                {
                    "id": "txn-60d",
                    "amount": "-2.00",
                    "description": "A month or two back",
                    "posted": now - 60 * day,
                },
                {
                    "id": "txn-recent",
                    "amount": "-12.34",
                    "description": "Coffee",
                    "posted": now - 10 * day,
                },
                # Pending is the present tense: the provider never dated it.
                {
                    "id": "txn-pending",
                    "amount": "-1.00",
                    "description": "Pending thing",
                    "pending": True,
                    "posted": 0,
                },
            ],
        },
        {
            "id": "acct-savings",
            "name": "Savings",
            "currency": "USD",
            "balance": "-5.50",
            "balance-date": now - day,
            "transactions": [
                {
                    "id": "txn-savings",
                    "amount": "25.00",
                    "description": "Transfer\nfrom checking",
                    "posted": now - 3 * day,
                },
            ],
        },
    ]
    return {
        "errors": [],
        "connections": [{"conn_id": "conn-1", "name": "Schwab"}],
        "accounts": accounts,
    }


def write_accountset(path: Path, document: dict | None = None) -> Path:
    path.write_text(json.dumps(document or accountset_document()), encoding="utf-8")
    return path


def collect(
    accountset: Path,
    feed: Path,
    *extra: str,
) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.data_plane.collectors.raw",
            "--captured-at",
            CAPTURED,
            "finance",
            "--accountset",
            str(accountset),
            "--accountset-url",
            URL,
            "--include-pending",
            "--now",
            str(NOW),
            "--feed",
            str(feed),
            *extra,
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_one_page_per_account_and_per_transaction_in_the_providers_own_bytes(
    tmp_path: Path,
) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    completed = collect(accountset, feed)
    assert completed.returncode == 0, completed.stderr

    assert (feed / "accounts/acct-checking.json").is_file()
    assert (feed / "transactions/acct-checking/txn-recent.json").is_file()
    assert (feed / "connections/conn-1.json").is_file()

    document = json.loads(accountset.read_text(encoding="utf-8"))
    checking = document["accounts"][0]
    # The account page is the provider's record: every field it sent, less the
    # transactions array, which is its own pages rather than a second copy.
    carried = {key: value for key, value in checking.items() if key != "transactions"}
    assert (feed / "accounts/acct-checking.json").read_bytes() == canonical_json(carried)
    assert carried["balance"] == "100.00"
    assert carried["extra"] == {"provider": "schwab"}
    recent = checking["transactions"][2]
    assert (feed / "transactions/acct-checking/txn-recent.json").read_bytes() == canonical_json(
        recent
    )
    assert (feed / "transactions/acct-savings/txn-savings.json").read_bytes() == canonical_json(
        document["accounts"][1]["transactions"][0]
    )
    assert (feed / "connections/conn-1.json").read_bytes() == canonical_json(
        document["connections"][0]
    )


def test_state_names_every_page_the_run_the_counts_and_the_window(tmp_path: Path) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    completed = collect(accountset, feed, "--window-days", "90")
    assert completed.returncode == 0, completed.stderr

    state = json.loads((feed / "state.json").read_text(encoding="utf-8"))
    assert state["source_id"] == "finance.ledger", state
    assert state["run_at"] == CAPTURED, state
    # The bounded read is the watermark: what the pass asked for, stored verbatim so
    # a reader can tell a transaction the bank dropped from one it never requested.
    assert state["watermark"] == {
        "window_days": 90,
        "start": NOW - 90 * 86400,
        "end": NOW,
    }, state
    assert state["counts"]["objects"] == 7, state["counts"]
    assert state["counts"]["written"] == 7, state["counts"]
    assert state["counts"]["deleted"] == 0, state["counts"]
    assert sorted(state["pages"]) == [
        "accounts/acct-checking.json",
        "accounts/acct-savings.json",
        "connections/conn-1.json",
        "transactions/acct-checking/txn-60d.json",
        "transactions/acct-checking/txn-pending.json",
        "transactions/acct-checking/txn-recent.json",
        "transactions/acct-savings/txn-savings.json",
    ], sorted(state["pages"])
    for page, entry in state["pages"].items():
        assert entry["present"] is True, entry
        assert entry["absence_reason"] is None, entry
        assert (feed / page).is_file(), page


def test_a_transaction_outside_the_window_is_not_written_and_its_old_page_is_carried(
    tmp_path: Path,
) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    first = collect(accountset, feed, "--window-days", "600")
    assert first.returncode == 0, first.stderr
    saved_60d = (feed / "transactions/acct-checking/txn-60d.json").read_bytes()
    saved_old = (feed / "transactions/acct-checking/txn-old.json").read_bytes()

    # The next pass asks for ninety days: the provider simply stops mentioning
    # the older transaction, which is not a deletion.
    second = collect(accountset, feed)
    assert second.returncode == 0, second.stderr
    assert (feed / "transactions/acct-checking/txn-60d.json").read_bytes() == saved_60d
    assert (feed / "transactions/acct-checking/txn-old.json").read_bytes() == saved_old
    state = json.loads((feed / "state.json").read_text(encoding="utf-8"))
    assert state["counts"]["carried"] == 2, state["counts"]
    page = state["pages"]["transactions/acct-checking/txn-60d.json"]
    assert page["present"] is True, page
    assert page["absence_reason"] == "provider-window", page
    assert page["absent_since"].startswith("2025-11-19T00:00:00"), page


def test_a_pending_item_is_kept_whatever_its_date(tmp_path: Path) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    completed = collect(accountset, feed)
    assert completed.returncode == 0, completed.stderr
    record = json.loads(
        (feed / "transactions/acct-checking/txn-pending.json").read_text(encoding="utf-8")
    )
    assert record["pending"] is True, record
    assert record["posted"] == 0, record
    state = json.loads((feed / "state.json").read_text(encoding="utf-8"))
    assert (
        state["pages"]["transactions/acct-checking/txn-pending.json"]["metadata"]["pending"] is True
    )


def test_an_unchanged_rerun_writes_no_page(tmp_path: Path) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    first = collect(accountset, feed)
    assert first.returncode == 0, first.stderr
    before = (feed / "transactions/acct-checking/txn-recent.json").stat().st_ino

    second = collect(accountset, feed)
    assert second.returncode == 0, second.stderr
    after = (feed / "transactions/acct-checking/txn-recent.json").stat().st_ino
    assert before == after
    state = json.loads((feed / "state.json").read_text(encoding="utf-8"))
    summary = json.loads(second.stdout)
    assert state["counts"]["written"] == 0, state["counts"]
    assert summary["written"] == 0, summary
    assert state["run_at"] == CAPTURED, state


def test_an_accountset_that_reports_a_problem_refuses_and_leaves_the_feed_as_it_was(
    tmp_path: Path,
) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    first = collect(accountset, feed)
    assert first.returncode == 0, first.stderr
    saved_state = (feed / "state.json").read_bytes()

    document = accountset_document()
    document["errlist"] = ["Connection to Schwab failed"]
    accountset.write_text(json.dumps(document), encoding="utf-8")
    second = collect(accountset, feed)
    assert second.returncode == 3
    assert "errlist" in second.stderr
    assert (feed / "state.json").read_bytes() == saved_state


def test_two_passes_over_one_document_produce_identical_pages(tmp_path: Path) -> None:
    accountset = write_accountset(tmp_path / "accountset.json")
    feed = tmp_path / "feeds" / "finance"
    first = collect(accountset, feed)
    assert first.returncode == 0, first.stderr
    saved = (feed / "accounts/acct-checking.json").read_bytes()

    second = collect(accountset, feed)
    assert second.returncode == 0, second.stderr
    assert (feed / "accounts/acct-checking.json").read_bytes() == saved


def test_a_transaction_id_that_would_escape_the_feed_is_refused(tmp_path: Path) -> None:
    document = accountset_document()
    document["accounts"][0]["transactions"].append(
        {"id": "../../escape", "amount": "-1.00", "posted": 0}
    )
    accountset = write_accountset(tmp_path / "accountset.json", document)
    feed = tmp_path / "feeds" / "finance"
    completed = collect(accountset, feed)
    assert completed.returncode == 3
    assert "unusable" in completed.stderr
    # A refusal commits nothing: no ledger, and no page outside the feed.
    assert not (feed / "state.json").exists()
    assert not (tmp_path / "feeds" / "escape").exists()
