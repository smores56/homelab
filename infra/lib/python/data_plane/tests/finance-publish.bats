#!/usr/bin/env bats
# bats file_tags=finance
# The finance feed (design #1204, SDLC #1208): the collector writes `feeds/finance`
# itself -- `accounts/<id>.json`, `transactions/<account>/<id>.json` and the
# connections those accounts hang off, plus `state.json` naming those pages,
# carrying the run, the counts and the window the pass was bounded to.
#
# There is no publish stage any more: the feed is the readable form, and the
# replica it used to publish from is gone. The suite drives the shipped command,
# so what it asserts here is what the unit runs against one SimpleFIN AccountSet.
load ../../../../../tests/helpers

load ../../../../../tests/helpers-assert
#: 2025-11-19T00:00:00Z, the pass's own clock and what `--now` pins.
NOW=1763510400
CAPTURED=2025-11-19T00:00:00+00:00
URL=https://bridge.example/simplefin/claim/x

setup() {
    export PYTHONPATH="$repo_root/infra/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
    accountset=$BATS_TEST_TMPDIR/accountset.json
    feed=$BATS_TEST_TMPDIR/feeds/finance
}

# accountset: one SimpleFIN AccountSet, written the way the endpoint answers one:
# connections beside accounts, the provider's own decimal text, pending items
# only because they were asked for.
accountset() {
    python3 - "$accountset" "$NOW" <<'PY'
import json
import sys

path, now = sys.argv[1], int(sys.argv[2])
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
            {"id": "txn-old", "amount": "-1.00", "description": "Ancient",
             "posted": now - 500 * day},
            {"id": "txn-60d", "amount": "-2.00", "description": "A month or two back",
             "posted": now - 60 * day},
            {"id": "txn-recent", "amount": "-12.34", "description": "Coffee",
             "posted": now - 10 * day},
            # Pending is the present tense: the provider never dated it.
            {"id": "txn-pending", "amount": "-1.00", "description": "Pending thing",
             "pending": True, "posted": 0},
        ],
    },
    {
        "id": "acct-savings",
        "name": "Savings",
        "currency": "USD",
        "balance": "-5.50",
        "balance-date": now - day,
        "transactions": [
            {"id": "txn-savings", "amount": "25.00",
             "description": "Transfer\nfrom checking", "posted": now - 3 * day},
        ],
    },
]

document = {
    "errors": [],
    "connections": [{"conn_id": "conn-1", "name": "Schwab"}],
    "accounts": accounts,
}
with open(path, "w", encoding="utf-8") as handle:
    json.dump(document, handle)
PY
}

collect() {
    python3 -m data_plane.collectors.raw \
        --captured-at "$CAPTURED" finance --accountset "$accountset" \
        --accountset-url "$URL" --include-pending --now "$NOW" --feed "$feed" "$@"
}

@test "one page per account and per transaction, in the provider's own bytes" {
    accountset
    run collect
    assert_success

    [[ -f $feed/accounts/acct-checking.json ]]
    [[ -f $feed/transactions/acct-checking/txn-recent.json ]]
    [[ -f $feed/connections/conn-1.json ]]
    run python3 - "$accountset" "$feed" <<'PY'
import json
import sys
from pathlib import Path

from data_plane.collectors.state import canonical_json

document = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
feed = Path(sys.argv[2])
checking = document["accounts"][0]
# The account page is the provider's record: every field it sent, less the
# transactions array, which is its own pages rather than a second copy.
carried = {key: value for key, value in checking.items() if key != "transactions"}
assert (feed / "accounts/acct-checking.json").read_bytes() == canonical_json(carried)
assert carried["balance"] == "100.00"
assert carried["extra"] == {"provider": "schwab"}
recent = checking["transactions"][2]
assert (feed / "transactions/acct-checking/txn-recent.json").read_bytes() == canonical_json(recent)
assert (feed / "transactions/acct-savings/txn-savings.json").read_bytes() == canonical_json(
    document["accounts"][1]["transactions"][0]
)
assert (feed / "connections/conn-1.json").read_bytes() == canonical_json(
    document["connections"][0]
)
print("pages")
PY
    assert_success
    assert_contains "$output" pages
}

