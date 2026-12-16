#!/usr/bin/env bats
# bats file_tags=core
# The run-id snapshot lifecycle (SDLC #1380, T5): one recursive `tank@run-<id>`
# snapshot per run, the hooks that make it consistent, the hold that keeps it,
# the retry window that bounds it, and the destroy path on success, failure and
# stop.
#
# zfs and the service hooks are stubs: they keep the snapshot list and the hold
# list in files the way the pool does, so a case reads back what the script did
# rather than trusting a claim about it. Nothing here needs a pool, a container
# or root.
#
#   bats hosts/server/tests/run-lifecycle.bats
load ../../../tests/helpers

script=hosts/server/scripts/run-lifecycle.sh
unit=hosts/server/units/systemd/run-lifecycle@.service

setup() {
    [ -r "$script" ]
    work=$BATS_TEST_TMPDIR
    bin=$work/bin
    export ZFS_LOG="$work/zfs.log"
    export ZFS_STATE="$work/snapshots"
    export ZFS_HOLDS="$work/holds"
    export RUN_STATE_DIR="$work/run"
    export RUN_HOOK_LOG="$work/hooks.log"
    export RUN_HOOK_ROOT="$work/hooks-root"
    export RUN_POLL_SECONDS=1
    export RUN_RETRY_WINDOW=2
    install -d "$bin" "$RUN_STATE_DIR" \
        "$RUN_HOOK_ROOT/var/lib/materia/scripts"
    : >"$ZFS_LOG"
    : >"$ZFS_STATE"
    : >"$ZFS_HOLDS"
    : >"$RUN_HOOK_LOG"
    install_hook success
    install_zfs_stub
}

# The declared hook (photos) is the one the table names, rooted at the scratch
# tree the same way STORAGE_MOUNT_ROOT roots the layout.
install_hook() {
    local kind=$1
    cat >"$RUN_HOOK_ROOT/var/lib/materia/scripts/immich-dump.sh" <<SH
#!/usr/bin/env bash
printf '%s %s\n' "\$RUN_SERVICE" "\$RUN_ID" >>"$RUN_HOOK_LOG"
[[ $kind != fail ]]
SH
    chmod 0755 "$RUN_HOOK_ROOT/var/lib/materia/scripts/immich-dump.sh"
}

# zfs keeps the snapshot list and the hold list in $ZFS_STATE and $ZFS_HOLDS:
# snapshot appends the recursive set, hold/release edit the tags, destroy removes
# a snapshot only when no tag holds it. That is enough for a case to prove the
# script created, held, released and destroyed exactly the run it owns.
install_zfs_stub() {
    cat >"$bin/zfs" <<'STUB'
#!/usr/bin/env bash
set -u
printf 'zfs' >>"$ZFS_LOG"
printf ' %s' "$@" >>"$ZFS_LOG"
printf '\n' >>"$ZFS_LOG"
case ${1-} in
    list)
        [[ ${2-} == -H && ${3-} == -o && ${4-} == name && ${5-} == -t ]] || exit 64
        if [[ ${7-} == -r ]]; then
            cat "$ZFS_STATE"
            exit 0
        fi
        grep -qxF -- "${7-}" "$ZFS_STATE"
        ;;
    snapshot)
        [[ ${2-} == -r ]] || exit 64
        [[ ${ZFS_FAIL_SNAPSHOT:-0} == 0 ]] || exit 1
        snap=${3-}
        printf '%s\n' "$snap" >>"$ZFS_STATE"
        suffix=${snap#*@}
        for child in tank/raw tank/state tank/cache; do
            printf '%s@%s\n' "$child" "$suffix" >>"$ZFS_STATE"
        done
        ;;
    holds)
        [[ ${2-} == -H ]] || exit 64
        awk -v s="${3-}" '$1 == s { print $1 "\t" $2 "\tnow" }' "$ZFS_HOLDS"
        ;;
    hold)
        if grep -qxF -- "${3-}"$'\t'"${2-}" "$ZFS_HOLDS"; then
            printf 'cannot hold snapshot %s: tag already exists\n' "${3-}" >&2
            exit 1
        fi
        printf '%s\t%s\n' "${3-}" "${2-}" >>"$ZFS_HOLDS"
        ;;
    release)
        grep -vxF -- "${3-}"$'\t'"${2-}" "$ZFS_HOLDS" >"$ZFS_HOLDS.tmp" || true
        mv "$ZFS_HOLDS.tmp" "$ZFS_HOLDS"
        ;;
    destroy)
        [[ ${ZFS_FAIL_DESTROY:-0} == 0 ]] || exit 1
        if [[ ${2-} == -r ]]; then
            snap=${3-}
        else
            snap=${2-}
        fi
        if awk -v s="$snap" '$1 == s { found = 1 } END { exit !found }' "$ZFS_HOLDS"; then
            printf 'cannot destroy %s: snapshot is held\n' "$snap" >&2
            exit 1
        fi
        if [[ ${2-} == -r ]]; then
            suffix=${snap#*@}
            grep -vE "@${suffix}\$" "$ZFS_STATE" >"$ZFS_STATE.tmp" || true
        else
            grep -vxF -- "$snap" "$ZFS_STATE" >"$ZFS_STATE.tmp" || true
        fi
        mv "$ZFS_STATE.tmp" "$ZFS_STATE"
        ;;
    *) exit 64 ;;
