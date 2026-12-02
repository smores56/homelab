#!/usr/bin/env bats
# bats file_tags=calendar
# The calendar feed (design #1204, SDLC #1207): the collector writes the feed
# itself -- `events/<uid>.ics`, one VEVENT per file, plus `state.json` naming
# those pages and carrying the sync cursor. There is no publish stage any more:
# the feed is the readable form, and the replica it used to publish from is gone.
#
# The suite drives the shipped command, so what it asserts here is what the unit
# runs against the entity dump `apps/tuta_calendar` leaves behind.

load ../helpers

#: 2025-11-19T00:00:00Z, and what every pass below is dated with.
NOW=2025-11-19T00:00:00+00:00

setup() {
    export PYTHONPATH="$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
    entities=$BATS_TEST_TMPDIR/entities
    feed=$BATS_TEST_TMPDIR/feeds/calendar
    mkdir -p "$entities"
}

# entity <name> <json>: one file of the dump, exactly as the exporter writes it.
entity() {
    printf '%s\n' "$2" >"$entities/$1.json"
}

collect() {
    python3 -m data_plane.collectors.raw --root "$BATS_TEST_TMPDIR/replica" \
        --captured-at "$NOW" calendar --entities "$entities" --feed "$feed" "$@"
}

COFFEE='{"id": "evt-coffee", "uid": "evt-coffee", "summary": "Coffee",
 "location": "Cafe", "dtstart": "2025-11-16T09:00:00Z", "dtend": "2025-11-16T10:00:00Z"}'
STANDUP='{"id": "evt-standup", "uid": "evt-standup", "summary": "Standup",
 "dtstart": "2025-11-03T09:00:00Z", "rrule": "FREQ=WEEKLY;BYDAY=MO"}'

@test "one .ics per event, byte-identical to what the collector derives" {
    entity coffee "$COFFEE"
    entity standup "$STANDUP"
    run collect
    assert_success

    [[ -f $feed/events/evt-coffee.ics ]]
    [[ -f $feed/events/evt-standup.ics ]]
    run python3 - "$entities/coffee.json" "$feed/events/evt-coffee.ics" <<'PY'
import json
import sys
from pathlib import Path

from data_plane.collectors.raw.calendar import to_ics

entity = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
page = Path(sys.argv[2]).read_bytes()
assert page == to_ics(entity), page
assert page.startswith(b"BEGIN:VCALENDAR\r\n")
assert b"SUMMARY:Coffee" in page
print("identical")
PY
    assert_success
    assert_contains "$output" identical
}

@test "state.json names every page, the cursor and the run, and carries no index" {
    entity coffee "$COFFEE"
    entity standup "$STANDUP"
    run collect
    assert_success

    run python3 - "$feed/state.json" <<'PY'
import json
import sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert state["source_id"] == "tuta.calendar", state
assert state["run_at"].startswith("2025-11-19T00:00:00"), state
assert len(state["watermark"]["cursor"]) == 64, state
assert state["counts"] == {"objects": 2, "written": 2, "carried": 0, "deleted": 0}, state
pages = state["pages"]
assert sorted(pages) == ["events/evt-coffee.ics", "events/evt-standup.ics"], pages
for page, entry in pages.items():
    assert entry["present"] is True, entry
    assert entry["absence_reason"] is None, entry
    assert len(entry["sha256"]) == 64, entry
    assert Path(sys.argv[1]).parent.joinpath(page).is_file(), page
print("ledger")
PY
    assert_success
    assert_contains "$output" ledger
    # An index of DTSTART would have to be wrong about a recurrence, so there is
    # none: the vdir is the answer.
    [[ ! -e $feed/events.jsonl ]]
    [[ ! -e $feed/calendar.jsonl ]]
}

@test "a recurrence keeps its RRULE unexpanded and an exception keeps RECURRENCE-ID" {
    entity standup "$STANDUP"
    entity moved '{"id": "evt-standup-moved", "uid": "evt-standup-moved",
      "summary": "Standup", "dtstart": "2025-11-11T10:00:00Z",
      "recurrence_id": "2025-11-10T09:00:00Z"}'
    run collect
    assert_success

    run python3 - "$feed/events" <<'PY'
import sys
from pathlib import Path

directory = Path(sys.argv[1])
files = sorted(p.name for p in directory.iterdir())
assert files == ["evt-standup-moved.ics", "evt-standup.ics"], files
recurring = (directory / "evt-standup.ics").read_text(encoding="utf-8")
# One VEVENT, not one per occurrence.
assert recurring.count("BEGIN:VEVENT") == 1, recurring
assert "RRULE:FREQ=WEEKLY;BYDAY=MO" in recurring, recurring
moved = (directory / "evt-standup-moved.ics").read_text(encoding="utf-8")
assert "RECURRENCE-ID:20251110T090000Z" in moved, moved
print("recurrence")
PY
    assert_success
    assert_contains "$output" recurrence
}

