# shellcheck shell=bash
# The shared half of the apps sync suites (SDLC #1159): the three fakes, the
# tenant tarball the fake curl serves, the per-test host paths, and the drivers
# the three files read.
#
# Sourced through `load ./apps-sync-lib` after `load ../helpers`; bats sources it
# again for every test, so this file only defines functions and the constants
# they read, and touches no host path of its own. Nothing here needs root, a
# network or systemd: every host location the program writes is redirected into
# $BATS_TEST_TMPDIR, and rendering runs the real scripts/apps-schema.py.
# shellcheck disable=SC2154,SC2034

apps=scripts/deploy-apps.sh
schema=scripts/apps-schema.py
# The commit the marker already records, and the tip this run lands.
previous=1111111111111111111111111111111111111111
tip=2222222222222222222222222222222222222222
digest=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
tip_url=https://api.invalid/repos/smores56/homelab-apps/commits/main
tarball_url=https://codeload.invalid/smores56/homelab-apps/tar.gz
apps_sync_bin=$BATS_FILE_TMPDIR/bin
apps_sync_tarball=$BATS_FILE_TMPDIR/homelab-apps.tar.gz
apps_sync_tarball_previous=$BATS_FILE_TMPDIR/homelab-apps-previous.tar.gz

apps_sync_setup_file() {
	local stage
	stage=$BATS_FILE_TMPDIR/stage
	mkdir -p "$apps_sync_bin" "$stage/homelab-apps-$tip/apps/alpha" \
		"$stage/homelab-apps-$tip/apps/beta" \
		"$stage/homelab-apps-$previous/apps/alpha" \
		"$stage/homelab-apps-$previous/apps/beta"
	write_tenant_tree "$stage/homelab-apps-$tip"
	write_tenant_tree "$stage/homelab-apps-$previous"
	# The fetch is one tarball with one top-level directory, which is the shape
	# codeload answers with; the program refuses anything else. The previous
	# commit's tree is what a revert converges to, so it is a real second tarball.
	tar -czf "$apps_sync_tarball" -C "$stage" "homelab-apps-$tip"
	tar -czf "$apps_sync_tarball_previous" -C "$stage" "homelab-apps-$previous"
	install_fake_curl
	install_fake_tenant_ctl
	install_fake_systemctl
	install_fake_probe
}

apps_sync_setup() {
	[[ -x $apps ]] || fail "$apps is missing or not executable"
	[[ -r $schema ]] || fail "$schema is missing"
	for tool in jq tar; do
		command -v "$tool" >/dev/null || fail "$tool is required"
	done
	export DEPLOY_RUN_DIR=$BATS_TEST_TMPDIR/run
	export DEPLOY_LOCK_WAIT=5
	export DEPLOY_WORK_DIR=$BATS_TEST_TMPDIR/run/work
	export DEPLOY_UNIT_DIR=$BATS_TEST_TMPDIR/units
	export DEPLOY_PLAN_FILE=$BATS_TEST_TMPDIR/var/apps/plan.json
	export DEPLOY_MARKER=$BATS_TEST_TMPDIR/var/apps/commit
	export DEPLOY_APPS_TIP_URL=$tip_url
	export DEPLOY_APPS_TARBALL_URL=$tarball_url
	export DEPLOY_CURL_BIN=$apps_sync_bin/curl
	export DEPLOY_USER_CTL=$apps_sync_bin/tenant-ctl
	export DEPLOY_SYSTEM_CTL=$apps_sync_bin/systemctl
	export DEPLOY_SCHEMA_BIN=$repo_root/$schema
	export FAKE_TIP=$tip
	export FAKE_TIP_URL=$tip_url
	export FAKE_TARBALL=$apps_sync_tarball
	export FAKE_TARBALL_PREVIOUS=$apps_sync_tarball_previous
	export FAKE_PREVIOUS=$previous
	export FAKE_NOTIFY_BODY=$BATS_TEST_TMPDIR/notify-body
	: >"$FAKE_NOTIFY_BODY"
	export FAKE_CURL_LOG=$BATS_TEST_TMPDIR/curl.log
	export TENANT_CTL_LOG=$BATS_TEST_TMPDIR/tenant.log
	export SYSTEM_CTL_LOG=$BATS_TEST_TMPDIR/systemctl.log
	export PODMAN_LOG=$BATS_TEST_TMPDIR/podman.log
	export FAKE_SECRET_STORE=$BATS_TEST_TMPDIR/secrets
	export DEPLOY_TENANT_CMD=$apps_sync_bin/tenant-ctl
	export DEPLOY_PROBE_CMD=$apps_sync_bin/probe
	export DEPLOY_AGE_KEY=$BATS_TEST_TMPDIR/age.txt
	export DEPLOY_PING_SECRET=$BATS_TEST_TMPDIR/notifications.yaml
	printf 'smortress-deploy: https://notify.invalid/smortress-deploy\n' >"$DEPLOY_PING_SECRET"
	mkdir -p "$FAKE_SECRET_STORE"
	printf 'AGE-SECRET-KEY-1\n' >"$DEPLOY_AGE_KEY"
	unset FAKE_RESTART_EXIT FAKE_INGRESS_EXIT FAKE_DISABLE_EXIT FAKE_SOPS_JSON FAKE_PROBE_FAIL
	mkdir -p "$DEPLOY_UNIT_DIR"
	reset_logs
}

# write_tenant_tree <tree>: two apps, one of each egress class, so a render
# produces both a container set and the internal network -- the same fixture
# shape the renderer's own suite uses.
write_tenant_tree() {
	cat >"$1/apps/alpha/app.toml" <<EOF
image = "ghcr.io/example/alpha:latest"
port = 8080
egress = "none"
EOF
	cat >"$1/apps/beta/app.toml" <<EOF
image = "ghcr.io/example/beta:latest"
port = 9090
egress = "internet"
EOF
}

