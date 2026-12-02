#!/usr/bin/env bats
# bats file_tags=docs
# The documentation reference check, run the way CI's check job runs a selected suite.
#
#   bats tests/docs.bats
#
# The command is the group table's line verbatim, so the test fails for the same
# reason the group would, and the checker's own output is the failure text.
load helpers

@test "every documentation reference resolves" {
    run python3 scripts/check/doc-refs.py
    assert_success
}

# The deploy model is timers, and the drill is what proves it: a runbook that
# drops either leaves an operator with no procedure for the plane it operates.
# Two assertions rather than a doc linter: the names are the ones the units are
# installed as, so a renamed timer fails here with the runbook that still names
# the old one.
@test "the server runbook holds the daily deploy and greenboot rollback drill" {
    runbook=hosts/server/runbook.md
    assert grep -qF '4.10 Daily deploy and greenboot rollback drill' "$runbook"
    for timer in smortress-platform-update.timer smortress-apps.timer; do
        assert grep -qF "$timer" "$runbook"
    done
    assert grep -qF 'grub2-editenv /boot/grub2/grubenv list' "$runbook"
}

@test "the edge runbook holds its drill and the edge update timer" {
    runbook=hosts/edge/runbook.md
    assert grep -qF 'Daily deploy and greenboot rollback drill (edge)' "$runbook"
    assert grep -qF 'smoresnet-platform-update.timer' "$runbook"
    assert grep -qF 'smoresnet-boot-counter-arm.service' "$runbook"
}

# The design's own complaint was that no document said which tree an agent
# reads (SDLC #1227). The mounts are the truth, so the check reads them rather
# than a copy of them: a feed mounted into the agent without a read path in the
# document fails here, and so does a container path the units do not mount.
@test "every mount an agent reads is documented with its path" {
    document=docs/agent-data-plane.md
    assert test -f "$document"
    # The container paths the two agent units mount read-only, taken from the
    # units themselves: the document cannot name a path nobody mounts, and a
    # mount added without a read path in the document fails here.
    mapfile -t mounted < <(
        grep -hoE '^Volume=/srv/(photos|music):[^:]+:ro$|^Volume=/var/lib/agent/feeds:[^:]+:ro$' \
            hosts/server/units/quadlet/agent-local.container \
            hosts/server/units/quadlet/agent-workspace-personal.container |
            sed 's/^Volume=[^:]*://; s/:ro$//' | sort -u
    )
    assert_equal "${#mounted[@]}" 6
    for path in "${mounted[@]}"; do
        assert grep -qF "\`$path" "$document"
    done
    # Each feed is named, not only the directory they share.
    for feed in calendar finance brave mail; do
        assert grep -qF "/opt/data/feeds/$feed" "$document"
    done
}

# A folder name on disk is not always the provider's folder name, and the
# document says what the rule is. Both halves are checked against the collector
# itself, so a rewritten encoder cannot leave the document describing the old one.
@test "the folder key rule the document states is the one the collector applies" {
    run python3 - <<'PY'
import sys

sys.path.insert(0, "lib/python")
from data_plane.collectors.stream.imap import folder_key, folder_of

# Flat names keep their own directory; a name with a separator, a colon or a
# percent is percent-encoded behind a leading `%`.
assert folder_key("Archive") == "Archive"
assert folder_key("Archive/2024") == "%Archive%2F2024"
assert folder_key("Tuta: Sent") == "%Tuta%3A%20Sent"
assert folder_key("100%") == "%100%25"
assert folder_of(folder_key("Archive/2024")) == "Archive/2024"
print("folder-key ok")
PY
    assert_success
    assert_contains "$output" folder-key ok
    document=docs/agent-data-plane.md
    assert grep -qF '%Archive%2F2024' "$document"
    for character in '/' ':' '%'; do
        assert grep -qF "\`$character\`" "$document"
    done
}
