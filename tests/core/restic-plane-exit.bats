#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane, offline: the backup driver's exit codes, its locks, and the daily maintenance.
#
# One file of the suite that was tests/core/restic-plane.bats, split so bats
# can run the sections as parallel files (a file is one job). The stubs, the
# storage table, the scratch tree, the drivers and the case helpers are in
# tests/core/restic-plane-lib.bash.
#
# Each exit code, lock case and maintenance stamp is one driver run: a second
# run of the same scenario can only restate what the first already recorded.
#
#   bats tests/core/restic-plane-exit.bats
load ../helpers
load ./restic-plane-lib

setup_file() { rp_setup_file; }
setup() { rp_setup; }

# --- 1. exit codes -------------------------------------------------------

@test "exit 1 is a failed run with its own reason and no verified tag" {
    backup_exit_1
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" failure
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" exit-1
    refute_logged '^tag ' "$log/restic"
}

# exit 3 is restic's incomplete-snapshot code: the snapshot exists in the
# repository, so its id is what a later reap has to remove, and it is never a
# recovery point.
@test "exit 3 records its reason and the incomplete snapshot for reaping" {
    backup_exit_3
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" exit-3
    assert_equal "$(restic_state_json ssd-photos '.pending_reap[0]')" incomplete1
    refute_logged '^tag ' "$log/restic"
}

@test "exit 0 succeeds, is recorded and is tagged verified" {
    backup_exit_0
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" success
    assert_equal "$(restic_state_json ssd-photos '.final.snapshot')" complete1
    assert_logged 'tag --add verified complete1' "$log/restic"
}

@test "a second verified snapshot does not shadow the one this run wrote" {
    backup_with_two_verified_snapshots
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.final.snapshot')" newer2
    staged=$(mount_for raw/photos)/.zfs/snapshot/ssd/photos
    [[ ! -e $staged || -z $(ls -A "$staged" 2>/dev/null) ]] ||
        fail "the staging snapshot survived the run"
}

# restic tag rewrites the snapshot, so the id changes; recording the pre-tag id
# would report a snapshot that no longer exists.
@test "the post-tag snapshot ID is the one recorded" {
    backup_with_retagged_snapshot
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos .final.snapshot)" tagged1
    assert_logged 'tag --add verified pretag1' "$log/restic"
}

# A snapshot that was written but never tagged verified is not a recovery point,
# so the run fails and reaps it by the id it knows.
@test "a failing tag fails the run and reaps the untagged snapshot" {
    backup_with_failing_tag
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" tag-failed
    assert_equal "$(restic_state_json ssd-photos '.pending_reap[0]')" complete2
}

# restic exit 11 is a lock failure: remove only stale locks, then retry once.
@test "a stale lock is removed and the retry succeeds" {
    backup_with_stale_lock
    assert_equal "$rc" 0
    assert_logged ' unlock' "$log/restic"
}

# The wait is the other half: a lock a stopped or still-running writer holds is
# waited on, not failed on, so a stop does not make the repository unusable for
# the next attempt (#138).
@test "a write waits for a live lock instead of failing on it" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="waits1"
    drive "$driver" ssd --unit photos --no-maintenance
    assert_logged '--retry-lock 2m backup' "$log/restic"
}

# --- 1b. maintenance is due once a day, not once a run -------------------
# The stamps are what make forget/prune daily and the data check weekly. An
# empty stamp read as "never ran", so every hourly run pruned and read 1/30 of
# the repository: on 2026-11-26 the host logged "maintenance ok" at 10:05, 11:05
# and 12:05.
@test "maintenance runs once a day and the second run says why it skipped" {
    maintenance_twice
    assert_equal "$prunes_first" 1
    assert_equal "$checks_first" 1
    assert_equal "$(grep -c ' prune' "$log/restic")" "$prunes_first"
    assert_equal "$(grep -c ' check ' "$log/restic")" "$checks_first"
    assert grep -qF 'ssd: maintenance not due' <<<"$out"
}

# --- 1c. exit 0 is not proof: the summary decides ------------------------
# The 2026-12 empty-snapshot failure (extension d13fb9ed): restic exited 0 with a
# snapshot id while its summary said error_count 1, because every dataset root at
# 0750 was unreadable to the dropped-capability root it ran as. The plane tagged
# that empty snapshot verified, so a restore would have produced nothing.

@test "a summary that reports errors fails the run and is never tagged" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="errors1" STUB_BACKUP_ERRORS=1 STUB_BACKUP_FILES=3
    drive "$driver" ssd --unit photos --no-maintenance
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" failure
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" summary-errors
    assert_equal "$(restic_state_json ssd-photos '.pending_reap[0]')" errors1
    refute_logged '^tag ' "$log/restic"
}

@test "a snapshot that archived no file from a non-empty dataset is not verified" {
    seed_staged_tree raw/photos
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="empty1" STUB_BACKUP_FILES=0
    drive "$driver" ssd --unit photos --no-maintenance
    assert_not_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" empty-snapshot
    assert_equal "$(restic_state_json ssd-photos '.pending_reap[0]')" empty1
    refute_logged '^tag ' "$log/restic"
}

# The other half: the guard fails a run that lost its data, not a dataset that has
# none. Every staged tree empty and no file archived is a snapshot of empty trees.
@test "a genuinely empty dataset still archives and is verified" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="emptyok" STUB_BACKUP_FILES=0
    drive "$driver" ssd --unit photos --no-maintenance
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" success
    assert_logged 'tag --add verified emptyok' "$log/restic"
}

@test "a summary with files and no error stays green" {
    seed_staged_tree raw/photos
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="clean1" STUB_BACKUP_FILES=42
    drive "$driver" ssd --unit photos --no-maintenance
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" success
    assert_logged 'tag --add verified clean1' "$log/restic"
}
