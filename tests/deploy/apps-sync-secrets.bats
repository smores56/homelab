#!/usr/bin/env bats
# bats file_tags=deploy
# The tenant's secrets: the ciphertext in the fetched tree is decrypted once into
# the work directory, each planned value becomes a podman secret before its app
# starts, a rotation replaces the value, and a secret whose app or key left the
# plan is removed. Nothing here touches the real sops, podman or age key.
#
#   bats tests/deploy/apps-sync-secrets.bats
load ../helpers
load ./apps-sync-lib

setup_file() {
	apps_sync_setup_file
	tree=$BATS_FILE_TMPDIR/stage/homelab-apps-$tip
	# alpha declares one secret; the tree carries the ciphertext the fake sops
	# "decrypts". Re-publish the tarball the fake curl serves.
	cat >"$tree/apps/alpha/app.toml" <<EOF
image = "ghcr.io/example/alpha:latest"
port = 8080
egress = "none"
secrets = ["api-key"]
EOF
	mkdir -p "$tree/secrets"
	printf '{"sops":{}}\n' >"$tree/secrets/apps.json"
	tar -czf "$apps_sync_tarball" -C "$(dirname -- "$tree")" "$(basename -- "$tree")"
	cat >"$apps_sync_bin/sops" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "${FAKE_SOPS_JSON:?}"
EOF
	chmod 0755 "$apps_sync_bin/sops"
}

setup() {
	apps_sync_setup
	export DEPLOY_SOPS_BIN=$apps_sync_bin/sops
	export FAKE_SOPS_JSON='{"apps":{"alpha":{"api_key":"v1"}}}'
}

@test "the planned secret is created with the decrypted value" {
	sync_run
	assert_success
	assert_equal "$(cat -- "$FAKE_SECRET_STORE/app-alpha-api-key")" v1
	grep -qxF 'secret create --replace app-alpha-api-key -' "$PODMAN_LOG"
}

@test "a rotation replaces the value" {
	sync_run
	assert_success
	assert_equal "$(cat -- "$FAKE_SECRET_STORE/app-alpha-api-key")" v1

	# The same tree, landed again: a marker behind the tip is the state a
	# rotation leaves when the value changed in place.
	set_marker "$previous"
	export FAKE_SOPS_JSON='{"apps":{"alpha":{"api_key":"v2"}}}'
	sync_run
	assert_success
	assert_equal "$(cat -- "$FAKE_SECRET_STORE/app-alpha-api-key")" v2
}

@test "a secret whose app left the plan is removed" {
	printf 'leftover\n' >"$FAKE_SECRET_STORE/app-gone-api-key"
	# Only a name an earlier plan declared is the deploy's to remove.
	mkdir -p "$(dirname -- "$DEPLOY_PLAN_FILE")"
	printf '{"version":1,"apps":{"gone":{"secretNames":{"api-key":"app-gone-api-key"}}}}\n' \
		>"$DEPLOY_PLAN_FILE"

	sync_run
	assert_success
	[[ ! -e $FAKE_SECRET_STORE/app-gone-api-key ]]
	grep -qxF 'secret rm app-gone-api-key' "$PODMAN_LOG"
	# A secret that belongs to someone else is not this program's to remove.
	[[ -e $FAKE_SECRET_STORE/app-alpha-api-key ]]
}

@test "a missing value fails before a unit or the marker is touched" {
	export FAKE_SOPS_JSON='{"apps":{}}'

	sync_run
	assert_failure
	assert_equal "$(marker_value)" ""
	assert_equal "$(cat -- "$PODMAN_LOG")" ""
	run find "$DEPLOY_UNIT_DIR" -mindepth 1
	assert_output ""
}

@test "no plaintext survives the run" {
	sync_run
	assert_success
	run find "$DEPLOY_WORK_DIR" -mindepth 1
	assert_output ""
}