# --- the fakes ---------------------------------------------------------------
# `curl` answers the tip's JSON, serves the commit's tarball when the call names
# an --output, and records the notification the converge posts when it reverts.
# Any other URL is a fetch this suite never meant to make.
install_fake_curl() {
	cat >"$apps_sync_bin/curl" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${FAKE_CURL_LOG:?}"
out=
url=
config=0
body=''
while (($#)); do
    case $1 in
        -o | --output)
            out=$2
            shift 2
            ;;
        -H | --header | --max-time)
            shift 2
            ;;
        --data-binary)
            body=${2#@}
            shift 2
            ;;
        --config)
            config=1
            shift
            [[ ${1:-} == - ]] && shift
            ;;
        -*)
            shift
            ;;
        *)
            url=$1
            shift
            ;;
    esac
done
if ((config)); then
    printf '%s\n' "$(cat)" >>"${FAKE_CURL_LOG:?}"
    [[ -n $body && -r $body && -n ${FAKE_NOTIFY_BODY:-} ]] && cp -- "$body" "$FAKE_NOTIFY_BODY"
    exit 0
fi
if [[ -n $out ]]; then
    if [[ -n ${FAKE_TARBALL_PREVIOUS:-} && ${url:-} == */"${FAKE_PREVIOUS:?}" ]]; then
        cp -- "$FAKE_TARBALL_PREVIOUS" "$out"
    else
        cp -- "${FAKE_TARBALL:?}" "$out"
    fi
    exit 0
fi
if [[ ${url:-} == "$FAKE_TIP_URL" ]]; then
    printf '{"sha":"%s"}\n' "${FAKE_TIP:?}"
    exit "${FAKE_CURL_EXIT:-0}"
fi
printf 'fake-curl: no answer for %s\n' "${url:-<none>}" >&2
exit 22
EOF
	chmod 0755 "$apps_sync_bin/curl"
}

# `tenant-ctl` stands in for
# `runuser -u apps -- env ... systemctl --user` and for the tenant's podman:
# manager calls are logged to one file and podman calls to another, and a
# `restart` or `disable` can be made to fail so a crash is provable.
install_fake_tenant_ctl() {
	cat >"$apps_sync_bin/tenant-ctl" <<'EOF'
#!/usr/bin/env bash
if [[ ${1:-} == mkdir ]]; then
    mkdir -p -- "${2:?}"
    exit 0
fi
if [[ ${1:-} == write ]]; then
    cat >"${2:?}"
    exit 0
fi
if [[ ${1:-} == podman ]]; then
    shift
    printf '%s\n' "$*" >>"${PODMAN_LOG:?}"
    case ${1:-}:${2:-} in
        secret:create)
            cat >"${FAKE_SECRET_STORE:?}/${4:?}"
            ;;
        secret:rm)
            rm -f -- "${FAKE_SECRET_STORE:?}/${3:-}"
            ;;
        secret:ls)
            ls -1 "${FAKE_SECRET_STORE:?}" 2>/dev/null || true
            ;;
    esac
    exit 0
fi
printf '%s\n' "$*" >>"${TENANT_CTL_LOG:?}"
if [[ ${1:-} == restart && -n ${FAKE_RESTART_EXIT:-} ]]; then
    exit "$FAKE_RESTART_EXIT"
fi
if [[ ${1:-} == disable && -n ${FAKE_DISABLE_EXIT:-} ]]; then
    exit "$FAKE_DISABLE_EXIT"
fi
exit 0
EOF
	chmod 0755 "$apps_sync_bin/tenant-ctl"
}

install_fake_systemctl() {
	cat >"$apps_sync_bin/systemctl" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${SYSTEM_CTL_LOG:?}"
if [[ -n ${FAKE_INGRESS_EXIT:-} ]]; then
    exit "$FAKE_INGRESS_EXIT"
fi
exit 0
EOF
	chmod 0755 "$apps_sync_bin/systemctl"
}

# `probe` stands in for the /dev/tcp connect: healthy unless the test says not.
install_fake_probe() {
	cat >"$apps_sync_bin/probe" <<'EOF'
#!/usr/bin/env bash
[[ -n ${FAKE_PROBE_FAIL:-} ]] && exit 1
exit 0
EOF
	chmod 0755 "$apps_sync_bin/probe"
}

# --- drivers and readers -----------------------------------------------------
reset_logs() {
	: >"$FAKE_CURL_LOG"
	: >"$TENANT_CTL_LOG"
	: >"$SYSTEM_CTL_LOG"
	: >"$PODMAN_LOG"
}

sync_run() { run "$apps" sync; }

tenant_calls() { cat -- "$TENANT_CTL_LOG"; }

system_calls() { cat -- "$SYSTEM_CTL_LOG"; }

marker_value() { cat -- "$DEPLOY_MARKER" 2>/dev/null || true; }

set_marker() { # <sha>: the commit this host last converged to
	mkdir -p "$(dirname -- "$DEPLOY_MARKER")"
	printf '%s\n' "$1" >"$DEPLOY_MARKER"
}

# plant_unit <dir> <file> [<first line>]: a unit already on the host. Without
# the rendered marker it is a file this platform did not write.
plant_unit() {
	mkdir -p "$1"
	if [[ -n ${3:-} ]]; then
		printf '%s\n' "$3" >"$1/$2"
	else
		printf '[Unit]\nDescription=operator unit\n' >"$1/$2"
	fi
}

plan_apps() { jq -r '.apps | keys | join(",")' "$DEPLOY_PLAN_FILE"; }
