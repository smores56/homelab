#!/usr/bin/env bats
# bats file_tags=core
# The pre-update snapshot (SDLC #1282): the unit that makes floating application
# images safe. It snapshots every `state/*` dataset before `podman auto-update`,
# holds what it took, keeps three nights and records what was running.
#
# zfs and podman are stubs: they keep the snapshot list in a file the way the
# real pool keeps it, so a case reads back what the script did rather than
# trusting a claim about it. Nothing here needs a pool, a container or root.
#
#   bats hosts/server/tests/state-snapshot.bats
load ../../../tests/helpers

script=apps/materia/components/host-jobs/state-snapshot.sh
service=apps/materia/components/host-jobs/state-snapshot.service
timer=apps/materia/components/host-jobs/state-snapshot.timer

setup() {
    [ -r "$script" ]
    work=$BATS_TEST_TMPDIR
    bin=$work/bin
    export ZFS_LOG="$work/zfs.log"
    export PODMAN_LOG="$work/podman.log"
    # One log across both stubs, so a case can prove an order between a zfs call
    # and a podman one; the per-tool logs stay for the assertions that read one.
    export CALL_LOG="$work/calls.log"
    export ZFS_STATE="$work/snapshots"
    export ZFS_CHILDREN="immich-postgres navidrome"
    export PODMAN_PS="$work/ps"
    export PODMAN_UPDATE_RC=0
    record="$work/records"
    install -d "$bin"
    : >"$ZFS_LOG"
    : >"$PODMAN_LOG"
    : >"$CALL_LOG"
    : >"$ZFS_STATE"
    printf 'immich-server ghcr.io/smores56/homelab/immich-server:latest\n' >"$PODMAN_PS"
    install_stubs
}

# zfs keeps the snapshot list in $ZFS_STATE -- snapshot appends, destroy removes --
# so the script's own re-read and its prune see what the run has done.
install_stubs() {
    cat >"$bin/zfs" <<'STUB'
#!/usr/bin/env bash
set -u
out=$(printf 'zfs'; printf ' %s' "$@")
printf '%s\n' "$out" >>"$ZFS_LOG"
printf '%s\n' "$out" >>"$CALL_LOG"
case $1 in
    list)
        [[ ${2:-} == -H && ${3:-} == -o ]] || exit 64
        if [[ ${4:-} == name && ${5:-} == -t ]]; then
            cat "$ZFS_STATE"
            exit 0
        fi
        # `list -H -o name <dataset>`: the existence probe.
        [[ ${4:-} == name && -n ${5:-} ]] || exit 64
        [[ ${STATE_EXISTS:-1} == 1 ]] || exit 1
        printf '%s\n' "$5"
        ;;
    snapshot)
        [[ ${2:-} == -r ]] || exit 64
        [[ "${ZFS_FAIL_SNAPSHOT:-0}" == 0 ]] || exit 1
        printf '%s\n' "${3}" >>"$ZFS_STATE"
        for child in $ZFS_CHILDREN; do
            printf '%s\n' "tank/state/$child@${3#*@}" >>"$ZFS_STATE"
        done
        ;;
    hold | release)
        [[ -n ${3:-} ]] || exit 64
        ;;
    destroy)
        [[ -n ${2:-} ]] || exit 64
        grep -vxF -- "$2" "$ZFS_STATE" >"$ZFS_STATE.tmp" || true
        mv "$ZFS_STATE.tmp" "$ZFS_STATE"
        ;;
    *) exit 64 ;;
esac
STUB
    cat >"$bin/podman" <<'STUB'
#!/usr/bin/env bash
set -u
out=$(printf 'podman'; printf ' %s' "$@")
printf '%s\n' "$out" >>"$PODMAN_LOG"
printf '%s\n' "$out" >>"$CALL_LOG"
case $1 in
    ps) cat "$PODMAN_PS" ;;
    image) printf 'sha256:%s\n' "$(printf 'b%.0s' {1..64})" ;;
    auto-update) exit "${PODMAN_UPDATE_RC:-0}" ;;
    *) exit 64 ;;
