#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane against a real repository (SDLC #1121, T3): the real restic
# creates, backs up, tags and reads a local repository in the test's own scratch
# tree, and the plane's own verifier judges it. Nothing here reaches the
# network: the repository is a directory, the password is a file, and the only
# HTTP client in play is a stub that records every call it is asked to make.
#
# What the stubbed matrix used to assert about snapshot shape, tag filtering,
# path sets, freshness and the newer-failed-attempt rule is asserted here
# against restic's own output instead of a JSON fixture.
#
#   bats tests/core/restic-integration.bats
load ../helpers

verify=hosts/server/scripts/smortress-restic-verify.sh
init=hosts/server/scripts/smortress-restic-init.sh
unit=photos

# unit_paths <unit>: the recorded path set the storage table names for the unit,
# as the snapshot carries it. The verifier compares a snapshot's paths against
# exactly this list, so the fixture backs up this list and no copy of it.
unit_paths() {
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/storage-layout.sh
        unit_paths_json "$1" x | jq -r '.[]'
    )
}

# stage_json <unit>: the same set as one JSON array, for a state document.
stage_json() {
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/storage-layout.sh
        unit_paths_json "$1" x
    )
}

# stage_binds <unit> <backend>: "<stage path>\t<scratch source>" per dataset. The
# stage path is what a snapshot records (`/photos`, `/lib/immich/postgres`) and
# does not exist on the test machine; production binds each dataset's snapshot
# directory there inside bwrap, and so does the fixture.
stage_binds() {
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/storage-layout.sh
        local key
        for key in $(unit_keys "$1"); do
            printf '%s\t%s/.zfs/snapshot/%s\n' \
                "$(dataset_stage_path "$key")" "$(mountpoint_for "$key")" "$2"
        done
    )
}

# The scratch plane: the two local repository roots, the unit's mountpoints, the
# secrets file restic reads its password from, the durable state tree the
# verifier joins against, and a mountinfo that says the repository root is a
# mountpoint (a test directory is not one, and the verifier must not treat a
# repository under an unmounted root as usable).
setup() {
    command -v restic >/dev/null 2>&1 || skip "restic is not on PATH"
    work=$BATS_TEST_TMPDIR/work
    fixture=$work/fixture
    state=$work/state
    secrets=$work/secrets
    install -d -m 0700 "$secrets" "$state"
    install -d -m 0755 "$work/restic/ssd" "$work/restic/hdd" "$work/bin" "$fixture"
    printf 'hunter2\n' >"$secrets/restic-password.yaml"
    chmod 0600 "$secrets/restic-password.yaml"
    printf '36 25 8:1 / %s/ssd rw,relatime - ext4 /dev/sdb1 rw\n37 25 8:2 / %s/hdd rw,relatime - ext4 /dev/sda1 rw\n' \
        "$work/restic" "$work/restic" >"$work/mountinfo"

    # The one HTTP client the aggregate mode can reach, and a record of every
    # call: the local mode must never touch it.
    cat >"$work/bin/curl" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "${*: -1}" >>"$CURL_LOG"
exit "${STUB_CURL_EXIT:-0}"
STUB
    chmod 0755 "$work/bin/curl"

    export STORAGE_MOUNT_ROOT=$fixture RESTIC_BASE=$work/restic
    export RESTIC_STATE_ROOT=$state RESTIC_CACHE_DIR=$work/cache
    export SMORTRESS_SECRETS_DIR=$secrets RESTIC_MOUNTINFO=$work/mountinfo
    export RESTIC_PASSWORD_FILE=$secrets/restic-password.yaml
    export RESTIC_HOST=smortress CURL_BIN=$work/bin/curl CURL_LOG=$work/curl
    export STUB_CURL_EXIT=0
    # The host's own retry and deadline knobs are not under test; keep a failing
    # verdict from waiting them out.
    export RESTIC_ATTEMPTS=1 RESTIC_RETRY_SLEEP_LOCAL=0
}

