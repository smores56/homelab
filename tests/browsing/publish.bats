#!/usr/bin/env bats
# bats file_tags=browsing
# The browsing feed: one Waterfox `places.sqlite` copy becomes
# `/opt/data/feeds/browsing`, one JSON line per visit inside `history.jsonl`,
# plus `state.json` naming that page, the run, the counts and the local
# `moz_historyvisits` high-water mark.
#
# Firefox (and Waterfox) store a visit time as PRTime -- microseconds since the
# Unix epoch, not Chromium's 1601 base -- so this suite is also the tripwire for
# that constant: a carried-over Chromium offset would put every visit in 1601.
#
# Static and behavioral, and no browser: the database is one these tests write
# in the Places schema the pinned Waterfox writes (user_version 86).
#
#   bats tests/browsing/publish.bats
load ../helpers

#: The pass's clock: every timestamp below is arithmetic on this value.
CAPTURED=2026-12-04T11:06:40+00:00
NOW=1796400000

setup() {
    export PYTHONPATH="$repo_root:$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
    quarantine=$BATS_TEST_TMPDIR/quarantine
    feed=$BATS_TEST_TMPDIR/feeds/browsing
    mkdir -p "$quarantine"
    places=$quarantine/places.sqlite
}

collect() {
    python3 -m data_plane.collectors.raw \
        --captured-at "$CAPTURED" browsing --database "$places" --feed "$feed" "$@"
}

# make_history <count> <newest-epoch>: <count> visits one second apart, the newest
# at <newest-epoch>. Visit 0 is the newest, so page/<n> is one second older than
# page/<n-1>.
make_history() {
    python3 - "$places" "$1" "$2" <<'PY'
import sqlite3, sys
from pathlib import Path

MAKE = [
    'CREATE TABLE moz_places (id INTEGER PRIMARY KEY, url LONGVARCHAR, title LONGVARCHAR,'
    ' rev_host LONGVARCHAR, visit_count INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0 NOT NULL,'
    ' typed INTEGER DEFAULT 0 NOT NULL, frecency INTEGER DEFAULT -1 NOT NULL,'
    ' last_visit_date INTEGER, guid TEXT, foreign_count INTEGER DEFAULT 0 NOT NULL,'
    ' url_hash INTEGER DEFAULT 0 NOT NULL, description TEXT, preview_image_url TEXT,'
    ' site_name TEXT, origin_id INTEGER, recalc_frecency INTEGER NOT NULL DEFAULT 0,'
    ' alt_frecency INTEGER, recalc_alt_frecency INTEGER NOT NULL DEFAULT 0)',
    'CREATE TABLE moz_historyvisits (id INTEGER PRIMARY KEY, from_visit INTEGER,'
    ' place_id INTEGER, visit_date INTEGER, visit_type INTEGER, session INTEGER,'
    ' source INTEGER, triggeringPlaceId INTEGER)',
]

path, count, newest = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
path.parent.mkdir(parents=True, exist_ok=True)
connection = sqlite3.connect(str(path))
try:
    for statement in MAKE:
        connection.execute(statement)
    for index in range(count):
        micros = (newest - index) * 1_000_000
        connection.execute(
            "INSERT INTO moz_places (id, url, title, visit_count) VALUES (?, ?, ?, ?)",
            (index + 1, f"https://www.example.com/page/{index}", f"Page {index}", index + 1),
        )
        connection.execute(
            "INSERT INTO moz_historyvisits (id, place_id, visit_date, visit_type)"
            " VALUES (?, ?, ?, 1)",
            (index + 1, index + 1, micros),
        )
    connection.commit()
finally:
    connection.close()
PY
}

