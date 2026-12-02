#!/usr/bin/env bats
# bats file_tags=deploy
# The sysext updater (SDLC #1234, T4): one release asset is the runtime plane.
#
# The host trusts the sha256 published beside the image, installs it atomically,
# and lets systemd-sysext verify the verity signature at merge. A merge that
# fails pages and leaves the previous image beside the new one; nothing probes
# the plane afterwards, because a boot that is unprepared is the safe failure and
# a half-swapped one is not.
#
#   bats tests/deploy/sysext-update.bats
load ../helpers

updater=scripts/sysext-update.sh

setup() {
    stub=$BATS_TEST_TMPDIR/stub
    install -d "$stub" "$BATS_TEST_TMPDIR/ext" "$BATS_TEST_TMPDIR/release"
    install -d "$BATS_TEST_TMPDIR/state"/{enabled,active,fail,verifyfail}
    log=$BATS_TEST_TMPDIR/calls
    : >"$log"
    # curl serves the release directory by path, so a test says what was
    # published and the updater sees a normal fetch.
    cat >"$stub/curl" <<'EOF'
#!/usr/bin/env bash
printf 'curl %s\n' "${*}" >>"$STUB_LOG"
out='' url=''
while (($#)); do
    case $1 in
        -o)
            out=$2
            shift 2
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
file=${url##*/}
[[ -f $STUB_RELEASE/$file ]] || exit 22
cp "$STUB_RELEASE/$file" "$out"
EOF
    cat >"$stub/systemd-sysext" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-sysext %s\n' "${*}" >>"$STUB_LOG"
exit "${STUB_MERGE_RC:-0}"
EOF
    # systemd state is a directory per answer: a file named for the unit is that
    # answer. Nothing else is enabled, running, or broken.
    cat >"$stub/systemctl" <<'EOF'
#!/usr/bin/env bash
printf 'systemctl %s\n' "${*}" >>"$STUB_LOG"
verb=$1
shift
while (($#)) && [[ $1 == -* ]]; do
    shift
done
case $verb in
    is-enabled) [[ -e $STUB_UNIT_STATE/enabled/${1:-} ]] ;;
    is-active) [[ -e $STUB_UNIT_STATE/active/${1:-} ]] ;;
    start) [[ ! -e $STUB_UNIT_STATE/fail/${1:-} ]] ;;
    *) exit 0 ;;
esac
EOF
    # systemd-analyze parses a unit the way PID 1 would; a file named for the
    # unit is a unit that does not verify, and nothing else does.
    cat >"$stub/systemd-analyze" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-analyze %s\n' "${*}" >>"$STUB_LOG"
[[ $1 == verify ]] || exit 0
shift
for unit; do [[ -e $STUB_UNIT_STATE/verifyfail/$unit ]] && exit 1; done
exit 0
EOF
    chmod +x "$stub"/*
    export STUB_LOG=$log STUB_RELEASE=$BATS_TEST_TMPDIR/release
    export STUB_UNIT_STATE=$BATS_TEST_TMPDIR/state
    export PATH=$stub:$PATH
    export SYSEXT_NAME=server SYSEXT_REPO=smores56/homelab-platform
    export SYSEXT_DIR=$BATS_TEST_TMPDIR/ext
    # The merged manifest inside the extension; a test that names no units
    # leaves it absent, which is what a host whose extension ships none sees.
    export SYSEXT_UNITS_FILE=$BATS_TEST_TMPDIR/units.txt
}

# ships <unit>...: the extension's manifest lists these units.
ships() {
    printf '%s\n' "$@" >"$SYSEXT_UNITS_FILE"
}

# state <enabled|active|fail|verifyfail> <unit>...: what the stubbed systemd
# answers.
state() {
    local dir=$1 unit
    shift
    for unit; do : >"$STUB_UNIT_STATE/$dir/$unit"; done
}

publish() {
    printf 'extension %s\n' "$1" >"$BATS_TEST_TMPDIR/release/server.sysext.raw"
    (cd "$BATS_TEST_TMPDIR/release" &&
        sha256sum server.sysext.raw >server.sysext.raw.sha256)
}

@test "a host already at the published digest does nothing" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"

    run "$updater"
    assert_success
    assert_output --partial 'already'
    refute grep -q 'systemd-sysext' "$log"
}

@test "both hosts merge only what they can vouch for, at boot and on a timer" {
    local host
    for host in server edge; do
        run grep -qF 'refresh --image-policy=root=verity+signed' \
            "hosts/$host/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf"
        assert_success
    done
    run grep -qF 'refresh --image-policy=root=verity+signed' "$updater"
    assert_success
}

@test "a published extension is installed, merged and reloaded" {
    publish two

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw")" 'extension two'
    grep -qF 'releases/download/sysext-server-latest/server.sysext.raw' "$log"
    grep -qxF 'systemd-sysext refresh --image-policy=root=verity+signed' "$log"
    grep -qxF 'systemctl daemon-reload' "$log"
}

@test "the previous extension is kept beside the new one" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw.prev")" 'extension one'
}

@test "a checksum that does not match the image installs nothing" {
    publish three
    printf '%s  server.sysext.raw\n' \
        '0000000000000000000000000000000000000000000000000000000000000000' \
        >"$BATS_TEST_TMPDIR/release/server.sysext.raw.sha256"

    run "$updater"
    assert_failure
    assert [ ! -e "$SYSEXT_DIR/server.sysext.raw" ]
    refute grep -q 'systemd-sysext' "$log"
}

@test "a merge that fails still leaves the image for the operator" {
    publish four
    export STUB_MERGE_RC=1
    run "$updater"
    assert_failure
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    refute grep -qxF 'systemctl daemon-reload' "$log"
}

@test "an unpublished release fails without touching the extension directory" {
    run "$updater"
    assert_failure
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
}

@test "an extension that ships no unit manifest is merged without starting anything" {
    publish two

    run "$updater"
    assert_success
    grep -qxF 'systemctl daemon-reload' "$log"
    assert_output --partial 'nothing to start'
    refute grep -q 'systemd-analyze' "$log"
    refute grep -q 'systemctl is-enabled' "$log"
    refute grep -q 'systemctl start' "$log"
}

@test "a unit the extension ships and the image enabled is started after the reload" {
    publish two
    ships smortress-prune.timer
    state enabled smortress-prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl is-enabled --quiet smortress-prune.timer' "$log"
    grep -qxF 'systemctl is-active --quiet smortress-prune.timer' "$log"
    grep -qxF 'systemctl start smortress-prune.timer' "$log"
    # The unit has to be visible before it is started, so the reload comes first.
    assert [ "$(grep -nxF 'systemctl daemon-reload' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start smortress-prune.timer' "$log" | cut -d: -f1)" ]
    assert_output --partial 'units: 1 started, 0 failed'
}

@test "an active unit is not restarted and a unit the image did not enable is not started" {
    publish two
    ships smortress-dump.timer smortress-fresh.service
    state enabled smortress-dump.timer
    state active smortress-dump.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl is-enabled --quiet smortress-fresh.service' "$log"
    refute grep -q 'systemctl is-active --quiet smortress-fresh.service' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'units: 0 started, 0 failed'
}

@test "a unit that will not start is reported and does not stop the others" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships smortress-broken.timer smortress-fine.timer
    state enabled smortress-broken.timer smortress-fine.timer
    state fail smortress-broken.timer

    run "$updater"
    # The merge verified, so the run fails to page and rolls nothing back: the
    # plane is in place and the operator has the previous image in hand.
    assert_failure
    assert_output --partial 'smortress-broken.timer'
    grep -qxF 'systemctl start smortress-fine.timer' "$log"
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
    assert_output --partial 'units: 1 started, 1 failed'
}

@test "a listed unit is verified before the reload starts it" {
    publish two
    ships smortress-prune.timer
    state enabled smortress-prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemd-analyze verify smortress-prune.timer' "$log"
    assert [ "$(grep -nxF 'systemd-analyze verify smortress-prune.timer' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start smortress-prune.timer' "$log" | cut -d: -f1)" ]
}

@test "a unit that does not verify pages and starts none of the listed units" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships smortress-a.timer smortress-b.timer
    state enabled smortress-a.timer smortress-b.timer
    state verifyfail smortress-b.timer

    run "$updater"
    # `a` verifies, `b` does not: the check is on the whole list before the
    # first start, so `a` is not started on the strength of its own result.
    assert_failure
    grep -qxF 'systemd-analyze verify smortress-a.timer' "$log"
    grep -qxF 'systemd-analyze verify smortress-b.timer' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'smortress-b.timer does not verify'
    assert_output --partial 'starting none of them'
    # Validated and paged, not rolled back: the merge and the previous image
    # stay exactly where the run left them.
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

@test "a Quadlet row is skipped with the reason instead of being verified" {
    publish two
    ships smortress-immich.container

    run "$updater"
    assert_success
    assert_output --partial 'smortress-immich.container is a Quadlet'
    refute grep -q 'systemd-analyze' "$log"
    assert_output --partial 'units: 0 started, 0 failed'
}