@test "state.json names every page, the run, the counts and the window" {
    accountset
    # The window is the pass's parameter, and the flag is what sets it.
    run collect --window-days 90
    assert_success

    run python3 - "$feed/state.json" "$NOW" <<'PY'
import json
import sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
now = int(sys.argv[2])
assert state["source_id"] == "finance.ledger", state
assert state["run_at"] == "2025-11-19T00:00:00+00:00", state
# The bounded read is the watermark: what the pass asked for, stored verbatim so
# a reader can tell a transaction the bank dropped from one it never requested.
assert state["watermark"] == {
    "window_days": 90,
    "start": now - 90 * 86400,
    "end": now,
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
    assert Path(sys.argv[1]).parent.joinpath(page).is_file(), page
print("ledger")
PY
    assert_success
    assert_contains "$output" ledger
}

@test "a transaction outside the window is not written and its old page is carried" {
    accountset
    # A first pass wide enough to hold every transaction in the document.
    run collect --window-days 600
    assert_success
    cp "$feed/transactions/acct-checking/txn-60d.json" "$BATS_TEST_TMPDIR/txn-60d.json"
    cp "$feed/transactions/acct-checking/txn-old.json" "$BATS_TEST_TMPDIR/txn-old.json"

    # The next pass asks for ninety days: the provider simply stops mentioning
    # the older transaction, which is not a deletion.
    run collect
    assert_success
    run cmp "$feed/transactions/acct-checking/txn-60d.json" "$BATS_TEST_TMPDIR/txn-60d.json"
    assert_success
    run cmp "$feed/transactions/acct-checking/txn-old.json" "$BATS_TEST_TMPDIR/txn-old.json"
    assert_success
    run python3 - "$feed/state.json" <<'PY'
import json
import sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
assert state["counts"]["carried"] == 2, state["counts"]
page = state["pages"]["transactions/acct-checking/txn-60d.json"]
assert page["present"] is True, page
assert page["absence_reason"] == "provider-window", page
assert page["absent_since"].startswith("2025-11-19T00:00:00"), page
print("carried")
PY
    assert_success
    assert_contains "$output" carried
}

@test "a pending item is kept whatever its date" {
    accountset
    run collect
    assert_success
    run python3 - "$feed/transactions/acct-checking/txn-pending.json" "$feed/state.json" <<'PY'
import json
import sys

record = json.loads(open(sys.argv[1], encoding="utf-8").read())
assert record["pending"] is True, record
assert record["posted"] == 0, record
state = json.loads(open(sys.argv[2], encoding="utf-8").read())
assert state["pages"]["transactions/acct-checking/txn-pending.json"]["metadata"]["pending"] is True
print("pending")
PY
    assert_success
    assert_contains "$output" pending
}

@test "an unchanged rerun writes no page" {
    accountset
    run collect
    assert_success
    before=$(stat -c %i "$feed/transactions/acct-checking/txn-recent.json")

    run collect
    assert_success
    after=$(stat -c %i "$feed/transactions/acct-checking/txn-recent.json")
    [[ $before == "$after" ]]
    run python3 - "$feed/state.json" "$output" <<'PY'
import json
import sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
summary = json.loads(sys.argv[2])
assert state["counts"]["written"] == 0, state["counts"]
assert summary["written"] == 0, summary
assert state["run_at"] == "2025-11-19T00:00:00+00:00", state
print("unchanged")
PY
    assert_success
    assert_contains "$output" unchanged
}

@test "an AccountSet that reports a problem refuses and leaves the feed as it was" {
    accountset
    run collect
    assert_success
    cp "$feed/state.json" "$BATS_TEST_TMPDIR/state.json"

    python3 - "$accountset" <<'PY'
import json
import sys

path = sys.argv[1]
document = json.loads(open(path, encoding="utf-8").read())
document["errlist"] = ["Connection to Schwab failed"]
open(path, "w", encoding="utf-8").write(json.dumps(document))
PY
    run collect
    assert_failure
    [[ $status -eq 3 ]]
    assert_contains "$output" "errlist"
    run cmp "$feed/state.json" "$BATS_TEST_TMPDIR/state.json"
    assert_success
}

@test "two passes over one document produce identical pages" {
    accountset
    run collect
    assert_success
    first=$BATS_TEST_TMPDIR/first
    mkdir -p "$first"
    cp "$feed/accounts/acct-checking.json" "$first/"

    run collect
    assert_success
    cmp "$first/acct-checking.json" "$feed/accounts/acct-checking.json"
}

@test "a transaction id that would escape the feed is refused" {
    accountset
    python3 - "$accountset" <<'PY'
import json
import sys

path = sys.argv[1]
document = json.loads(open(path, encoding="utf-8").read())
document["accounts"][0]["transactions"].append(
    {"id": "../../escape", "amount": "-1.00", "posted": 0}
)
open(path, "w", encoding="utf-8").write(json.dumps(document))
PY
    run collect
    assert_failure
    [[ $status -eq 3 ]]
    assert_contains "$output" "unusable"
    # A refusal commits nothing: no ledger, and no page outside the feed.
    [[ ! -e $feed/state.json ]]
    [[ ! -e $BATS_TEST_TMPDIR/escape ]]
}
