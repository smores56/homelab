#!/usr/bin/env bats
# bats file_tags=secrets
# The daily assertion behind SDLC #1220: the account is read through the
# Management API and compared with infra/lib/notify/checks.tsv, so a check deleted in
# the dashboard, or one recreated with the wrong period, is a red run instead of
# a page that never arrives.
#
#   bats infra/scripts/tests/notify-sync.bats
load ../../../tests/helpers

script=infra/scripts/notify-sync.sh
repo_root=$BATS_TEST_DIRNAME/../../..

setup() {
	work=$BATS_TEST_TMPDIR
	mkdir -p "$work/bin" "$work/repo/infra/lib/notify"
	cp "$repo_root/infra/lib/notify/checks.tsv" "$work/repo/infra/lib/notify/checks.tsv"

	# The stub is the account: it answers with whatever the fixture holds.
	cat >"$work/bin/curl" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >"$work/curl.args"
cat "$work/account.json"
EOF
	chmod 0755 "$work/bin/curl"

	cat >"$work/account.json" <<'JSON'
{"checks":[
 {"slug":"smortress-deploy","name":"smortress-deploy","timeout":300,"grace":900},
 {"slug":"smortress-restic","name":"smortress-restic","timeout":3600,"grace":2700},
 {"slug":"smoresnet-fleet","name":"smoresnet-fleet","timeout":86400,"grace":21600},
 {"slug":"smoresnet-boot","name":"smoresnet-boot","timeout":86400,"grace":21600},
 {"slug":"smortress-data","name":"smortress-data","timeout":900,"grace":2700}
]}
JSON
	export HEALTHCHECKS_API_KEY=read-only-key CURL_BIN=$work/bin/curl
}

run_assert() {
	run bash "$script" --assert --repo "$work/repo" "$@"
}

@test "a matching account passes" {
	run_assert
	assert_success
	assert_output --partial "the account matches"
	assert_output --partial "0 problems"
}

@test "the key travels in the curl config, never in argv" {
	run_assert
	assert_success
	refute grep -qF 'read-only-key' "$work/curl.args"
}

@test "a declared check the account does not have fails" {
	jq 'del(.checks[] | select(.slug == "smoresnet-boot"))' \
		"$work/account.json" >"$work/t" && mv "$work/t" "$work/account.json"

	run_assert
	assert_failure
	assert_output --partial "smoresnet-boot is in the account"
}

@test "an older API that answers with period is read the same" {
	jq '(.checks[0] |= (del(.timeout) + {"period": 300}))' "$work/account.json" >"$work/t" &&
		mv "$work/t" "$work/account.json"

	run_assert
	assert_success
}

@test "a period that drifted fails" {
	jq '(.checks[1].timeout) = 1800' "$work/account.json" >"$work/t" && mv "$work/t" "$work/account.json"

	run_assert
	assert_failure
	assert_output --partial "smortress-restic has its declared period"
	assert_output --partial "declared 1h (3600s), account has 1800s"
}

@test "a grace that drifted fails" {
	jq '(.checks[0].grace) = 60' "$work/account.json" >"$work/t" && mv "$work/t" "$work/account.json"

	run_assert
	assert_failure
	assert_output --partial "smortress-deploy has its declared grace"
}

@test "an undeclared check in the account is a note, not a failure" {
	jq '.checks += [{"slug":"old-watchdog","name":"retired-watchdog","timeout":300,"grace":600}]' \
		"$work/account.json" >"$work/t" && mv "$work/t" "$work/account.json"

	run_assert
	assert_success
	assert_output --partial "note old-watchdog"
}

@test "--strict turns an undeclared check into a failure" {
	jq '.checks += [{"slug":"old-watchdog","name":"retired-watchdog","timeout":300,"grace":600}]' \
		"$work/account.json" >"$work/t" && mv "$work/t" "$work/account.json"

	run_assert --strict
	assert_failure
	assert_output --partial "the account has no undeclared check"
}

@test "an unset key fails instead of passing silently" {
	unset HEALTHCHECKS_API_KEY

	run_assert
	assert_failure
	assert_output --partial "HEALTHCHECKS_API_KEY is unset"
}

@test "an API that answers nothing fails instead of passing silently" {
	printf '{"checks":[]}\n' >"$work/account.json"

	run_assert
	assert_failure
	assert_output --partial "returned no checks"
}
