#!/usr/bin/env bats
# bats file_tags=deploy
# The laptop's sysext updater (SDLC #1234, T4). One release asset is the
# runtime plane: the sha256 published beside it decides whether the host already
# has that plane, the pre-check refuses a release built for another stream, and
# systemd-sysext verifies the verity signature at merge. The previous image stays
# beside the new one as the operator's rollback; a merge that reports success is
# read back once so an extension systemd ignored cannot report success.
#
# Only the laptop still carries an extension, and its payload is files only: the
# updater has no unit start pass, no Quadlet digest diff, no retire list, no
# apply hook and no image baseline.
#
#   bats infra/scripts/tests/sysext-update.bats
load ../../../tests/helpers

updater=infra/scripts/sysext-update.sh

setup() {
    stub=$BATS_TEST_TMPDIR/stub
    install -d "$stub" "$BATS_TEST_TMPDIR/ext" "$BATS_TEST_TMPDIR/release" \
        "$BATS_TEST_TMPDIR/shadow" "$BATS_TEST_TMPDIR/plane/usr/lib/extension-release.d"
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
    # The fetch pre-check mounts the downloaded DDI read-only and reads its
    # extension-release.
    cat >"$stub/systemd-dissect" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-dissect %s\n' "${*}" >>"$STUB_LOG"
dir=${@: -1}
install -d "$dir/usr/lib/extension-release.d"
cp -- "$STUB_DISSECT_RELEASE" \
    "$dir/usr/lib/extension-release.d/extension-release.${SYSEXT_NAME:-laptop}"
EOF
    cat >"$stub/umount" <<'EOF'
#!/usr/bin/env bash
printf 'umount %s\n' "${*}" >>"$STUB_LOG"
[[ -d ${1:-} ]] && find "$1" -mindepth 1 -delete
exit 0
EOF
    chmod +x "$stub"/*
    unset STUB_MERGE_RC
    export STUB_LOG=$log STUB_RELEASE=$BATS_TEST_TMPDIR/release
    export PATH=$stub:$PATH
    export SYSEXT_NAME=laptop SYSEXT_REPO=smores56/homelab
    export SYSEXT_DIR=$BATS_TEST_TMPDIR/ext
    export SYSEXT_SHADOW_DIRS=$BATS_TEST_TMPDIR/shadow
    export SYSEXT_PLANE_ROOT=$BATS_TEST_TMPDIR/plane
    plane_release=$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d/extension-release.laptop
    host_release "$BATS_TEST_TMPDIR/host-release"
    cp -- "$BATS_TEST_TMPDIR/host-release" "$plane_release"
    export STUB_DISSECT_RELEASE=$BATS_TEST_TMPDIR/host-release
}

# host_release <file>: the extension-release the updater's pre-check matches
# against /etc/os-release. Both fields come from the host, so the fixture is the
# host's own stream on a Fedora box and on the Ubuntu CI runner alike.
host_release() {
    local id version
    id=$(. /etc/os-release && printf '%s' "${ID:-}")
    version=$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")
    printf 'ID=%s\nVERSION_ID=%s\n' "$id" "$version" >"$1"
}

publish() {
    printf 'extension %s\n' "$1" >"$BATS_TEST_TMPDIR/release/laptop.sysext.raw"
    (cd "$BATS_TEST_TMPDIR/release" &&
        sha256sum laptop.sysext.raw >laptop.sysext.raw.sha256)
}

@test "a host already at the published digest merges nothing" {
    publish one
    install -m 0644 "$STUB_RELEASE/laptop.sysext.raw" \
        "$SYSEXT_DIR/laptop.sysext.raw"

    run "$updater"
    assert_success
    assert_output --partial 'already at'
    refute grep -q '^systemd-sysext' "$log"
}

@test "every merge is forced and admits only a signed extension" {
    publish one
    run "$updater"
    assert_success
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
    refute grep -qxF 'systemd-sysext refresh --image-policy=root=signed' "$log"
}

@test "a shadow copy in a search directory is refused before fetching" {
    publish one
    printf 'stale' >"$BATS_TEST_TMPDIR/shadow/laptop.sysext.raw"

    run "$updater"
    assert_failure
    assert_output --partial 'shadows'
    refute grep -q '^curl' "$log"
}

@test "a published extension is installed and merged" {
    publish two
    sha=$(sha256sum "$STUB_RELEASE/laptop.sysext.raw" | cut -d' ' -f1)

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/laptop.sysext.raw")" 'extension two'
    assert_output --partial "merged $sha"
    grep -qF 'releases/download/sysext-laptop-latest/laptop.sysext.raw' "$log"
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
}

@test "the previous extension is kept beside the new one" {
    publish one
    install -m 0644 "$STUB_RELEASE/laptop.sysext.raw" \
        "$SYSEXT_DIR/laptop.sysext.raw"
    publish two

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/laptop.sysext.raw")" 'extension two'
    assert_equal "$(cat "$SYSEXT_DIR/laptop.sysext.raw.prev")" 'extension one'
}

@test "a checksum that does not match installs nothing" {
    publish three
    printf '%s  laptop.sysext.raw\n' \
        '0000000000000000000000000000000000000000000000000000000000000000' \
        >"$STUB_RELEASE/laptop.sysext.raw.sha256"

    run "$updater"
    assert_failure
    assert [ ! -e "$SYSEXT_DIR/laptop.sysext.raw" ]
    refute grep -q '^systemd-sysext' "$log"
}

@test "a merge that fails leaves the installed image for the operator" {
    publish four
    export STUB_MERGE_RC=1

    run "$updater"
    assert_failure
    assert_equal "$(cat "$SYSEXT_DIR/laptop.sysext.raw")" 'extension four'
}

@test "an unpublished release fails without touching the extension directory" {
    run "$updater"
    assert_failure
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
}

# The package sysext ships files only: no unit pass, digest diff, retire list,
# apply hook or image baseline remains in the updater.
@test "the updater starts no unit and runs no apply hook" {
    run bash -c 'grep -vE "^[[:space:]]*#" "$1" | grep -qE "systemctl|SYSEXT_(APPLY|BASELINE|RETIRE|UNITS|QUADLET)|daemon-reload"' _ "$updater"
    assert_failure
}

@test "a release built for another stream is refused before .prev moves" {
    publish one
    printf 'old\n' >"$SYSEXT_DIR/laptop.sysext.raw"
    printf 'ID=fedora\nVERSION_ID=99\n' >"$BATS_TEST_TMPDIR/other-release"
    export STUB_DISSECT_RELEASE=$BATS_TEST_TMPDIR/other-release

    run "$updater"
    assert_failure
    assert_output --partial 'release-moved'
    assert_equal "$(cat "$SYSEXT_DIR/laptop.sysext.raw")" old
    refute [ -e "$SYSEXT_DIR/laptop.sysext.raw.prev" ]
}

@test "a merge that lands no release file fails the run" {
    publish one
    printf 'old\n' >"$SYSEXT_DIR/laptop.sysext.raw"
    rm -f "$plane_release"

    run "$updater"
    assert_failure
    assert_output --partial 'the merge did not land'
    assert [ -e "$SYSEXT_DIR/laptop.sysext.raw.prev" ]
}

@test "a merge that leaves another version fails the run" {
    publish one
    printf 'old\n' >"$SYSEXT_DIR/laptop.sysext.raw"
    printf 'ID=%s\nVERSION_ID=44\n' \
        "$(. /etc/os-release && printf '%s' "${ID:-}")" >"$plane_release"

    run "$updater"
    assert_failure
    assert_output --partial "the merged plane is version '44'"
}

# The boot unit runs before timers.target, so it merges what is on disk and
# fetches nothing: a download here would hold every timer behind the network.
@test "the boot path refreshes what is on disk and downloads nothing" {
    printf 'installed\n' >"$SYSEXT_DIR/laptop.sysext.raw"

    run "$updater" --boot
    assert_success
    assert_output --partial "boot: refreshed $SYSEXT_DIR/laptop.sysext.raw"
    refute grep -q '^curl' "$log"
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
    assert_equal "$(cat "$SYSEXT_DIR/laptop.sysext.raw")" installed
}

# A laptop with no extension yet is the normal first state: refresh over nothing
# succeeds and there is no plane to read back.
@test "the boot path with nothing to merge does not probe a plane" {
    rm -f "$plane_release"

    run "$updater" --boot
    assert_success
    assert_output --partial 'boot: refreshed'
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
}

@test "an unknown mode fails before applying anything" {
    run "$updater" --nope
    assert_failure 2
    assert_output --partial 'usage:'
    refute grep -q '^curl' "$log"
    refute grep -q '^systemd-sysext' "$log"
}
