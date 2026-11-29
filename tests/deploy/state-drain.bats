#!/usr/bin/env bats
# bats file_tags=deploy
# Offline checks for the drain loop itself: what it does with the queue it was
# fired for -- the rescan that closes the exit race, an interrupted apps apply it
# reverts before anything else, an entry it cannot read, and a staged platform
# deploy that ends the run by design.
#
# One file of the suite that was tests/deploy/state.bats, split so bats can run
# the sections in parallel (a single file is one job); the stubs, the
# without-a-clock helpers and the queue and journal fixtures are in
# state-lib.bash, and the deferral and verdict sections are
# tests/deploy/state-drain-defer.bats.
#
#   bats tests/deploy/state-drain.bats
load ../helpers
load ./state-lib

setup_file() { state_setup_file; }
setup() { state_setup; }

# --- the drain ---------------------------------------------------------------
# The apps entry goes first: a staged platform deploy ends the drain by design (the
# host is rebooting), so a late entry has to be drainable before it.
seed_drain_queue() {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_a" homelab-apps 1
}

# The rescan window is what closes the exit race: a request that lands while the
# drain is finishing must still be drained by the same run. The old suite slept
# half a second and hoped; waiting for the drain's own start record makes the
# window explicit, and the late entry lands inside it.
drain_a_late_entry() {
    seed_drain_queue
    DEPLOY_DRAIN_RESCAN_PAUSE=1 timeout 30 bash "$drain" \
        >"$BATS_TEST_TMPDIR/drain.log" 2>&1 &
    drain_pid=$!
    wait_until journal_has drain-start
    queue_seed "$id_c" homelab-platform 2
    drain_rc=0
    wait "$drain_pid" || drain_rc=$?
}

@test "the drain exits 0 on an empty queue" {
    deploy_state_init
    drain_once
    assert_equal "$drain_rc" 0
}

@test "the drain empties the queue" {
    seed_drain_queue
    queue_seed "$id_c" homelab-platform 2
    drain_once
    assert_equal "$(queue_count)" 0
}

@test "the drain rescans and drains the late entry" {
    drain_a_late_entry
    assert_equal "$(journal_events verified)" 2
}

@test "the drain journals its start once" {
    drain_a_late_entry
    assert_equal "$(journal_events drain-start)" 1
}

@test "the drain journals its finish once" {
    drain_a_late_entry
    assert_equal "$(journal_events drain-finish)" 1
}

@test "each drained entry carries its repository" {
    drain_a_late_entry
    assert_equal "$(jq -r 'select(.event=="verified") | .repo' "$DEPLOY_STATE_DIR/journal.jsonl" |
        sort | tr '\n' ' ')" 'homelab-apps homelab-platform '
}

@test "the drain counts what it drained" {
    drain_a_late_entry
    assert_equal "$(journal_field drain-finish .drained)" 2
}

@test "the drain hands the verified apps entry to the apps apply" {
    drain_a_late_entry
    assert_equal "$(grep -c 'apply --commit' "$FAKE_APPS_LOG")" 1
}

# An interrupted apps apply is reverted before anything is drained: the next
# entry would otherwise be applied on top of half of the previous revision.
interrupt_an_apply() {
    deploy_state_init
    printf '{"schema":1,"phase":"installing","previousUnits":[],"intendedUnits":[]}\n' |
        apply_write
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    drain_once
}

@test "the drain reverts an interrupted apps apply" {
    interrupt_an_apply
    assert_equal "$drain_rc" 0
}

@test "the interrupted apply is reverted before the queue is drained" {
    interrupt_an_apply
    assert_equal "$(head -n 1 "$FAKE_APPS_LOG")" revert
}

@test "the drain journals the reverted apply" {
    interrupt_an_apply
    assert_equal "$(journal_field apply-reverted .by)" drain
}

@test "the reverted apply clears the record" {
    interrupt_an_apply
    assert [ ! -e "$DEPLOY_STATE_DIR/apply.json" ]
}

# An entry that cannot be read must never wedge the queue behind it.
seed_unreadable_entry() {
    deploy_state_init
    printf '{"id":"%s"}\n' "$id_b" | atomic_write "$DEPLOY_STATE_DIR/queue/$id_b.json"
    drain_once
}

@test "the drain accepts an unreadable entry" {
    seed_unreadable_entry
    assert_equal "$drain_rc" 0
}

@test "an invalid entry is removed, not retried forever" {
    seed_unreadable_entry
    assert_equal "$(queue_count)" 0
}

@test "the invalid entry is journaled with its id" {
    seed_unreadable_entry
    assert_equal "$(journal_field queue-invalid .id)" "$id_b"
}

# Every tree an interrupted apply left behind is plaintext secrets; the drain
# sweeps the stale ones before it drains anything.
@test "the drain sweeps the apps work trees" {
    seed_unreadable_entry
    assert [ "$(grep -c '^sweep$' "$FAKE_APPS_LOG")" -ge 1 ]
}

# --- a staged reboot ends the drain ------------------------------------------
# `stage` writes pending.json and asks for the reboot: every later entry would be
# handled by a process the shutdown is about to kill, and an apps apply behind it
# would be half-applied with the reboot already on its way.
drain_a_staged_reboot() {
    deploy_state_init
    printf '{"schema":1,"repos":{}}' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_a" homelab-platform 80 cccccccccccccccccccccccccccccccccccccccc
    queue_seed "$id_b" homelab-apps 81 dddddddddddddddddddddddddddddddddddddddd
    drain_once
}

@test "the drain exits 0 after a staged platform deploy" {
    drain_a_staged_reboot
    assert_equal "$drain_rc" 0
}

@test "the drain stages the platform entry" {
    drain_a_staged_reboot
    assert [ "$(grep -c '^stage ' "$FAKE_PLATFORM_LOG")" -ge 1 ]
}

@test "a staged reboot applies no later apps entry" {
    drain_a_staged_reboot
    assert [ "$(grep -c 'apply --commit' "$FAKE_APPS_LOG")" -eq 0 ]
}

@test "the entry behind a staged reboot stays queued" {
    drain_a_staged_reboot
    assert_equal "$(queue_count)" 1
}

@test "the entry left queued is the later one" {
    drain_a_staged_reboot
    assert_equal "$(queue_field "$id_b" repo)" homelab-apps
}

# Without the stop the drain reaches the reboot's own entry again and stages it
# twice, so a reboot is requested while the host is going down.
@test "a staged reboot is staged once" {
    drain_a_staged_reboot
    assert_equal "$(grep -c '^stage ' "$FAKE_PLATFORM_LOG")" 1
}
