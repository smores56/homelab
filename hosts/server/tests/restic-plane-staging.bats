#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane, offline: stale staging, the mount gates and the retention filter.
#
# One file of the suite that was tests/core/restic-plane.bats, split so bats
# can run the sections as parallel files (a file is one job). The stubs, the
# storage table, the scratch tree, the drivers and the case helpers are in
# hosts/server/tests/restic-plane-lib.bash.
#
# Each gate is one driver run: the mock matrix re-ran the same job once per
# assertion, which only proved the stub was deterministic.
#
#   bats hosts/server/tests/restic-plane-staging.bats
load ../../../tests/helpers
load ./restic-plane-lib

setup_file() { rp_setup_file; }
setup() { rp_setup; }

@test "the backup binds the run snapshot behind each recorded path and never mutates ZFS" {
    backup_exit_0
    backup_run=$(grep ' backup --host' "$log/podman")
    [[ -n $backup_run ]] || fail "the backup started no container"
    # One bind per recorded path: the raw group is a child dataset, so its own
    # snapshot root is what carries the files.
    assert_contains "$backup_run" "--volume $(run_path_for /raw/photos):/raw/photos:ro"
    assert_contains "$backup_run" "--volume $(run_path_for /state/immich):/state/immich:ro"
    # The parent raw snapshot holds an empty photos directory and must not be
    # staged over a mounted group.
    if grep -qF -- "--volume $(run_root_for raw):/raw:ro" <<<"$backup_run"; then
        fail "the parent raw snapshot was staged over the group"
    fi
    # The run snapshot is T5's; the driver reads it and nothing else. Two
    # .zfs bind sources is the whole staging contract.
    assert_equal "$(grep -o -- ".zfs/snapshot/run-${RUN_ID}[^ ]*" <<<"$backup_run" | wc -l)" 2
    assert_equal "$(cat "$log/zfs")" ""
}

@test "a missing run root fails the service before any container" {
    run_with_missing_run_root
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" run-snapshot-missing
    refute_logged '^backup ' "$log/restic"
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
    if grep -nE -- '--tag "unit:\$[a-z]+" --tag verified' "${plane_scripts[@]}"; then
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
    if grep -qE -- '--keep-last|--keep-within|--keep-tag|unlock' "${plane_scripts[@]}"; then
        fail "a retention command keeps a wildcard bucket or unlocks routinely"
    fi
}

@test "no restic write bypasses the lock wait" {
    # restic_with_lock/restic_staged_with_lock are the only callers that carry
    # --retry-lock; a write run through the engine directly would fail on a lock
    # instead of waiting it out, which is the window that blocked forget and
    # prune on 2026-11-25 (#138).
    if grep -nE -- 'restic_run[^#]*(backup|forget|prune|tag|check)\b' \
        "${plane_scripts[@]}"; then
        fail "a restic write runs without the lock wait"
    fi
}

