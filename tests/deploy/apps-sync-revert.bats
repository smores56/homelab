#!/usr/bin/env bats
# bats file_tags=deploy
# The tenant auto-revert (SDLC #1378, T5): one failed probe pages, two
# consecutive failed probes converge back to the previous commit once, and a
# failed tip is not retried so the revert cannot flap.
#
#   bats tests/deploy/apps-sync-revert.bats
load ../helpers
load ./apps-sync-lib

setup_file() { apps_sync_setup_file; }

setup() {
	apps_sync_setup
	mkdir -p "$(dirname -- "$DEPLOY_PLAN_FILE")"
	state=$(dirname -- "$DEPLOY_MARKER")
	# The host was serving the previous commit before the bad tip landed.
	set_marker "$previous"
}

previous_fetches() {
	grep -c -- "$previous" "$FAKE_CURL_LOG" 2>/dev/null || true
}

@test "one failed probe does not revert" {
	export FAKE_PROBE_FAIL=1

	sync_run
	assert_failure
	assert_equal "$(marker_value)" "$tip"
	assert_equal "$(cat "$state/probe-failures")" 1
	assert_output --partial "not reverting yet"
	assert_equal "$(previous_fetches)" 0
}

@test "two consecutive failed probes revert once to the previous commit" {
	export FAKE_PROBE_FAIL=1
	sync_run || true

	sync_run
	assert_failure
	assert_equal "$(marker_value)" "$previous"
	assert_output --partial "reverting homelab-apps $tip to $previous"
	assert_output --partial "reverted homelab-apps $tip -> $previous"
	# The page names both commits, so a reader knows what moved and why.
	assert grep -qF "$tip" "$FAKE_NOTIFY_BODY"
	assert grep -qF "$previous" "$FAKE_NOTIFY_BODY"
	assert_equal "$(previous_fetches)" 1
}

@test "a successful probe resets the failure counter" {
	export FAKE_PROBE_FAIL=1
	sync_run || true
	assert [ -f "$state/probe-failures" ]

	unset FAKE_PROBE_FAIL
	sync_run
	assert_success
	assert_equal "$(marker_value)" "$tip"
	refute [ -e "$state/probe-failures" ]
}

@test "a reverted tip is not retried and the revert cannot flap" {
	export FAKE_PROBE_FAIL=1
	sync_run || true
	sync_run || true
	assert_equal "$(marker_value)" "$previous"
	tip_fetches=$(grep -c -- "$tip" "$FAKE_CURL_LOG" || true)

	# The reverted plane is still not serving: a page, no converge, no revert.
	sync_run
	assert_failure
	assert_equal "$(marker_value)" "$previous"
	assert_equal "$(grep -c -- "$tip" "$FAKE_CURL_LOG" || true)" "$tip_fetches"
	assert_output --partial "was reverted to $previous"

	# The reverted plane recovers. It keeps serving the previous commit; the
	# broken tip is not fetched again.
	unset FAKE_PROBE_FAIL
	sync_run
	assert_success
	assert_equal "$(marker_value)" "$previous"
	assert_equal "$(grep -c -- "$tip" "$FAKE_CURL_LOG" || true)" "$tip_fetches"
}

@test "a revert that cannot land pages and leaves the failed tip recorded" {
	printf 'not a tarball\n' >"$BATS_TEST_TMPDIR/bad-previous.tar.gz"
	export FAKE_PROBE_FAIL=1
	sync_run || true

	export FAKE_TARBALL_PREVIOUS=$BATS_TEST_TMPDIR/bad-previous.tar.gz
	sync_run
	assert_failure
	assert_equal "$(marker_value)" "$tip"
	assert_output --partial "revert to $previous failed"
	assert grep -qF "$tip" "$FAKE_NOTIFY_BODY"
	refute [ -e "$state/reverted-from" ]
}
