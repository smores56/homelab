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
    cat >"$bin/deploy-apps" <<'EOF'
#!/usr/bin/env bash
# The role's order is the contract -- the sweep has to precede the tip fetch --
# so both programs append to the one sequence log the test reads.
printf 'deploy-apps %s\n' "$*" >>"${FAKE_CURL_LOG:?}"
printf '%s\n' "$*" >>"${APPS_LOG:?}"
if [[ ${1:-} == sweep ]]; then exit "${FAKE_SWEEP_EXIT:-0}"; fi
exit "${FAKE_APPS_EXIT:-0}"
EOF
    chmod 0755 "$bin/deploy-apps"
    install -m 0755 "$repo_root/tests/deploy/fake-curl.sh" "$bin/curl"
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
    # The apps role: a throwaway state tree, the one fake curl the deploy suites
    # share, and a stand-in for the apply that records its argv. Nothing here
    # touches the network or the host.
    export DEPLOY_STATE_DIR=$BATS_TEST_TMPDIR/state
    mkdir -p "$DEPLOY_STATE_DIR"
    export DEPLOY_CURL_BIN=$BATS_FILE_TMPDIR/bin/curl
    # The same file the fake curl appends its argv to, so a test can see the
    # sweep before the tip fetch.
    export FAKE_CURL_LOG=$BATS_TEST_TMPDIR/sequence
    : >"$FAKE_CURL_LOG"
    export DEPLOY_APPS_BIN=$BATS_FILE_TMPDIR/bin/deploy-apps
    export APPS_LOG=$BATS_TEST_TMPDIR/apps.log
    : >"$APPS_LOG"
}

tip=1111111111111111111111111111111111111111
previous=2222222222222222222222222222222222222222

resolves_tip() { # <sha>
    export FAKE_CURL_RESPONSE="{\"sha\":\"$1\"}"
}

records_applied() { # <sha>: the record a landed revision leaves in state.json
    jq -nc --arg commit "$1" \
        '{schema:1,repos:{"homelab-apps":{commit:$commit}}}' >"$DEPLOY_STATE_DIR/state.json"
}

# answers <tip> <status>: the two API answers the role reads, as the one fake
# curl routes them. Both URLs are file-backed, so the tip and the compare answer
# differ in one run.
answers() {
    export FAKE_ENDPOINT_MATCH='https://api.github.com/*'
    export FAKE_ENDPOINT_BASE='https://api.github.com/'
    export FAKE_ENDPOINT_BODY_DIR=$BATS_TEST_TMPDIR/answers
    mkdir -p "$FAKE_ENDPOINT_BODY_DIR"
    printf '{"sha":"%s"}\n' "$1" \
        >"$FAKE_ENDPOINT_BODY_DIR/repos_smores56_homelab-apps_commits_main.json"
    printf '{"status":"%s"}\n' "$2" \
        >"$FAKE_ENDPOINT_BODY_DIR/repos_smores56_homelab-apps_compare_${previous}...${1}.json"
}

