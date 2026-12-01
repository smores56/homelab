#!/usr/bin/env bats
# bats file_tags=deploy
# The probe: a planned app that does not accept a connection on its loopback
# port is named and fails the run, a no-op run still probes, and `status`
# reports the commit, the apps and the same probe.
#
#   bats tests/deploy/apps-sync-probe.bats
load ../helpers
load ./apps-sync-lib

setup_file() { apps_sync_setup_file; }

setup() {
	apps_sync_setup
	mkdir -p "$(dirname -- "$DEPLOY_PLAN_FILE")"
}

@test "a failing probe fails the run and names the app" {
	export FAKE_PROBE_FAIL=1

	sync_run
	assert_failure
	assert_output --partial "alpha is not accepting connections"
	# The tree did land: the marker records convergence, the page carries health.
	assert_equal "$(marker_value)" "$tip"
}

@test "a no-op run still probes" {
	sync_run
	assert_success

	export FAKE_PROBE_FAIL=1
	sync_run
	assert_failure
	assert_output --partial "already applied"
	assert_output --partial "not accepting connections"
}

@test "status reports the commit, the apps and the probe" {
	sync_run
	assert_success

	run "$apps" status
	assert_success
	assert_output --partial "homelab-apps $tip"
	assert_output --partial "app alpha"
	assert_output --partial "app beta"
}

@test "status fails closed when the real connect is refused" {
	# A real listener on a port the kernel hands out, so the probe's own
	# /dev/tcp connect is what is exercised here.
	portfile=$BATS_TEST_TMPDIR/port
	python3 - "$portfile" <<'PY' &
import socket, sys
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
sock.listen(8)
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    handle.write(str(sock.getsockname()[1]))
while True:
    conn, _ = sock.accept()
    conn.close()
PY
	listener=$!
	for _ in $(seq 1 100); do
		[[ -s $portfile ]] && break
		sleep 0.02
	done
	port=$(<"$portfile")
	jq -n --argjson p "$port" '{version:1,apps:{alpha:{loopbackPort:$p}}}' >"$DEPLOY_PLAN_FILE"

	unset DEPLOY_PROBE_CMD
	run "$apps" status
	assert_success

	kill "$listener" 2>/dev/null
	wait "$listener" 2>/dev/null || true

	run "$apps" status
	assert_failure
	assert_output --partial "alpha is not accepting connections on 127.0.0.1:$port"
}
