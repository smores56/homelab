#!/usr/bin/env bats
# bats file_tags=brave
# The Brave feed (design #1204, SDLC #1208): the collector writes `feeds/brave`
# itself -- one JSON line per visit inside `history.jsonl`, plus `state.json`
# naming that page, carrying the run, the counts and the rowid high-water mark.
#
# The view that used to be published beside the replica is gone, and so are its
# bounds: the feed is the only copy an agent reads, so nothing is windowed to 90
# days or 2000 rows. Static and behavioral, and no browser: the History database
# is one these tests write in the schema the pinned artifact writes.
#
#   bats tests/brave/publish.bats
load ../helpers

#: The pass's clock: every timestamp below is arithmetic on this value.
CAPTURED=2026-11-18T11:06:40+00:00
NOW=1795000000

setup() {
    export PYTHONPATH="$repo_root:$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
    quarantine=$BATS_TEST_TMPDIR/quarantine
    feed=$BATS_TEST_TMPDIR/feeds/brave
    mkdir -p "$quarantine"
    history=$quarantine/History
}

collect() {
    python3 -m data_plane.collectors.raw --root "$BATS_TEST_TMPDIR/replica" \
        --captured-at "$CAPTURED" brave --database "$history" --device smortress \
        --profile default --feed "$feed" "$@"
}

# make_history <count> <newest-epoch>: <count> visits one second apart, the newest
# at <newest-epoch>, in the schema `apps/brave_ingest/tests/history_fixture.py`
# records for the pinned browser. Visit 0 is the newest, so page/<n> is one
# second older than page/<n-1>.
make_history() {
    python3 - "$history" "$1" "$2" <<'PY'
import sqlite3, sys
from pathlib import Path

from apps.brave_ingest.tests.history_fixture import SCHEMA

path, count, newest = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
urls, visits = [], []
for index in range(count):
    chromium = (newest - index + 11_644_473_600) * 1_000_000
    urls.append(
        (index + 1, f"https://www.example.com/page/{index}", f"Page {index}", index + 1, chromium)
    )
    visits.append((index + 1, index + 1, chromium))
path.parent.mkdir(parents=True, exist_ok=True)
connection = sqlite3.connect(str(path))
try:
    for statement in SCHEMA:
        connection.execute(statement)
    connection.executemany(
        "INSERT INTO urls (id, url, title, visit_count, last_visit_time)"
        " VALUES (?, ?, ?, ?, ?)",
        urls,
    )
    connection.executemany(
        "INSERT INTO visits (id, url, visit_time, transition) VALUES (?, ?, ?, 805306368)",
        visits,
    )
    connection.commit()
finally:
    connection.close()
PY
}

# make_history_rows <json>: a History holding exactly the rows given, each
# {"url": ..., "title": ..., "visit_count": ..., "epoch": <unix seconds>}.
make_history_rows() {
    python3 - "$history" "$1" <<'PY'
import json, sqlite3, sys
from pathlib import Path

from apps.brave_ingest.tests.history_fixture import SCHEMA

path, rows = Path(sys.argv[1]), json.loads(sys.argv[2])
path.parent.mkdir(parents=True, exist_ok=True)
connection = sqlite3.connect(str(path))
try:
    for statement in SCHEMA:
        connection.execute(statement)
    for index, row in enumerate(rows):
        chromium = (int(row["epoch"]) + 11_644_473_600) * 1_000_000
        connection.execute(
            "INSERT INTO urls (id, url, title, visit_count, last_visit_time)"
            " VALUES (?, ?, ?, ?, ?)",
            (index + 1, row["url"], row.get("title", ""), row.get("visit_count", 1), chromium),
        )
        connection.execute(
            "INSERT INTO visits (id, url, visit_time, transition) VALUES (?, ?, ?, 805306368)",
            (index + 1, index + 1, chromium),
        )
    connection.commit()
finally:
    connection.close()
PY
}

@test "history.jsonl is one line per visit, newest first" {
    make_history 5 "$NOW"
    run collect
    assert_success

    [[ -f $feed/history.jsonl ]]
    run python3 - "$feed/history.jsonl" "$NOW" <<'PY'
import json, sys
from datetime import datetime, timezone

records = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
now = int(sys.argv[2])
assert len(records) == 5, records
keys = {"ts", "url", "title", "host", "visit_count"}
assert [set(record) for record in records] == [keys] * 5, records
stamps = [record["ts"] for record in records]
expected = [
    datetime.fromtimestamp(now - index, timezone.utc)
    .isoformat(timespec="seconds")
    .replace("+00:00", "Z")
    for index in range(5)
]
assert stamps == expected, (stamps, expected)
assert records[0]["url"] == "https://www.example.com/page/0", records[0]
assert records[0]["title"] == "Page 0", records[0]
assert records[0]["visit_count"] == 1, records[0]
assert records[4]["url"] == "https://www.example.com/page/4", records[4]
print("rows")
PY
    assert_success
    assert_contains "$output" rows
}

