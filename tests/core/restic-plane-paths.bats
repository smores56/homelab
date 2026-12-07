#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane, offline: a recorded path set that went stale, and the
# listings the verifier reads it out of.
#
# One file of the suite that was tests/core/restic-plane.bats, split so bats
# can run the sections as parallel files (a file is one job). The stubs, the
# storage table, the scratch tree, the drivers and the case helpers are in
# tests/core/restic-plane-lib.bash.
#
#   bats tests/core/restic-plane-paths.bats
load ../helpers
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
