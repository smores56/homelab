#!/usr/bin/env bats
# bats file_tags=deploy
# Work-directory hygiene: the directory holds the decrypted tenant secrets, so a
# run removes its own even when it fails, and a directory an interrupted run left
# behind is swept once it is old enough to belong to no live run.
#
#   bats tests/deploy/apps-sync-sweep.bats
load ../helpers
load ./apps-sync-lib

setup_file() { apps_sync_setup_file; }

setup() { apps_sync_setup; }

@test "a stale work directory is swept" {
	mkdir -p "$DEPLOY_WORK_DIR/stale"
	printf 'plaintext\n' >"$DEPLOY_WORK_DIR/stale/secrets.json"
	touch -d '2 hours ago' "$DEPLOY_WORK_DIR/stale"

	sync_run
	assert_success
	[[ ! -e $DEPLOY_WORK_DIR/stale ]]
}

@test "a fresh work directory is left alone" {
	mkdir -p "$DEPLOY_WORK_DIR/fresh"

	sync_run
	assert_success
	[[ -d $DEPLOY_WORK_DIR/fresh ]]
}

@test "a failed run leaves no work directory of its own" {
	export FAKE_RESTART_EXIT=1

	sync_run
	assert_failure
	run find "$DEPLOY_WORK_DIR" -mindepth 1 -maxdepth 1 -type d
	assert_output ""
}
