#!/usr/bin/env bats
# bats file_tags=lint
# infra/scripts/remote-pants.sh selects the NativeLink tier from the GitHub
# event, asks step-ca for a one-hour mTLS certificate only for a same-repo pull
# request or a direct push to main, verifies execution capabilities before
# enabling remote execution, and always retries locally when that is unavailable
# or fails.
#
#   bats infra/scripts/tests/remote-pants.bats
load ../../../tests/helpers

helper=$repo_root/infra/scripts/remote-pants.sh

setup() {
    [[ -x $helper ]] || fail "$helper is missing or not executable"
    bin=$BATS_TEST_TMPDIR/bin
    tmp=$BATS_TEST_TMPDIR/tmp
    logs=$BATS_TEST_TMPDIR/logs
    mkdir -p "$bin" "$tmp" "$logs"
    : >"$logs/pants"
    : >"$logs/curl"
    : >"$logs/step"
    export PANTS_LOG="$logs/pants"
    export CURL_LOG="$logs/curl"
    export STEP_LOG="$logs/step"

    cat >"$bin/pants" <<'EOF'
#!/usr/bin/env bash
printf 'pants' >>"$PANTS_LOG"
printf ' %s' "$@" >>"$PANTS_LOG"
printf '\n' >>"$PANTS_LOG"
if [[ ${PANTS_FAIL_REMOTE:-0} == 1 && $* == *--remote-execution=true* ]]; then
    exit 1
fi
if [[ ${PANTS_FAIL_LOCAL:-0} == 1 && $* == *--remote-execution=false* ]]; then
    exit 1
fi
exit 0
EOF
    cat >"$bin/curl" <<'EOF'
#!/usr/bin/env bash
printf 'curl' >>"$CURL_LOG"
printf ' %q' "$@" >>"$CURL_LOG"
printf '\n' >>"$CURL_LOG"
out=''
url=''
data=''
prev=''
for arg in "$@"; do
    case $prev in
    -o) out=$arg ;;
    --data-binary) data=${arg#@} ;;
    esac
    case $arg in
    https://*) url=$arg ;;
    esac
    prev=$arg
done
case $url in
*oidc.test*)
    [[ ${CURL_FAIL_OIDC:-0} == 0 ]] || exit 22
    printf '{"value":"oidc-token-value"}\n' >"$out"
    ;;
*"/ca/pr/roots.pem" | *"/ca/main/roots.pem")
    [[ ${CURL_FAIL_ROOTS:-0} == 0 ]] || exit 22
    printf '%s\n' '-----BEGIN CERTIFICATE-----' 'dGVzdC1yb290' '-----END CERTIFICATE-----' >"$out"
    ;;
*"/ca/pr/health" | *"/ca/main/health")
    [[ ${CURL_FAIL_CA_HEALTH:-0} == 0 ]] || exit 22
    printf '{"status":"ok"}\n'
    ;;
*".Capabilities/GetCapabilities")
    [[ ${CURL_FAIL_CAPABILITIES:-0} == 0 ]] || exit 22
    if cmp -s "$data" "$FRAME_PR"; then
        printf 'frame:pr\n' >>"$CURL_LOG"
    elif cmp -s "$data" "$FRAME_MAIN"; then
        printf 'frame:main\n' >>"$CURL_LOG"
    else
        printf 'curl stub: bad GetCapabilities frame\n' >&2
        exit 3
    fi
    cp "${CAPABILITIES_BODY:-$CAPS_OK}" "$out"
    printf '%s' "${CURL_CAPABILITIES_STATUS:-200}"
    ;;
*)
    printf 'curl stub: unexpected url %s\n' "$url" >&2
    exit 2
    ;;
esac
EOF
    cat >"$bin/step" <<'EOF'
#!/usr/bin/env bash
printf 'step' >>"$STEP_LOG"
printf ' %q' "$@" >>"$STEP_LOG"
printf '\n' >>"$STEP_LOG"
[[ ${STEP_FAIL:-0} != 1 ]] || exit 1
if [[ ${1:-} == ca && ${2:-} == certificate ]]; then
    printf '-----BEGIN CERTIFICATE-----\n' >"$4"
    printf '-----BEGIN PRIVATE KEY-----\n' >"$5"
