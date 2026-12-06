#!/usr/bin/env bats
# bats file_tags=deploy
# `deploy-apps sync` when the tenant's app health fails: one bad tick is a page,
# two consecutive ticks revert to the previous commit once, and a revert that
# also fails pages without trying again (SDLC #1378, T5).
#
#   bats tests/deploy/apps-sync-revert.bats
load ../helpers
load ./apps-sync-lib

newtip=3333333333333333333333333333333333333333

setup_file() {
	apps_sync_setup_file
	# The revert fetches by commit, so the fake serves one tarball per sha. The
	# tip's tree is the fixture already built; the previous one is its copy.
	mkdir -p "$BATS_FILE_TMPDIR/tarballs"
	cp "$apps_sync_tarball" "$BATS_FILE_TMPDIR/tarballs/$tip.tar.gz"
	stage=$BATS_FILE_TMPDIR/previous-stage
	mkdir -p "$stage"
	cp -a "$BATS_FILE_TMPDIR/stage/homelab-apps-$tip" "$stage/homelab-apps-$previous"
	tar -czf "$BATS_FILE_TMPDIR/tarballs/$previous.tar.gz" -C "$stage" "homelab-apps-$previous"
	cp -a "$BATS_FILE_TMPDIR/stage/homelab-apps-$tip" "$stage/homelab-apps-$newtip"
	tar -czf "$BATS_FILE_TMPDIR/tarballs/$newtip.tar.gz" -C "$stage" "homelab-apps-$newtip"
}

setup() {
	apps_sync_setup
	# A fetch by commit: the last path component is the sha, and the page's
	# notify call (`--config -`) is captured from stdin, never argv.
	unset DEPLOY_APPS_TARBALL_URL
	cat >"$apps_sync_bin/curl" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >>"\${FAKE_CURL_LOG:?}"
out='' url='' config=0
while ((\$#)); do
    case \$1 in
        -o | --output) out=\$2; shift 2 ;;
        --config) config=1; shift 2 ;;
        --data-binary) body=\${2#@}; shift 2 ;;
        -H | --header | --max-time) shift 2 ;;
        -*) shift ;;
        *) url=\$1; shift ;;
    esac
done
if ((config)); then
    [[ -n \${body:-} ]] && cat -- "\$body" >>"$BATS_FILE_TMPDIR/page.log"
    exit 0
fi
if [[ \${url:-} == "\$FAKE_TIP_URL" ]]; then
    printf '{"sha":"%s"}\n' "\${FAKE_TIP:?}"
    exit 0
fi
if [[ -n \$out ]]; then
    sha=\${url##*/}
    [[ -f $BATS_FILE_TMPDIR/tarballs/\$sha.tar.gz ]] || exit 22
    cp -- "$BATS_FILE_TMPDIR/tarballs/\$sha.tar.gz" "\$out"
    exit 0
fi
printf 'fake-curl: no answer for %s\n' "\${url:-<none>}" >&2
exit 22
EOF
	chmod 0755 "$apps_sync_bin/curl"
	export DEPLOY_PREVIOUS=$BATS_TEST_TMPDIR/var/apps/previous
	export DEPLOY_FAILURE_COUNTER=$BATS_TEST_TMPDIR/var/apps/failed-ticks
	export DEPLOY_REVERTED=$BATS_TEST_TMPDIR/var/apps/reverted-to
	export DEPLOY_FAILED=$BATS_TEST_TMPDIR/var/apps/failed
	export DEPLOY_PING_SECRET=$BATS_TEST_TMPDIR/notifications.yaml
	printf 'smortress-deploy: http://example.invalid/deploy\n' >"$DEPLOY_PING_SECRET"
	: >"$BATS_FILE_TMPDIR/page.log"
	# The host was already serving the previous commit, and that commit's probe
	# passed: `previous` is the last healthy tip, so it is seeded as one.
	mkdir -p "$(dirname -- "$DEPLOY_MARKER")"
	printf '%s\n' "$previous" >"$DEPLOY_MARKER"
	printf '%s\n' "$previous" >"$DEPLOY_PREVIOUS"
}

@test "one failed probe pages and does not revert" {
	FAKE_PROBE_FAIL_MARKER=$tip sync_run
	assert_failure
	assert_equal "$(cat "$DEPLOY_MARKER")" "$tip"
	assert_equal "$(cat "$DEPLOY_FAILURE_COUNTER")" 1
	refute [ -e "$DEPLOY_REVERTED" ]
	refute grep -q "$previous" "$FAKE_CURL_LOG"
}

@test "two consecutive failed probes revert to the previous commit once" {
	FAKE_PROBE_FAIL_MARKER=$tip sync_run
	assert_failure
	FAKE_PROBE_FAIL_MARKER=$tip sync_run
	assert_success
	assert_equal "$(cat "$DEPLOY_MARKER")" "$previous"
	assert_equal "$(cat "$DEPLOY_REVERTED")" "$previous"
	grep -q "/$previous" "$FAKE_CURL_LOG"
	# The page names the commit that failed and the one serving again.
	grep -q "$tip" "$BATS_FILE_TMPDIR/page.log"
	grep -q "$previous" "$BATS_FILE_TMPDIR/page.log"
	grep -q 'reverted after two failed probes' "$BATS_FILE_TMPDIR/page.log"
}

@test "a successful probe resets the counter" {
	FAKE_PROBE_FAIL_MARKER=$tip sync_run
	assert_failure
	unset FAKE_PROBE_FAIL_MARKER
	sync_run
	assert_success
	refute [ -e "$DEPLOY_FAILURE_COUNTER" ]
	refute [ -e "$DEPLOY_REVERTED" ]
}

# Every tick fails, including the reverted tree. The second tick reverts once;
# the third sees reverted-to and pages without a second revert, so the host
# cannot flap between two commits.
@test "a revert that also fails does not revert again" {
	export FAKE_PROBE_FAIL=1
	sync_run
	assert_failure
	sync_run
	assert_failure
	sync_run
	assert_failure
	assert_equal "$(cat "$DEPLOY_MARKER")" "$previous"
	assert_equal "$(grep -c "/$previous" "$FAKE_CURL_LOG")" 1
	assert_contains "$output" "already failed a revert"
}

# The marker records convergence, not health: a commit that converged and then
# failed its probe is not a revert target. The next tick's revert must land the
# last commit whose probe passed, even after a newer, also-failing tip landed.
@test "a new tip after a failure reverts to the last healthy commit, not the failed one" {
	FAKE_TIP=$tip FAKE_PROBE_FAIL_MARKER=$tip sync_run
	assert_failure
	FAKE_TIP=$newtip FAKE_PROBE_FAIL_MARKER=$newtip sync_run
	assert_success
	assert_equal "$(cat "$DEPLOY_MARKER")" "$previous"
	assert_equal "$(cat "$DEPLOY_PREVIOUS")" "$previous"
	grep -q "$newtip" "$BATS_FILE_TMPDIR/page.log"
	grep -q "$previous" "$BATS_FILE_TMPDIR/page.log"
}
