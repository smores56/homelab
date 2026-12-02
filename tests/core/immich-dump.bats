#!/usr/bin/env bats
# bats file_tags=core
# The Immich database dump (#1240, T1): the exec argv it runs, the guards that
# must refuse instead of writing a restore point nobody can read, and the file
# the success path leaves behind.
#
# The script's guards read two absolute dataset paths (/var/lib/immich/postgres,
# /var/lib/immich/dumps) because a dataset's mountpoint is host state, so every
# case runs it in a user and mount namespace whose /var/lib is a fresh tmpfs:
# the dataset paths exist there and this machine is untouched. The scratch dumps
# tree is bind-mounted at the dataset path, so what the script wrote can be read
# back afterwards and the directory is a real mount; a case that wants it
# refused simply leaves the mount out and the real `mountpoint` says so. Only
# podman and `timeout` are stubs, and both only record what they were asked; the
# `stat` that reports the file's size in the summary line is the real one.
#
#   bats tests/core/immich-dump.bats
load ../helpers

script=hosts/server/scripts/immich-dump.sh
unit=hosts/server/units/systemd/smortress-immich-dump.service

# A host that refuses a user and mount namespace cannot run the dump itself;
# the probe is one fork at load time, and the cases that need it skip by name.
if unshare -rm sh -c 'mount -t tmpfs tmpfs /var/lib' 2>/dev/null; then
    no_sandbox=''
else
    no_sandbox='this host has no unprivileged user and mount namespaces'
fi

setup() {
    [ -r "$script" ]
    work=$BATS_TEST_TMPDIR
    bin=$work/bin
    dumps=$work/dumps
    podman_log=$work/podman.log
    timeout_log=$work/timeout.log
    stream=$work/stream
    # A failed run leaves yesterday's file intact, so the tree starts out as one
    # that already holds a dump; the directory's mode is loose on purpose, so a
    # case can see the script tighten it rather than read its own fixture back.
    install -d -m 0755 "$bin" "$dumps"
    : >"$podman_log"
    : >"$timeout_log"
    printf 'PGDMP fake custom-format archive payload\n' >"$stream"
    # The scenario a case varies: the dataset directory, the mount, and how the
    # two stubs answer.
    pgdir=1
    bind=1
    exists_rc=0
    exec_rc=0
    install_stubs
}

# The two binaries the script calls and the suite must not run for real.
install_stubs() {
    cat >"$bin/podman" <<'STUB'
#!/bin/sh
# Logs one tab-separated line per call -- the argv, exactly -- answers the
# existence probe from the case, and streams the fixture as pg_dump's stdout.
{ printf 'argv'; printf '\t%s' "$@"; printf '\n'; } >>"$PODMAN_LOG"
case $1 in
    container)
        [ "${2:-}" = exists ] || exit 64
        exit "${PODMAN_EXISTS_RC:-0}"
        ;;
    exec)
        cat "$PG_DUMP_STREAM" || exit 66
        exit "${PODMAN_EXEC_RC:-0}"
        ;;
esac
exit 64
STUB
    cat >"$bin/timeout" <<'STUB'
#!/bin/sh
# The per-attempt deadline, recorded rather than waited out. The rest of the
# argv is what the script would have run under it.
{ printf 'argv'; printf '\t%s' "$@"; printf '\n'; } >>"$TIMEOUT_LOG"
shift
exec "$@"
STUB
    chmod 0755 "$bin/podman" "$bin/timeout"
}

