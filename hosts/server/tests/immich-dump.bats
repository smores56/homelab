#!/usr/bin/env bats
# bats file_tags=core
# The Immich database dump (#1240, T1): the exec argv it runs, the guards that
# must refuse instead of writing a restore point nobody can read, and the file
# the success path leaves behind.
#
# The script's guard reads the absolute state root (/var/lib/state) and the
# directories under it, because a dataset's mountpoint is host state, so every
# case runs it in a user and mount namespace whose /var/lib is a fresh tmpfs:
# the state root and its directories exist there and this machine is untouched.
# The state root is a tmpfs of its own unless a case asks for an unmounted one,
# so the real `mountpoint` answers for it; the scratch dumps tree is bind-mounted
# at the dumps path so what the script wrote can be read back afterwards, and a
# case that only wants the directories leaves the bind out. Only podman and
# `timeout` are stubs, and both only record what they were asked; the `stat` that
# reports the file's size in the summary line is the real one.
#
#   bats hosts/server/tests/immich-dump.bats
load ../../../tests/helpers

script=apps/materia/components/immich/immich-dump.sh
unit=apps/materia/components/immich/immich-dump.service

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
    # The scenario a case varies: the state root's mount, the directories under
    # it, and how the two stubs answer.
    state_mounted=1
    pgdir=1
    dumpsdir=1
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
        # A case that runs two invocations at once holds the first here long
        # enough that the second is still waiting on the lock when it finishes;
        # the sleep comes before the stream so the dump is not written early.
        sleep "${PG_DUMP_SLEEP:-0}"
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

# run_dump [<VAR=value>...]: the script under the unit's own umask (0077 unless
# a case sets DUMP_UMASK), in the namespace. `pgdir` decides whether the
# postgres dataset is there, `bind` whether the dumps tree is mounted; extra
# arguments are environment for the script itself. `rc` and `out` are what the
# cases assert on.
run_dump() {
    [ -z "$no_sandbox" ] || skip "$no_sandbox"
    rc=0
    out=$(dump_in_namespace "$@" 2>&1) || rc=$?
}

# dump_in_namespace [<VAR=value>...]: the script in a fresh user and mount
# namespace, its streams unmerged on stdout so a case can capture one run or
# start several. The extra arguments are environment assignments for `env`.
dump_in_namespace() {
    unshare -rm env PATH="$bin:$PATH" \
        PODMAN_LOG="$podman_log" TIMEOUT_LOG="$timeout_log" \
        PG_DUMP_STREAM="$stream" PODMAN_EXISTS_RC="$exists_rc" \
        PODMAN_EXEC_RC="$exec_rc" STATE_MOUNTED="$state_mounted" \
        PGDIR="$pgdir" DUMPSDIR="$dumpsdir" BIND="$bind" \
        DUMP_SRC="$dumps" SCRIPT="$script" "$@" \
        sh -c '
            mount -t tmpfs tmpfs /var/lib || exit 90
            mkdir -p /var/lib/state || exit 91
            if [ "$STATE_MOUNTED" = 1 ]; then
                mount -t tmpfs tmpfs /var/lib/state || exit 90
            fi
            [ "$DUMPSDIR" = 0 ] || mkdir -p /var/lib/state/immich/dumps || exit 91
            [ "$PGDIR" = 0 ] || mkdir -p /var/lib/state/immich/postgres || exit 91
            if [ "$BIND" = 1 ]; then
                mount --bind "$DUMP_SRC" /var/lib/state/immich/dumps || exit 92
            fi
            umask "${DUMP_UMASK:-0077}"
            exec bash "$SCRIPT"
        '
}

@test "the dump is pg_dump -Fc --no-owner -U immich immich in the postgres container" {
    run_dump
    assert_equal "$rc" 0
    run cat -- "$podman_log"
    assert_line --index 0 "$(printf 'argv\tcontainer\texists\timmich-postgres')"
    assert_line --index 1 "$(printf 'argv\texec\timmich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich')"
}

@test "the dump runs under the script's 1740 s per-attempt deadline" {
    run_dump
    assert_equal "$rc" 0
    run cat -- "$timeout_log"
    assert_line --index 0 "$(printf 'argv\t1740\tpodman\texec\timmich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich')"
}

