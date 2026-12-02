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
    cat >"$stub/systemctl" <<'EOF'
#!/usr/bin/env bash
printf 'systemctl %s\n' "${*}" >>"$STUB_LOG"
EOF
    chmod +x "$stub"/*
    export STUB_LOG=$log STUB_RELEASE=$BATS_TEST_TMPDIR/release
    export PATH=$stub:$PATH
    export SYSEXT_NAME=server SYSEXT_REPO=smores56/homelab-platform
    export SYSEXT_DIR=$BATS_TEST_TMPDIR/ext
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