# seed_paths <backend>: the unit's staging tree for that backend, at the paths
# the storage table names. A unit's path set carries the backend, so the ssd and
# hdd repositories hold different paths and each is backed up from its own.
seed_paths() {
    local stage source unit=${backup_unit:-$unit}
    pairs=()
    paths=()
    while IFS=$'\t' read -r stage source; do
        install -d -m 0755 "$source"
        printf 'fixture\n' >"$source/one.txt"
        pairs+=("$stage" "$source")
        paths+=("$stage")
    done < <(stage_binds "$unit" "$1")
}

# init_repository <backend>: a real repository at the path the plane uses for
# that backend, with the password file the plane's decrypt writes.
init_repository() {
    restic -r "$RESTIC_BASE/$1/restic" init >/dev/null 2>&1
}

# back_up <backend> [<restic backup flag>...]: one snapshot of the unit's tree,
# tagged the way the driver tags it. The snapshot id lands in `sid`.
#
# The recorded paths are absolute (/photos, /lib/immich/postgres) and this
# machine's / is read-only, so restic runs chrooted into a scratch root where
# they exist — the same shape production gives it with bwrap's bind mounts.
# The repository goes in and comes back out around the run.
#
# The run's own stderr is kept: unshare, chroot and restic each report why they
# stopped there, and a discarded stderr turns any of them into a silent empty
# snapshot id that names no cause.
back_up() {
    local backend=$1
    shift
    seed_paths "$backend"
    local root=$work/root-$backend i stage source rc=0
    local json=$work/backup-$backend.json stderr=$work/backup-$backend.log why
    rm -rf "$root"
    install -d -m 0755 "$root/tmp"
    cp -- "$(readlink -f "$(command -v restic)")" "$root/restic"
    for ((i = 0; i < ${#pairs[@]}; i += 2)); do
        stage=${pairs[i]}
        source=${pairs[i + 1]}
        install -d -m 0755 "$root$(dirname -- "$stage")"
        cp -a -- "$source" "$root$stage"
    done
    cp -a -- "$RESTIC_BASE/$backend/restic" "$root/repo"
    unshare --map-root-user \
        env -u RESTIC_PASSWORD_FILE -u RESTIC_CACHE_DIR -u RESTIC_REPOSITORY \
        TMPDIR=/tmp RESTIC_PASSWORD="$(cat -- "$RESTIC_PASSWORD_FILE")" \
        chroot "$root" /restic --no-cache -r /repo backup \
        --host "$RESTIC_HOST" --tag "unit:$unit" --tag "host:$RESTIC_HOST" \
        --json "$@" "${paths[@]}" 2>"$stderr" >"$json" || rc=$?
    sid=$(jq -r 'select(.message_type == "summary") | .snapshot_id' "$json")
    rm -rf -- "$RESTIC_BASE/$backend/restic"
    cp -a -- "$root/repo" "$RESTIC_BASE/$backend/restic"
    rm -rf -- "$root"
    if [[ -z $sid ]]; then
        why=$(cat -- "$stderr" "$json")
        fail "backing up $backend wrote no snapshot (exit $rc): $why"
    fi
}

# tag_verified <backend> <snapshot>: the plane's tag step. `restic tag` rewrites
# the snapshot, so the id it returns is the one the repository holds afterwards.
tag_verified() {
    restic -r "$RESTIC_BASE/$1/restic" tag --add verified "$2" >/dev/null 2>&1
    restic -r "$RESTIC_BASE/$1/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null |
        jq -r '.[0].id // empty'
}

# verified_repository <backend>: init, back up and tag, leaving the verified id
# in `verified_id`. The common case for every freshness test.
verified_repository() {
    init_repository "$1"
    back_up "$1"
    verified_id=$(tag_verified "$1" "$sid")
    [[ -n $verified_id ]] || fail "the snapshot was not tagged verified: $sid"
}

# seed_state <backend> <unit> <result> <snapshot>: the durable state and journal
# a run with that result leaves, for the one unit under test. The path set is
# the table's, which is what a successful run records.
seed_state() {
    local backend=$1 name=$2 result=$3 snap=$4 now
    now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    install -d -m 0700 "$state/state" "$state/journal"
    jq -n --arg b "$backend" --arg u "$name" --arg now "$now" \
        --arg result "$result" --arg snap "$snap" \
        --argjson p "$(stage_json "$name")" '
        {schema: 2, backend: $b, unit: $u, host: "smortress",
         repository: "test",
         paths: $p,
         last_attempt: {n: 1, start: $now, end: $now, exit: 0,
                        result: $result, reason: (if $result == "success" then "" else "exit-3" end),
                        snapshot: (if $result == "success" then $snap else null end)},
         last_success: (if $result == "success" then {end: $now, snapshot: $snap} else null end),
         final: (if $result == "success" then {end: $now, snapshot: $snap} else null end),
         pending_reap: []}' >"$state/state/$backend-$name.json"
    jq -cn --arg result "$result" --arg snap "$snap" '
        {schema: 2, attempt: 1, result: $result,
         snapshot: (if $result == "success" then $snap else null end)}' \
        >"$state/journal/$backend-$name.jsonl"
}

verify_local() { # the gate's question: one read-only query per backend
    rc=0
    out=$("$verify" --local --json 2>"$work/verify-stderr") || rc=$?
}

verify_plane() { # the hourly evaluation, with the HTTP client stubbed
    rc=0
    out=$("$verify" "$@" 2>&1) || rc=$?
}

@test "init creates a repository and never re-initialises one" {
    run "$init" ssd
    assert_success
    assert_output --partial "ssd: created $RESTIC_BASE/ssd/restic"
    id=$(restic -r "$RESTIC_BASE/ssd/restic" cat config 2>/dev/null | jq -r '.id // empty')
    assert_equal "${#id}" 64

    # A second boot runs the same command: the repository it finds is the one it
    # created, so nothing is re-initialised.
    run "$init" ssd
    assert_success
    assert_output --partial "already initialised"
    assert_equal "$(restic -r "$RESTIC_BASE/ssd/restic" cat config 2>/dev/null | jq -r '.id')" "$id"
}

@test "init refuses a repository root that is not mounted" {
    : >"$work/mountinfo"
    run "$init" ssd
    assert_failure
    assert_output --partial "is not a mountpoint"
    if [[ -e $RESTIC_BASE/ssd/restic ]]; then
        fail "a repository was created under an unmounted root"
    fi
}

@test "the unit's tree backs up and the snapshot tags verified" {
    verified_repository ssd
    listed=$(restic -r "$RESTIC_BASE/ssd/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null)
    assert_equal "$(jq -r 'length' <<<"$listed")" 1
    assert_equal "$(jq -r '.[0].id' <<<"$listed")" "$verified_id"
    assert_equal "$(jq -r '.[0].tags | sort | join(",")' <<<"$listed")" \
        "host:$RESTIC_HOST,unit:$unit,verified"
    assert_equal "$(jq -c '.[0].paths | sort' <<<"$listed")" \
        "$(printf '%s\n' "${paths[@]}" | jq -R . | jq -s -c 'sort')"
}

@test "the verifier reports the tagged snapshot fresh on both local repositories" {
    verified_repository ssd
    ssd_id=$verified_id
    verified_repository hdd
    hdd_id=$verified_id
    : >"$CURL_LOG"

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.usable' <<<"$out")" true
    assert_equal "$(jq -r '.hdd.usable' <<<"$out")" true
    assert_equal "$(jq -r '.ssd.units.photos.fresh' <<<"$out")" true
    assert_equal "$(jq -r '.ssd.units.photos.reason' <<<"$out")" ok
    assert_equal "$(jq -r '.ssd.units.photos.snapshot' <<<"$out")" "$ssd_id"
    assert_equal "$(jq -r '.hdd.units.photos.snapshot' <<<"$out")" "$hdd_id"
    # Every restore unit of the table is answered, and only the two local
    # repositories are in the payload.
    assert_equal "$(jq -r '.ssd.units | length' <<<"$out")" \
        "$(source hosts/server/scripts/storage-layout.sh && printf '%s\n' "${#units[@]}")"
    assert_equal "$(jq -r 'has("r2")' <<<"$out")" false
    # Read-only: the query never reached the HTTP client, and needs no URL.
    if [[ -s $CURL_LOG ]]; then
        fail "the local query pinged: $(cat "$CURL_LOG")"
    fi
}

@test "a verified snapshot past the maximum age is a stale verdict, not a failure" {
    init_repository ssd
    # restic reads a naive --time as local time, so it is built without -u.
    back_up ssd --time "$(date -d "@$(($(date -u +%s) - 9000))" '+%Y-%m-%d %H:%M:%S')"
    verified_id=$(tag_verified ssd "$sid")

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.units.photos.fresh' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.units.photos.reason' <<<"$out")" stale
    assert_equal "$(jq -r '.ssd.units.photos.snapshot' <<<"$out")" "$verified_id"
}

@test "a newer unverified attempt is not fresh and the verified snapshot still stands" {
    verified_repository ssd
    # The failed attempt of a later run: restic wrote a snapshot, the run never
    # tagged it verified, so it is not a recovery point.
    back_up ssd
    newer_id=$sid
    if [[ $newer_id == "$verified_id" ]]; then
        fail "the second attempt did not write a new snapshot"
    fi

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.units.photos.fresh' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.units.photos.reason' <<<"$out")" unverified
    # The newest snapshot is what the verdict names: an older verified one does
    # not excuse a newer run that did not pass.
    assert_equal "$(jq -r '.ssd.units.photos.snapshot' <<<"$out")" "$newer_id"
    # The verifier's own filter still offers exactly one recovery point.
    assert_equal "$(restic -r "$RESTIC_BASE/ssd/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null |
        jq -r 'length')" 1
    assert_equal "$(restic -r "$RESTIC_BASE/ssd/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null |
        jq -r '.[0].id')" "$verified_id"
}

@test "a healthy unit verifies in the aggregate evaluation" {
    verified_repository ssd
    seed_state ssd "$unit" success "$verified_id"

    verify_plane --no-ping
    assert_contains "$out" "ok   ssd/$unit snapshot $verified_id"
}

@test "a newer failed attempt fails the plane even with a recent success" {
    verified_repository ssd
    back_up ssd
    # The recorded run is the failed one: its exit 3 left an untagged snapshot.
    seed_state ssd "$unit" failure ""
    jq '.last_attempt = {n: 2, start: .last_success.end, end: .last_success.end,
        exit: 3, result: "failure", reason: "exit-3", snapshot: null}
        | .last_success = {end: .last_success.end, snapshot: $s}
        | .final = .last_success' --arg s "$verified_id" \
        "$state/state/ssd-$unit.json" >"$state/state/ssd-$unit.json.tmp" &&
        mv "$state/state/ssd-$unit.json.tmp" "$state/state/ssd-$unit.json"
    jq -cn '{schema: 2, attempt: 2, result: "failure", snapshot: null}' \
        >>"$state/journal/ssd-$unit.jsonl"
    export RESTIC_HEALTHCHECK_URL=https://healthcheck.invalid/ping/abc

    verify_plane
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd/$unit: latest attempt is failure (exit-3)"
    # The failure is reported to the check, and the success ping never fires.
    assert_contains "$(cat "$CURL_LOG")" "$RESTIC_HEALTHCHECK_URL/fail"
    if grep -qx "$RESTIC_HEALTHCHECK_URL" "$CURL_LOG"; then
        fail "the success check was pinged while a destination is failing"
    fi
}

