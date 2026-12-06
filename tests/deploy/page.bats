#!/usr/bin/env bats
# bats file_tags=deploy
# The OnFailure target: the page names the unit and carries its status, the ping
# URL travels in the curl config rather than argv, and a host with no URL pages
# nothing instead of failing into a loop.
#
#   bats tests/deploy/page.bats
load ../helpers

page=scripts/deploy-page.sh

setup() {
	[ -x "$page" ]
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
	cat >"$work/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
printf 'unit %s is failed\n' "${*: -1}"
EOF
	chmod 0755 "$work/bin/systemctl"
	ping=$work/notifications.yaml
	cat >"$ping" <<'EOF'
smortress-deploy: https://hc.invalid/ping/abc
smoresnet-boot: https://hc.invalid/ping/edge
EOF
	export DEPLOY_PING_SECRET=$ping
	export DEPLOY_PING_KEY=smortress-deploy
	export DEPLOY_CURL_BIN=$work/bin/curl
	export DEPLOY_SYSTEMCTL_BIN=$work/bin/systemctl
	export HOSTNAME=smortress
}

@test "the page posts the failure to the check and names the host, unit and result" {
	run "$page" apps.service
	assert_success
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/abc/fail"'
	assert_equal "$(head -n 1 -- "$work/curl.body")" "smortress apps.service failed"
	grep -q "unit apps.service is failed" "$work/curl.body"
}

@test "--ok reports the success to the same check with the host and unit" {
	run "$page" --ok apps.service
	assert_success
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/abc"'
	assert_equal "$(head -n 1 -- "$work/curl.body")" "smortress apps.service ok"
}

@test "a host pages the key it owns, not another host's" {
	export DEPLOY_PING_KEY=smoresnet-boot
	export HOSTNAME=smoresnet

	run "$page" platform-update.service
	assert_success
	assert_equal "$(cat -- "$work/curl.config")" 'url = "https://hc.invalid/ping/edge/fail"'
	assert_equal "$(head -n 1 -- "$work/curl.body")" "smoresnet platform-update.service failed"
}

@test "a host with no ping url pages nothing" {
	export DEPLOY_PING_SECRET=$work/missing.yaml

	run "$page" apps.service
	assert_success
	[[ ! -e $work/curl.args ]]
	assert_output --partial "not paging"
}

@test "an empty ping url pages nothing" {
	printf 'smortress-deploy:\n' >"$DEPLOY_PING_SECRET"

	run "$page" apps.service
	assert_success
	[[ ! -e $work/curl.args ]]
}

@test "a unit with no check key pages nothing" {
	unset DEPLOY_PING_KEY

	run "$page" apps.service
	assert_success
	[[ ! -e $work/curl.args ]]
	assert_output --partial "no DEPLOY_PING_KEY"
}

@test "the unit argument is required" {
	run "$page"
	assert_failure
	assert_output --partial "usage"
}
