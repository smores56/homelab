#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane, offline: repository init, the sops-decrypt column, the seed and the image manifest.
#
# One file of the suite that was tests/core/restic-plane.bats, split so bats
# can run the sections as parallel files (a file is one job). The stubs, the
# storage table, the scratch tree, the drivers and the case helpers are in
# hosts/server/tests/restic-plane-lib.bash.
#
# Every scenario here runs its driver once and asserts everything that run
# proves: the mock matrix's one-assertion-per-restart shape spent a fresh repo
# and a fresh staging tree per assertion without proving anything more.
#
#   bats hosts/server/tests/restic-plane-init.bats
load ../../../tests/helpers
load ./restic-plane-lib

setup_file() { rp_setup_file; }
setup() { rp_setup; }

@test "init refuses an unmounted mountpoint and initialises nothing there" {
    init_unmounted_mountpoint
    assert_not_equal "$rc" 0
    refute_logged '^init' "$log/restic"
}

@test "init refuses a non-empty non-repository directory" {
    init_non_repository_directory
    assert_not_equal "$rc" 0
}

# The row is the only source of the repository path. Rewriting it in a copy of
# the scripts proves init reads it: a path init hardcoded instead would still be
# the fixture's `ssd/restic`, and the row's `ssd/custom` would never appear.
@test "init takes its repository path from the backend's row" {
    init_fixture
    local scripts=$work/row-scripts
    install -d -m 0755 "$scripts"
    cp hosts/server/scripts/restic-init.sh hosts/server/scripts/restic-plane-common.sh "$infra/scripts/"
    sed -i "s#^[[:space:]]*\[ssd\]=.*#  [ssd]='var-lib-restic-ssd.mount|restic-ssd|ssd/custom|weekly|10%,20GiB|-'#" \
        "$infra/scripts/restic-plane-common.sh"
    drive STUB_CAT_EXIT=0 "$infra/scripts/restic-init.sh" ssd
    assert_equal "$rc" 0
    assert_contains "$out" "ssd: $repos/ssd/custom is already initialised"
}

@test "sops-decrypt writes a value secret and keeps a document verbatim" {
    decrypt_listed_set
    assert_equal "$rc" 0
    assert_equal "$(cat "$dec/dst/restic-password.yaml")" "hunter2"
    assert_equal "$(cat "$dec/dst/canary.yaml")" "canary: sops-decrypt-ok"
}

@test "a missing age identity fails closed" {
    decrypt_without_identity
    assert_not_equal "$rc" 0
}

@test "a multi-key secret cannot be written as value" {
    decrypt_multi_key_value
    assert_not_equal "$rc" 0
}

@test "an unlisted ciphertext still fails closed" {
    decrypt_unlisted_ciphertext
    assert_not_equal "$rc" 0
}

@test "the seed copies the baked ciphertext root-only" {
    seeded_host
    assert_equal "$rc" 0
    assert_equal "$(cat "$seed/host/canary.yaml" 2>/dev/null)" "canary: baked"
    assert_equal "$(stat -c %a "$seed/host/canary.yaml" 2>/dev/null)" 600
    assert_equal "$(stat -c %a "$seed/host" 2>/dev/null)" 700
}

# A rotation lands in /var and must never be undone by the image's baked copy.
@test "a host copy is never overwritten" {
    seeded_then_rotated
    assert_equal "$(cat "$seed/host/canary.yaml")" "canary: rotated"
}

@test "a ciphertext the image added after the host's copy exists is seeded" {
    seeded_after_image_addition
    assert_equal "$rc" 0
    assert_equal "$(cat "$seed/host/restic-password.yaml" 2>/dev/null)" "password: baked"
    assert_equal "$(cat "$seed/host/canary.yaml")" "canary: rotated"
}

@test "nothing baked is not an error and copies nothing" {
    seeded_from_nothing
    assert_equal "$rc" 0
    if [[ -e $seed/host/canary.yaml ]]; then
        fail "the seed copied a ciphertext with nothing baked: $(cat "$seed/host/canary.yaml")"
    fi
}

# The mixed rotation the incident hit: one entry the host already rotated and one
# the image added. The manifest refresh must not touch the first, must seed the
# second, and the set has to match afterwards or every consumer fails.
@test "the seed applies the image manifest over the host's stale copy" {
    refresh_seeded
    assert_equal "$rc" 0
    if ! cmp -s "$refresh/hosts/server/secrets.manifest" "$refresh/host/secrets.manifest"; then
        fail "the host manifest is not the image's: $(cat "$refresh/host/secrets.manifest")"
    fi
    assert_equal "$(stat -c %a "$refresh/host/secrets.manifest" 2>/dev/null)" 644
    assert_equal "$(cat "$refresh/host/canary.yaml")" "canary: rotated"
    assert_equal "$(cat "$refresh/host/new-token.yaml" 2>/dev/null)" "token: baked"
}

@test "a host that only ran the seed decrypts the new set" {
    refresh_decrypted
    assert_equal "$rc" 0
    assert_equal "$(cat "$refresh/run/new-token.yaml" 2>/dev/null)" "sops-decrypt-ok"
    if [[ ! -s $refresh/run/canary.yaml ]]; then
        fail "the rotated ciphertext did not decrypt"
    fi
}