esac
STUB
    chmod 0755 "$bin/zfs"
}

run_lifecycle() {
    PATH="$bin:$PATH" "$script" "$@"
}

@test "run ids are the scope and the UTC slot, deterministically" {
    epoch=$(date -u -d '2026-12-06T05:07:00Z' +%s)
    run run_lifecycle id hdd "$epoch"
    assert_success
    assert_output 'hdd-20261206T050000Z'
    run run_lifecycle id hdd "$((epoch + 59))"
    assert_output 'hdd-20261206T050000Z'
    run run_lifecycle id hdd "$((epoch + 3600))"
    assert_output 'hdd-20261206T060000Z'
    # A daily source slots to midnight.
    run run_lifecycle id r2 "$epoch"
    assert_output 'r2-20261206T000000Z'
}

@test "begin runs the hook and one recursive snapshot once per run" {
    run run_lifecycle begin ssd
    assert_success
    id=$output
    assert_equal "$(count_in "$RUN_HOOK_LOG" '^photos ')" 1
    assert_equal "$(count_in "$ZFS_LOG" "snapshot -r tank@run-$id")" 1
    assert_equal "$(count_in "$ZFS_STATE" "@run-$id\$")" 4
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$id")" 4

    # A retry inside the same slot resumes the run: no second hook, no second
    # snapshot, no second hold.
    run run_lifecycle begin ssd
    assert_success
    assert_output "$id"
    assert_equal "$(count_in "$RUN_HOOK_LOG" '^photos ')" 1
    assert_equal "$(count_in "$ZFS_LOG" "snapshot -r tank@run-$id")" 1
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$id")" 4
}

@test "the retry window is fixed at begin and does not extend" {
    export RUN_SERVICES=files
    export RUN_RETRY_WINDOW=1
    run run_lifecycle begin hdd
    assert_success
    id=$output
    deadline=$(jq -r .deadline "$RUN_STATE_DIR/state/$id.json")
    run run_lifecycle begin hdd
    assert_output "$id"
    assert_equal "$(jq -r .deadline "$RUN_STATE_DIR/state/$id.json")" "$deadline"

    run run_lifecycle wait hdd
    assert_failure
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output failure

    # A second wait reports the same verdict immediately; it does not start a
    # fresh window.
    started=$(date +%s)
    run run_lifecycle wait hdd
    assert_failure
    assert [ $(($(date +%s) - started)) -lt 2 ]
}

@test "a completed run destroys exactly its own snapshots and holds" {
    printf 'tank@run-other\n' >>"$ZFS_STATE"
    printf 'tank@preupdate-20261201\n' >>"$ZFS_STATE"
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle complete "$id" files
    assert_success
    run run_lifecycle wait ssd
    assert_success

    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$id")" 0
    # Nothing another run, another script or a rollback point owns is touched.
    run grep -qxF 'tank@run-other' "$ZFS_STATE"
    assert_success
    run grep -qxF 'tank@preupdate-20261201' "$ZFS_STATE"
    assert_success
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output success
}