fi
exit 0
EOF
    chmod 0755 "$bin/pants" "$bin/curl" "$bin/step"

    # Minimal gRPC frames: 5-byte header, then ServerCapabilities. Field 2 is
    # ExecutionCapabilities; nested field 2 is exec_enabled.
    CAPS_OK=$BATS_TEST_TMPDIR/caps-ok
    CAPS_NO_EXEC=$BATS_TEST_TMPDIR/caps-no-exec
    CAPS_DISABLED=$BATS_TEST_TMPDIR/caps-disabled
    CAPS_EMPTY=$BATS_TEST_TMPDIR/caps-empty
    printf '\000\000\000\000\004\022\002\020\001' >"$CAPS_OK"
    printf '\000\000\000\000\004\012\002\010\001' >"$CAPS_NO_EXEC"
    printf '\000\000\000\000\004\022\002\020\000' >"$CAPS_DISABLED"
    printf '\000\000\000\000\000' >"$CAPS_EMPTY"
    FRAME_PR=$BATS_TEST_TMPDIR/frame-pr
    FRAME_MAIN=$BATS_TEST_TMPDIR/frame-main
    printf '\000\000\000\000\004\012\002pr' >"$FRAME_PR"
    printf '\000\000\000\000\006\012\004main' >"$FRAME_MAIN"
    export CAPS_OK CAPS_NO_EXEC CAPS_DISABLED CAPS_EMPTY FRAME_PR FRAME_MAIN
}

