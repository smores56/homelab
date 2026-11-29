#!/usr/bin/env bats
# bats file_tags=deploy
# Offline checks for the ways an entry leaves the drain unfinished or unconsumed:
# an infrastructure failure or a staging outage defers it, a drain with only
# deferred work parks instead of exiting, a verification reads the tip and not
# the cache, and a commit with no image is popped without a rejection.
#
# One file of the suite that was tests/deploy/state.bats, split so bats can run
# the sections in parallel (a single file is one job); the stubs, the
# without-a-clock helpers and the queue and journal fixtures are in
# state-lib.bash, and the drain loop itself is tests/deploy/state-drain.bats.
#
#   bats tests/deploy/state-drain-defer.bats
load ../helpers
load ./state-lib

setup_file() { state_setup_file; }
setup() { state_setup; }

# --- an infrastructure failure defers the entry ------------------------------
# A 429 or a dead tailnet says nothing about the commit, and retrying at once is
# worse than waiting: the path unit re-fires the drain the moment it exits, so an
# immediate retry is a loop that spends the unit's start limit and freezes the
# queue behind it.
seed_infra_failure() {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_b" homelab-apps 85 eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee
    drain_once DEPLOY_VERIFY_BIN="$stubs/fake-verify-infra"
}

@test "an infrastructure failure defers the entry and exits 0" {
    seed_infra_failure
    assert_equal "$drain_rc" 0
}

@test "a deferred entry keeps its place in the queue" {
    seed_infra_failure
    assert_equal "$(queue_count)" 1
}

@test "the deferral is journaled with its reason" {
    seed_infra_failure
    assert_equal "$(journal_field deferred .reason)" rate-limited
}

@test "the deferral stamps a retry at least five minutes out" {
    seed_infra_failure
    deferred_until=$(queue_field "$id_b" retry_at 2>/dev/null) || deferred_until=0
    assert [ "$deferred_until" -ge "$(($(date +%s) + 250))" ]
}

@test "the deferral counts the attempt" {
    seed_infra_failure
    assert_equal "$(queue_field "$id_b" attempts)" 1
}

# The stamp is five minutes out, so no bound shorter than that can change the
# outcome: the drain parks on the stamp instead. Three seconds is well past the
# point where it would otherwise have verified the entry.
@test "a deferred entry is skipped until its retry_at" {
    seed_infra_failure
    : >"$FAKE_VERIFY_LOG"
    drain_timeout=3
    drain_once DEPLOY_VERIFY_BIN="$stubs/fake-verify-infra"
    assert_equal "$(cat "$FAKE_VERIFY_LOG")" ""
}

@test "a deferred entry is verified again once its retry_at passes" {
    seed_infra_failure
    queue_defer "$id_b" "$(($(date +%s) - 1))" rate-limited
    : >"$FAKE_VERIFY_LOG"
    drain_once DEPLOY_VERIFY_BIN="$stubs/fake-verify-infra"
    assert_equal "$(grep -c 'rate-limited\|--commit' "$FAKE_VERIFY_LOG")" 1
}

# --- a verification looks at the tip, not at the cache ----------------------
# The verifier answers from a 120 s cache; a commit pushed inside that window
# would be rejected as a tip mismatch for every entry that arrived there. The
# drain clears the cache before it verifies, so the second request in the same
# second sees the tip main is at now.
drain_two_tips() {
    deploy_state_init
    rm -f "$DEPLOY_STATE_DIR/cache.json"
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    printf '%s\n' "$sha_old" >"$FAKE_TIP_FILE"
    queue_seed "$id_a" homelab-apps 90 "$sha_old"
    drain_once DEPLOY_VERIFY_BIN="$stubs/fake-verify-cached"
    printf '%s\n' "$sha_new" >"$FAKE_TIP_FILE"
    queue_seed "$id_b" homelab-apps 91 "$sha_new"
    drain_once DEPLOY_VERIFY_BIN="$stubs/fake-verify-cached"
}

@test "a second request in the same second sees the fresh tip" {
    drain_two_tips
    assert_equal "$(journal_events verified)" 2
}

@test "no request is rejected on a cached tip" {
    drain_two_tips
    assert_equal "$(journal_events verify-rejected)" 0
}

# --- a commit with no image is skipped, not paged ----------------------------
# The publish workflow only builds image-bearing paths, so the poll sees a main
# tip with no tag. That must pop the entry without a rejection page or a
# denylist entry, or a docs-only commit would page every hour.
drain_a_commit_with_no_image() {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_c" homelab-platform 92 "$sha_old"
    drain_once DEPLOY_VERIFY_BIN="$stubs/fake-verify-noimage"
}

@test "a commit without an image is journaled as not deployable" {
    drain_a_commit_with_no_image
    assert_equal "$(journal_events verify-not-deployable)" 1
}

@test "a commit without an image is not a rejection" {
    drain_a_commit_with_no_image
    assert_equal "$(journal_events verify-rejected)" 0
}

@test "the skipped entry is popped" {
    drain_a_commit_with_no_image
    assert_equal "$(find "$DEPLOY_STATE_DIR/queue" -name '*.json' | wc -l)" 0
}

# --- a staging outage is deferred, never a hot loop --------------------------
# systemd re-fires a path-triggered service as soon as it exits, so exiting on a
# stage failure re-ran verification, the gate and `bootc switch` every fourteen
# seconds on the host until the entry was deferred.
drain_a_staging_outage() {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_d" homelab-platform 93 "$sha_old"
    drain_once FAKE_STAGE_EXIT=4
}

@test "a staging outage ends the drain without failing it" {
    drain_a_staging_outage
    assert_equal "$drain_rc" 0
}

@test "a staging outage is deferred" {
    drain_a_staging_outage
    assert_equal "$(journal_events deferred)" 1
}

@test "the deferred entry stays queued" {
    drain_a_staging_outage
    assert_equal "$(find "$DEPLOY_STATE_DIR/queue" -name '*.json' | wc -l)" 1
}

@test "the deferred entry carries a retry time" {
    drain_a_staging_outage
    assert [ -n "$(queue_field "$id_d" retry_at 2>/dev/null)" ]
}

# --- a drain with only deferred work parks, never exits ----------------------
# The path unit re-fires a oneshot the instant it exits while the queue is
# non-empty, so exiting on "all deferred" spun the host into start-limit-hit and
# a failed path unit. The drain waits for the stamp instead.
@test "a drain with only deferred work parks instead of exiting" {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_park" homelab-platform 94 "$sha_old"
    queue_defer "$id_park" "$(($(date +%s) + 3600))" test-hold
    drain_rc=0
    DEPLOY_DRAIN_RESCAN_PAUSE=0 timeout 2 bash "$drain" >/dev/null 2>&1 || drain_rc=$?
    assert_equal "$drain_rc" 124
}

@test "the parked drain journals why it is waiting" {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    queue_seed "$id_park" homelab-platform 94 "$sha_old"
    queue_defer "$id_park" "$(($(date +%s) + 3600))" test-hold
    DEPLOY_DRAIN_RESCAN_PAUSE=0 timeout 2 bash "$drain" >/dev/null 2>&1 || true
    assert_equal "$(journal_events drain-parked)" 1
}