@test "the host is the URL's host, lowercased, and empty for an opaque scheme" {
    make_history_rows "[
      {\"url\": \"https://News.Example.COM:8443/a?b=c#d\", \"title\": \"Mixed case\", \"visit_count\": 3, \"epoch\": $((NOW - 10))},
      {\"url\": \"file:///tmp/report.pdf\", \"title\": \"A file\", \"visit_count\": 1, \"epoch\": $((NOW - 20))},
      {\"url\": \"about:blank\", \"title\": \"\", \"visit_count\": 2, \"epoch\": $((NOW - 30))}
    ]"
    run collect
    assert_success
    run python3 - "$feed/history.jsonl" <<'PY'
import json, sys

records = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
hosts = [record["host"] for record in records]
assert hosts == ["news.example.com", "", ""], hosts
# The URL is carried verbatim: the feed is the provider's history, not a rewrite.
assert records[0]["url"] == "https://News.Example.COM:8443/a?b=c#d", records[0]
assert records[2]["title"] == "", records[2]
print("hosts")
PY
    assert_success
    assert_contains "$output" hosts
}

@test "state.json names the page, the run and the rowid high-water mark" {
    make_history 3 "$NOW"
    run collect
    assert_success

    run python3 - "$feed/state.json" <<'PY'
import json, sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert state["source_id"] == "brave.history", state
assert state["run_at"] == "2026-11-18T11:06:40+00:00", state
# The provider position this pass reached, stored verbatim: the highest visits
# rowid it read. Nothing in the writer interprets it.
assert state["watermark"] == {"visits_rowid": 3}, state
assert state["counts"] == {"objects": 1, "written": 1, "carried": 0, "deleted": 0}, state
assert list(state["pages"]) == ["history.jsonl"], state["pages"]
entry = state["pages"]["history.jsonl"]
assert entry["present"] is True, entry
assert entry["metadata"]["visits"] == 3, entry
assert entry["metadata"]["urls"] == 3, entry
assert Path(sys.argv[1]).parent.joinpath("history.jsonl").is_file()
print("ledger")
PY
    assert_success
    assert_contains "$output" ledger
}

@test "the feed is not windowed: old visits and a long history are all kept" {
    # The view published beside the replica held 90 days and 2000 rows. The feed
    # is the only copy, so a visit the browser still has is a visit the feed has.
    make_history_rows "[
      {\"url\": \"https://example.com/recent\", \"epoch\": $((NOW - 86400))},
      {\"url\": \"https://example.com/old\", \"epoch\": $((NOW - 400 * 86400))}
    ]"
    run collect
    assert_success
    assert_equal "$(grep -c . "$feed/history.jsonl")" 2
    grep -qF 'https://example.com/old' "$feed/history.jsonl"

    rm -f "$history"
    make_history 2100 "$NOW"
    run collect
    assert_success
    assert_equal "$(grep -c . "$feed/history.jsonl")" 2100
}

@test "an unchanged rerun rewrites nothing" {
    make_history 4 "$NOW"
    run collect
    assert_success
    before=$(stat -c %i "$feed/history.jsonl")

    run collect
    assert_success
    after=$(stat -c %i "$feed/history.jsonl")
    [[ $before == "$after" ]]
    run python3 - "$feed/state.json" "$output" <<'PY'
import json, sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
summary = json.loads(sys.argv[2])
assert state["counts"]["written"] == 0, state["counts"]
assert summary["written"] == 0, summary
assert state["watermark"] == {"visits_rowid": 4}, state
print("unchanged")
PY
    assert_success
    assert_contains "$output" unchanged
}

@test "the copy is read, not moved: the quarantine snapshot stays" {
    make_history 2 "$NOW"
    before=$(sha256sum "$history" | cut -d' ' -f1)
    run collect
    assert_success
    assert [ -f "$history" ]
    assert_equal "$(sha256sum "$history" | cut -d' ' -f1)" "$before"
}

@test "a corrupt database is refused and writes no feed" {
    printf 'this is not a database\n' >"$history"
    run collect
    assert_failure 3
    assert_contains "$output" "not a readable SQLite database"
    assert [ ! -e "$feed/history.jsonl" ]
    assert [ ! -e "$feed/state.json" ]
}

@test "a missing History is refused and writes no feed" {
    run collect
    assert_failure 3
    assert_contains "$output" "is not a file"
    assert [ ! -e "$feed/state.json" ]
}

@test "a copy with a write-ahead log beside it is refused" {
    make_history 2 "$NOW"
    : >"$history-wal"
    run collect
    assert_failure 3
    assert_contains "$output" "still being written"
    assert [ ! -e "$feed/state.json" ]
}
