#!/usr/bin/env bats
# bats file_tags=deploy
# The edge's greenboot check (SDLC #939): what "this deployment works" means.
#
# greenboot rolls a deployment back when a required check exits non-zero, so the
# two properties that matter are that it fails when the edge is not serving, and
# that it does not fail on a merely slow boot -- a check that gives up early is a rollback
# loop that punishes a healthy host.
#
# The check is the shared program (units/platform/state/greenboot/required.d) and what it asserts
# is the edge's file (units/platform/state/greenboot/assertions.d/edge), which is the file the
# image installs into /etc/greenboot/assertions.d (SDLC #1024).
#
#   bats hosts/edge/tests/edge-health.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
check=units/platform/state/greenboot/required.d/10-health.sh
assertions=units/platform/state/greenboot/assertions.d/edge/10-health.sh
dropin=hosts/edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf
controller=hosts/edge/units/systemd/gateway-update.service

setup() {
    bin=$BATS_TEST_TMPDIR/bin
    rm -rf "$bin"
    mkdir -p "$bin"
    export GREENBOOT_EDGE_BUDGET=0
    export GREENBOOT_ASSERTIONS_DIR=$repo_root/units/platform/state/greenboot/assertions.d/edge
    # The marker the controller's ExecStartPost writes after a successful first
    # sync. Tests that assert the wait remove it explicitly.
    export GREENBOOT_EDGE_SYNC_MARKER=$BATS_TEST_TMPDIR/first-sync.complete
    : >"$GREENBOOT_EDGE_SYNC_MARKER"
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
    assert_equal "$(wc -l <"$STUB_LOG" | tr -d ' ')" 8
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
    # deadline can overshoot by one 10 s required probe, so the 120 s budget
    # plus 3 x 3 s stays inside the oneshot's 600 s timeout; 10 s each would
    # still fit but spends the budget on a diagnostic that never fails a boot.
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
    # systemd's default TimeoutStartSec is 90 s, so the image installs a drop-in
    # raising it for the edge's sync-then-probe wait. A budget past that is
    # killed and reads as a failure, which rolls back a healthy host.
    local budget timeout
    budget=$(grep -o 'GREENBOOT_EDGE_BUDGET:-[0-9]*' "$assertions" | grep -o '[0-9]*$')
    [[ -n $budget ]] || fail "the budget is not a literal"
    timeout=$(sed -n 's/^TimeoutStartSec=\([0-9]*\)$/\1/p' "$dropin")
    [[ -n $timeout ]] || fail "the drop-in sets no TimeoutStartSec"
    ((budget < timeout)) || fail "a ${budget}s budget outlives the unit's ${timeout}s start limit"
}

@test "greenboot waits for the first successful sync before probing" {
    rm -f "$GREENBOOT_EDGE_SYNC_MARKER"

    run "$check"
    assert_failure
    assert_contains "$output" 'materia: first sync not complete'
    # Nothing is probed until the sync has succeeded.
    [[ ! -s $STUB_LOG ]] || fail "a name was probed before the first sync completed"
}

@test "the controller writes the first-sync marker only after a successful run" {
    grep -qF 'ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete' "$controller" ||
        fail "the controller does not write the first-sync marker"
    # ExecStartPost runs only after ExecStart succeeds, so a failed sync leaves
    # the marker absent and pages via OnFailure instead of looking healthy.
    grep -qF 'OnFailure=deploy-page@%n.service' "$controller" ||
        fail "a failed controller run does not page"
    grep -qF 'first-sync.complete' "$assertions" ||
        fail "the assertions do not name the first-sync marker"
}

@test "greenboot is ordered after the controller with a raised timeout" {
    grep -qxF 'Wants=gateway-update.service' "$dropin" ||
        fail "the drop-in does not pull the controller in"
    grep -qxF 'After=gateway-update.service' "$dropin" ||
        fail "greenboot is not ordered after the controller"
    grep -qxF 'TimeoutStartSec=600' "$dropin" ||
        fail "the drop-in does not raise the healthcheck timeout"
    grep -qF 'greenboot-healthcheck.service.d/10-materia.conf' hosts/edge/Containerfile ||
        grep -qF 'COPY hosts/edge/rootfs/ /' hosts/edge/Containerfile ||
        fail "the image does not ship the ordering drop-in"
}

@test "the recovery and file-server services must be active" {
    STUB_INACTIVE=recovery run "$check"
    assert_failure
    assert_contains "$output" "recovery: not active"
    STUB_INACTIVE=copyparty run "$check"
    assert_failure
    assert_contains "$output" "copyparty: not active"
}
