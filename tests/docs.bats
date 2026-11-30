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
    for timer in smortress-platform-update.timer smortress-apps-update.timer; do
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
