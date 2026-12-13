#!/usr/bin/env bats
# bats file_tags=core
# The verifier's destination signals: free space under the row's floor, a
# maintenance check stamp older than twice the row's cadence, a maintenance
# result that recorded failure, and a repository id that is not the declared
# one. Each is a property of the backend, so one page names it once.
#
# The stubs, the storage table, the scratch tree and the drivers live in
# hosts/server/tests/restic-plane-lib.bash.
#
#   bats hosts/server/tests/restic-plane-verify.bats
load ../../../tests/helpers
load ./restic-plane-lib

setup_file() { rp_setup_file; }
setup() { rp_setup; }

# seed_healthy_plane: every service the aggregate evaluation owes, with the
# maintenance state a healthy day leaves behind. The fixture's df is healthy
# unless a case says otherwise.
seed_healthy_plane() {
    local service
    for service in $hourly_services; do
        seed_restic_state ssd "$service"
        seed_restic_state hdd "$service"
    done
    for service in $rp_service_paths; do
        seed_restic_state r2 "${service%%=*}"
    done
}

@test "free space under the percentage floor names the backend and the measurement" {
    seed_healthy_plane
    # 5% free (95% used) with 50 GiB available: only the percentage floor is
    # breached, so the finding has to be the percentage one.
    export STUB_DF_OUTPUT=$'Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/stub 1048576000 996147200 52428800 95% /stub'
    drive hosts/server/scripts/restic-verify.sh --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd: free space 5% on $RESTIC_BASE/ssd"
    assert_contains "$out" "below the floor 10%"
}

@test "free space under the GiB floor names the backend and the measurement" {
    seed_healthy_plane
    # 50% free (the percentage floor is met) with 10 GiB available.
    export STUB_DF_OUTPUT=$'Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/stub 20971520 10485760 10485760 50% /stub'
    drive hosts/server/scripts/restic-verify.sh --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd: free space 10 GiB on $RESTIC_BASE/ssd"
    assert_contains "$out" "below the floor 20 GiB"
}

@test "a maintenance check stamp older than twice the cadence names the backend and its age" {
    seed_healthy_plane
    # 1,300,000 s is past twice the weekly cadence (1,209,600 s).
    touch -d "@$(( $(date -u +%s) - 1300000 ))" "$work/state/maintenance/ssd.check"
    drive hosts/server/scripts/restic-verify.sh --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd: maintenance check stamp is 1300"
    assert_contains "$out" "old (maximum 1209600s)"
}

@test "a maintenance result that recorded failure names the backend and its time" {
    seed_healthy_plane
    jq '.result = "failure" | .exit = 1 | .end = "2026-12-08T00:00:00Z"' \
        "$work/state/state/ssd-maintenance.json" >"$work/state/state/ssd-maintenance.json.tmp" &&
        mv "$work/state/state/ssd-maintenance.json.tmp" \
            "$work/state/state/ssd-maintenance.json"
    drive hosts/server/scripts/restic-verify.sh --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd: maintenance recorded failure at 2026-12-08T00:00:00Z"
}

# row_scripts <repository id>: a copy of the verifier and its vocabulary with
# the ssd row's declared id rewritten, the way restic-plane-init.bats proves
# the repository path comes from the row. The shipped row stays `-`, so this is
# the only place a declared id exists.
row_scripts() {
    local id=$1 scripts=$work/row-scripts
    install -d -m 0755 "$scripts"
    cp hosts/server/scripts/restic-verify.sh \
        hosts/server/scripts/restic-plane-common.sh "$infra/scripts/"
    sed -i "s#^[[:space:]]*\[ssd\]=.*#  [ssd]='var-lib-restic-ssd.mount|restic-ssd|ssd/restic|weekly|10%,20GiB|$id'#" \
        "$infra/scripts/restic-plane-common.sh"
    printf '%s\n' "$scripts"
}

# drive_row <repository id>: run the copied verifier, which reads the rewritten
# row instead of the shipped `-`.
drive_row() {
    local scripts
    scripts=$(row_scripts "$1")
    drive NOTIFY_LIB=$repo_root/infra/scripts/lib/notify.sh \
        "$infra/scripts/restic-verify.sh" --no-ping
}

@test "a repository id that is not the declared one names both ids" {
    seed_healthy_plane
    drive_row declared1
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd: repository id stubrepo does not match the declared declared1"
    # The mismatch must not be reported once per service.
    assert_equal "$(grep -c 'does not match the declared' <<<"$out")" 1
}

@test "a declared repository id that matches is not a finding" {
    seed_healthy_plane
    drive_row stubrepo
    assert_equal "$rc" 0
    if grep -q 'does not match the declared' <<<"$out"; then
        fail "a matching repository id was reported as a mismatch"
    fi
}

@test "a healthy plane passes capacity, maintenance and identity together" {
    seed_healthy_plane
    drive hosts/server/scripts/restic-verify.sh --no-ping
    assert_equal "$rc" 0
    assert_contains "$out" "all destinations are fresh"
}