esac
STUB
    chmod 0755 "$bin/zfs" "$bin/podman"
}

# seed <stamp>: one night's snapshots, the parent and every child, as a real
# `zfs snapshot -r` leaves them.
seed() {
    printf '%s\n' "tank/state@preupdate-$1" >>"$ZFS_STATE"
    for child in $ZFS_CHILDREN; do
        printf '%s\n' "tank/state/$child@preupdate-$1" >>"$ZFS_STATE"
    done
}

run_snapshot() { # [VAR=value...]
    rc=0
    out=$(env PATH="$bin:$PATH" \
        ZFS_LOG="$ZFS_LOG" PODMAN_LOG="$PODMAN_LOG" ZFS_STATE="$ZFS_STATE" \
        ZFS_CHILDREN="$ZFS_CHILDREN" PODMAN_PS="$PODMAN_PS" \
        PODMAN_UPDATE_RC="$PODMAN_UPDATE_RC" APP_UPDATE_RECORD_DIR="$record" \
        SNAPSHOT_DATE=20261204 "$@" \
        bash "$script" 2>&1) || rc=$?
}

nights() { # the distinct dates the pool still holds
    sed -n 's/.*@preupdate-//p' "$ZFS_STATE" | sort -u | paste -sd' '
}

@test "the snapshot covers every state dataset and leaves raw/ alone" {
    run_snapshot
    assert_equal "$rc" 0
    run grep '^zfs snapshot' "$ZFS_LOG"
    assert_output 'zfs snapshot -r tank/state@preupdate-20261204'
    # raw/* is the files the system serves, not application state: a nightly
    # snapshot of the photo library is a second copy with no use.
    refute grep -q 'raw/' "$ZFS_LOG"
    assert_equal "$(nights)" '20261204'
}

@test "the unit refuses to snapshot a tree whose parent is not a dataset" {
    run_snapshot STATE_EXISTS=0
    assert_equal "$rc" 1
    assert [ "${out#*tank/state is not a dataset}" != "$out" ]
    refute grep -q '^zfs snapshot' "$ZFS_LOG"
}

@test "every snapshot the run takes is held" {
    run_snapshot
    assert_equal "$rc" 0
    assert_equal "$(grep -c '^zfs hold autoupdate tank/state' "$ZFS_LOG")" 3
    assert_equal "$(grep -c '^zfs hold autoupdate tank/state/' "$ZFS_LOG")" 2
}

@test "three nights are kept and the older ones released then destroyed" {
    seed 20261201
    seed 20261202
    seed 20261203
    run_snapshot
    assert_equal "$rc" 0
    # One night is the unit of retention, so the whole oldest set goes, not one
    # dataset of it.
    assert_equal "$(grep -c '^zfs release autoupdate tank/state.*preupdate-20261201' "$ZFS_LOG")" 3
    assert_equal "$(grep -c '^zfs destroy tank/state.*preupdate-20261201' "$ZFS_LOG")" 3
    assert_equal "$(nights)" '20261202 20261203 20261204'
    refute grep -qE '(release|destroy) .*preupdate-2026120[234]' "$ZFS_LOG"
}

@test "a held snapshot is released before it is destroyed" {
    seed 20261201
    seed 20261202
    seed 20261203
    run_snapshot
    assert_equal "$rc" 0
    # ZFS refuses to destroy a held snapshot, so the order is the reason the
    # release exists at all: a prune that skipped it would free no space and
    # report a held snapshot instead.
    release_line=$(grep -n '^zfs release autoupdate tank/state@preupdate-20261201' "$ZFS_LOG" | cut -d: -f1)
    destroy_line=$(grep -n '^zfs destroy tank/state@preupdate-20261201' "$ZFS_LOG" | cut -d: -f1)
    assert [ -n "$release_line" ]
    assert [ "$release_line" -lt "$destroy_line" ]
}

