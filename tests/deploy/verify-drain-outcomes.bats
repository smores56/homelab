#!/usr/bin/env bats
# bats file_tags=deploy
# What the snapshot gate and the apps apply do to a queued entry: a hold is a
# decision about the deploy and is popped, a gate that could not run or a drifted
# host defers the entry, and an apps commit goes straight to the apply whose exit
# code is the whole verdict -- applied, rejected, or retried later (SDLC #1025).
#
# One file of the suite that was tests/deploy/verify.bats, split so bats can run
# the sections in parallel (a single file is one job); the fake GitHub API and
# registry, the fakes the drain calls, the fixture and the shared drivers are in
# verify-lib.bash. The verification action itself is
# tests/deploy/verify-drain.bats; the verdicts are tests/deploy/verify.bats.
#
#   bats tests/deploy/verify-drain-outcomes.bats
#
# The apps apply is T5 and has its own suite; what these sections prove is that
# the drain hands a verified apps entry to it and acts on its exit code, and that
# a platform entry's gate outcome is read as a decision, a deferral or a drift.
load ../helpers
load ./verify-lib

setup_file() { verify_setup_file; }
setup() { verify_setup; }
teardown() { verify_teardown; }

# The snapshot gate's own outcome decides the entry: a hold is a decision about
# the deploy and is popped, a gate that could not run leaves the request queued
# so the next trigger retries it.
held_deploy_entry() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    queue_seed "$id_e" homelab-platform "$commit"
    drain_once FAKE_PLATFORM_EXIT=5
}

@test "a held deploy does not fail the drain" {
    held_deploy_entry
    assert_drain_ok
}

@test "a held deploy is removed from the queue" {
    held_deploy_entry
    assert_equal "$(queue_count)" 0
}

@test "the drain counts the held deploy" {
    held_deploy_entry
    assert_equal "$(journal_field drain-finish '.held')" 1
}

unclearable_gate_entry() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    queue_seed "$id_e" homelab-platform "$commit"
    drain_once FAKE_PLATFORM_EXIT=4
}

@test "a gate that cannot run defers the entry instead of failing the drain" {
    unclearable_gate_entry
    assert_drain_ok
}

@test "an entry the gate could not clear stays queued" {
    unclearable_gate_entry
    assert_equal "$(queue_count)" 1
}

@test "the gate failure is journaled as a deferral" {
    unclearable_gate_entry
    assert_equal "$(journal_field deferred '.reason')" snapshot-gate-exit-4
}

drifted_host_entry() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    queue_seed "$id_e" homelab-platform "$commit"
    drain_once FAKE_PLATFORM_EXIT=6
}

@test "a host manager drop-in defers the entry under its own name" {
    drifted_host_entry
    assert_drain_ok
    assert_equal "$(journal_field deferred '.reason')" host-drift
}

@test "a drift-deferred entry stays queued" {
    drifted_host_entry
    assert_equal "$(queue_count)" 1
}

# An apps commit has no reboot: it goes straight to the apps apply, and that
# program's exit code is the whole verdict.
applied_apps_entry() {
    scenario .
    seed_verified_state "$deployed" "$deployed" >/dev/null
    queue_seed "$id_g" homelab-apps "$commit"
    drain_once
}

@test "a verified apps commit does not fail the drain" {
    applied_apps_entry
    assert_drain_ok
}

@test "the applied apps entry is removed from the queue" {
    applied_apps_entry
    assert_equal "$(queue_count)" 0
}

@test "the drain hands the apps entry to the apps apply" {
    applied_apps_entry
    assert_equal "$(count_in "$work/apps-calls" '^apply --commit')" 1
}

@test "the drain no longer defers the apps apply" {
    applied_apps_entry
    assert_equal "$(journal_field apps-deferred '.commit')" ""
}

@test "an apps commit never reaches the snapshot gate" {
    applied_apps_entry
    assert_equal "$(cat "$work/platform-calls")" ""
}

# A commit the schema refused is final: the apply denylisted it, so the entry is
# popped and counted, and the same commit is not retried forever.
rejected_apps_entry() {
    scenario .
    seed_verified_state "$deployed" "$deployed" >/dev/null
    queue_seed "$id_g" homelab-apps "$commit"
    drain_once FAKE_APPS_EXIT=3
}

@test "a rejected apps commit does not fail the drain" {
    rejected_apps_entry
    assert_drain_ok
}

@test "a rejected apps entry is removed from the queue" {
    rejected_apps_entry
    assert_equal "$(queue_count)" 0
}

@test "the drain counts the rejected apps commit" {
    rejected_apps_entry
    assert_equal "$(journal_field drain-finish '.rejected')" 1
}

# A retryable or reverted failure leaves the entry queued and deferred so the retry
# timer tries again; the apply changed nothing or put the previous revision back.
reverted_apps_entry() {
    scenario .
    seed_verified_state "$deployed" "$deployed" >/dev/null
    queue_seed "$id_g" homelab-apps "$commit"
    drain_once FAKE_APPS_EXIT=5
}

@test "a reverted apps apply defers the entry instead of failing the drain" {
    reverted_apps_entry
    assert_drain_ok
}

@test "an apps entry that changed nothing stays queued" {
    reverted_apps_entry
    assert_equal "$(queue_count)" 1
}

@test "the apps failure is journaled as a deferral" {
    reverted_apps_entry
    assert_equal "$(journal_field deferred '.reason')" apps-apply-exit-5
}