@test "PODMAN_BIN names the binary and IMMICH_DUMP_DIR the output" {
    run_dump PODMAN_BIN="$bin/podman" IMMICH_DUMP_DIR="$work/elsewhere" \
        IMMICH_PG_CONTAINER=immich-pg-other
    assert_equal "$rc" 0
    run cat -- "$timeout_log"
    assert_line --index 0 "$(printf 'argv\t1740\t%s\texec\timmich-pg-other\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich' "$bin/podman")"
    assert_equal "$(stat -c %a "$work/elsewhere/immich.dump")" 600
}

@test "the script refuses when the state root is not a mounted dataset" {
    state_mounted=0
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: /var/lib/state is not a mounted dataset; refusing to write the dump to the root filesystem"
    # Nothing was asked of podman, and no file was created for it to fill.
    assert_equal "$(cat -- "$podman_log")" ''
}

@test "the script refuses when a directory under a mounted state root is missing" {
    pgdir=0
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: the immich postgres or dumps directory is missing under /var/lib/state"
    assert_equal "$(cat -- "$podman_log")" ''

    pgdir=1
    dumpsdir=0
    # No bind: it would need the very directory the case leaves out.
    bind=0
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: the immich postgres or dumps directory is missing under /var/lib/state"
    assert_equal "$(cat -- "$podman_log")" ''
}

@test "a dumps directory that is no mount of its own does not stop the dump" {
    # SDLC #1380 folded the state root into one dataset: immich/dumps is an
    # ordinary directory now, so a plain one under a mounted root is healthy.
    bind=0
    run_dump
    assert_equal "$rc" 0
    assert_contains "$out" "immich-dump: wrote /var/lib/state/immich/dumps/immich.dump"
}

@test "the script refuses a container that does not exist" {
    exists_rc=1
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: container immich-postgres does not exist"
    # The probe is the whole of what ran: no dump was attempted.
    run cat -- "$podman_log"
    assert_output "$(printf 'argv\tcontainer\texists\timmich-postgres')"
}

@test "a failed pg_dump leaves yesterday's dump in place" {
    printf 'yesterday\n' >"$dumps/immich.dump"
    # A real previous dump is a day old, not one written this second.
    touch -d '1 day ago' "$dumps/immich.dump"
    exec_rc=1
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "pg_dump failed; /var/lib/state/immich/dumps/immich.dump is unchanged"
    assert_equal "$(cat -- "$dumps/immich.dump")" yesterday
    # The temporary name is removed, so the next run starts from a clean tree.
    run ls -A -- "$dumps"
    assert_output "immich.dump
immich.dump.lock"
}

@test "a stream that is not a custom archive fails the run and keeps the old dump" {
    printf 'yesterday\n' >"$dumps/immich.dump"
    touch -d '1 day ago' "$dumps/immich.dump"
    printf -- '--\npg_dump: error: connection to server failed\n' >"$stream"
    run_dump
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: pg_dump output is not a custom-format archive"
    assert_equal "$(cat -- "$dumps/immich.dump")" yesterday
    run ls -A -- "$dumps"
    assert_output "immich.dump
immich.dump.lock"
}

@test "two concurrent runs dump once and the waiter reuses the finished file" {
    # Both local Restic backends fire their hook in the same minute, so the script
    # runs twice at once. The first to take the lock dumps; the second waits on
    # it, finds the file the first renamed into place, and exits without running
    # pg_dump a second time.
    [ -z "$no_sandbox" ] || skip "$no_sandbox"
    rc_a=0 rc_b=0
    dump_in_namespace PG_DUMP_SLEEP=2 >"$work/a.out" 2>&1 &
    pid_a=$!
    dump_in_namespace PG_DUMP_SLEEP=2 >"$work/b.out" 2>&1 &
    pid_b=$!
    wait "$pid_a" || rc_a=$?
    wait "$pid_b" || rc_b=$?
    if ((rc_a != 0 || rc_b != 0)); then
        printf 'run A rc=%d\n%s\nrun B rc=%d\n%s\n' \
            "$rc_a" "$(cat -- "$work/a.out")" "$rc_b" "$(cat -- "$work/b.out")" >&2
    fi
    assert_equal "$rc_a" 0
    assert_equal "$rc_b" 0
    # Exactly one pg_dump across the pair.
    run grep -c $'^argv\texec\timmich-postgres\tpg_dump\t' "$podman_log"
    assert_output 1
    # Exactly one run names the file it reused, and it is the finished dump.
    run grep -h 'reusing' "$work/a.out" "$work/b.out"
    assert_output 'immich-dump: reusing /var/lib/state/immich/dumps/immich.dump written while this run waited'
    assert_equal "$(cat -- "$dumps/immich.dump")" "$(cat -- "$stream")"
}

