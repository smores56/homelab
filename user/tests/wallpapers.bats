#!/usr/bin/env bats
# The wallpaper mirror, with fakes for rclone, tailscale and noctalia. Noctalia
# owns the picker and rotation, so the script only mirrors the served tree and
# nudges a first-seed rotation.
load helpers

setup() {
    [ "$(uname -s)" = Linux ] || skip "the wallpaper mirror is Linux-only"
    script=$dotfiles_root/desktop-linux/.local/bin/wallpapers
    home=$BATS_TEST_TMPDIR/home
    bin=$BATS_TEST_TMPDIR/bin
    log=$BATS_TEST_TMPDIR/log
    noctalia_log=$BATS_TEST_TMPDIR/noctalia.log
    nojq=$BATS_TEST_TMPDIR/nojq
    mkdir -p "$home" "$bin"

    # tailscale serve publishes https://<node>.<tailnet>.ts.net/<path>; the
    # tailnet suffix is machine-specific, so the script reads it from tailscaled.
    cat >"$bin/tailscale" <<'EOF'
#!/bin/sh
[ "$*" = "status --json" ] || exit 1
[ "${FAKE_TS_FAIL:-}" = 1 ] && exit 1
[ "${FAKE_TS_NONAME:-}" = 1 ] && { printf '{"Self":{}}'; exit 0; }
printf '%s' '{"Self":{"DNSName":"smorespro.tail1234.ts.net."}}'
EOF

    cat >"$bin/rclone" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$RCLONE_LOG"
case $1 in
    lsf)
        [ "${FAKE_LSF_FAIL:-}" = 1 ] && exit 1
        [ "${FAKE_LSF_EMPTY:-}" = 1 ] && exit 0
        if [ "${FAKE_LSF_MISSING:-}" = 1 ]; then
            printf 'Standard/\n'
        else
            printf 'Standard/\nUltrawide/\n'
        fi ;;
    sync)
        mkdir -p "$3/Standard" "$3/Ultrawide"
        printf x >"$3/Standard/a.jpg"
        printf y >"$3/Ultrawide/b.png" ;;
esac
EOF

    cat >"$bin/noctalia" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$NOCTALIA_LOG"
