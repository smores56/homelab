#!/usr/bin/env bats
# bats file_tags=core
# Serve status is a nicety, not a precondition for core ingress.
#
# One file of the suite that was tests/core/tailscale-serve.bats, split so bats
# can run the sections as parallel files (a file is one job). The fake, the Serve
# state, the drivers and the case helpers are in
# hosts/server/tests/tailscale-serve-lib.bash.
#
#   bats hosts/server/tests/tailscale-serve-status.bats
load ../../../tests/helpers
load ./tailscale-serve-lib

setup_file() { ts_setup_file; }
setup() { ts_setup; }

# --- Serve status is a nicety, not a precondition for core ingress ----------

status_fail_run() {
    reset_case
    status_fail=1
    drive
}

@test "an unreadable status still declares the core routes" {
    status_fail_run
    assert_equal "$rc" 0
}

@test "the core route and the wallpaper route are declared without status" {
    status_fail_run
    if [[ $(grep -c -- '--bg --https=' "$log") != $(($(core_route_count) + 1)) ]]; then
        cat "$log" >&2
        return 1
    fi
}