# make_history_rows <json>: a Places database holding exactly the rows given,
# each {"url": ..., "title": ... (or null), "visit_count": ..., "epoch": <unix seconds>}.
make_history_rows() {
    python3 - "$places" "$1" <<'PY'
import json, sqlite3, sys
from pathlib import Path

MAKE = [
    'CREATE TABLE moz_places (id INTEGER PRIMARY KEY, url LONGVARCHAR, title LONGVARCHAR,'
    ' rev_host LONGVARCHAR, visit_count INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0 NOT NULL,'
    ' typed INTEGER DEFAULT 0 NOT NULL, frecency INTEGER DEFAULT -1 NOT NULL,'
    ' last_visit_date INTEGER, guid TEXT, foreign_count INTEGER DEFAULT 0 NOT NULL,'
    ' url_hash INTEGER DEFAULT 0 NOT NULL, description TEXT, preview_image_url TEXT,'
    ' site_name TEXT, origin_id INTEGER, recalc_frecency INTEGER NOT NULL DEFAULT 0,'
    ' alt_frecency INTEGER, recalc_alt_frecency INTEGER NOT NULL DEFAULT 0)',
    'CREATE TABLE moz_historyvisits (id INTEGER PRIMARY KEY, from_visit INTEGER,'
    ' place_id INTEGER, visit_date INTEGER, visit_type INTEGER, session INTEGER,'
    ' source INTEGER, triggeringPlaceId INTEGER)',
]

path, rows = Path(sys.argv[1]), json.loads(sys.argv[2])
path.parent.mkdir(parents=True, exist_ok=True)
connection = sqlite3.connect(str(path))
try:
    for statement in MAKE:
        connection.execute(statement)
    for index, row in enumerate(rows):
        micros = int(row["epoch"]) * 1_000_000
        connection.execute(
            "INSERT INTO moz_places (id, url, title, visit_count) VALUES (?, ?, ?, ?)",
            (index + 1, row["url"], row.get("title"), row.get("visit_count", 1)),
        )
        connection.execute(
            "INSERT INTO moz_historyvisits (id, place_id, visit_date, visit_type)"
            " VALUES (?, ?, ?, 1)",
            (index + 1, index + 1, micros),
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

@test "the visit time is PRTime: microseconds since the Unix epoch, not 1601" {
    make_history_rows "[{\"url\": \"https://example.com/one\", \"epoch\": 1796356489}]"
    run collect
    assert_success
    run python3 - "$feed/history.jsonl" <<'PY'
import json, sys

record = json.loads(open(sys.argv[1], encoding="utf-8").readline())
assert record["ts"] == "2026-12-04T03:54:49Z", record
print("prtime")
PY
    assert_success
    assert_contains "$output" prtime
}

@test "the host is the URL's host, lowercased, and empty for an opaque scheme" {
    make_history_rows "[
      {\"url\": \"https://News.Example.COM:8443/a?b=c#d\", \"title\": \"Mixed case\", \"visit_count\": 3, \"epoch\": $((NOW - 10))},
      {\"url\": \"file:///tmp/report.pdf\", \"title\": \"A file\", \"visit_count\": 1, \"epoch\": $((NOW - 20))},
      {\"url\": \"about:blank\", \"title\": null, \"visit_count\": 2, \"epoch\": $((NOW - 30))}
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
# A NULL title is the empty string, not the word "None".
assert records[2]["title"] == "", records[2]
print("hosts")
PY
    assert_success
    assert_contains "$output" hosts
}

@test "state.json names the page, the browser, the origin and the rowid high-water mark" {
    make_history 3 "$NOW"
    run collect
    assert_success

    run python3 - "$feed/state.json" <<'PY'
import json, sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert state["source_id"] == "browsing.history", state
assert state["run_at"] == "2026-12-04T11:06:40+00:00", state
assert state["watermark"] == {"visits_rowid": 3}, state
assert state["counts"] == {"objects": 1, "written": 1, "carried": 0, "deleted": 0}, state
assert list(state["pages"]) == ["history.jsonl"], state["pages"]
entry = state["pages"]["history.jsonl"]
assert entry["present"] is True, entry
metadata = entry["metadata"]
assert metadata["browser"] == "waterfox", metadata
assert metadata["origin"] == "mozilla-sync", metadata
assert metadata["visits"] == 3, metadata
assert metadata["urls"] == 3, metadata
assert metadata["captured_at"] == "2026-12-04T11:06:40+00:00", metadata
assert Path(sys.argv[1]).parent.joinpath("history.jsonl").is_file()
print("ledger")
PY
    assert_success
    assert_contains "$output" ledger
}

@test "the feed is not windowed: old visits and a long history are all kept" {
    make_history_rows "[
      {\"url\": \"https://example.com/recent\", \"epoch\": $((NOW - 86400))},
      {\"url\": \"https://example.com/old\", \"epoch\": $((NOW - 400 * 86400))}
    ]"
    run collect
    assert_success
    assert_equal "$(grep -c . "$feed/history.jsonl")" 2
    grep -qF 'https://example.com/old' "$feed/history.jsonl"
}

@test "a copy with a sidecar is refused and publishes nothing" {
    make_history 2 "$NOW"
    : > "$places-wal"
    run collect
    assert_equal "$status" 3
    assert_contains "$output" "still being written"
    [[ ! -f $feed/state.json ]]
}

@test "a database that fails integrity_check is refused" {
    mkdir -p "$quarantine"
    printf 'not a database' > "$places"
    run collect
    assert_equal "$status" 3
    assert_contains "$output" "places.sqlite"
    [[ ! -f $feed/state.json ]]
}

@test "the subcommand takes no device or profile, because the feed is account-wide" {
    make_history 1 "$NOW"
    run collect --device smortress
    assert_equal "$status" 2
    assert_contains "$output" "unrecognized arguments"
}