@test "a failed hook still snapshots and fails the run" {
    install_hook fail
    export RUN_SERVICES=photos
    export RUN_RETRY_WINDOW=1
    run run_lifecycle begin ssd
    assert_success
    id=$(cat "$RUN_STATE_DIR/active/ssd")
    # The ZFS snapshot remains the crash-consistent fallback the design names.
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_success
    run run_lifecycle wait ssd
    assert_failure
    run jq -r '.hook_failed[]' "$RUN_STATE_DIR/state/$id.json"
    assert_output photos
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output failure
}

@test "stop destroys the held snapshot and is idempotent" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle stop ssd
    assert_success
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$id")" 0
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output stopped
    run run_lifecycle stop ssd
    assert_success
}

@test "finish is idempotent and destroys only the named run" {
    printf 'tank@run-other\n' >>"$ZFS_STATE"
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle finish "$id" failure ssd
    assert_success
    run run_lifecycle finish "$id" failure ssd
    assert_success
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
    run grep -qxF 'tank@run-other' "$ZFS_STATE"
    assert_success
}

@test "a failed slot retries as a new run with its own snapshot and hold" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    first=$output
    run run_lifecycle finish "$first" failure ssd
    assert_success

    run run_lifecycle begin ssd
    assert_success
    retry=$output
    assert [ "$retry" != "$first" ]
    assert_equal "$retry" "$first-r1"
    assert_equal "$(cat "$RUN_STATE_DIR/active/ssd")" "$retry"
    run jq -r .status "$RUN_STATE_DIR/state/$retry.json"
    assert_output running
    run jq -r .attempt "$RUN_STATE_DIR/state/$retry.json"
    assert_output 1
    run jq -c '.completed, .hook_failed' "$RUN_STATE_DIR/state/$retry.json"
    assert_output $'[]\n[]'

    # The new attempt takes its own snapshot and hold; the failed attempt's are
    # already gone, so nothing is pinned twice.
    assert_equal "$(count_in "$ZFS_STATE" "@run-$retry\$")" 4
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$retry")" 4
    run grep -qxF "tank@run-$first" "$ZFS_STATE"
    assert_failure
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$first\$")" 0
}

@test "a stale finish cannot destroy a new attempt" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    first=$output
    run run_lifecycle finish "$first" failure ssd
    assert_success
    run run_lifecycle begin ssd
    assert_success
    retry=$output
    assert [ "$retry" != "$first" ]

    # The dead attempt's id still names its old record, not the live attempt.
    run run_lifecycle finish "$first" failure ssd
    assert_success
    assert_equal "$(count_in "$ZFS_STATE" "@run-$retry\$")" 4
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$retry")" 4
    run jq -r .status "$RUN_STATE_DIR/state/$retry.json"
    assert_output running
    assert_equal "$(cat "$RUN_STATE_DIR/active/ssd")" "$retry"
}

@test "a successful slot is not retried" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle complete "$id" files
    assert_success
    run run_lifecycle wait ssd
    assert_success

    run run_lifecycle begin ssd
    assert_failure
    assert_output --partial "already success"
    assert [ ! -e "$RUN_STATE_DIR/state/$id-r1.json" ]
    assert [ ! -e "$RUN_STATE_DIR/active/ssd" ]
    run grep -F "@run-" "$ZFS_STATE"
    assert_failure
}

@test "a stopped slot is not retried" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle stop ssd
    assert_success
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output stopped

    run run_lifecycle begin ssd
    assert_failure
    assert_output --partial "already stopped"
    assert [ ! -e "$RUN_STATE_DIR/state/$id-r1.json" ]
    assert [ ! -e "$RUN_STATE_DIR/active/ssd" ]
    run grep -F "@run-" "$ZFS_STATE"
    assert_failure
}