run_helper() { # run_helper [ENV=VALUE ...] [-- <pants args...>]
    local envs=()
    while (($#)); do
        case $1 in
        --)
            shift
            break
            ;;
        *)
            envs+=("$1")
            shift
            ;;
        esac
    done
    if (($# == 0)); then
        set -- test ::
    fi
    run env \
        PATH="$bin:$PATH" TMPDIR="$tmp" \
        GITHUB_REPOSITORY=smores56/homelab \
        GITHUB_EVENT_NAME=pull_request \
        GITHUB_REF=refs/pull/42/merge \
        PR_HEAD_REPO=smores56/homelab \
        ACTIONS_ID_TOKEN_REQUEST_URL=https://oidc.test/request \
        ACTIONS_ID_TOKEN_REQUEST_TOKEN=request-token \
        PANTS_LOG="$PANTS_LOG" CURL_LOG="$CURL_LOG" STEP_LOG="$STEP_LOG" \
        CAPS_OK="$CAPS_OK" CAPS_NO_EXEC="$CAPS_NO_EXEC" \
        CAPS_DISABLED="$CAPS_DISABLED" CAPS_EMPTY="$CAPS_EMPTY" \
        FRAME_PR="$FRAME_PR" FRAME_MAIN="$FRAME_MAIN" \
        "${envs[@]}" "$helper" "$@"
}

assert_local_only() {
    run grep -c -- '--remote-execution=true' "$PANTS_LOG"
    assert_output 0
    run grep -c -- '--remote-execution=false --remote-cache-read=false --remote-cache-write=false' "$PANTS_LOG"
    assert_output 1
    run grep -c . "$CURL_LOG"
    assert_output 0
    run grep -c . "$STEP_LOG"
    assert_output 0
}

assert_temp_clean() {
    run find "$tmp" -mindepth 1
    assert_output ""
}

@test "a same-repo pull request uses the PR instance and leaves the cache read-only" {
    run_helper -- test ::
    assert_success
    grep -F -- '--remote-provider=reapi --remote-execution=true --remote-cache-read=true --remote-cache-write=false' \
        "$PANTS_LOG"
    grep -F -- '--remote-store-address=grpcs://builder.sammohr.dev --remote-execution-address=grpcs://builder.sammohr.dev --remote-instance-name=pr --remote-execution-overall-deadline-secs=300' \
        "$PANTS_LOG"
    grep -F -- 'test ::' "$PANTS_LOG"
    grep -F 'audience=nativelink-pr' "$CURL_LOG"
    grep -F 'https://builder.sammohr.dev/ca/pr/health' "$CURL_LOG"
    grep -F 'https://builder.sammohr.dev/ca/pr/roots.pem' "$CURL_LOG"
    grep -F 'https://builder.sammohr.dev/build.bazel.remote.execution.v2.Capabilities/GetCapabilities' \
        "$CURL_LOG"
    grep -Fx 'frame:pr' "$CURL_LOG"
    grep -F -- '--ca-url https://builder.sammohr.dev/ca/pr' "$STEP_LOG"
    grep -F -- '--token oidc-token-value' "$STEP_LOG"
    run grep -c -- '--no-password' "$STEP_LOG"
    assert_output 0
    assert_temp_clean
}

@test "a fork pull request stays local without requesting a credential" {
    # The OIDC endpoint is present in the event, but a fork's head repository
    # fails the same-repo check before any curl or step call.
    run_helper PR_HEAD_REPO=someone/homelab -- test ::
    assert_success
    assert_local_only
    assert_temp_clean
}

@test "a direct push to main uses the main instance and writes the cache" {
    run_helper GITHUB_EVENT_NAME=push GITHUB_REF=refs/heads/main PR_HEAD_REPO= -- test ::
    assert_success
    grep -F -- '--remote-execution=true --remote-cache-read=true --remote-cache-write=true' "$PANTS_LOG"
    grep -F -- '--remote-instance-name=main' "$PANTS_LOG"
    grep -F 'audience=nativelink-main' "$CURL_LOG"
    grep -F 'https://builder.sammohr.dev/ca/main/health' "$CURL_LOG"
    grep -Fx 'frame:main' "$CURL_LOG"
    grep -F -- '--ca-url https://builder.sammohr.dev/ca/main' "$STEP_LOG"
    assert_temp_clean
}

@test "other refs and events stay local without a credential" {
    local event ref head
    for spec in \
        'push refs/heads/feature' \
        'schedule refs/heads/main' \
        'workflow_dispatch refs/heads/main' \
        'workflow_call refs/heads/main'; do
        read -r event ref <<<"$spec"
        : >"$PANTS_LOG"
        : >"$CURL_LOG"
        : >"$STEP_LOG"
        run_helper GITHUB_EVENT_NAME="$event" GITHUB_REF="$ref" PR_HEAD_REPO=smores56/homelab -- test ::
        assert_success
        assert_local_only
    done
    assert_temp_clean
}

@test "a missing head repository on a pull request stays local" {
    run_helper PR_HEAD_REPO= -- test ::
    assert_success
    assert_local_only
}

@test "an unavailable CA, OIDC token, trust root or step-ca falls back locally" {
    local failure
    for failure in \
        'CURL_FAIL_CA_HEALTH=1' \
        'CURL_FAIL_OIDC=1' \
        'CURL_FAIL_ROOTS=1' \
        'STEP_FAIL=1'; do
        : >"$PANTS_LOG"
        : >"$CURL_LOG"
        : >"$STEP_LOG"
        run_helper "$failure" -- test ::
        assert_success
        assert_output --partial 'remote execution unavailable; running locally with remote execution disabled'
        run grep -c -- '--remote-execution=true' "$PANTS_LOG"
        assert_output 0
        run grep -c -- '--remote-execution=false --remote-cache-read=false --remote-cache-write=false' "$PANTS_LOG"
        assert_output 1
        assert_temp_clean
    done
    # A failed CA health check fails closed before any OIDC token request.
    : >"$CURL_LOG"
    run_helper CURL_FAIL_CA_HEALTH=1 -- test ::
    assert_success
    run grep -c 'oidc.test' "$CURL_LOG"
    assert_output 0
}

@test "missing OIDC request variables fall back before calling curl or step" {
    run_helper ACTIONS_ID_TOKEN_REQUEST_URL= -- test ::
    assert_success
    assert_output --partial 'remote execution unavailable'
    run grep -c -- '--remote-execution=true' "$PANTS_LOG"
    assert_output 0
    run grep -c 'oidc.test' "$CURL_LOG"
    assert_output 0
    run grep -c . "$STEP_LOG"
    assert_output 0
}

@test "a capability response without enabled execution falls back locally" {
    local case_name
    for case_name in no-exec disabled empty; do
        : >"$PANTS_LOG"
        : >"$CURL_LOG"
        : >"$STEP_LOG"
        run_helper CAPABILITIES_BODY="$BATS_TEST_TMPDIR/caps-$case_name" -- test ::
        assert_success
        assert_output --partial 'remote execution unavailable'
        run grep -c -- '--remote-execution=true' "$PANTS_LOG"
        assert_output 0
    done
    : >"$CURL_LOG"
    run_helper CURL_CAPABILITIES_STATUS=503 -- test ::
    assert_success
    assert_output --partial 'remote execution unavailable'
    run grep -c -- '--remote-execution=true' "$PANTS_LOG"
    assert_output 0
}

@test "a remote Pants failure retries the same command locally with remote disabled" {
    run_helper PANTS_FAIL_REMOTE=1 -- test ::
    assert_success
    assert_output --partial 'remote Pants failed; retrying locally with remote execution disabled'
    assert_equal "$(grep -c . "$PANTS_LOG")" 2
    local first second
    first=$(sed -n '1p' "$PANTS_LOG")
    second=$(sed -n '2p' "$PANTS_LOG")
    [[ $first == *"--remote-execution=true"* ]]
    [[ $second == *"--remote-execution=false --remote-cache-read=false --remote-cache-write=false"* ]]
    [[ $second == *"test ::"* ]]
    assert_temp_clean
}

@test "a local retry failure is the command's exit status" {
    run_helper PANTS_FAIL_REMOTE=1 PANTS_FAIL_LOCAL=1 -- test ::
    assert_failure 1
    assert_output --partial 'retrying locally with remote execution disabled'
    assert_equal "$(grep -c . "$PANTS_LOG")" 2
    assert_temp_clean
}

@test "the helper passes Pants arguments through unchanged" {
    run_helper -- --changed-since=abc123 --changed-dependents=transitive list
    assert_success
    grep -F -- '--changed-since=abc123 --changed-dependents=transitive list' "$PANTS_LOG"
    assert_temp_clean
}