# The engine lives in the pinned image and is started in one place. A host
# `restic` invocation would be a binary the plane does not use, and a `podman
# run` written out in a driver would be a container built outside the boundary
# the runner fixes (name, cidfile, mounts, capabilities).
@test "the engine is started by the runner, never by a host restic" {
    plane=(hosts/server/scripts/restic-plane-common.sh "${plane_scripts[@]}")
    host_calls=$(grep -nE -- '(^|[;&|]|\$\()[[:space:]]*restic([[:space:]]|$)' "${plane[@]}" || true)
    assert_equal "$host_calls" ""
    bypass=$(grep -nE -- '(["'\'']?\$\{?podman_bin\}?["'\'']?|podman)[[:space:]]+(run|start|create)([[:space:]]|$)' \
        "${plane[@]}" || true)
    assert_equal "$bypass" ""
    assert_equal "$(grep -h -- '--entrypoint /usr/bin/restic' "${plane[@]}" | wc -l)" 1
}

# A stop in any of the four drivers has to reach the container: verify, init and
# the drill hold a repository lock for hours too, and a dropped podman client
# leaves a rootful restic behind.
@test "every driver installs the stop handling" {
    for script in backup verify init restore-drill; do
        file=hosts/server/scripts/restic-$script.sh
        grep -q 'restic_install_stop_trap' "$file" ||
            fail "$file does not install the stop trap"
    done
}

@test "no bulk deletion of snapshot sets or repository roots" {
    if grep -qE -- 'forget .*\*|rm -rf[^#]*(/var/lib/restic|/var/lib/homelab/restic)' \
        "${plane_scripts[@]}"; then
        fail "something deletes snapshot sets or repository roots in bulk"
    fi
}

# --- 6. the snapshot-internal path shape --------------------------------

@test "a service records its stable run-snapshot paths" {
    backup_exit_0
    assert_logged '--one-file-system --json /raw/photos /state/immich' "$log/restic"
}

@test "the recorded path set names no host or ZFS path" {
    backup_exit_0
    assert_equal "$(restic_state_json ssd-photos '.paths | sort | join(",")')" \
        "/raw/photos,/state/immich"
}

# Syncthing's version history is a plain directory beside its config under the
# state root, so the service records the directory that holds both. A path named
# after the config dataset alone would leave the history out of every snapshot.
@test "the files service records the whole Syncthing state directory" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="complete1"
    drive "$driver" ssd --service files --no-maintenance
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-files '.paths | sort | join(",")')" \
        "/raw/files,/state/syncthing"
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

# The stage binds are dataset roots owned by their service account at 0750, and a
# root whose DAC_OVERRIDE is dropped is subject to that mode: every scan then
# fails `open /lib/immich/postgres: permission denied` and the plane records an
# empty snapshot (extension d13fb9ed). The one capability is part of every run --
# the local and r2 shapes, and the staged backup that consumes the dataset mounts
# along with the unstaged calls around it.
@test "every run adds back the one capability the read needs" {
    backup_exit_0
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="r2cap"
    drive "$driver" r2 --service photos --no-maintenance
    assert_equal "$rc" 0
    assert_logged ' backup --host' "$log/podman"
    runs=$(grep -c '^run ' "$log/podman")
    ((runs > 0)) || fail "the runs started no container"
    for flag in '--cap-drop=all' '--cap-add=DAC_OVERRIDE'; do
        missing=$(grep '^run ' "$log/podman" | grep -vcF -- "$flag" || true)
        assert_equal "$missing" 0
    done
    # DAC_OVERRIDE covers the open and the directory search together, so the read
    # path needs nothing beside it. CHOWN is the restore's alone: a backup never
    # changes an owner, and granting it here would widen every run for it.
    refute_logged 'DAC_READ_SEARCH' "$log/podman"
    refute_logged 'CHOWN\|FOWNER' "$log/podman"
}

@test "a local repository is bound read-write and gets no network" {
    backup_exit_0
    assert_logged "--volume $repos/ssd:$repos/ssd:rw" "$log/podman"
    assert_logged '--network none' "$log/podman"
    refute_logged '--network host' "$log/podman"
}

@test "the R2 backup binds the cache and the password file but no local repository" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=r2one
    drive "$driver" r2 --service photos --no-maintenance
    assert_equal "$rc" 0
    assert_logged "--volume $work/cache:$work/cache:rw" "$log/podman"
    # The password file itself: the R2 keys arrive through the environment, so
    # the rest of the secrets directory has no reason to cross into the image.
    assert_logged "--volume $fx/secrets/restic-password.yaml:$fx/secrets/restic-password.yaml:ro" "$log/podman"
    refute_logged "--volume $fx/secrets:$fx/secrets" "$log/podman"
    assert_logged '--network host' "$log/podman"
    refute_logged "--volume $repos" "$log/podman"
    refute_logged '--network none' "$log/podman"
}

@test "the R2 backup carries the credentials through the environment" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=r2two
    drive "$driver" r2 --service photos --no-maintenance
    assert_equal "$rc" 0
    for var in RESTIC_PASSWORD_FILE RESTIC_CACHE_DIR AWS_ACCESS_KEY_ID \
        AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION; do
        assert_logged "-e $var " "$log/podman"
    done
    refute_logged 'stub-secret' "$log/podman"
}