@test "a waiting run follows the active pointer instead of a captured id" {
    export RUN_SERVICES=files
    export RUN_RETRY_WINDOW=3
    export RUN_POLL_SECONDS=1
    real_sleep=$(command -v sleep)
    cat >"$bin/sleep" <<SH
#!/usr/bin/env bash
printf 'sleep\n' >>"$work/sleep.log"
exec "$real_sleep" "\$@"
SH
    chmod 0755 "$bin/sleep"
    : >"$work/sleep.log"

    run run_lifecycle begin ssd
    assert_success
    first=$output

    run_lifecycle wait ssd >"$work/wait.out" 2>&1 &
    wait_pid=$!
    # The first sleep proves the wait has read the pointer and entered its poll.
    for ((i = 0; i < 100; i++)); do
        [[ -s $work/sleep.log ]] && break
        sleep 0.05
    done
    assert [ -s "$work/sleep.log" ]

    run run_lifecycle finish "$first" failure ssd
    assert_success
    run run_lifecycle begin ssd
    assert_success
    retry=$output
    wait "$wait_pid" || true

    assert [ "$retry" != "$first" ]
    assert_equal "$(cat "$RUN_STATE_DIR/active/ssd")" "$retry"
    assert_equal "$(count_in "$ZFS_STATE" "@run-$retry\$")" 4
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$retry")" 4
    run jq -r .status "$RUN_STATE_DIR/state/$retry.json"
    assert_output running
}

@test "a mark from a dead attempt does not count in the retry" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    first=$output
    run run_lifecycle finish "$first" failure ssd
    assert_success
    run run_lifecycle begin ssd
    assert_success
    retry=$output

    # The dead driver still holds the dead attempt's id.
    run run_lifecycle complete "$first" files
    assert_failure
    run jq -r '.completed | length' "$RUN_STATE_DIR/state/$retry.json"
    assert_output 0
    # The old scope-shaped call is not a run id either.
    run run_lifecycle complete ssd files
    assert_failure
    run jq -r '.completed | length' "$RUN_STATE_DIR/state/$retry.json"
    assert_output 0

    # The live attempt's own id is the only mark that counts.
    run run_lifecycle complete "$retry" files
    assert_success
    run jq -c '.completed' "$RUN_STATE_DIR/state/$retry.json"
    assert_output '["files"]'
}

@test "a failed destroy still closes the run and the next begin refuses" {
    export RUN_SERVICES=files
    export ZFS_FAIL_DESTROY=1
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle stop ssd
    assert_failure

    # The verdict is terminal even though the snapshot could not be destroyed.
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output stopped
    assert [ ! -e "$RUN_STATE_DIR/active/ssd" ]

    unset ZFS_FAIL_DESTROY
    run run_lifecycle begin ssd
    assert_failure
    assert_output --partial "already stopped"
    assert [ ! -e "$RUN_STATE_DIR/state/$id-r1.json" ]
    run jq -r .status "$RUN_STATE_DIR/state/$id.json"
    assert_output stopped
}

@test "a surviving retry snapshot is never re-minted" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    first=$output
    run run_lifecycle finish "$first" failure ssd
    assert_success
    run run_lifecycle begin ssd
    assert_success
    retry=$output
    assert_equal "$retry" "$first-r1"

    # Lose the retry's record and the pointer, not its held snapshot.
    rm -f "$RUN_STATE_DIR/state/$retry.json" "$RUN_STATE_DIR/active/ssd"
    run run_lifecycle begin ssd
    assert_success
    next=$output

    # The surviving @run-<slot>-r1 is a used number: start r2, keep r1's hold.
    assert_equal "$next" "$first-r2"
    assert [ ! -e "$RUN_STATE_DIR/state/$first-r1.json" ]
    assert_equal "$(count_in "$ZFS_STATE" "@run-$retry\$")" 4
    assert_equal "$(count_in "$ZFS_STATE" "@run-$next\$")" 4
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$retry\$")" 4
    assert_equal "$(count_in "$ZFS_HOLDS" "run-$next\$")" 4
}

@test "a failed verdict write never leaves a destroyed snapshot with a running record" {
    export RUN_SERVICES=files
    real_mktemp=$(command -v mktemp)
    cat >"$bin/mktemp" <<SH
#!/usr/bin/env bash
if [[ \${1-} == */.state.* && -e "$work/fail-state-write" ]]; then
    exit 1
fi
exec "$real_mktemp" "\$@"
SH
    chmod 0755 "$bin/mktemp"

    run run_lifecycle begin ssd
    assert_success
    id=$output
    : >"$work/fail-state-write"
    run run_lifecycle finish "$id" failure ssd
    assert_failure

    # Either state is safe: fully resumable, or terminal with no snapshot.
    # The mix the check refuses is snapshot gone while the record says running.
    status=$(jq -r .status "$RUN_STATE_DIR/state/$id.json")
    pointer=$(cat "$RUN_STATE_DIR/active/ssd" 2>/dev/null || true)
    snapshots=$(count_in "$ZFS_STATE" "@run-$id\$")
    if [[ $status == running ]]; then
        assert_equal "$pointer" "$id"
        assert_equal "$snapshots" 4
    else
        assert_equal "$status" failure
        assert_equal "$pointer" ""
        assert_equal "$snapshots" 0
    fi
}