@test "an unchanged rerun rewrites nothing" {
    entity coffee "$COFFEE"
    entity standup "$STANDUP"
    run collect
    assert_success
    before=$(stat -c %i "$feed/events/evt-coffee.ics")
    cursor=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["watermark"]["cursor"])' \
        "$feed/state.json")

    run collect
    assert_success
    after=$(stat -c %i "$feed/events/evt-coffee.ics")
    [[ $before == "$after" ]]
    run python3 - "$feed/state.json" "${output}" "$cursor" <<'PY'
import json
import sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
summary = json.loads(sys.argv[2])
assert summary["written"] == 0, summary
assert state["counts"]["written"] == 0, state["counts"]
assert state["watermark"]["cursor"] == sys.argv[3], state["watermark"]
print("unchanged")
PY
    assert_success
    assert_contains "$output" unchanged
}

@test "a tombstoned event leaves the feed and the deletion is counted" {
    entity coffee "$COFFEE"
    entity standup "$STANDUP"
    run collect
    assert_success
    [[ -f $feed/events/evt-standup.ics ]]

    # The one deletion Tuta proves: the SDK marked the entity deleted.
    entity standup '{"id": "evt-standup", "uid": "evt-standup", "deleted": true}'
    run collect
    assert_success

    [[ ! -e $feed/events/evt-standup.ics ]]
    [[ -f $feed/events/evt-coffee.ics ]]
    run python3 - "$feed/state.json" <<'PY'
import json
import sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
assert state["counts"]["objects"] == 1, state["counts"]
assert state["counts"]["deleted"] == 1, state["counts"]
page = state["pages"]["events/evt-standup.ics"]
assert page["present"] is False, page
assert "deleted" in page["absence_reason"], page
print("tombstoned")
PY
    assert_success
    assert_contains "$output" tombstoned
}

@test "an event the provider stopped listing keeps its bytes and is marked absent" {
    entity coffee "$COFFEE"
    entity standup "$STANDUP"
    run collect
    assert_success
    cp "$feed/events/evt-standup.ics" "$BATS_TEST_TMPDIR/previous.ics"

    # Silence is not a deletion: the dump simply no longer holds the entity.
    rm "$entities/standup.json"
    run collect
    assert_success

    run cmp "$feed/events/evt-standup.ics" "$BATS_TEST_TMPDIR/previous.ics"
    assert_success
    run python3 - "$feed/state.json" <<'PY'
import json
import sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
assert state["counts"]["carried"] == 1, state["counts"]
page = state["pages"]["events/evt-standup.ics"]
assert page["present"] is True, page
assert page["absence_reason"] == "provider-supplies-no-tombstone", page
assert page["absent_since"].startswith("2025-11-19T00:00:00"), page
print("carried")
PY
    assert_success
    assert_contains "$output" carried
}

@test "a page whose file vanished is refused by the ledger, and the next pass restores it" {
    entity coffee "$COFFEE"
    run collect
    assert_success
    cp "$feed/events/evt-coffee.ics" "$BATS_TEST_TMPDIR/previous.ics"

    # Damage, not a stale cache: the ledger names a page that is not there.
    rm "$feed/events/evt-coffee.ics"
    run python3 - "$feed" <<'PY'
import sys

from data_plane.collectors.state import FeedState

try:
    FeedState(sys.argv[1], read_only=True).read("events/evt-coffee.ics")
except Exception as error:
    print(error)
else:
    raise AssertionError("a vanished page was served as current")
PY
    assert_success
    assert_contains "$output" "no page file"

    run collect
    assert_success
    run cmp "$feed/events/evt-coffee.ics" "$BATS_TEST_TMPDIR/previous.ics"
    assert_success
}

@test "an event whose id would escape the feed directory is refused" {
    entity escape '{"id": "..", "uid": "..", "summary": "Escape"}'
    run collect
    assert_failure
    [[ $status -eq 3 ]]
    assert_contains "$output" "unusable"
    # A refusal commits nothing: no ledger and no page directory.
    [[ ! -e $feed/state.json ]]
    [[ ! -e $feed/events ]]
}

@test "an event named state.json cannot clobber the run record" {
    entity record '{"id": "state.json", "uid": "state.json",
      "summary": "Not the run record", "dtstart": "2025-11-16T09:00:00Z"}'
    run collect
    assert_success

    [[ -f $feed/events/state.json.ics ]]
    run python3 - "$feed/state.json" <<'PY'
import json
import sys

state = json.loads(open(sys.argv[1], encoding="utf-8").read())
assert state["source_id"] == "tuta.calendar", state
assert state["counts"]["objects"] == 1, state
assert list(state["pages"]) == ["events/state.json.ics"], state["pages"]
print("run-record")
PY
    assert_success
    assert_contains "$output" run-record
}

@test "a dump that is not there refuses and writes no feed" {
    rm -rf "$entities"
    run collect
    assert_failure
    [[ $status -eq 3 ]]
    [[ ! -e $feed/state.json ]]
    assert_contains "$output" "not a directory"
}
