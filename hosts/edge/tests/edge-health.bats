#!/usr/bin/env bats
# bats file_tags=deploy
# The edge's greenboot check (SDLC #939): what "this deployment works" means.
#
# greenboot rolls a deployment back when a required check exits non-zero, so the
# two properties that matter are that it fails when the edge is not serving, and
# that it does not fail on a merely slow boot -- a check that gives up early is a rollback
# loop that punishes a healthy host.
#
# The check is the shared program (infra/lib/greenboot/required.d) and what it asserts
# is the edge's file (infra/lib/greenboot/assertions.d/edge), which is the file the
# image installs into /etc/greenboot/assertions.d (SDLC #1024).
#
#   bats hosts/edge/tests/edge-health.bats
load ../../../tests/helpers

check=infra/lib/greenboot/required.d/10-health.sh
assertions=infra/lib/greenboot/assertions.d/edge/10-health.sh

setup() {
    bin=$BATS_TEST_TMPDIR/bin
    rm -rf "$bin"
    mkdir -p "$bin"
    export GREENBOOT_EDGE_BUDGET=0
    export GREENBOOT_ASSERTIONS_DIR=$repo_root/infra/lib/greenboot/assertions.d/edge
    # curl: the status each required name must answer, the upstream's own
    # healthy statuses, or a test's override. $STUB_UPSTREAM_STATUS moves all
    # three proxied names together; the per-name variables move one at a time.
    cat >"$bin/curl" <<'STUB'
#!/usr/bin/env bash
for argument; do
    case $argument in
        https://*) url=$argument ;;
    esac
done
status=${STUB_CURL_STATUS:-}
if [[ -z $status ]]; then
    case $url in
        https://photos.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-200} ;;
        https://opds.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-401} ;;
        https://recovery.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-401} ;;
        https://bootstrap.sammohr.dev/*) status=302 ;;
        https://resume.sammohr.dev/*) status=302 ;;
        https://keyboards.sammohr.dev/*) status=${STUB_KEYBOARDS_STATUS:-301} ;;
        https://sammohr.dev/*) status=${STUB_APEX_STATUS:-200} ;;
        https://mta-sts.sammohr.dev/.well-known/mta-sts.txt) status=200 ;;
        *) status=200 ;;
    esac
fi
printf '%s\n' "$url" >>"$STUB_LOG"
printf '%s' "$status"
exit "${STUB_CURL_EXIT:-0}"
STUB
    cat >"$bin/systemctl" <<'STUB'
#!/usr/bin/env bash
for argument; do last=$argument; done
[[ $last == "${STUB_INACTIVE:-none}" ]] && exit 3
exit 0
STUB
    cat >"$bin/tailscale" <<'STUB'
#!/usr/bin/env bash
exit "${STUB_TAILSCALE_EXIT:-0}"
STUB
    chmod 0755 "$bin"/*
    export STUB_LOG=$BATS_TEST_TMPDIR/probes
    : >"$STUB_LOG"
    export PATH=$bin:$PATH
}

@test "a serving edge passes" {
    run "$check"
    assert_success
    # Five required probes and three advisory ones, one request each.
    assert_equal "$(wc -l <"$STUB_LOG")" 8
    assert_contains "$output" 'photos.sammohr.dev: answered 200 (advisory'
    assert_contains "$output" 'opds.sammohr.dev: answered 401 (advisory'
    assert_contains "$output" 'recovery.sammohr.dev: answered 401 (advisory'
    # The policy path is the endpoint the name answers; its root is a 404.
    grep -qF 'https://mta-sts.sammohr.dev/.well-known/mta-sts.txt' "$STUB_LOG" ||
        fail 'the MTA-STS probe did not fetch the policy document'
}

@test "upstreams that answer 502 never fail the boot" {
    STUB_UPSTREAM_STATUS=502 run "$check"
    assert_success
    assert_contains "$output" 'photos.sammohr.dev: answered 502 (advisory'
    assert_contains "$output" 'opds.sammohr.dev: answered 502 (advisory'
    assert_contains "$output" 'recovery.sammohr.dev: answered 502 (advisory'
    for name in photos opds recovery; do
        assert_equal "$(count_in "$STUB_LOG" "$name.sammohr.dev")" 1
    done
}

@test "a name that answers the wrong status fails the deployment" {
    STUB_CURL_STATUS=500 run "$check"
    assert_failure
    assert_contains "$output" "expected 302"
}

@test "the apex answering the wrong status fails the deployment" {
    STUB_APEX_STATUS=502 run "$check"
    assert_failure
    assert_contains "$output" 'sammohr.dev: answered 502, expected 200'
}

@test "a redirect answering the wrong status fails the deployment" {
    STUB_KEYBOARDS_STATUS=200 run "$check"
    assert_failure
    assert_contains "$output" 'keyboards.sammohr.dev: answered 200, expected 301'
}

@test "the required probes are only names this deployment serves" {
    # The three proxied names are advisory. A probe_name call for one of them
    # would put an upstream's status back into the boot verdict.
    refute grep -qE '^[[:space:]]*probe_name (photos|opds|recovery)\.' "$assertions"
    for spec in \
        'bootstrap.sammohr.dev 302' \
        'sammohr.dev 200' \
        'resume.sammohr.dev 302' \
        'keyboards.sammohr.dev 301'; do
        assert grep -qE "^[[:space:]]*probe_name ${spec% *} ${spec##* }$" "$assertions"
    done
    assert grep -qE '^[[:space:]]*probe_name mta-sts\.sammohr\.dev 200 /\.well-known/mta-sts\.txt$' "$assertions"
}

@test "the advisory probes fit inside the unit timeout" {
    # Three unresponsive upstreams are this block's worst case. The shared
    # deadline can overshoot by one 10 s required probe, so 70 s + 3 x 3 s
    # stays inside the oneshot's 90 s timeout; 10 s each would not.
    local body
    body=$(awk '/^[[:space:]]*probe_advisory\(\) \{/ { f = 1 } f { print } f && /^[[:space:]]*\}$/ { exit }' "$assertions")
    [[ -n $body ]] || fail "probe_advisory is not defined"
    assert_contains "$body" '--max-time 3'
    [[ $body != *'--max-time 10'* ]] || fail "an advisory probe still allows 10 s"
}

@test "caddy being down fails the deployment" {
    STUB_INACTIVE=caddy run "$check"
    assert_failure
    assert_contains "$output" "caddy: not active"
}

@test "an unjoined tailnet fails the deployment" {
    STUB_TAILSCALE_EXIT=1 run "$check"
    assert_failure
    assert_contains "$output" "not joined"
}

@test "the check ships executable, which is what makes greenboot run it" {
    [[ -x $check ]] || fail "$check is not executable: greenboot would skip it silently"
}

@test "the budget stays inside greenboot's oneshot timeout" {
    # systemd's default TimeoutStartSec is 90 s; a check that waits longer is
    # killed and reads as a failure, which rolls back a healthy host.
    local budget
    budget=$(grep -o 'GREENBOOT_EDGE_BUDGET:-[0-9]*' "$assertions" | grep -o '[0-9]*$')
    [[ -n $budget ]] || fail "the budget is not a literal"
    ((budget < 90)) || fail "a ${budget}s budget outlives the unit's 90s start limit"
}