@test "a verified snapshot of the wrong path set fails the unit" {
    init_repository ssd
    # A snapshot tagged and verified like a recovery point, but archiving another
    # unit's tree: what the storage table names for this unit is what it must
    # hold, and an accepted wrong path set would restore the wrong data.
    backup_unit=books back_up ssd
    verified_id=$(tag_verified ssd "$sid")
    seed_state ssd "$unit" success "$verified_id"

    verify_plane --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd/$unit: snapshot $verified_id fails checks"
}

@test "a recorded snapshot the repository does not hold fails" {
    verified_repository ssd
    seed_state ssd "$unit" success "$(printf 'deadbeef%.0s' {1..8})"

    verify_plane --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd/$unit: recorded snapshot deadbeef"
    assert_contains "$out" "is not in $RESTIC_BASE/ssd/restic"
}

@test "a run that never completed expires" {
    seed_state ssd "$unit" success "$(printf 'deadbeef%.0s' {1..8})"
    jq '.last_attempt = {n: 2, result: "running",
        start: "2000-01-01T00:00:00Z", end: null, exit: null,
        reason: "", snapshot: null}' "$state/state/ssd-$unit.json" \
        >"$state/state/ssd-$unit.json.tmp" &&
        mv "$state/state/ssd-$unit.json.tmp" "$state/state/ssd-$unit.json"

    verify_plane --no-ping
    assert_contains "$out" "ssd/$unit: run started 2000-01-01T00:00:00Z never completed"
}

