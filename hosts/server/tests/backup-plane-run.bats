#!/usr/bin/env bats
# bats file_tags=core
# The run-id lifecycle against the backup plane's declarations (SDLC #1380 T8).
#
# T5 owns the one recursive `tank@run-<id>` snapshot; T6 marks each service
# complete and closes the run; T7 exposes what the run holds. This file pins the
# cross-plane part T5's own suite does not: the run covers exactly the services
# the T1 table selects for that cadence, a failure is named for one service and
# leaves the others alone, and the unit really begins and stops the run.
#
# zfs and the service hook are stubs, as in hosts/server/tests/run-lifecycle.bats:
# nothing here needs a pool, a container or root.
#
#   bats hosts/server/tests/backup-plane-run.bats
load ../../../tests/helpers

layout=hosts/server/scripts/storage-layout.sh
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
    install -d "$bin" "$RUN_STATE_DIR" "$RUN_HOOK_ROOT/var/lib/materia/scripts"
    : >"$ZFS_LOG"
    : >"$ZFS_STATE"
    : >"$ZFS_HOLDS"
    : >"$RUN_HOOK_LOG"
    install_hook success
    install_zfs_stub
}

install_hook() {
    local kind=$1
    cat >"$RUN_HOOK_ROOT/var/lib/materia/scripts/immich-dump.sh" <<SH
#!/usr/bin/env bash
printf '%s %s\n' "\$RUN_SERVICE" "\$RUN_ID" >>"$RUN_HOOK_LOG"
[[ $kind != fail ]]
SH
    chmod 0755 "$RUN_HOOK_ROOT/var/lib/materia/scripts/immich-dump.sh"
}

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

# declared_services <hourly|all>: the table's selection, printed one per line.
declared_services() {
    bash -c 'set -euo pipefail; source "$1"; for s in "${services[@]}"; do
        [[ $2 == all || $(service_cadence_for "$s") == hourly ]] && printf "%s\n" "$s"
    done' _ "$layout" "$1"
}

@test "a local run covers exactly the hourly services the table declares" {
    run run_lifecycle begin hdd
    assert_success
    id=$output
    assert_equal "$(jq -r '.services | sort | .[]' "$RUN_STATE_DIR/state/$id.json")" \
        "$(declared_services hourly | sort)"
    run run_lifecycle stop hdd
    assert_success
}

@test "the daily offsite run covers every service in the table" {
    run run_lifecycle begin r2
    assert_success
    id=$output
    assert_equal "$(jq -r '.services | sort | .[]' "$RUN_STATE_DIR/state/$id.json")" \
        "$(declared_services all | sort)"
    run run_lifecycle stop r2
    assert_success
}

@test "a service the source does not select cannot be marked complete" {
    run run_lifecycle begin hdd
    assert_success
    id=$output
    # music is daily, so the hourly local run never contains it.
    run run_lifecycle complete "$id" music
    assert_failure
    assert_output --partial "music is not due"
    run run_lifecycle stop hdd
    assert_success
}

# The design's failure isolation at the lifecycle boundary: a hook failure is
# named for that service alone, the snapshot is still taken as the fallback, and
# the other service in the run can still finish its part.
@test "one service's hook failure does not fail another service" {
    install_hook fail
    export RUN_SERVICES="files photos"
    run run_lifecycle begin ssd
    assert_success
    id=$(cat "$RUN_STATE_DIR/active/ssd")
    assert_equal "$(jq -c '.services' "$RUN_STATE_DIR/state/$id.json")" '["files","photos"]'
    assert_equal "$(jq -c '.hook_failed' "$RUN_STATE_DIR/state/$id.json")" '["photos"]'
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_success

    run run_lifecycle complete "$id" files
    assert_success
    run run_lifecycle wait ssd
    assert_failure
    assert_equal "$(jq -c '.completed' "$RUN_STATE_DIR/state/$id.json")" '["files"]'
    assert_equal "$(jq -c '.hook_failed' "$RUN_STATE_DIR/state/$id.json")" '["photos"]'
    # The failed service names itself; the completed one does not.
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
}

@test "an expired run names only the service that did not complete" {
    export RUN_SERVICES="files photos"
    export RUN_RETRY_WINDOW=1
    run run_lifecycle begin ssd
    assert_success
    id=$output
    run run_lifecycle complete "$id" files
    assert_success
    run run_lifecycle wait ssd
    assert_failure
    assert_output --partial "not complete: photos"
    refute_output --partial "not complete: files"
    run grep -F "@run-$id" "$ZFS_STATE"
    assert_failure
}

@test "the unit begins the run, waits for every service and stops it" {
    run grep -qxF 'ExecStartPre=/usr/libexec/run-lifecycle begin %i' "$unit"
    assert_success
    run grep -qxF 'ExecStart=/usr/libexec/run-lifecycle wait %i' "$unit"
    assert_success
    run grep -qxF 'ExecStopPost=/usr/libexec/run-lifecycle stop %i' "$unit"
    assert_success
    run grep -qxF 'OnFailure=deploy-page@%n.service' "$unit"
    assert_success
    run grep -qxF $'hosts/server/scripts/run-lifecycle.sh\t/usr/libexec/run-lifecycle' \
        hosts/server/sysext/payload.tsv
    assert_success
    run grep -qxF $'hosts/server/units/systemd/run-lifecycle@.service\t/usr/lib/systemd/system/run-lifecycle@.service' \
        hosts/server/sysext/payload.tsv
    assert_success
}