@test "a failed update keeps the snapshot and fails the unit" {
    PODMAN_UPDATE_RC=1
    run_snapshot
    assert [ "$rc" -ne 0 ]
    # The night that broke something is exactly the one that must not be pruned
    # later in the same run, and the hold is what says so.
    assert_equal "$(nights)" '20261204'
    refute grep -qE '^(zfs (release|destroy)) ' "$ZFS_LOG"
    assert_equal "$(grep -c '^zfs hold autoupdate' "$ZFS_LOG")" 3
}

@test "a second run on the same night reuses the snapshot instead of failing" {
    seed 20261204
    run_snapshot
    assert_equal "$rc" 0
    refute grep -q '^zfs snapshot' "$ZFS_LOG"
    # The hold is already there; taking it twice is the error this avoids.
    refute grep -q '^zfs hold' "$ZFS_LOG"
    assert_equal "$(nights)" '20261204'
}

@test "the run records what each container was running before the update" {
    run_snapshot
    assert_equal "$rc" 0
    run cat "$record/20261204.tsv"
    assert_line --index 0 '# name	image	digest'
    assert_line --index 1 "immich-server	ghcr.io/smores56/homelab/immich-server:latest	sha256:$(printf 'b%.0s' {1..64})"
    # The record is written before the update, so a rollback has a target even
    # for a night whose update moved `:latest`.
    upd=$(grep -n '^podman auto-update' "$CALL_LOG" | cut -d: -f1)
    assert [ -n "$upd" ]
}

@test "the update runs after the snapshot and the prune" {
    seed 20261201
    seed 20261202
    seed 20261203
    run_snapshot
    assert_equal "$rc" 0
    snap=$(grep -n '^zfs snapshot' "$CALL_LOG" | cut -d: -f1)
    hold=$(grep -n '^zfs hold' "$CALL_LOG" | head -1 | cut -d: -f1)
    destroy=$(grep -n '^zfs destroy' "$CALL_LOG" | head -1 | cut -d: -f1)
    update=$(grep -n '^podman auto-update' "$CALL_LOG" | cut -d: -f1)
    assert [ "$snap" -lt "$hold" ]
    assert [ "$hold" -lt "$destroy" ]
    # The record and the update both follow the prune; the update is last because
    # it is the thing the snapshot exists to undo.
    assert [ "$destroy" -lt "$update" ]
    assert_equal "$(grep -c '^podman' "$PODMAN_LOG")" 3
}

@test "the timer runs at 02:30 in the host's zone, after the backups" {
    grep -qxF 'OnCalendar=*-*-* 02:30:00' "$timer"
    grep -qxF 'Persistent=false' "$timer"
    grep -qxF 'Unit=state-snapshot.service' "$timer"
}

@test "the service runs the script and pages on a failure" {
    grep -qxF 'ExecStart=/var/lib/materia/scripts/state-snapshot.sh' "$service"
    grep -qxF 'OnFailure=deploy-page@%n.service' "$service"
    grep -qxF 'Requires=zpool.service' "$service"
}

@test "the unit and the script are host-jobs component resources" {
    grep -qF 'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]' \
        apps/materia/components/host-jobs/MANIFEST.toml
    grep -qF 'Service = "state-snapshot.service"' apps/materia/components/host-jobs/MANIFEST.toml
    grep -qF 'Service = "state-snapshot.timer"' apps/materia/components/host-jobs/MANIFEST.toml
    for dest in /var/lib/materia/scripts/state-snapshot.sh /etc/systemd/system/state-snapshot.service \
        /etc/systemd/system/state-snapshot.timer; do
        run grep -qF "$dest" hosts/server/sysext/payload.tsv
        assert_failure
    done
    refute [ -e hosts/server/scripts/state-snapshot.sh ]
    run grep -qF 'L /etc/systemd/system/timers.target.wants/state-snapshot.timer' \
        hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
    assert_failure
}
