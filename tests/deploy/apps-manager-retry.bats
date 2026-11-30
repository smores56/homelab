#!/usr/bin/env bats
# bats file_tags=deploy
# Transport blips and connection resets are retried (§9l-§9m).
#
# One file of the suite that was tests/deploy/apps.sh, split so bats can run the
# sections in parallel (a single file is one job). The fakes, the published
# commits, the fixture, the drivers and the assertions are in apps-lib.bash.
#
#   bats tests/deploy/apps-manager-retry.bats
load ../helpers
load ./apps-lib

setup_file() { apps_setup_file; }
setup() { apps_setup; }
# --- 9l. a transport blip on a control call is asked again ------------------
apply_through_a_restart_blip() {
    fixture
    run_apply "$c_v1"
    same "$rc" 0 "the two-app revision applies"
    set_secrets "$secrets_v1b"
    export FAKE_SYSTEMCTL_TRANSPORT_ONCE='restart alpha.service'
    run_apply "$c_v2"
    unset FAKE_SYSTEMCTL_TRANSPORT_ONCE
    assert_tenant_transport "a transport blip is retried over the tenant route"
}

@test "a transport blip on restart does not fail the apply" {
    apply_through_a_restart_blip
    assert_equal "$rc" 0
}

@test "the restart is retried once" {
    apply_through_a_restart_blip
    assert_equal "$(grep -c 'user restart alpha.service' "$log/actions")" 2
}

# --- the retry loop's own bounds ---------------------------------------------
# The apply reaches the tenant manager through user_ctl and samples it through
# user_state; each is bounded, and a knob a suite or an operator zeroed must not
# turn the bound into an abort or an unbounded loop.
transport_run() { # <body>: the transport sourced, the fakes on PATH
    run env APPS_RUNTIME_DIR="$APPS_RUNTIME_DIR" SYSTEMCTL_STUB="${SYSTEMCTL_STUB:-}" \
        bash -c 'set -u
            cd '"$repo_root"'
            source scripts/lib/log.sh
            source scripts/deploy/apps/transport.sh
            apps_user=apps apps_uid=1001 apps_runtime_dir=$APPS_RUNTIME_DIR
            runuser_bin=runuser systemctl_bin=${SYSTEMCTL_STUB:-systemctl}
            ctl_timeout=5 deadline=$(($(date -u +%s) + 60))
            eval "$1"' _ "$1"
}

@test "a zero retry count fails the call instead of aborting the apply" {
    fixture
    transport_run 'ctl_retries=0; user_ctl restart demo.service; printf "rc=%s\n" "$?"'
    assert_output --partial "rc=1"
    refute_output --partial "unbound variable"
}

@test "the sample loop stops when the retry window closes" {
    fixture
    export SHOWS=$BATS_TEST_TMPDIR/shows
    : >"$SHOWS"
    cat >"$BATS_TEST_TMPDIR/systemctl-fail" <<'EOF'
#!/usr/bin/env bash
printf 'show\n' >>"$SHOWS"
printf 'Failed to connect to user scope bus\n' >&2
exit 1
EOF
    chmod 0755 "$BATS_TEST_TMPDIR/systemctl-fail"
    export SYSTEMCTL_STUB=$BATS_TEST_TMPDIR/systemctl-fail
    transport_run 'ctl_retry_window=0; user_state demo.service; printf "rc=%s\n" "$?"'
    assert_output --partial "rc=0"
    assert_equal "$(wc -l <"$SHOWS")" 1
}

@test "ten unanswered samples are not taken past the retry window" {
    fixture
    export SHOWS=$BATS_TEST_TMPDIR/shows
    : >"$SHOWS"
    cat >"$BATS_TEST_TMPDIR/systemctl-fail" <<'EOF'
#!/usr/bin/env bash
printf 'show\n' >>"$SHOWS"
printf 'Failed to connect to user scope bus\n' >&2
exit 1
EOF
    chmod 0755 "$BATS_TEST_TMPDIR/systemctl-fail"
    export SYSTEMCTL_STUB=$BATS_TEST_TMPDIR/systemctl-fail
    transport_run 'ctl_retry_window=2; user_state demo.service'
    # Three samples fit a two-second window at one second apart; ten did not.
    assert [ "$(wc -l <"$SHOWS")" -le 4 ]
    assert [ "$(wc -l <"$SHOWS")" -ge 2 ]
}

# --- 9m. a connection reset on a control call is asked again ----------------
apply_through_a_reset() {
    fixture
    run_apply "$c_v1"
    same "$rc" 0 "the two-app revision applies"
    set_secrets "$secrets_v1b"
    export FAKE_SYSTEMCTL_RESET_ONCE='restart alpha.service'
    run_apply "$c_v2"
    unset FAKE_SYSTEMCTL_RESET_ONCE
    assert_tenant_transport "a connection reset is retried over the tenant route"
}

@test "a connection reset on restart does not fail the apply" {
    apply_through_a_reset
    assert_equal "$rc" 0
}

@test "the restart is retried after a reset" {
    apply_through_a_reset
    assert_equal "$(grep -c 'user restart alpha.service' "$log/actions")" 2
}
