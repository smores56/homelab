#!/usr/bin/env bats
# bats file_tags=deploy
# The one sender: a key document, one URL per check, and the URL never on argv.
#
#   bats infra/scripts/tests/notify.bats
load ../../../tests/helpers

set -euo pipefail

setup() {
	work=$BATS_TEST_TMPDIR
	mkdir -p "$work/bin"
	cat >"$work/bin/curl" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >"$work/curl.args"
while ((\$#)); do
    case \$1 in
        --config) cat >"$work/curl.config"; shift 2 ;;
        --data-binary) cp -- "\${2#@}" "$work/curl.body"; shift 2 ;;
        *) shift ;;
    esac
done
EOF
	chmod 0755 "$work/bin/curl"
	doc=$work/notifications.yaml
	cat >"$doc" <<'EOF'
# The operator's map of check urls.
smortress-deploy: https://hc.invalid/ping/deploy
smortress-restic: "https://hc.invalid/ping/restic"
smoresnet-boot: 'https://hc.invalid/ping/edge'
EOF
	export DEPLOY_PING_SECRET=$doc
	export DEPLOY_CURL_BIN=$work/bin/curl
	# shellcheck source=../../../infra/scripts/lib/notify.sh
	source infra/scripts/lib/notify.sh
}

@test "a check posts to its own url and nobody else's" {
	notify_ping smortress-deploy success
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/deploy"'

	notify_ping smoresnet-boot success
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/edge"'
}

@test "quoted and bare values read the same" {
	assert_equal "$(notify_url smortress-restic)" "https://hc.invalid/ping/restic"
	assert_equal "$(notify_url smoresnet-boot)" "https://hc.invalid/ping/edge"
}

@test "fail and start are suffixes on the check's own url" {
	notify_ping smortress-deploy fail
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/deploy/fail"'

	notify_ping smortress-deploy start
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/deploy/start"'
}

@test "a body travels as a file, never as argv" {
	printf 'example.service failed\n' >"$work/body"
	notify_ping smortress-deploy fail --body "$work/body"
	assert_equal "$(head -n 1 -- "$work/curl.body")" "example.service failed"
	refute grep -qF 'example.service failed' "$work/curl.args"
}

@test "the url is never on argv" {
	notify_ping smortress-deploy success
	refute grep -qF 'hc.invalid' "$work/curl.args"
}

@test "an absent key warns instead of paging, and does not fail the caller" {
	run notify_ping nope success
	assert_success
	assert_output --partial "no 'nope' url"
	[[ ! -e $work/curl.args ]]
}

@test "--require turns a missing url into a failure" {
	run notify_ping nope success --require
	assert_failure
}

@test "--require turns a failed ping into a failure" {
	cat >"$work/bin/curl" <<'EOF'
#!/usr/bin/env bash
cat >/dev/null
exit 22
EOF
	chmod 0755 "$work/bin/curl"

	run notify_ping smortress-deploy success --require
	assert_failure
	assert_output --partial "could not notify"
}

@test "a failed ping without --require leaves the caller alone" {
	cat >"$work/bin/curl" <<'EOF'
#!/usr/bin/env bash
cat >/dev/null
exit 22
EOF
	chmod 0755 "$work/bin/curl"

	run notify_ping smortress-deploy success
	assert_success
}

@test "a document that is absent at all warns instead of paging" {
	export DEPLOY_PING_SECRET=$work/missing.yaml
	run notify_ping smortress-deploy success
	assert_success
	assert_output --partial "no 'smortress-deploy' url"
}