@test "a run without the pinned image fails the attempt and starts no container" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=should-not-happen
    drive RESTIC_IMAGE= "$driver" ssd --service photos --no-maintenance
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" engine-missing
    refute_logged '^run ' "$log/podman"
}

@test "a run without podman fails the attempt and starts no container" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=should-not-happen
    drive PODMAN_BIN=/nonexistent/podman "$driver" ssd --service photos --no-maintenance
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" engine-missing
    refute_logged '^run ' "$log/podman"
}

@test "a stop kills the restic container instead of leaving it holding the lock" {
    # A systemd stop only drops the podman client; conmon keeps the container
    # running, and a restic inside it holds the repository lock until its own
    # deadline. The trap kills it by the id in the cidfile.
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=stopped STUB_BACKUP_SLEEP=3
    ("$driver" ssd --service photos --no-maintenance) >"$work/stop.out" 2>&1 &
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
    assert_logged '^kill --signal=KILL restic-ssd-photos-' "$log/podman"
}

# A service that a previous run left a snapshot for reaps it before the backup:
# an unstaged restic call between the stage binds and the backup that consumes
# them. The runner must keep the run-root mounts for the backup after its own
# unstaged listing, or the backup archives an empty tree under the right names.
@test "a service with a snapshot to reap still carries its run snapshot binds" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=complete1 STUB_VERIFIED_ID=complete1v
    seed_restic_state ssd photos failure 3 incomplete1
    seed_pending_reap ssd photos incomplete1
    drive "$driver" ssd --service photos --no-maintenance
    assert_equal "$rc" 0
    assert_logged ' forget incomplete1' "$log/restic"
    backup_run=$(grep ' backup --host' "$log/podman")
    [[ -n $backup_run ]] || fail "the backup started no container"
    assert_contains "$backup_run" "--volume $(run_path_for /raw/photos):/raw/photos:ro"
    assert_contains "$backup_run" "--volume $(run_path_for /state/immich):/state/immich:ro"
    # The stub writes the cidfile where podman does and refuses a directory that
    # is gone, so a backup that reached restic had a cidfile whose parent existed.
    assert_contains "$backup_run" '--cidfile '
}

# bash defers a trap until the interrupted pipeline returns, so the handle the
# trap has is whatever call is in flight -- not the name an earlier call
# captured. The reap makes an unstaged call first, with a container and a name of
# its own; the stop must reach the backup's container, which is the live one and
# holds the lock.
@test "a stop during the backup kills the backup's container, not the reaped one" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=stopped STUB_BACKUP_SLEEP=3
    seed_restic_state ssd photos failure 3 incomplete1
    seed_pending_reap ssd photos incomplete1
    ("$driver" ssd --service photos --no-maintenance) >"$work/stop.out" 2>&1 &
    pid=$!
    for _ in $(seq 100); do
        grep -q ' backup --host' "$log/podman" && break
        sleep 0.1
    done
    kill -TERM "$pid"
    rc=0
    wait "$pid" || rc=$?
    assert_equal "$rc" 143
    live=$(sed -n 's/.*--name \([^ ]*\).*/\1/p' <<<"$(grep ' backup --host' "$log/podman")")
    [[ -n $live ]] || fail "the backup started no named container"
    reaped=$(sed -n 's/.*--name \([^ ]*\).*/\1/p' <<<"$(grep ' snapshots ' "$log/podman" | head -n1)")
    [[ -n $reaped && $reaped != "$live" ]] ||
        fail "expected a separate container for the unstaged call, got ${reaped:-none}"
    assert_logged "^kill --signal=KILL $live\$" "$log/podman"
    refute_logged "^kill --signal=KILL $reaped\$" "$log/podman"
}

@test "a timed-out run kills the container it started" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=slow STUB_BACKUP_SLEEP=5
    drive RESTIC_DEADLINE_LOCAL=1 RESTIC_DEADLINE_FIRST_LOCAL=1 \
        "$driver" ssd --service photos --no-maintenance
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