@test "finish refuses a live run without its scope" {
    export RUN_SERVICES=files
    run run_lifecycle begin hdd
    assert_success
    id=$output

    run run_lifecycle finish "$id" failure
    assert_failure
    assert_output --partial "active hdd run"
    assert_equal "$(cat "$RUN_STATE_DIR/active/hdd")" "$id"
    assert_equal "$(count_in "$ZFS_STATE" "@run-$id\$")" 4
}

@test "finish destroys a dead run by id alone" {
    export RUN_SERVICES=files
    run run_lifecycle begin ssd
    assert_success
    id=$output
    file=$RUN_STATE_DIR/state/$id.json

    # The driver wrote the verdict and died before destroying: the pointer and
    # the snapshot remain, but the record is terminal, not running.
    jq '.status = "failure" | .outcome = "failure"
        | .finished = "2026-12-09T02:00:00Z"' "$file" >"$file.next" &&
        mv "$file.next" "$file"

    run run_lifecycle finish "$id" failure
    assert_success
    assert [ ! -e "$RUN_STATE_DIR/active/ssd" ]
    assert_equal "$(count_in "$ZFS_STATE" "@run-$id\$")" 0
    run jq -r .status "$file"
    assert_output failure
}

@test "finish refuses an id from another scope" {
    export RUN_SERVICES=files
    run run_lifecycle begin hdd
    assert_success
    id=$output

    run run_lifecycle finish "$id" failure ssd
    assert_failure
    assert_output --partial "does not belong to scope ssd"
    assert_equal "$(cat "$RUN_STATE_DIR/active/hdd")" "$id"
    assert_equal "$(count_in "$ZFS_STATE" "@run-$id\$")" 4
}

@test "finish refuses a record whose scope disagrees with its id" {
    export RUN_SERVICES=files
    run run_lifecycle begin hdd
    assert_success
    id=$output
    file=$RUN_STATE_DIR/state/$id.json
    jq '.scope = "ssd"' "$file" >"$file.next" && mv "$file.next" "$file"

    run run_lifecycle finish "$id" failure
    assert_failure
    assert_output --partial "recorded under scope ssd"
    assert_equal "$(cat "$RUN_STATE_DIR/active/hdd")" "$id"
    assert_equal "$(count_in "$ZFS_STATE" "@run-$id\$")" 4
}

@test "a local run covers the hourly services and r2 covers all of them" {
    run run_lifecycle begin hdd
    assert_success
    id=$output
    run jq -r '.services | index("music") == null' "$RUN_STATE_DIR/state/$id.json"
    assert_output true
    run jq -r '.services | index("photos") != null' "$RUN_STATE_DIR/state/$id.json"
    assert_output true
    run run_lifecycle stop hdd
    assert_success

    run run_lifecycle begin r2
    assert_success
    id=$output
    run jq -r '.services | index("music") != null' "$RUN_STATE_DIR/state/$id.json"
    assert_output true
    run run_lifecycle stop r2
    assert_success
}

@test "the unit begins, waits and stops the lifecycle" {
    run grep -qxF 'ExecStartPre=/usr/libexec/run-lifecycle begin %i' "$unit"
    assert_success
    run grep -qxF 'ExecStart=/usr/libexec/run-lifecycle wait %i' "$unit"
    assert_success
    run grep -qxF 'ExecStopPost=/usr/libexec/run-lifecycle stop %i' "$unit"
    assert_success
    run grep -qxF $'hosts/server/scripts/run-lifecycle.sh\t/usr/libexec/run-lifecycle' \
        hosts/server/sysext/payload.tsv
    assert_success
    run grep -qxF $'hosts/server/units/systemd/run-lifecycle@.service\t/usr/lib/systemd/system/run-lifecycle@.service' \
        hosts/server/sysext/payload.tsv
    assert_success
}
