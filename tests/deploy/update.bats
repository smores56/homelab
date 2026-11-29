#!/usr/bin/env bats
# bats file_tags=deploy
# The daily update program: one role, one deploy lock, one pre-switch hook pass.
#
# The bootc binary is a fake that records its argv; the hook directory and the
# lock file are per-test, so nothing here needs root or a bootc host.
#
#   bats tests/deploy/update.bats
load ../helpers

update=scripts/deploy-update.sh

setup_file() {
    [[ -x $update ]] || fail "$update is missing or not executable"
    bin=$BATS_FILE_TMPDIR/bin
    mkdir -p "$bin"
    cat >"$bin/bootc" <<'EOF'
#!/usr/bin/env bash
if [[ ${FAKE_BOOTC_CHECK_LOCK:-0} == 1 ]] && flock -n "$DEPLOY_LOCK_FILE" true; then
    printf 'unlocked\n' >>"${BOOTC_LOG:?}"
    exit 9
fi
printf '%s\n' "$*" >>"${BOOTC_LOG:?}"
exit "${FAKE_BOOTC_EXIT:-0}"
EOF
    chmod 0755 "$bin/bootc"
}

setup() {
    export DEPLOY_LOCK_FILE=$BATS_TEST_TMPDIR/deploy.lock
    export DEPLOY_LOCK_WAIT=1
    export DEPLOY_PRE_SWITCH_DIR=$BATS_TEST_TMPDIR/hooks
    export DEPLOY_PLATFORM_REF=ghcr.io/example/server:latest
    export BOOTC_BIN=$BATS_FILE_TMPDIR/bin/bootc
    export BOOTC_LOG=$BATS_TEST_TMPDIR/bootc.log
    : >"$BOOTC_LOG"
    mkdir -p "$DEPLOY_PRE_SWITCH_DIR"
}

@test "a missing role prints the usage and exits 2" {
    run "$update"
    assert_failure 2
    assert_output --partial "usage:"
}

@test "an unknown role exits 2" {
    run "$update" nope
    assert_failure 2
}

@test "the platform role switches to the published reference with signature policy" {
    run "$update" platform
    assert_success
    assert_equal "$(cat "$BOOTC_LOG")" "switch --enforce-container-sigpolicy --apply ghcr.io/example/server:latest"
}

@test "a failing switch fails the role" {
    export FAKE_BOOTC_EXIT=7
    run "$update" platform
    assert_failure 7
}

@test "the pre-switch hooks run in name order before the switch" {
    cat >"$DEPLOY_PRE_SWITCH_DIR/20-second" <<'EOF'
#!/usr/bin/env bash
printf 'second\n' >>"${HOOK_LOG:?}"
EOF
    cat >"$DEPLOY_PRE_SWITCH_DIR/10-first" <<'EOF'
#!/usr/bin/env bash
printf 'first\n' >>"${HOOK_LOG:?}"
EOF
    chmod 0755 "$DEPLOY_PRE_SWITCH_DIR/10-first" "$DEPLOY_PRE_SWITCH_DIR/20-second"
    export HOOK_LOG=$BATS_TEST_TMPDIR/hook.log
    : >"$HOOK_LOG"
    run "$update" platform
    assert_success
    assert_equal "$(cat "$HOOK_LOG")" $'first\nsecond'
}

@test "a failing pre-switch hook stops the switch" {
    cat >"$DEPLOY_PRE_SWITCH_DIR/10-fail" <<'EOF'
#!/usr/bin/env bash
exit 3
EOF
    chmod 0755 "$DEPLOY_PRE_SWITCH_DIR/10-fail"
    run "$update" platform
    assert_failure 3
    assert_equal "$(cat "$BOOTC_LOG")" ""
}

@test "an empty hook directory is a no-op and the switch runs" {
    run "$update" platform
    assert_success
    assert_equal "$(cat "$BOOTC_LOG")" "switch --enforce-container-sigpolicy --apply ghcr.io/example/server:latest"
}

@test "a held deploy lock stops the run before the switch" {
    exec {fd}>"$DEPLOY_LOCK_FILE"
    flock -n "$fd"
    run "$update" platform
    assert_failure 1
    assert_equal "$(cat "$BOOTC_LOG")" ""
    exec {fd}>&-
}

@test "the lock is released after a successful run" {
    run "$update" platform
    assert_success
    run flock -n "$DEPLOY_LOCK_FILE" true
    assert_success
}

@test "the switch runs while the deploy lock is held" {
    export FAKE_BOOTC_CHECK_LOCK=1
    run "$update" platform
    assert_success
    assert_equal "$(cat "$BOOTC_LOG")" "switch --enforce-container-sigpolicy --apply ghcr.io/example/server:latest"
}

@test "the default reference is the server latest tag" {
    unset DEPLOY_PLATFORM_REF
    run "$update" platform
    assert_success
    assert_equal "$(cat "$BOOTC_LOG")" "switch --enforce-container-sigpolicy --apply ghcr.io/smores56/homelab-platform/server:latest"
}

@test "an explicit missing hook directory fails the update" {
    export DEPLOY_PRE_SWITCH_DIR=$BATS_TEST_TMPDIR/missing
    run "$update" platform
    assert_failure 1
    assert_equal "$(cat "$BOOTC_LOG")" ""
}

@test "a non-executable hook entry is skipped" {
    printf '#!/usr/bin/env bash\nexit 9\n' >"$DEPLOY_PRE_SWITCH_DIR/10-skip"
    chmod 0644 "$DEPLOY_PRE_SWITCH_DIR/10-skip"
    run "$update" platform
    assert_success
    assert_equal "$(cat "$BOOTC_LOG")" "switch --enforce-container-sigpolicy --apply ghcr.io/example/server:latest"
}

@test "extra arguments exit 2" {
    run "$update" platform extra
    assert_failure 2
}
