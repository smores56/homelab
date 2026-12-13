#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane, offline: a recorded path set that went stale, and the
# listings the verifier reads it out of.
#
# One file of the suite that was tests/core/restic-plane.bats, split so bats
# can run the sections as parallel files (a file is one job). The stubs, the
# storage table, the scratch tree, the drivers and the case helpers are in
# hosts/server/tests/restic-plane-lib.bash.
#
#   bats hosts/server/tests/restic-plane-paths.bats
load ../../../tests/helpers
load ./restic-plane-lib

setup_file() { rp_setup_file; }
setup() { rp_setup; }

# --- 5b. a service that gained a path reconciles its recorded set --------
#
# The verifier reads .paths from the state the backup driver wrote, because that
# is the set actually archived. When a path joins a service after it has run,
# the stored set is stale until the next successful run. Without the rewrite the
# verifier keeps comparing new snapshots against the old paths and the service
# can never be fresh again, which holds every deploy.
@test "a service whose path set changed backs up and records the set it archived" {
    stale_recorded_path_set
    export STUB_BACKUP_ID=reconcile1 STUB_BACKUP_TREE=treeR
    drive "$driver" ssd --service photos --no-maintenance
    assert_equal "$rc" 0
    assert_equal "$(jq -c '.paths | sort' "$work/state/state/ssd-photos.json")" \
        "$(service_paths photos | jq -c 'sort')"
}

# --- 5c. a stale recorded path set is not called fresh ---------------------
#
# The local query prefers the state's recorded set while it still matches the
# table. After a path joins a service and before its first new-family backup,
# the recorded set is stale; using it would report a pre-change snapshot as
# fresh while the new path has never been backed up.
@test "a snapshot from the old path family is not fresh" {
    stale_recorded_path_set
    STUB_SNAPSHOTS_JSON=$(jq -cn --arg t "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        --arg run "$RUN_ID" '
        [{id: "oldfam", time: $t, hostname: "smortress", paths: ["/photos"],
          tags: ["run:" + $run, "unit:photos", "host:smortress", "verified"]}]')
    export STUB_SNAPSHOTS_JSON
    drive hosts/server/scripts/restic-verify.sh --local --json
    assert_equal "$(jq -r '.ssd.services.photos.fresh' <<<"$out")" false
}

# --- 5d. one listing answers every service -------------------------------
#
# The hourly evaluation judges every service against every backend. restic
# answers a listing from the repository's whole index whatever tag filter it
# carries, so the verifier lists each backend once and partitions that listing
# by the `unit:` tag: one read where a query per service made a dozen (SDLC
# #1193). Every due service is fresh here, which is the run the host makes when
# the plane is healthy — the per-service verdicts have to survive the partition,
# not just the read count.
@test "the aggregate evaluation lists each backend once for every service" {
    local service
    for service in $hourly_services; do
        seed_restic_state ssd "$service"
        seed_restic_state hdd "$service"
    done
    for service in $rp_service_paths; do
        seed_restic_state r2 "${service%%=*}"
    done
    drive hosts/server/scripts/restic-verify.sh --no-ping
    assert_equal "$rc" 0
    # The engine adds --retry-lock before the subcommand, hence the gap.
    assert_equal "$(count_in "$log/restic" '/ssd/restic .* snapshots')" 1
    assert_equal "$(count_in "$log/restic" '/hdd/restic .* snapshots')" 1
    assert_equal "$(count_in "$log/restic" 's3:.* snapshots')" 1
    assert_contains "$out" "ok   ssd/photos snapshot strepo"
    assert_contains "$out" "ok   hdd/books snapshot strepo"
}

# --- 5e. one inventory row is the only spelling of a destination ---------
#
# A path each script concatenates for itself is how the reader and the writer
# drift apart. Every backend's row is the one source of its repository path: a
# missing row and a field the row does not carry are errors, never the empty
# string that would become a silently wrong path.
common=hosts/server/scripts/restic-plane-common.sh

field_of() { # <backend> <field>
    bash -c 'source "$1"; repository_field "$2" "$3"' _ "$common" "$1" "$2"
}

@test "every backend carries a complete repository row" {
    local backend field
    for backend in ssd hdd r2; do
        for field in mount_unit identity path cadence capacity repository_id; do
            run field_of "$backend" "$field"
            assert_success
            [[ -n $output ]] || fail "$backend carries no $field"
        done
    done
}

@test "a backend with no row fails instead of printing an empty path" {
    run field_of archive path
    assert_failure
    assert_output --partial "unknown repository backend: archive"
    [[ -n $output ]] || fail "a missing row printed an empty value"
}

@test "a field the row does not carry fails" {
    run field_of ssd colour
    assert_failure
    assert_output --partial "unknown repository field: colour"
    [[ -n $output ]] || fail "an unknown field printed an empty value"
}

@test "a row that does not carry the field fails instead of returning empty" {
    run bash -c 'source "$1"; repository_inventory[ssd]="var-lib-restic-ssd.mount|restic-ssd|ssd/restic"; repository_field ssd cadence' \
        _ "$common"
    assert_failure
    assert_output --partial "ssd: repository row has no cadence"
    [[ -n $output ]] || fail "a short row printed an empty value"
}

@test "a row that stops before the declared repository id fails instead of skipping the check" {
    run bash -c 'source "$1"; repository_inventory[ssd]="var-lib-restic-ssd.mount|restic-ssd|ssd/restic|weekly|10%,20GiB"; repository_field ssd repository_id' \
        _ "$common"
    assert_failure
    assert_output --partial "ssd: repository row has no repository_id"
    [[ -n $output ]] || fail "a short row printed an empty value"
}

@test "the composed repository path is the row's path below restic_base" {
    local backend expected
    for backend in ssd hdd; do
        expected=$RESTIC_BASE/$(field_of "$backend" path)
        run bash -c 'source "$1"; repo_for "$2"' _ "$common" "$backend"
        assert_success
        assert_output "$expected"
    done
    run bash -c 'source "$1"; repo_for r2' _ "$common"
    assert_success
    assert_output "$(field_of r2 path)"
}
