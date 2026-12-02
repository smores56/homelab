#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane, offline: stale staging, the mount gates and the retention filter.
#
# One file of the suite that was tests/core/restic-plane.bats, split so bats
# can run the sections as parallel files (a file is one job). The stubs, the
# storage table, the scratch tree, the drivers and the case helpers are in
# tests/core/restic-plane-lib.bash.
#
# Each gate is one driver run: the mock matrix re-ran the same job once per
# assertion, which only proved the stub was deterministic.
#
#   bats tests/core/restic-plane-staging.bats
load ../helpers
load ./restic-plane-lib

setup_file() { rp_setup_file; }
setup() { rp_setup; }

@test "a stale staging snapshot is destroyed before the new one and does not block the run" {
    run_with_stale_staging
    assert_equal "$rc" 0
    destroy_line=$(grep -n '^destroy smortress/raw/photos@ssd' "$log/zfs" | head -n1 | cut -d: -f1)
    snapshot_line=$(grep -n '^snapshot smortress/raw/photos@ssd' "$log/zfs" | head -n1 | cut -d: -f1)
    [[ -n $destroy_line && -n $snapshot_line ]] ||
        fail "expected both a destroy and a snapshot: $(cat "$log/zfs")"
    assert_equal "$((destroy_line < snapshot_line))" 1
    refute_logged 'destroy smortress/raw/photos@hdd\|destroy smortress/raw/books@ssd' "$log/zfs"
}

# The 2026-11-22 hdd/photos failure recorded "snapshot-reconcile" and nothing
# else, because zfs's stderr went to /dev/null at every destroy site.
@test "a stale snapshot that will not destroy fails the job and records zfs's message" {
    run_with_busy_stale_snapshot
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" snapshot-reconcile
    assert_contains "$out" "$busy"
    assert_equal "$(grep -c '^destroy smortress/raw/photos@ssd' "$log/zfs" || true)" 2
}

# The staging snapshot this run created will not destroy either, but that is the
# end-of-run cleanup: the backup itself succeeded.
@test "a staging snapshot that will not destroy does not fail a good backup" {
    run_with_failing_cleanup
    assert_equal "$rc" 0
    assert_contains "$out" "$busy"
}

@test "a failed readiness unit fails the job before any snapshot or backup" {
    run_with_failing_readiness
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" readiness
    refute_logged 'zfs snapshot\|^backup ' "$log/zfs" "$log/restic"
}

@test "an unmounted repository fails the job and nothing is written there" {
    run_with_unmounted_repository
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" repo-not-mounted
    refute_logged '^tag ' "$log/restic"
}

# --- 4. retention filter and deletion shape -----------------------------

@test "unit and verified are matched with one AND tag" {
    # Two --tag flags are OR in restic; only one comma-separated flag is AND, and
    # a wrong form makes one unit's forget touch another unit's verified
    # snapshots.
    if grep -nE -- '--tag "unit:\$[a-z]+" --tag verified' hosts/server/scripts/smortress-restic-*.sh; then
        fail "a retention command matches unit and verified with two OR tags"
    fi
}

@test "every retention command requires both unit and verified tags" {
    joined=$(sed -e :a -e '/\\$/N; s/\\\n/ /; ta' "$driver")
    retention_bad=""
    while IFS= read -r line; do
        [[ $line == *--keep-* ]] || continue
        [[ $line == *'--tag "unit:'* && $line == *',verified'* ]] || retention_bad=$line
    done <<<"$joined"
    assert_equal "$retention_bad" ""
}

@test "retention uses no wildcard bucket and no routine unlock" {
    if grep -qE -- '--keep-last|--keep-within|--keep-tag|unlock' hosts/server/scripts/smortress-restic-*.sh; then
        fail "a retention command keeps a wildcard bucket or unlocks routinely"
    fi
}

@test "no restic write bypasses the lock wait" {
    # restic_with_lock/restic_staged_with_lock are the only callers that carry
    # --retry-lock; a write run through the engine directly would fail on a lock
    # instead of waiting it out, which is the window that blocked forget and
    # prune on 2026-11-25 (#138).
    if grep -nE -- 'restic_run[^#]*(backup|forget|prune|tag|check)\b' \
        hosts/server/scripts/smortress-restic-*.sh; then
        fail "a restic write runs without the lock wait"
    fi
    # And nothing starts the engine behind the runner's back: restic lives in
    # the pinned image now, so a raw call would be a binary the host does not
    # have.
    if grep -nE -- '"\$\{?restic_bin\}?"|podman run' \
        hosts/server/scripts/smortress-restic-*.sh; then
        fail "a restic call bypasses the container runner"
    fi
}

@test "no bulk deletion of snapshot sets or repository roots" {
    if grep -qE -- 'forget .*\*|rm -rf[^#]*(/var/lib/restic|/var/lib/homelab/restic)' \
        hosts/server/scripts/smortress-restic-*.sh; then
        fail "something deletes snapshot sets or repository roots in bulk"
    fi
}

# --- 6. the snapshot-internal path shape --------------------------------

@test "raw datasets are recorded at the snapshot root and state under /lib" {
    backup_exit_0
    assert_logged '--one-file-system --json /photos /lib/immich/postgres /lib/immich/dumps' "$log/restic"
}