@test "a first upload inside its own window is not called dead" {
    seed_state ssd "$unit" success "$(printf 'deadbeef%.0s' {1..8})"
    jq --arg start "$(date -u -d "@$(($(date -u +%s) - 6000))" +%Y-%m-%dT%H:%M:%SZ)" '
        .last_attempt = {n: 2, result: "running", start: $start, end: null,
                         exit: null, reason: "", snapshot: null}
        | .last_success = null | .final = null' "$state/state/ssd-$unit.json" \
        >"$state/state/ssd-$unit.json.tmp" &&
        mv "$state/state/ssd-$unit.json.tmp" "$state/state/ssd-$unit.json"

    verify_plane --no-ping
    if grep -q "ssd/$unit: run started .* never completed" <<<"$out"; then
        fail "a legal first upload was called dead" "$out"
    fi
}

@test "missing status state fails closed" {
    verify_plane --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "no status state at $state/state/ssd-$unit.json"
}

@test "an absent local repository is unusable while the other keeps answering" {
    verified_repository hdd

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.usable' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.units.photos.fresh' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.units.photos.reason' <<<"$out")" repository-unusable
    assert_equal "$(jq -r '.hdd.usable' <<<"$out")" true
    assert_equal "$(jq -r '.hdd.units.photos.fresh' <<<"$out")" true
}

@test "an uncreatable cache is a verdict, not a crash" {
    verified_repository ssd

    rc=0
    out=$(RESTIC_CACHE_DIR=/proc/smortress-restic-cache "$verify" --local --json \
        2>"$work/cache-stderr") || rc=$?
    assert_equal "$rc" 0
    # The verdict stays the JSON document a consumer parses.
    assert_equal "$(jq -r '.ssd.usable' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.units.photos.reason' <<<"$out")" repository-unusable
    assert_contains "$(cat "$work/cache-stderr")" 'cannot create the restic cache'
}

@test "the local query cannot answer without a state tree" {
    verified_repository ssd
    export RESTIC_STATE_ROOT=$work/absent

    verify_local
    assert_not_equal "$rc" 0
    assert_contains "$(cat "$work/verify-stderr")" 'cannot answer the gate'
}

@test "the two modes' flags are exclusive" {
    run "$verify" --local
    assert_equal "$status" 2
    run "$verify" --json
    assert_equal "$status" 2
}