journal_event() { # <event>: the details of the last line carrying it
    [[ -s $DEPLOY_STATE_DIR/journal.jsonl ]] || return 0
    jq -c --arg event "$1" 'select(.event == $event)' "$DEPLOY_STATE_DIR/journal.jsonl" | tail -n 1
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

# --- the apps role -----------------------------------------------------------
# The tenant's `main` is resolved through the one fake curl the deploy suites
# share (DEPLOY_CURL_RESPONSE is its answer, FAKE_CURL_EXIT its failure) and the
# apply is a stand-in that records the argv it was handed.

@test "the apps role applies a tip that differs from the applied record" {
    answers "$tip" ahead
    records_applied "$previous"
    run "$update" apps
    assert_success
    assert_equal "$(cat "$APPS_LOG")" $'sweep\napply --commit '"$tip"
    assert_equal "$(journal_event apps-update-applied | jq -r '.commit')" "$tip"
}

@test "the compare is asked whether the tip descends from the applied commit" {
    answers "$tip" ahead
    records_applied "$previous"
    run "$update" apps
    assert_success
    assert grep -qF -- "repos/smores56/homelab-apps/compare/$previous...$tip" "$FAKE_CURL_LOG"
}

@test "a tip behind the applied commit is refused" {
    answers "$tip" behind
    records_applied "$previous"
    run "$update" apps
    assert_failure 1
    assert_equal "$(cat "$APPS_LOG")" "sweep"
    assert_equal "$(journal_event apps-update-refused | jq -r '.status')" behind
    assert_equal "$(journal_event apps-update-applied | jq -r '.commit // ""')" ''
}

@test "an opaque compare answer is refused" {
    resolves_tip "$tip"
    records_applied "$previous"
    run "$update" apps
    assert_failure 1
    assert_equal "$(cat "$APPS_LOG")" "sweep"
    assert_equal "$(journal_event apps-update-refused | jq -r '.status')" ''
}

@test "a host with no applied record applies the tip" {
    resolves_tip "$tip"
    run "$update" apps
    assert_success
    assert_equal "$(cat "$APPS_LOG")" $'sweep\napply --commit '"$tip"
}

@test "the tip comes from the tenant main endpoint" {
    resolves_tip "$tip"
    export FAKE_CURL_LOG=$BATS_TEST_TMPDIR/curl.log
    : >"$FAKE_CURL_LOG"
    run "$update" apps
    assert_success
    assert_equal "$(grep 'commits/main' "$FAKE_CURL_LOG" | awk '{print $NF}' | head -n 1)" \
        "https://api.github.com/repos/smores56/homelab-apps/commits/main"
}

@test "an applied tip applies nothing and journals the skip" {
    resolves_tip "$tip"
    records_applied "$tip"
    run "$update" apps
    assert_success
    assert_output --partial "already applied"
    assert_equal "$(cat "$APPS_LOG")" "sweep"
    assert_equal "$(journal_event apps-update-skipped | jq -r '.commit')" "$tip"
}

@test "the sweep runs before the tip is fetched, even when the tip is applied" {
    resolves_tip "$tip"
    records_applied "$tip"
    run "$update" apps
    assert_success
    assert_equal "$(head -n 1 "$FAKE_CURL_LOG")" "deploy-apps sweep"
    assert grep -q 'commits/main' "$FAKE_CURL_LOG"
}

@test "a failed sweep is journaled and does not fail the update" {
    export FAKE_SWEEP_EXIT=1
    resolves_tip "$tip"
    records_applied "$tip"
    run "$update" apps
    assert_success
    assert_equal "$(journal_event apps-swept | jq -r '.exit')" 1
}

@test "an unresolved tip reverts the crashed apply it finds" {
    export FAKE_CURL_EXIT=7
    jq -nc --arg commit "$tip" '{schema:1,phase:"installing",commit:$commit}' >"$DEPLOY_STATE_DIR/apply.json"
    run "$update" apps
    assert_failure 1
    assert_equal "$(cat "$APPS_LOG")" $'sweep\nrevert'
    assert_equal "$(journal_event apps-revert | jq -r '.reason')" tip-unresolved
    assert_equal "$(journal_event apps-revert | jq -r '.exit')" 0
}

@test "the tip fetch timeout is clamped away from unlimited" {
    export DEPLOY_APPS_TIP_TIMEOUT=0
    resolves_tip "$tip"
    run "$update" apps
    assert_success
    assert grep -qF -- '--max-time 1' "$FAKE_CURL_LOG"
}

@test "an interrupted apply runs again even when the tip matches the record" {
    resolves_tip "$tip"
    records_applied "$tip"
    jq -nc --arg commit "$tip" '{schema:1,phase:"installing",commit:$commit}' >"$DEPLOY_STATE_DIR/apply.json"
    run "$update" apps
    assert_success
    assert_equal "$(cat "$APPS_LOG")" $'sweep\napply --commit '"$tip"
}

@test "a failed tip fetch fails the role and applies nothing" {
    export FAKE_CURL_EXIT=7
    run "$update" apps
    assert_failure 1
    assert_equal "$(cat "$APPS_LOG")" "sweep"
    assert_equal "$(journal_event apps-tip-unresolved | jq -r '.url')" \
        "https://api.github.com/repos/smores56/homelab-apps/commits/main"
}

@test "an answer that carries no commit fails the role" {
    export FAKE_CURL_RESPONSE='{"message":"API rate limit exceeded"}'
    run "$update" apps
    assert_failure 1
    assert_output --partial "cannot resolve homelab-apps main"
    assert_equal "$(cat "$APPS_LOG")" "sweep"
}

@test "the apps apply's exit code is the role's" {
    resolves_tip "$tip"
    export FAKE_APPS_EXIT=5
    run "$update" apps
    assert_failure 5
    assert_equal "$(journal_event apps-update-failed | jq -r '.exit')" 5
}

@test "a missing apps apply fails closed" {
    resolves_tip "$tip"
    export DEPLOY_APPS_BIN=$BATS_TEST_TMPDIR/no-such-deploy-apps
    run "$update" apps
    assert_failure 1
    assert_output --partial "no apps apply at"
}

@test "the apps role runs under the deploy lock" {
    resolves_tip "$tip"
    exec {fd}>"$DEPLOY_LOCK_FILE"
    flock -n "$fd"
    run "$update" apps
    assert_failure 1
    assert_equal "$(cat "$APPS_LOG")" ""
    exec {fd}>&-
}

# --- the platform update units -----------------------------------------------
# The pair the image ships for the other plane: one window a day, and a run that
# outlives its own limits rather than one systemd cuts short.

platform_service=hosts/server/units/systemd/smortress-platform-update.service
platform_timer=hosts/server/units/systemd/smortress-platform-update.timer

@test "the platform service runs the daily program" {
    grep -qx 'ExecStart=/usr/libexec/deploy-update platform' "$platform_service"
}

@test "the platform service outlasts the lock wait and the switch" {
    grep -qx 'TimeoutStartSec=8000' "$platform_service"
}

@test "the platform timer fires at 03:00 and catches up nothing" {
    grep -qx 'OnCalendar=\*-\*-\* 03:00:00 America/New_York' "$platform_timer"
    grep -qx 'Persistent=false' "$platform_timer"
    grep -qx 'Unit=smortress-platform-update.service' "$platform_timer"
    grep -qx 'WantedBy=timers.target' "$platform_timer"
}

@test "the image enables the platform update timer" {
    grep -qF 'smortress-platform-update.timer' hosts/server/Containerfile
    grep -qF 'timers.target.wants/smortress-platform-update.timer' hosts/server/Containerfile
}

# --- the apps update units ---------------------------------------------------
# The pair the image ships. The writability assertions are the ones the tenant
# transport depends on: /run/user writable and no ProtectHome over it.

apps_service=hosts/server/units/systemd/smortress-apps-update.service
apps_timer=hosts/server/units/systemd/smortress-apps-update.timer

@test "the apps service runs the daily program" {
    grep -qx 'ExecStart=/usr/libexec/deploy-update apps' "$apps_service"
}

@test "the apps service is one root oneshot with the net above the apps budget" {
    grep -qx 'Type=oneshot' "$apps_service"
    grep -qx 'User=root' "$apps_service"
    # 3600 s of lock wait plus the 5400 s apply budget, with the net above both.
    grep -qx 'TimeoutStartSec=9600' "$apps_service"
}

@test "the apps service holds the deploy lock in its own runtime directory" {
    grep -qx 'RuntimeDirectory=smortress-deploy' "$apps_service"
    grep -qx 'RuntimeDirectoryPreserve=yes' "$apps_service"
}

@test "the apps service leaves the tenant's runtime directory writable" {
    grep -qx 'ReadWritePaths=/run/user' "$apps_service"
    # ProtectHome covers /run/user, so the pair cannot both be there.
    run grep -q '^ProtectHome=' "$apps_service"
    assert_failure
}

@test "the apps service measures free space on the data root" {
    grep -qx 'Environment=APPS_FREE_ROOT_PATH=/var' "$apps_service"
}

@test "the timer fires at 04:00 and catches up a missed window" {
    grep -qx 'OnCalendar=\*-\*-\* 04:00:00 America/New_York' "$apps_timer"
    grep -qx 'Persistent=true' "$apps_timer"
    grep -qx 'Unit=smortress-apps-update.service' "$apps_timer"
    grep -qx 'WantedBy=timers.target' "$apps_timer"
}

@test "the image enables the apps update timer" {
    run grep -qE '^[[:space:]]*smortress-apps-update\.timer([[:space:]]|;)' hosts/server/Containerfile
    assert_success
    run grep -qF 'timers.target.wants/smortress-apps-update.timer' hosts/server/Containerfile
    assert_success
}
