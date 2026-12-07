#!/usr/bin/env bats
# bats file_tags=deploy
# `deploy-apps sync` on a host that has not converged this commit yet: the whole
# first run end to end. The units and the plan land with the modes the boot
# reads, every planned app is enabled and then restarted as the tenant, a unit
# whose app the tenant deleted is stopped and removed, the ingress reconciler is
# restarted, and the marker records the commit.
#
#   bats tests/deploy/apps-sync-converge.bats
load ../helpers
load ./apps-sync-lib

setup_file() { apps_sync_setup_file; }

setup() { apps_sync_setup; }

@test "the first sync installs the rendered units and the plan" {
	sync_run
	assert_success
	for unit in alpha.container beta.container apps.network; do
		assert_equal "$(stat -c %a "$DEPLOY_UNIT_DIR/$unit")" 644
	done
	assert_equal "$(stat -c %a "$DEPLOY_PLAN_FILE")" 644
	assert_equal "$(plan_apps)" alpha,beta
	assert_equal "$(stat -c %a "$DEPLOY_RUN_DIR")" 700
}

@test "the converge writes the tenant's cache storage config" {
	sync_run
	assert_success
	conf=$BATS_TEST_TMPDIR/storage.conf
	assert_equal "$(grep '^graphroot' "$conf")" 'graphroot = "/var/lib/cache/apps/containers"'
}

@test "every planned app is restarted as the tenant" {
	sync_run
	assert_success
	# A rendered Quadlet is generated: its [Install] section starts it, and
	# `enable` on one fails, so restart is the whole converge.
	assert_equal "$(tenant_calls)" 'daemon-reload
restart alpha.service
restart beta.service'
}

@test "the ingress reconciler is restarted and the marker records the commit" {
	sync_run
	assert_success
	# The quota applier runs before the apps: it creates the data directory and
	# stamps the project id a new app's volume needs.
	assert_equal "$(system_calls)" 'restart apps-quota
restart apps-ingress-reconcile'
	assert_equal "$(marker_value)" "$tip"
	assert_output --partial "converged 2 apps at homelab-apps $tip"
}

@test "a unit the plan no longer defines is disabled, its file and network removed" {
	plant_unit "$DEPLOY_UNIT_DIR" gone.container '# Rendered from apps/gone/app.toml'
	plant_unit "$DEPLOY_UNIT_DIR" old.network '# Rendered from apps/ by scripts/apps-schema.py.'
	# A unit this platform never rendered is not the sync's to remove.
	plant_unit "$DEPLOY_UNIT_DIR" operator.network

	sync_run
	assert_success
	assert_contains "$(tenant_calls)" "disable --now gone.service"
	[[ ! -e $DEPLOY_UNIT_DIR/gone.container ]]
	[[ ! -e $DEPLOY_UNIT_DIR/old.network ]]
	[[ -e $DEPLOY_UNIT_DIR/operator.network ]]
}

@test "a container unit this platform did not render is left alone" {
	plant_unit "$DEPLOY_UNIT_DIR" operator.container

	sync_run
	assert_success
	[[ -e $DEPLOY_UNIT_DIR/operator.container ]]
	! grep -q "operator.service" <<<"$(tenant_calls)"
}

@test "a failing disable removes the file and does not wedge the converge" {
	plant_unit "$DEPLOY_UNIT_DIR" gone.container '# Rendered from apps/gone/app.toml'
	export FAKE_DISABLE_EXIT=1

	sync_run
	assert_success
	[[ ! -e $DEPLOY_UNIT_DIR/gone.container ]]
	assert_equal "$(marker_value)" "$tip"
}

@test "a tree without apps/ fails before any unit or the marker changes" {
	stage=$BATS_TEST_TMPDIR/empty
	mkdir -p "$stage/homelab-apps-$tip"
	tar -czf "$BATS_TEST_TMPDIR/empty.tar.gz" -C "$stage" "homelab-apps-$tip"
	export FAKE_TARBALL=$BATS_TEST_TMPDIR/empty.tar.gz

	sync_run
	assert_failure
	assert_equal "$(marker_value)" ""
	assert_equal "$(tenant_calls)" ""
	run find "$DEPLOY_UNIT_DIR" -mindepth 1
	assert_output ""
}

@test "the work directory does not survive a converged run" {
	sync_run
	assert_success
	run find "$DEPLOY_WORK_DIR" -mindepth 1 -maxdepth 1 -type d
	assert_output ""
}

@test "the image plane runs after the converge" {
	sync_run
	assert_success
	# The secret sweep also calls podman; the image plane is the last call.
	assert_equal "$(tail -n 1 -- "$PODMAN_LOG")" "auto-update"
}