@test "a lock wait that times out is an error, not a silent skip" {
    # A sibling that never releases the lock must not turn into a second dump or
    # a stale reuse: the run fails and says which wait it gave up on.
    [ -z "$no_sandbox" ] || skip "$no_sandbox"
    exec 9>"$dumps/immich.dump.lock"
    flock --exclusive 9
    run_dump IMMICH_DUMP_LOCK_WAIT=1
    flock --unlock 9
    exec 9>&-
    assert_equal "$rc" 1
    assert_contains "$out" "immich-dump: timed out after 1s waiting for the lock on /var/lib/state/immich/dumps/immich.dump; not dumping"
    # The guard ran, but no dump was attempted.
    run cat -- "$podman_log"
    assert_output "$(printf 'argv\tcontainer\texists\timmich-postgres')"
}

@test "the success path writes immich.dump 0600 and removes the .tmp" {
    run_dump
    assert_equal "$rc" 0
    bytes=$(wc -c <"$stream")
    assert_contains "$out" "immich-dump: wrote /var/lib/state/immich/dumps/immich.dump ($bytes bytes)"
    # 0600 is the script's own umask at work, and the directory is the script's.
    assert_equal "$(stat -c %a -- "$dumps/immich.dump")" 600
    assert_equal "$(stat -c %a -- "$dumps")" 700
    assert_equal "$(cat -- "$dumps/immich.dump")" "$(cat -- "$stream")"
    run ls -A -- "$dumps"
    assert_output "immich.dump
immich.dump.lock"
}

@test "the success path writes immich.dump 0600 under a caller umask 022" {
    run_dump DUMP_UMASK=0022
    assert_equal "$rc" 0
    # The hook may run under a looser umask than the unit's; the file must not
    # inherit it, and the directory keeps the mode the script installs.
    assert_equal "$(stat -c %a -- "$dumps/immich.dump")" 600
    assert_equal "$(stat -c %a -- "$dumps")" 700
}

@test "the dump lands at the dumps path and nowhere else" {
    run_dump
    assert_equal "$rc" 0
    # One dump artifact in the whole scratch tree, under its final name; the
    # lock beside it is coordination state, not a dump.
    run find "$work" -name 'immich.dump*' ! -name 'immich.dump.lock'
    assert_output "$dumps/immich.dump"
    run test -f "$dumps/immich.dump.lock"
    assert_success
    # The bytes reached the file, not the run's own stdout.
    [[ $out != *PGDMP* ]] || fail "the dump reached stdout"
}

@test "the unit ships its own UMask=0077 beside the script's" {
    run grep -x 'UMask=0077' "$unit"
    assert_success
    run grep -x 'ExecStart=/var/lib/materia/scripts/immich-dump.sh' "$unit"
    assert_success
    # The immich component installs the script as a Materia script resource; no
    # static payload row or old script remains.
    grep -qF 'Scripts = ["immich-dump.sh"]' apps/materia/components/immich/MANIFEST.toml
    refute [ -e hosts/server/scripts/immich-dump.sh ]
    run grep -qF 'hosts/server/scripts/immich-dump.sh' hosts/server/sysext/payload.tsv
    assert_failure
}

@test "the unit's outer timeout is above the script's own deadline" {
    deadline=$(sed -n 's/.*timeout \([0-9]\{1,\}\).*/\1/p' "$script")
    outer=$(sed -n 's/^TimeoutStartSec=\([0-9]\{1,\}\)$/\1/p' "$unit")
    [[ -n $deadline && -n $outer ]] || fail "no deadline ($deadline) or no TimeoutStartSec ($outer)"
    ((outer > deadline)) || fail "TimeoutStartSec=$outer would cut the dump off at timeout $deadline"
}