# run_dump [<VAR=value>...]: the script under the unit's own umask, in the
# namespace. `pgdir` decides whether the postgres dataset is there, `bind`
# whether the dumps tree is mounted; extra arguments are environment for the
# script itself. `rc` and `out` are what the cases assert on.
run_dump() {
    [ -z "$no_sandbox" ] || skip "$no_sandbox"
    rc=0
    out=$(unshare -rm env PATH="$bin:$PATH" \
        PODMAN_LOG="$podman_log" TIMEOUT_LOG="$timeout_log" \
        PG_DUMP_STREAM="$stream" PODMAN_EXISTS_RC="$exists_rc" \
        PODMAN_EXEC_RC="$exec_rc" PGDIR="$pgdir" BIND="$bind" \
        DUMP_SRC="$dumps" SCRIPT="$script" "$@" \
        sh -c '
            mount -t tmpfs tmpfs /var/lib || exit 90
            mkdir -p /var/lib/immich/dumps || exit 91
            [ "$PGDIR" = 0 ] || mkdir -p /var/lib/immich/postgres || exit 91
            if [ "$BIND" = 1 ]; then
                mount --bind "$DUMP_SRC" /var/lib/immich/dumps || exit 92
            fi
            umask 0077
            exec bash "$SCRIPT"
        ' 2>&1) || rc=$?
}

@test "the dump is pg_dump -Fc --no-owner -U immich immich in the postgres container" {
    run_dump
    assert_equal "$rc" 0
    run cat -- "$podman_log"
    assert_line --index 0 "$(printf 'argv\tcontainer\texists\tsmortress-immich-postgres')"
    assert_line --index 1 "$(printf 'argv\texec\tsmortress-immich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich')"
}

@test "the dump runs under the script's 1740 s per-attempt deadline" {
    run_dump
    assert_equal "$rc" 0
    run cat -- "$timeout_log"
    assert_line --index 0 "$(printf 'argv\t1740\tpodman\texec\tsmortress-immich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich')"
}

@test "PODMAN_BIN names the binary and IMMICH_DUMP_DIR the output" {
    run_dump PODMAN_BIN="$bin/podman" IMMICH_DUMP_DIR="$work/elsewhere" \
        IMMICH_PG_CONTAINER=immich-pg-other
    assert_equal "$rc" 0
    run cat -- "$timeout_log"
    assert_line --index 0 "$(printf 'argv\t1740\t%s\texec\timmich-pg-other\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich' "$bin/podman")"
    assert_equal "$(stat -c %a "$work/elsewhere/immich.dump")" 600
}

@test "the script refuses when the postgres dataset is not mounted" {
    pgdir=0
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: the postgres or dumps dataset is not mounted"
    # Nothing was asked of podman, and no file was created for it to fill.
    assert_equal "$(cat -- "$podman_log")" ''
}

@test "the script refuses a dumps path that is not a mountpoint" {
    bind=0
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: the postgres or dumps dataset is not mounted"
    assert_equal "$(cat -- "$podman_log")" ''
}

@test "the script refuses a container that does not exist" {
    exists_rc=1
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: container smortress-immich-postgres does not exist"
    # The probe is the whole of what ran: no dump was attempted.
    run cat -- "$podman_log"
    assert_output "$(printf 'argv\tcontainer\texists\tsmortress-immich-postgres')"
}

@test "a failed pg_dump leaves yesterday's dump in place" {
    printf 'yesterday\n' >"$dumps/immich.dump"
    exec_rc=1
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "pg_dump failed; /var/lib/immich/dumps/immich.dump is unchanged"
    assert_equal "$(cat -- "$dumps/immich.dump")" yesterday
    # The temporary name is removed, so the next run starts from a clean tree.
    run ls -A -- "$dumps"
    assert_output immich.dump
}

@test "a stream that is not a custom archive fails the run and keeps the old dump" {
    printf 'yesterday\n' >"$dumps/immich.dump"
    printf -- '--\npg_dump: error: connection to server failed\n' >"$stream"
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: pg_dump output is not a custom-format archive"
    assert_equal "$(cat -- "$dumps/immich.dump")" yesterday
    run ls -A -- "$dumps"
    assert_output immich.dump
}

@test "the success path writes immich.dump 0600 and removes the .tmp" {
    run_dump
    assert_equal "$rc" 0
    bytes=$(wc -c <"$stream")
    assert_contains "$out" "immich-dump: wrote /var/lib/immich/dumps/immich.dump ($bytes bytes)"
    # 0600 is the unit's UMask=0077 at work, and the directory is the script's.
    assert_equal "$(stat -c %a -- "$dumps/immich.dump")" 600
    assert_equal "$(stat -c %a -- "$dumps")" 700
    assert_equal "$(cat -- "$dumps/immich.dump")" "$(cat -- "$stream")"
    run ls -A -- "$dumps"
    assert_output immich.dump
}

@test "the dump lands at the dumps path and nowhere else" {
    run_dump
    assert_equal "$rc" 0
    # One dump artifact in the whole scratch tree, under its final name.
    run find "$work" -name 'immich.dump*'
    assert_output "$dumps/immich.dump"
    # The bytes reached the file, not the run's own stdout.
    [[ $out != *PGDMP* ]] || fail "the dump reached stdout"
}

@test "the unit supplies the umask the 0600 depends on" {
    run grep -x 'UMask=0077' "$unit"
    assert_success
    run grep -x 'ExecStart=/usr/libexec/immich-dump' "$unit"
    assert_success
    # The extension ships the script at the path this unit runs (SDLC #1240): the
    # payload row names the final name, not the `.sh` source, because nothing
    # strips the suffix on that side.
    run awk -F'\t' '$1 == "hosts/server/scripts/immich-dump.sh" && $2 == "/usr/libexec/immich-dump" { found = 1 } END { exit !found }' \
        hosts/server/sysext/payload.tsv
    assert_success
}

@test "the unit's outer timeout is above the script's own deadline" {
    deadline=$(sed -n 's/.*timeout \([0-9]\{1,\}\).*/\1/p' "$script")
    outer=$(sed -n 's/^TimeoutStartSec=\([0-9]\{1,\}\)$/\1/p' "$unit")
    [[ -n $deadline && -n $outer ]] || fail "no deadline ($deadline) or no TimeoutStartSec ($outer)"
    ((outer > deadline)) || fail "TimeoutStartSec=$outer would cut the dump off at timeout $deadline"
}
