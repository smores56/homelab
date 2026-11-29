#!/usr/bin/env bats
# bats file_tags=deploy
# The drain's verification action: a verified entry is popped, journaled and
# handed to the snapshot gate with the digests the verdict resolved; a rejection
# is final; an already-deployed commit spends no API call; an infrastructure
# failure defers the entry instead of failing the drain (SDLC #1025).
#
# One file of the suite that was tests/deploy/verify.bats, split so bats can run
# the sections in parallel (a single file is one job); the fake GitHub API and
# registry, the fakes the drain calls, the fixture and the shared drivers are in
# verify-lib.bash. The verdicts are tests/deploy/verify.bats, the host's table is
# tests/deploy/verify-policy.bats, and the gate's own outcomes and the apps
# entries are tests/deploy/verify-drain-outcomes.bats.
#
#   bats tests/deploy/verify-drain.bats
#
# The platform snapshot gate is T3 and has its own suite (tests/deploy/platform-*.bats);
# what these sections prove is that a verified platform entry reaches it with the
# digests the verdict resolved, and that the entry's fate is decided by the drain
# and not by the next trigger's luck.
load ../helpers
load ./verify-lib

setup_file() { verify_setup_file; }
setup() { verify_setup; }
teardown() { verify_teardown; }

# --- the drain's verification action ---------------------------------------
verified_platform_entry() {
    scenario .
    seed_verified_state "$deployed" "$deployed" >/dev/null
    queue_seed "$id_a" homelab-platform "$commit"
    drain_once
    gate_digests=$(sed -n 's/.*--digests \(.*\)$/\1/p' "$work/platform-calls" | head -n1)
}

@test "the drain exits 0 after verifying an entry" {
    verified_platform_entry
    assert_drain_ok
}

@test "a verified entry is removed from the queue" {
    verified_platform_entry
    assert_equal "$(queue_count)" 0
}

@test "the verified entry journals the resolved manifest digest" {
    verified_platform_entry
    assert_equal "$(journal_field verified '.verdict.digests.manifest')" "$manifest_digest"
}

@test "the verified entry journals its commit" {
    verified_platform_entry
    assert_equal "$(journal_field verified '.commit')" "$commit"
}

@test "a verified platform entry is handed to the snapshot gate" {
    verified_platform_entry
    assert_contains "$(cat "$work/platform-calls")" "prepare --commit $commit --digests "
}

@test "the gate receives the resolved index digest" {
    verified_platform_entry
    json_is "$gate_digests" .index "$index_digest"
}

@test "the gate receives the resolved manifest digest" {
    verified_platform_entry
    json_is "$gate_digests" .manifest "$manifest_digest"
}

# A rejection is final for that entry: the same commit is popped, not retried.
rejected_entry() {
    scenario '.tip["homelab-platform"] = "89abcdef0123456789abcdef0123456789abcdef"'
    seed_verified_state "$deployed" >/dev/null
    queue_seed "$id_b" homelab-platform "$commit"
    drain_once
}

@test "a rejected entry does not fail the drain" {
    rejected_entry
    assert_drain_ok
}

@test "a rejected entry is removed from the queue" {
    rejected_entry
    assert_equal "$(queue_count)" 0
}

@test "the rejected entry journals the reason" {
    rejected_entry
    assert_equal "$(journal_field verify-rejected '.reason')" tip-mismatch
}

# A commit the state already records is a no-op: no verification, no API call.
already_deployed_entry() {
    scenario .
    seed_verified_state "$commit" "$deployed" >/dev/null
    : >"$requests"
    queue_seed "$id_d" homelab-platform "$commit"
    drain_once
}

@test "the drain exits 0 on an already-deployed entry" {
    already_deployed_entry
    assert_drain_ok
}

@test "an already-deployed entry is removed from the queue" {
    already_deployed_entry
    assert_equal "$(queue_count)" 0
}

@test "the already-deployed entry is journaled" {
    already_deployed_entry
    assert_equal "$(journal_field already-deployed '.commit')" "$commit"
}

@test "an already-deployed entry spends no API call" {
    already_deployed_entry
    assert_equal "$(wc -l <"$requests" | tr -d ' ')" 0
}

# An infrastructure failure leaves the work queued, deferred: the path unit re-fires
# the drain the moment it exits, so retrying now would spin the 403 into a loop. The
# entry carries when it may be tried again and the retry timer brings that attempt.
deferred_entry() {
    scenario '.github_status = 403'
    # Back to a commit that is not the deployed one, or the drain would no-op.
    seed_verified_state "$deployed" >/dev/null
    queue_seed "$id_c" homelab-platform "$commit"
    drain_once
    retry_at=$(queue_field "$id_c" retry_at 2>/dev/null) || retry_at=0
}

@test "an infrastructure failure defers the entry instead of failing the drain" {
    deferred_entry
    assert_drain_ok
}

@test "an entry that could not be verified stays queued" {
    deferred_entry
    assert_equal "$(queue_count)" 1
}

@test "the infrastructure failure journals the reason" {
    deferred_entry
    assert_equal "$(journal_field verify-infra-failure '.reason')" rate-limited
}

@test "the deferral journals the reason" {
    deferred_entry
    assert_equal "$(journal_field deferred '.reason')" rate-limited
}

@test "the deferral counts the attempt" {
    deferred_entry
    assert_equal "$(queue_field "$id_c" attempts 2>/dev/null)" 1
}

@test "the deferral stamps a retry five minutes out" {
    deferred_entry
    if ((retry_at >= $(date +%s) + 250)); then
        :
    else
        fail "retry_at=$retry_at"
    fi
}