@test "a second seed run is a no-op, not a rewrite" {
    refresh_reseeded
    assert_equal "$rc" 0
    assert_equal "$(stat -c %i "$refresh/host/secrets.manifest")" "$manifest_inode"
}

@test "an image without a manifest leaves the host copy alone" {
    refresh_without_image_manifest
    assert_equal "$rc" 0
    assert_equal "$(cat "$refresh/host/secrets.manifest")" "canary.yaml  $me $mg 0600"
}

# --- 8. units cannot start before the dataset is ready ------------------
# The ordering is one check per dataset in the storage table, so the table is
# read here, where bats sources this file, and not inside a test body.
# shellcheck source=/dev/null
source hosts/server/scripts/storage-layout.sh

backup_service=hosts/server/units/systemd/restic-backup@.service

# T4 keeps the readiness instance per raw group even though the group is a
# directory inside one dataset, so the unit names `raw-files` and the like; the
# root's own instance is never used. The actual datasets keep one check each.
_readiness_keys=()
for _key in "${dataset_roots[@]}"; do
    if [[ $_key == raw ]]; then
        for _group in "${dataset_order[@]}"; do
            [[ $_group == raw/* ]] && _readiness_keys+=("$_group")
        done
    else
        _readiness_keys+=("$_key")
    fi
done
for _key in "${_readiness_keys[@]}"; do
    _instance=$(readiness_instance "$_key")
    register "the backup driver is ordered after zfs-ready@$_instance" \
        ordered_after_zfs_ready "$_instance"
done
unset _key _group _instance _readiness_keys

for _unit in var-lib-restic-ssd.mount var-lib-restic-hdd.mount \
    restic-init.service restic-backup-ssd.timer \
    restic-backup-hdd.timer restic-backup-r2.timer \
    restic-verify.timer; do
    register "the unit chain starts $_unit" unit_is_started "$_unit"
done
unset _unit

@test "retention keeps 14 daily, 8 weekly, 12 monthly" {
    maintenance_twice
    assert_logged 'forget .*--keep-daily 14 --keep-weekly 8 --keep-monthly 12' "$log/restic"
}

@test "a service with no recorded success gets one first attempt and records its failure" {
    first_upload_failing
    assert_equal "$(grep -c ' backup --host' "$log/restic" || true)" 1
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" failure
}

@test "the first upload can succeed" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="first1" STUB_VERIFIED_ID="first1v"
    drive "$driver" ssd --service photos --no-maintenance
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" success
}

@test "a service with a recorded success keeps the routine retries" {
    first_upload_then_failing_routine
    assert_equal "$(grep -c ' backup --host' "$log/restic" || true)" 2
}

@test "a success against another repository does not count as a success" {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="first1" STUB_VERIFIED_ID="first1v"
    drive "$driver" ssd --service photos --no-maintenance
    # Same state, different repository: the recorded success proves nothing about
    # the repository this run writes, so it is a first upload again.
    : >"$log/restic"
    jq '.repository = "s3:https://elsewhere.invalid/other"' \
        "$work/state/state/ssd-photos.json" >"$work/state/state/ssd-photos.json.tmp" &&
        mv "$work/state/state/ssd-photos.json.tmp" "$work/state/state/ssd-photos.json"
    export STUB_BACKUP_EXIT=1 STUB_BACKUP_ID=""
    drive RESTIC_ATTEMPTS=2 RESTIC_ATTEMPTS_FIRST=1 \
        "$driver" ssd --service photos --no-maintenance
    assert_equal "$(grep -c ' backup --host' "$log/restic" || true)" 1
}

# The deadline varies per service, which is what the run is actually given: the
# slow first upload outlives the routine deadline, the same slowness afterwards
# does not.
@test "a slow first upload is not killed by the routine deadline" {
    slow_first_upload
    assert_equal "$rc" 0
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.result')" success
}

@test "a slow routine run keeps the tighter deadline" {
    slow_first_upload
    : >"$log/restic"
    drive RESTIC_DEADLINE_LOCAL=2 "$driver" ssd --service photos --no-maintenance
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" timeout
}

@test "agent-local's routine run gets the long local deadline, the others keep the hourly one" {
    long_local_unit_seeded
    drive RESTIC_DEADLINE_LOCAL=2 RESTIC_DEADLINE_LOCAL_LONG=15 \
        "$driver" ssd --service agent-local --no-maintenance
    assert_equal "$(restic_state_json ssd-agent-local '.last_attempt.result')" success
    drive RESTIC_DEADLINE_LOCAL=2 RESTIC_DEADLINE_LOCAL_LONG=15 \
        "$driver" ssd --service photos --no-maintenance
    assert_equal "$(restic_state_json ssd-photos '.last_attempt.reason')" timeout
}

@test "agent-local's budgets follow its deadline" {
    # The freshness and expiry budgets are derived from the deadline the unit
    # actually gets, so the long attempt is not called stale while it is legal.
    budgets=$(RESTIC_ATTEMPTS=2 RESTIC_RETRY_SLEEP_LOCAL=60 \
        RESTIC_DEADLINE_LOCAL=1800 RESTIC_DEADLINE_LOCAL_LONG=14400 bash -c '
        source hosts/server/scripts/restic-plane-common.sh
        printf "%s %s %s\n" "$(max_age_for ssd agent-local)" \
          "$(run_expiry_for ssd agent-local)" "$(max_age_for ssd photos)"')
    assert_equal "$budgets" "33600 29520 8400"
}