@test "the recorded path set names no host or ZFS path" {
    backup_exit_0
    assert_equal "$(restic_state_json ssd-photos '.paths | sort | join(",")')" \
        "/lib/immich/dumps,/lib/immich/postgres,/photos"
}

@test "each dataset snapshot is bind-mounted at its stage path" {
    backup_exit_0
    assert_logged "--volume $(mount_for raw/photos)/.zfs/snapshot/ssd:/photos:ro" "$log/podman"
    assert_logged "--volume $(mount_for state/immich-postgres)/.zfs/snapshot/ssd:/lib/immich/postgres:ro" "$log/podman"
}

@test "the backup runs the restic image, not a binary from the host" {
    backup_exit_0
    assert_logged "--entrypoint /usr/bin/restic $RESTIC_IMAGE -r $repos/ssd/restic --retry-lock 2m backup" "$log/podman"
    refute_logged '^/.*/restic ' "$log/podman"
}

@test "every run carries the container boundary" {
    # The mount set is the boundary now that bwrap is gone: a dropped capability,
    # no new privileges, a read-only root and a private /tmp are what stand in.
    backup_exit_0
    runs=$(grep -c '^run ' "$log/podman")
    ((runs > 0)) || fail "the run started no container"
    for flag in '--rm' '--cidfile ' '--name ' '--read-only' '--security-opt label=disable' \
        '--cap-drop=all' '--security-opt no-new-privileges' '--tmpfs /tmp:rw,size=1g'; do
        missing=$(grep '^run ' "$log/podman" | grep -vcF -- "$flag" || true)
        assert_equal "$missing" 0
    done
}

@test "a local repository is bound read-write and gets no network" {
    backup_exit_0
    assert_logged "--volume $repos/ssd:$repos/ssd:rw" "$log/podman"
    assert_logged '--network none' "$log/podman"
    refute_logged '--network host' "$log/podman"
}

@test "the R2 backup binds the cache and secrets but no local repository" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=r2one
    drive "$driver" r2 --unit photos --no-maintenance
    assert_equal "$rc" 0
    assert_logged "--volume $work/cache:$work/cache:rw" "$log/podman"
    assert_logged "--volume $fx/secrets:$fx/secrets:ro" "$log/podman"
    assert_logged '--network host' "$log/podman"
    refute_logged "--volume $repos" "$log/podman"
    refute_logged '--network none' "$log/podman"
}

@test "the R2 backup carries the credentials through the environment" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=r2two
    drive "$driver" r2 --unit photos --no-maintenance
    assert_equal "$rc" 0
    for var in RESTIC_PASSWORD_FILE RESTIC_CACHE_DIR AWS_ACCESS_KEY_ID \
        AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION; do
        assert_logged "-e $var " "$log/podman"
    done
    refute_logged 'stub-secret' "$log/podman"
}

@test "a run without the pinned image fails the attempt and starts no container" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=should-not-happen
    drive RESTIC_IMAGE= "$driver" ssd --unit photos --no-maintenance
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" engine-missing
    refute_logged '^run ' "$log/podman"
}

@test "a run without podman fails the attempt and starts no container" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=should-not-happen
    drive PODMAN_BIN=/nonexistent/podman "$driver" ssd --unit photos --no-maintenance
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" engine-missing
    refute_logged '^run ' "$log/podman"
}

@test "a stop kills the restic container instead of leaving it holding the lock" {
    # A systemd stop only drops the podman client; conmon keeps the container
    # running, and a restic inside it holds the repository lock until its own
    # deadline. The trap kills it by the id in the cidfile.
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=stopped STUB_BACKUP_SLEEP=3
    ("$driver" ssd --unit photos --no-maintenance) >"$work/stop.out" 2>&1 &
    pid=$!
    for _ in $(seq 100); do
        grep -q '^run ' "$log/podman" && break
        sleep 0.1
    done
    kill -TERM "$pid"
    rc=0
    wait "$pid" || rc=$?
    assert_equal "$rc" 143
    # The trap runs after the interrupted pipeline cleaned up, so it names the
    # container rather than reading an id that no longer exists.
    assert_logged '^kill --signal=KILL smortress-restic-ssd-photos-' "$log/podman"
}

@test "a timed-out run kills the container it started" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=slow STUB_BACKUP_SLEEP=5
    drive RESTIC_DEADLINE_LOCAL=1 RESTIC_DEADLINE_FIRST_LOCAL=1 \
        "$driver" ssd --unit photos --no-maintenance
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" timeout
    assert_logged '^kill --signal=KILL stubcid$' "$log/podman"
}

@test "a snapshot root may not shadow the sandbox" {
    if (
        # shellcheck source=/dev/null
        source hosts/server/scripts/restic-plane-common.sh
        stage_path_reserved /lib
    ); then :; else fail "/lib is not reserved"; fi
    if (
        # shellcheck source=/dev/null
        source hosts/server/scripts/restic-plane-common.sh
        stage_path_reserved /var
    ); then :; else fail "/var is not reserved"; fi
    if (
        # shellcheck source=/dev/null
        source hosts/server/scripts/restic-plane-common.sh
        stage_path_reserved /photos
    ); then fail "/photos is reserved"; fi
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/restic-plane-common.sh
        stage_path_valid raw/photos && stage_path_valid state/immich-postgres
    ) || fail "a real dataset is rejected"
}
