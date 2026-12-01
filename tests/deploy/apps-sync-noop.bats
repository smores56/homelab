#!/usr/bin/env bats
# bats file_tags=deploy
# `deploy-apps sync` with nothing to do: a marker that already records the tip
# ends the run before any mutation, so the tenant's manager is not called, no
# tarball is fetched, and the marker is left exactly as it was.
#
#   bats tests/deploy/apps-sync-noop.bats
load ../helpers
load ./apps-sync-lib

setup_file() { apps_sync_setup_file; }

setup() { apps_sync_setup; }

@test "a marker at the tip converges nothing" {
	set_marker "$tip"

	sync_run
	assert_success
	assert_output --partial "homelab-apps $tip is already applied"
	assert_equal "$(tenant_calls)" ""
	assert_equal "$(system_calls)" ""
	# Only the tip was resolved: a no-op run fetches no tarball.
	assert_equal "$(wc -l <"$FAKE_CURL_LOG")" 1
	[[ ! -e $DEPLOY_PLAN_FILE ]]
	assert_equal "$(marker_value)" "$tip"
}

@test "the run after a converge is a no-op and keeps the marker" {
	sync_run
	assert_success
	assert_equal "$(marker_value)" "$tip"
	reset_logs

	sync_run
	assert_success
	assert_output --partial "homelab-apps $tip is already applied"
	assert_equal "$(tenant_calls)" ""
	assert_equal "$(system_calls)" ""
	assert_equal "$(marker_value)" "$tip"
}

@test "a no-op run still moves images" {
	set_marker "$tip"

	sync_run
	assert_success
	assert_equal "$(cat -- "$PODMAN_LOG")" "auto-update"
}
