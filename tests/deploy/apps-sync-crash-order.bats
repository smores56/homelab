#!/usr/bin/env bats
# bats file_tags=deploy
# The marker is written last, and this is the proof: a run that fails while
# converging exits non-zero and leaves the previous commit recorded, so the host
# is never described as being at a commit it did not reach -- and the next run
# converges again instead of trusting the failed one.
#
#   bats tests/deploy/apps-sync-crash-order.bats
load ../helpers
load ./apps-sync-lib

setup_file() { apps_sync_setup_file; }

setup() { apps_sync_setup; }

@test "a converge that fails leaves the old marker and exits non-zero" {
    set_marker "$previous"
    export FAKE_RESTART_EXIT=1

    sync_run
    assert_failure
    assert_equal "$(marker_value)" "$previous"
    # The crash is after a mutation, not before one: the units are installed and
    # the tenant manager was already called.
    [[ -e $DEPLOY_UNIT_DIR/alpha.container ]]
    assert_contains "$(tenant_calls)" "restart alpha.service"
}

@test "the run after a failed converge converges and lands the tip" {
    set_marker "$previous"
    export FAKE_RESTART_EXIT=1
    sync_run
    assert_failure
    assert_equal "$(marker_value)" "$previous"

    reset_logs
    unset FAKE_RESTART_EXIT
    sync_run
    assert_success
    assert_equal "$(marker_value)" "$tip"
    assert_output --partial "converged 2 apps at homelab-apps $tip"
    assert_contains "$(tenant_calls)" "restart beta.service"
}

@test "a failed ingress restart also leaves the old marker" {
    set_marker "$previous"
    export FAKE_INGRESS_EXIT=1

    sync_run
    assert_failure
    assert_equal "$(marker_value)" "$previous"
}