EOF
    chmod +x "$bin"/*
}

# wallpapers [args]: run the script with the fakes on PATH. FAKE_* and
# WALLPAPERS_* are read from the test, so a test may set them before the call.
wallpapers() {
    env -i HOME="$home" PATH="${RUN_PATH:-$bin:/usr/bin:/bin}" \
        XDG_STATE_HOME="$home/.local/state" \
        RCLONE_LOG="$log" NOCTALIA_LOG="$noctalia_log" \
        FAKE_LSF_FAIL="${FAKE_LSF_FAIL:-}" \
        FAKE_LSF_EMPTY="${FAKE_LSF_EMPTY:-}" \
        FAKE_LSF_MISSING="${FAKE_LSF_MISSING:-}" \
        FAKE_TS_FAIL="${FAKE_TS_FAIL:-}" FAKE_TS_NONAME="${FAKE_TS_NONAME:-}" \
        WALLPAPERS_RCLONE="$bin/rclone" \
        WALLPAPERS_DEST="${WALLPAPERS_DEST:-}" \
        WALLPAPERS_SOURCE="${WALLPAPERS_SOURCE:-}" \
        sh "$script" "$@"
}

@test "a sync mirrors the served tree into Pictures/Wallpapers" {
    run wallpapers sync
    assert_success
    assert [ -f "$home/Pictures/Wallpapers/Standard/a.jpg" ]
    assert [ -f "$home/Pictures/Wallpapers/Ultrawide/b.png" ]
    run grep -q '^sync ' "$log"
    assert_success
}

@test "the sync reads the served URL for the resolved tailnet" {
    run wallpapers sync
    assert_success
    run cat "$log"
    assert_output --partial ":http,url='https://smortress.tail1234.ts.net/wallpapers/':"
}

# The served tree is device-authenticated, so the sync carries no credential.
@test "the sync carries no credential" {
    run wallpapers sync
    assert_success
    assert [ -s "$log" ]
    run grep -E 'key_file|known_hosts|ssh=|user=' "$log"
    assert_failure
}

@test "WALLPAPERS_SOURCE overrides the served URL" {
    WALLPAPERS_DEST=$home/Pictures/Wallpapers2
    WALLPAPERS_SOURCE=https://cache.example.test/wallpapers/
    run wallpapers sync
    assert_success
    run cat "$log"
    assert_output --partial ":http,url='https://cache.example.test/wallpapers/':"
}

@test "a host:path source is refused" {
    WALLPAPERS_DEST=$home/Pictures/Wallpapers3
    WALLPAPERS_SOURCE=smortress:/srv/wallpapers/
    run wallpapers sync
    assert_failure
}

@test "an unreadable tailscale status fails the sync" {
    FAKE_TS_FAIL=1
    WALLPAPERS_DEST=$home/Pictures/Wallpapers4
    run --separate-stderr wallpapers sync
    assert_failure
    assert_stderr --partial 'cannot read the tailnet name'
}

@test "a node without a MagicDNS name fails the sync" {
    FAKE_TS_NONAME=1
    WALLPAPERS_DEST=$home/Pictures/Wallpapers5
    run wallpapers sync
    assert_failure
}

# jq does the parse, so a host without it must hear that, not "cannot read the
# tailnet name". The PATH carries only what the run needs up to the parse, so
# nothing else can be the missing command.
@test "a missing jq fails the sync and is not blamed on tailscaled" {
    mkdir -p "$nojq"
    for tool in sh mkdir flock; do
        ln -sf "$(command -v "$tool")" "$nojq/$tool"
    done
    ln -sf "$bin/tailscale" "$bin/rclone" "$nojq/"
    RUN_PATH=$nojq
    WALLPAPERS_DEST=$home/Pictures/Wallpapers6
    run --separate-stderr wallpapers sync
    assert_failure
    assert_stderr --partial 'jq is required'
    refute_stderr --partial 'cannot read the tailnet name'
}

# The probe runs before the sync, so an unreachable host never empties the mirror.
@test "an unreachable source keeps the mirrored set" {
    mkdir -p "$home/Pictures/Wallpapers"
    printf keep >"$home/Pictures/Wallpapers/old.jpg"
    FAKE_LSF_FAIL=1
    run --separate-stderr wallpapers sync
    assert_failure
    assert_stderr --partial 'keeping the mirrored set'
    assert [ -f "$home/Pictures/Wallpapers/old.jpg" ]
    run test -e "$noctalia_log"
    assert_failure
}

# An exposed tree with no entries is a bad mount, not an instruction to delete
# the local mirror.
@test "an empty source listing keeps the mirrored set" {
    mkdir -p "$home/Pictures/Wallpapers"
    printf keep >"$home/Pictures/Wallpapers/old.jpg"
    FAKE_LSF_EMPTY=1
    run --separate-stderr wallpapers sync
    assert_failure
    assert_stderr --partial 'source listing is empty'
    assert [ -f "$home/Pictures/Wallpapers/old.jpg" ]
}

# Noctalia points one monitor at each aspect folder, so a tree missing one would
# leave that monitor with a deleted folder and no candidates.
@test "a source missing an aspect keeps the mirrored set" {
    mkdir -p "$home/Pictures/Wallpapers/Ultrawide"
    printf keep >"$home/Pictures/Wallpapers/Ultrawide/old.png"
    FAKE_LSF_MISSING=1
    run --separate-stderr wallpapers sync
    assert_failure
    assert_stderr --partial 'source is missing Ultrawide/'
    assert [ -f "$home/Pictures/Wallpapers/Ultrawide/old.png" ]
}

# Noctalia's startup rotation can run against the empty folder and then wait a
# whole interval; the first sync makes it retry.
@test "a first successful sync nudges Noctalia" {
    run wallpapers sync
    assert_success
    run cat "$noctalia_log"
    assert_output --partial 'msg wallpaper-random'
}

@test "a sync over an existing mirror does not nudge Noctalia" {
    run wallpapers sync
    assert_success
    : >"$noctalia_log"
    run wallpapers sync
    assert_success
    run cat "$noctalia_log"
    assert_output ''
}

@test "a run while another holds the lock skips" {
    mkdir -p "$home/.local/state/wallpapers"
    exec 8>"$home/.local/state/wallpapers/lock"
    flock 8
    run --separate-stderr wallpapers sync
    assert_success
    assert_stderr --partial 'another run holds'
    exec 8>&-
}
