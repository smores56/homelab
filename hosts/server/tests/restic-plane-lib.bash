# The shared half of the Restic plane suite (SDLC #706): the stubs, the storage
# table, the per-test scratch tree, the drivers and every case helper the
# section files call. Split out of tests/core/restic-plane.bats so the sections
# run as parallel files; sourced with `load ./restic-plane-lib`.
# `repo_root` comes from tests/helpers.bash; the storage table is read in
# setup_file into `service_paths`/`run_roots` and the case helpers below hand on
# fixtures the section files read, so a check of this file alone cannot see
# where they come from or who uses them.
# shellcheck disable=SC2154,SC2034

driver=hosts/server/scripts/restic-backup.sh
# The five drivers, named rather than globbed: `restic-*.sh` also matches
# restic-plane-common.sh, which is the shared engine and unlocks a stuck lock on
# purpose (rc 11), so a scan for a routine unlock would read its recovery path.
plane_scripts=(
    hosts/server/scripts/restic-backup.sh
    hosts/server/scripts/restic-verify.sh
    hosts/server/scripts/restic-init.sh
    hosts/server/scripts/restic-restore-drill.sh
    hosts/server/scripts/restic-feeds-drill.sh
)
init=hosts/server/scripts/restic-init.sh
decrypt=hosts/server/scripts/sops-decrypt.sh
seeder=hosts/server/scripts/secrets-seed.sh

# bats sources this file, and runs setup_file, inside a function, so the storage
# table's `declare -A` arrays are local to it and gone by the test body. The
# table is read once here and handed on as two plain strings, which also stops
# the stubs sourcing 550 lines on every call to derive paths this file already
# knows. Everything here is read-only for the rest of the run.
rp_setup_file() {
    fx=$BATS_FILE_TMPDIR/fixture
    mkdir -p "$fx/bin" "$fx/repos/ssd" "$fx/repos/hdd" "$fx/secrets"

    printf 'hunter2\n' >"$fx/secrets/restic-password.yaml"
    chmod 0600 "$fx/secrets/restic-password.yaml"
    cat >"$fx/secrets/r2-credentials.yaml" <<'EOF'
r2_access_key_id: stub-id
r2_secret_access_key: stub-secret
EOF
    chmod 0600 "$fx/secrets/r2-credentials.yaml"

    cat >"$fx/bin/restic" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_LOG/restic"
cmd=""
i=0
args=("$@")
while ((i < ${#args[@]})); do
  case ${args[i]} in
    -r) repo=${args[i + 1]}; i=$((i + 2)); continue ;;
    --retry-lock) i=$((i + 2)); continue ;;
    -*) i=$((i + 1)); continue ;;
    *) cmd=${args[i]}; break ;;
  esac
done
# The storage table as the harness read it once: RP_SERVICE_PATHS maps a service
# to the stable snapshot paths it records. Sourcing storage-layout to derive the
# same list cost ~10ms per call.
service_paths_of() {
  local e
  for e in $RP_SERVICE_PATHS; do
    [[ ${e%%=*} == "$1" ]] && { printf '%s' "${e#*=}"; return 0; }
  done
  return 1
}
case $cmd in
  backup)
    # A slow upload is the only way to prove which deadline a run was given.
    [[ -n ${STUB_BACKUP_SLEEP:-} ]] && sleep "$STUB_BACKUP_SLEEP"
    [[ -n ${STUB_BACKUP_ID:-} ]] &&
      printf '{"message_type":"summary","snapshot_id":"%s","tree_id":"%s","files_new":%s,"files_changed":0,"files_unmodified":0,"total_files_processed":%s,"error_count":%s}\n' \
        "$STUB_BACKUP_ID" "${STUB_BACKUP_TREE:-tree1}" "${STUB_BACKUP_FILES:-0}" \
        "${STUB_BACKUP_FILES:-0}" "${STUB_BACKUP_ERRORS:-0}"
    exit "${STUB_BACKUP_EXIT:-0}"
    ;;
  tag)
    if [[ -n ${STUB_TAG_EXIT_ONCE:-} ]]; then
      c="$STUB_LOG/tag-count"; n=$(cat "$c" 2>/dev/null || echo 0)
      if ((n == 0)); then echo 1 >"$c"; exit "$STUB_TAG_EXIT_ONCE"; fi
    fi
    exit "${STUB_TAG_EXIT:-0}" ;;
  cat)
    # The verifier's identity check reads the repository's own id. The other
    # callers only use `cat config` as an init probe, so an id is harmless.
    printf '{"id":"%s","tree":"%s"}\n' "${STUB_REPO_ID:-stubrepo}" \
      "${STUB_BACKUP_TREE:-tree1}"
    exit "${STUB_CAT_EXIT:-0}" ;;
  snapshots)
    if [[ -n ${STUB_SNAPSHOTS_JSON:-} ]]; then
      printf '%s\n' "$STUB_SNAPSHOTS_JSON"
      exit 0
    fi
    service=""
    for ((j = 0; j < ${#args[@]}; j++)); do
      if [[ ${args[j]} == --tag && ${args[j + 1]} == unit:* ]]; then
        service=${args[j + 1]#unit:}
        service=${service%%,*}
      fi
    done
    case $repo in
      */restic) backend=$(basename "$(dirname "$repo")") ;;
      *) backend=r2 ;;
    esac
    # A listing without a service filter is the whole backend's, which is the read
    # the verifier makes once and partitions itself: real restic answers a
    # listing from the repository's whole index either way, so the same loop
    # serves both and the filter only decides how many snapshots it prints.
    if [[ -n $service ]]; then
      services_wanted=$service
    else
      services_wanted=""
      for entry in $RP_SERVICE_PATHS; do
        services_wanted+=" ${entry%%=*}"
      done
    fi
    printf '['
    sep=""
    for wanted in $services_wanted; do
      paths_csv=$(service_paths_of "$wanted") || { printf 'restic stub: unknown service %s\n' "$wanted" >&2; exit 1; }
      paths=()
      for path in ${paths_csv//,/ }; do paths+=("$path"); done
      # restic stores a multi-path snapshot with its paths sorted
      printf '%s{"id":"%s","tree":"%s","time":"%s","hostname":"smortress","paths":%s,"tags":["run:%s","unit:%s","host:smortress","verified"]}' \
        "$sep" \
        "${STUB_VERIFIED_ID:-${STUB_BACKUP_ID:-strepo}}" \
        "${STUB_BACKUP_TREE:-tree1}" \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        "$(jq -cn --args '$ARGS.positional | sort' -- "${paths[@]}")" "${RUN_ID:-run-test}" "$wanted"
      sep=","
    done
    printf ']\n'
    exit 0
    ;;
  forget | prune | check | init) exit 0 ;;
  restore) exit 0 ;;
esac
exit 0
STUB

    cat >"$fx/bin/zfs" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_LOG/zfs"
case $1 in
  list) exit "${STUB_ZFS_LIST_EXIT:-1}" ;;
  destroy)
    # A real zfs says why on stderr; the driver has to keep that sentence.
    if (( ${STUB_ZFS_DESTROY_EXIT:-0} != 0 )); then
      printf '%s\n' "${STUB_ZFS_STDERR:-cannot destroy snapshot}" >&2
      exit "$STUB_ZFS_DESTROY_EXIT"
    fi
    # Fail only snapshots this run created, i.e. the end-of-run cleanup: the
    # reconciliation of a stale one happens before any create.
    if [[ -n ${STUB_ZFS_DESTROY_FAIL_LATE:-} ]] && grep -qx "${2##*@}" "$STUB_LOG/snapshots" 2>/dev/null; then
      printf '%s\n' "${STUB_ZFS_STDERR:-cannot destroy snapshot}" >&2
      exit 1
    fi
    exit 0
    ;;
  snapshot)
    name=${2##*@}
    ds=${2%@*}
    key=${ds#*/}
    printf '%s\n' "$name" >>"$STUB_LOG/snapshots"
    # The mountpoint comes from the table the harness read once, rooted at the
    # per-test scratch tree.
    mp=""
    for e in $RP_MOUNTS; do
      [[ ${e%%=*} == "$key" ]] && { mp=${e#*=}; break; }
    done
    [[ -n $mp ]] || { printf 'zfs stub: unknown dataset %s\n' "$key" >&2; exit 1; }
    install -d -m 0755 "$STORAGE_MOUNT_ROOT$mp/.zfs/snapshot/$name"
    exit 0
    ;;
esac
exit 0
STUB

    # The engine is the pinned restic image, so `podman run` is where a restic
    # call is observable now: tests/helpers.bash has the stub every suite shares.
    stub_podman "$fx/bin/podman"

    cat >"$fx/bin/zfs-ready" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_LOG/ready"
# One instance can be made to fail alone, which is how a unit that fails after it
# has staged some of its mounts is reached.
[[ -z ${STUB_READY_FAIL_INSTANCE:-} || $1 != "$STUB_READY_FAIL_INSTANCE" ]] || exit 1
exit "${STUB_READY_EXIT:-0}"
STUB

    cat >"$fx/bin/curl" <<'STUB'
#!/usr/bin/env bash
url=""
for a in "$@"; do url=$a; done
printf '%s\n' "$url" >>"$STUB_LOG/curl-urls"
exit "${STUB_CURL_EXIT:-0}"
STUB

    # The verifier measures a destination's free space. A test runner's disk is
    # not the fixture, so the default is a healthy 50% free and 50 GiB; a case
    # that needs a breached floor sets STUB_DF_OUTPUT.
    cat >"$fx/bin/df" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_LOG/df"
if [[ -n ${STUB_DF_OUTPUT:-} ]]; then
  printf '%s\n' "$STUB_DF_OUTPUT"
  exit "${STUB_DF_EXIT:-0}"
fi
printf 'Filesystem 1024-blocks Used Available Capacity Mounted on\n'
printf '/dev/stub 104857600 52428800 52428800 50%% /stub\n'
exit 0
STUB

    # The secret pipeline's decrypt: a fixed plaintext per bundle, except that
    # STUB_SOPS_PLAINTEXT makes it emit a document of the caller's choosing, which
    # is how the two-key value case is reached.
    cat >"$fx/bin/sops" <<'STUB'
#!/usr/bin/env bash
if [[ -n ${STUB_SOPS_PLAINTEXT:-} ]]; then
  printf '%s\n' "$STUB_SOPS_PLAINTEXT"
  exit 0
fi
file=""
for a in "$@"; do file=$a; done
if [[ $file == *restic-password.yaml ]]; then
  printf 'password: hunter2\n'
else
  printf 'canary: sops-decrypt-ok\n'
fi
STUB
    # The run lifecycle is T5's program; the driver only marks services complete
    # and closes an unfiltered run, so the stub records the calls.
    cat >"$fx/bin/run-lifecycle" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_LOG/run-lifecycle"
exit 0
STUB
    chmod 0755 "$fx/bin"/*

    # The harness builds its stub tree from the real storage table: the verifier
    # fails closed on a service with no state, so a hardcoded list would stop
    # testing whichever service was added last without failing. The real roots,
    # not a scratch tree, so a test's work dir can be prefixed to them.
    unset STORAGE_MOUNT_ROOT
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    rp_service_paths=''
    for service in "${services[@]}"; do
        rp_service_paths+=" $service=$(service_paths_for "$service" | paste -sd, -)"
    done
    hourly_services=''
    for service in "${services[@]}"; do
        [[ $(service_cadence_for "$service") == hourly ]] && hourly_services+=" $service"
    done
    run_roots=''
    for key in raw state; do run_roots+=" $key=${lifecycle_mount[$key]}"; done
    export fx rp_service_paths hourly_services run_roots
}

# Every scratch tree is per test: each @test runs in its own process and the file
# may run under --jobs, so nothing may be left where a sibling test would race.
# The stubs, the repository roots and the secrets are the read-only fixture; the
# state, the log and the mountpoints are this test's alone.
rp_setup() {
    work=$BATS_TEST_TMPDIR/work
    repos=$fx/repos
    log=$work/log
    mkdir -p "$log" "$work/cache"
    install -d -m 0700 "$work/state"
    for f in restic podman zfs curl-urls ready snapshots run-lifecycle df; do : >"$log/$f"; done

    # One run snapshot root per lifecycle dataset. The driver reads only these
    # three, so the fixture creates exactly them (the cache root is never staged).
    export RUN_ID=ssd-20261206T000000Z
    local entry
    for entry in $run_roots; do
        install -d -m 0755 "$work${entry#*=}/.zfs/snapshot/run-$RUN_ID"
    done
    # The raw groups are child datasets: the recursive run snapshot gives each
    # its own root, and that is the one a mounted group is staged from.
    local _entry _path
    local -a _paths
    for _entry in $rp_service_paths; do
        IFS=, read -r -a _paths <<<"${_entry#*=}"
        for _path in "${_paths[@]}"; do
            case $_path in
            /raw/*)
                install -d -m 0755 \
                    "$work/var/srv/${_path#/raw/}/.zfs/snapshot/run-$RUN_ID"
                ;;
            /state/*)
                install -d -m 0755 \
                    "$work/var/lib/state/.zfs/snapshot/run-$RUN_ID/${_path#/state/}"
                ;;
            esac
        done
    done

    printf '36 25 8:1 / %s/ssd rw,relatime - ext4 /dev/sdb1 rw\n37 25 8:2 / %s/hdd rw,relatime - ext4 /dev/sda1 rw\n' \
        "$repos" "$repos" >"$work/mountinfo"

    export STUB_LOG=$log REPO_ROOT=$PWD PODMAN_LOG=$log/podman
    export PATH="$fx/bin:$PATH"
    # RESTIC_BIN is the stub the podman stub execs; the drivers never run a host
    # restic, only the pinned image through PODMAN_BIN.
    export RESTIC_BIN=$fx/bin/restic PODMAN_BIN=$fx/bin/podman \
        RESTIC_IMAGE=example.invalid/restic/restic@sha256:test \
        ZFS_BIN=$fx/bin/zfs ZFS_READY_BIN=$fx/bin/zfs-ready \
        CURL_BIN=$fx/bin/curl SOPS_BIN=$fx/bin/sops
    export RESTIC_BASE=$repos RESTIC_STATE_ROOT=$work/state \
        STORAGE_LAYOUT=$PWD/hosts/server/scripts/storage-layout.sh
    # The driver refuses to run without a cache it can create; the unit supplies
    # one via CacheDirectory, so the harness supplies its own instead of relying
    # on /var/cache being writable (it is not on a CI runner).
    export RESTIC_CACHE_DIR=$work/cache
    export HOMELAB_SECRETS_DIR=$fx/secrets RESTIC_MOUNTINFO=$work/mountinfo
    export STORAGE_MOUNT_ROOT=$work
    export RUN_STATE_DIR=$work/run RUN_LIFECYCLE_BIN=$fx/bin/run-lifecycle
    export RP_SERVICE_PATHS="$rp_service_paths" RP_RUN_ROOTS="$run_roots"
    export RESTIC_ATTEMPTS=1 RESTIC_RETRY_SLEEP_LOCAL=0 RESTIC_RETRY_SLEEP_R2=0
    export RESTIC_LOCK_WAIT=5 RESTIC_DEADLINE_LOCAL=20 RESTIC_DEADLINE_R2=20
    export RESTIC_DEADLINE_MAINTENANCE=20
}

# drive [<var=value>...] <command...>: the shell suite's `run`, except bats owns
# that name. The driver's output lands in `out`, its status in `rc`.
drive() {
    rc=0
    out=$(env "$@" 2>&1) || rc=$?
}

restic_state_json() { jq -r "$2" "$work/state/state/$1.json" 2>/dev/null; }

# run_root_for <lifecycle key>: this test's run snapshot root.
run_root_for() {
    local entry
    for entry in $run_roots; do
        [[ ${entry%%=*} == "$1" ]] && {
            printf '%s\n' "$work${entry#*=}/.zfs/snapshot/run-$RUN_ID"
            return 0
        }
    done
    printf 'unknown run root: %s\n' "$1" >&2
    return 1
}

# run_path_for <stable snapshot path>: the file behind it in the run snapshot.
# A raw group is its own dataset until T4, so its data is in the group's own
# snapshot root, not in the parent's empty directory of the same name.
run_path_for() {
    case $1 in
    /raw) printf '%s\n' "$(run_root_for raw)" ;;
    /raw/*) printf '%s\n' "$work/var/srv/${1#/raw/}/.zfs/snapshot/run-$RUN_ID" ;;
    /state) printf '%s\n' "$(run_root_for state)" ;;
    /state/*) printf '%s\n' "$(run_root_for state)/${1#/state/}" ;;
    *) return 1 ;;
    esac
}

# service_path_list <service>: the stable paths, one per line.
service_path_list() {
    local entry
    for entry in $RP_SERVICE_PATHS; do
        if [[ ${entry%%=*} == "$1" ]]; then
            printf '%s\n' "${entry#*=}" | tr ',' '\n'
            return 0
        fi
    done
    printf 'unknown service: %s\n' "$1" >&2
    return 1
}

# service_paths <service>: the storage table's recorded path set, as JSON.
service_paths() {
    local path
    local -a paths=()
    while IFS= read -r path; do paths+=("$path"); done < <(service_path_list "$1")
    jq -cn --args '$ARGS.positional' -- "${paths[@]}"
}

# assert_logged <pattern> <file>: the run wrote a line matching it.
assert_logged() { grep -q -- "$1" "$2" || fail "$2 has no line matching: $1"; }

# seed_staged_tree <service>: one file in the service's first path inside the run
# snapshot, so the run has something to archive and the empty-snapshot guard has
# a non-empty service to judge.
seed_staged_tree() {
    local path
    path=$(run_path_for "$(service_path_list "$1" | head -n1)")
    install -d -m 0755 "$path"
    printf 'original\n' >"$path/IMG_0001.jpg"
}

# refute_logged <pattern> <file...>: nothing in the run's logs matches it.
refute_logged() {
    local file
    for file in "${@:2}"; do
        if grep -q -- "$1" "$file"; then fail "$file matches: $1"; fi
    done
}

# exit 1 is restic's generic failure: no snapshot id to reap, and nothing to tag.
backup_exit_1() {
    export STUB_BACKUP_EXIT=1 STUB_BACKUP_ID=""
    drive "$driver" ssd --service photos --no-maintenance
}
# exit 3 is restic's incomplete-snapshot code: the snapshot exists in the
# repository, so its id is what a later reap has to remove.
backup_exit_3() {
    export STUB_BACKUP_EXIT=3 STUB_BACKUP_ID="incomplete1"
    drive "$driver" ssd --service photos --no-maintenance
}
backup_exit_0() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="complete1"
    drive "$driver" ssd --service photos --no-maintenance
}
# A second verified snapshot for the same service and path set is normal. The run
# must pick the one whose tree it just wrote, not whichever is newest by time.
backup_with_two_verified_snapshots() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID=complete3 STUB_BACKUP_TREE=treeB
    STUB_SNAPSHOTS_JSON=$(cat <<JSON
[{"id":"older1","tree":"treeA","time":"2026-01-01T00:00:00Z","hostname":"smortress","paths":[],"tags":["run:$RUN_ID","unit:photos","host:smortress","verified"]},
{"id":"newer2","tree":"treeB","time":"2026-01-01T00:05:00Z","hostname":"smortress","paths":[],"tags":["run:$RUN_ID","unit:photos","host:smortress","verified"]}]
JSON
    )
    export STUB_SNAPSHOTS_JSON
    drive "$driver" ssd --service photos --no-maintenance
}
# restic tag rewrites the snapshot, so the id changes; recording the pre-tag id
# makes the freshness verifier report a snapshot that no longer exists.
backup_with_retagged_snapshot() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="pretag1" STUB_VERIFIED_ID="tagged1"
    drive "$driver" ssd --service photos --no-maintenance
}
# A snapshot that was written but never tagged verified is not a recovery point,
# so the run has to reap it by the id it knows.
backup_with_failing_tag() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="complete2" STUB_TAG_EXIT=1
    drive "$driver" ssd --service photos --no-maintenance
}
# restic exit 11 is a lock failure: remove only stale locks, then retry once.
backup_with_stale_lock() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="lock1" STUB_VERIFIED_ID="lock1v" STUB_TAG_EXIT_ONCE=11
    drive "$driver" ssd --service photos --no-maintenance
}
# --- 1b. maintenance is due once a day, not once a run -------------------
# The stamps are what make forget/prune daily and the data check weekly. An
# empty stamp read as "never ran", so every hourly run pruned and read 1/30 of
# the repository: on 2026-11-26 the host logged "maintenance ok" at 10:05, 11:05
# and 12:05.
maintenance_twice() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="maint1"
    drive "$driver" ssd --service photos
    prunes_first=$(grep -c ' prune' "$log/restic")
    checks_first=$(grep -c ' check ' "$log/restic")
    drive "$driver" ssd --service photos
}
# --- 2. the run snapshot is the only staging ---------------------------
run_with_missing_run_root() {
    rm -rf "$(run_root_for state)"
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="should-not-happen"
    drive "$driver" ssd --service photos --no-maintenance
}
# --- 3. mount gate ------------------------------------------------------
run_with_unmounted_repository() {
    sed -i "\|$repos/ssd|d" "$work/mountinfo"
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="should-not-happen"
    drive "$driver" ssd --service photos --no-maintenance
}
# seed_maintenance <backend>: a fresh weekly integrity stamp and a successful
# result, the state run_maintenance leaves after a healthy day. The verifier
# ages the stamp against the row's cadence, so every seeded backend needs one.
seed_maintenance() {
    local backend=$1 stamp
    install -d -m 0700 "$work/state/maintenance" "$work/state/state"
    stamp=$work/state/maintenance/$backend.check
    printf '%s\n' "$(date -u +%s)" >"$stamp"
    chmod 0600 "$stamp"
    jq -cn --arg b "$backend" --arg end "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        '{schema:1,backend:$b,end:$end,exit:0,result:"success"}' \
        >"$work/state/state/$backend-maintenance.json"
}
# seed_restic_state <backend> <service> [<result>] [<exit>] [<snapshot>]:
# one service's status file and journal, as a run with that result leaves them.
seed_restic_state() {
    local backend=$1 service=$2 now
    now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    install -d -m 0700 "$work/state/state" "$work/state/journal"
    jq -n --arg b "$backend" --arg s "$service" --argjson p "$(service_paths "$service")" \
        --arg run "$RUN_ID" --arg start "$now" --arg end "$now" \
        --arg result "${3:-success}" --argjson exit "${4:-0}" --arg snap "${5:-strepo}" '
        {schema: 3, backend: $b, service: $s, host: "smortress",
         repository: "stub", paths: $p, run: $run,
         last_attempt: {n: 1, start: $start, end: $end, exit: $exit,
                        result: $result, reason: "", snapshot: $snap, run: $run},
         last_success: {end: $end, snapshot: $snap, run: $run},
         final: {end: $end, snapshot: $snap},
         pending_reap: []}' >"$work/state/state/$backend-$service.json"
    jq -cn --arg result "${3:-success}" --arg snap "${5:-strepo}" --arg run "$RUN_ID" \
        '{schema:3, attempt:1, result:$result, snapshot:$snap, run:$run}' \
        >"$work/state/journal/$backend-$service.jsonl"
    seed_maintenance "$backend"
}
# seed_pending_reap <backend> <service> <snapshot id>: the state an interrupted
# attempt leaves plus the listing the reap reads. Only an id the state recorded
# is reaped, so both halves are the fixture.
seed_pending_reap() {
    local backend=$1 service=$2 id=$3 state
    state=$work/state/state/$backend-$service.json
    jq --arg id "$id" '.pending_reap = [$id]' "$state" >"$state.tmp" &&
        mv "$state.tmp" "$state"
    STUB_SNAPSHOTS_JSON=$(jq -cn --arg id "$id" --arg s "$service" --arg run "$RUN_ID" \
        --arg t "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg tree "${STUB_BACKUP_TREE:-tree1}" '
        [{id: $id, tree: $tree, time: $t, hostname: "smortress", paths: [],
          tags: ["run:" + $run, "unit:" + $s, "host:smortress"]}]')
    export STUB_SNAPSHOTS_JSON
}
# stale_recorded_path_set: photos' state records only /raw/photos, the set it
# archived before the Immich state path joined the service.
stale_recorded_path_set() {
    seed_restic_state ssd photos
    jq '.paths = ["/raw/photos"]' \
        "$work/state/state/ssd-photos.json" >"$work/state/state/ssd-photos.json.tmp" &&
        mv "$work/state/state/ssd-photos.json.tmp" "$work/state/state/ssd-photos.json"
}
# --- 6. repository init --------------------------------------------------
# The two happy paths — a new repository is created, an existing one is left
# alone — are hosts/server/tests/restic-integration.bats': there the template build runs
# this same script against an absent repository and every test starts from what
# it created, with restic's own config as the proof. What stays here are the two
# refusals, which are the paths a stub can reach without a real repository and
# which the integration suite does not cover: a disk that is not mounted and a
# directory that holds files but is not a repository.
#
# The init checks create and delete repositories, so each test builds its own
# root and mountinfo: this file's fixture is shared by every sibling test under
# --jobs, and a half-built repository is exactly what they must not see.
init_fixture() {
    repos=$work/repos
    install -d -m 0755 "$repos/ssd" "$repos/hdd"
    printf '36 25 8:1 / %s/ssd rw,relatime - ext4 /dev/sdb1 rw\n37 25 8:2 / %s/hdd rw,relatime - ext4 /dev/sda1 rw\n' \
        "$repos" "$repos" >"$work/mountinfo"
    export RESTIC_BASE=$repos
}
init_unmounted_mountpoint() {
    init_fixture
    sed -i "\|$repos/ssd|d" "$work/mountinfo"
    drive STUB_CAT_EXIT=10 "$init" ssd
}
init_non_repository_directory() {
    init_fixture
    install -d -m 0755 "$repos/ssd/restic"
    printf 'not a repo\n' >"$repos/ssd/restic/stray"
    drive STUB_CAT_EXIT=10 "$init" ssd
}
# --- 7. sops-decrypt output column ---------------------------------------
# The decrypt writes /run from a manifest whose last column decides how a
# secret is written: `value` takes the one scalar (what a restic password file
# must be), `document` keeps the document verbatim. The fixture is the age identity,
# the ciphertext set and that manifest, per test because every scenario breaks
# one of them.
sops_fixture() {
    dec=$work/sops
    install -d -m 0700 "$dec/src" "$dec/dst"
    printf 'AGE-SECRET-KEY-STUB\n' >"$dec/age"
    printf 'canary: sops-decrypt-ok\n' >"$dec/src/canary.yaml"
    printf 'password: hunter2\n' >"$dec/src/restic-password.yaml"
    me=$(id -un)
    mg=$(id -gn)
    cat >"$dec/manifest" <<EOF
canary.yaml           $me $mg 0600
restic-password.yaml  $me $mg 0600 value
EOF
    export SMORTRESS_SECRETS_SRC=$dec/src SMORTRESS_SECRETS_DST=$dec/dst \
        HOMELAB_SECRETS_MANIFEST=$dec/manifest SMORTRESS_AGE_KEY=$dec/age
}
decrypt_listed_set() {
    sops_fixture
    drive "$decrypt"
}
decrypt_without_identity() {
    sops_fixture
    mv "$dec/age" "$dec/age.missing"
    drive "$decrypt"
}
decrypt_multi_key_value() {
    sops_fixture
    export STUB_SOPS_PLAINTEXT=$'first: one\nsecond: two\n'
    drive "$decrypt"
}
decrypt_unlisted_ciphertext() {
    sops_fixture
    printf 'extra.yaml\n' >"$dec/src/extra.yaml"
    drive "$decrypt"
}
# --- 7b. the ciphertext seed that makes /var authoritative ----------------
# The decrypt reads /var now, and the image's baked set is only the seed for a
# host that has none. Nothing may overwrite a host copy: that is where a rotation
# lands, and reinstating the baked value would silently undo it.
#
# Both manifest paths are pointed into the work dir: the seed rewrites the host
# manifest, and a harness run must never touch the machine's /etc.
seed_fixture() {
    seed=$work/seed
    install -d -m 0700 "$seed/baked"
    printf 'canary: baked\n' >"$seed/baked/canary.yaml"
    printf 'password: baked\n' >"$seed/baked/restic-password.yaml"
    # Every path the seeder reads or writes is pointed into the fixture. Without
    # the index and the retired directory the script falls back to the host's
    # real `/usr/share/homelab/secrets.index.json` and `/var/lib/homelab`, so a
    # machine that has an index retires the fixture's own ciphertext into a
    # root-only directory and the seed refuses (measured on the server,
    # 2026-12-05), while a machine without one silently skips the branch. The
    # retirement path has its own isolated suite in hosts/server/tests/migration.bats.
    export SMORTRESS_SECRETS_BAKED=$seed/baked SMORTRESS_SECRETS_SRC=$seed/host \
        SMORTRESS_SECRETS_IMAGE_MANIFEST=$seed/image.manifest \
        SMORTRESS_SECRETS_IMAGE_INDEX=$seed/image.index.json \
        SMORTRESS_INDEX_BIN=$repo_root/infra/scripts/secrets-index.py \
        SMORTRESS_SECRETS_RETIRED=$seed/retired \
        HOMELAB_SECRETS_MANIFEST=$seed/host.manifest
}
seed_run() { drive "$seeder"; }
seeded_host() {
    seed_fixture
    seed_run
}
seeded_then_rotated() {
    seeded_host
    printf 'canary: rotated\n' >"$seed/host/canary.yaml"
    seed_run
}
# A secret the image added after the host's copy existed: the manifest names it,
# so leaving it out fails the decrypt's set check for every consumer.
seeded_after_image_addition() {
    seeded_then_rotated
    rm -f "$seed/host/restic-password.yaml"
    seed_run
}
seeded_from_nothing() {
    seed_fixture
    rm -f "$seed/baked"/*.yaml
    seed_run
}
# --- 7c. the manifest the image owns --------------------------------------
# The manifest is metadata (name, owner, group, mode, output), never a secret, so
# the image is authoritative for it. bootc merges /etc once per deployment and
# keeps whatever the host already had, so on 2026-11-22 the image added two lines
# and an existing host never saw them: the seed copied both ciphertexts, /etc
# still listed the old set, and every consumer died on "ciphertext set and
# manifest disagree" until an operator appended the lines by hand. The seed now
# replaces the host copy from the image on every run, so the case below is a boot
# and nothing else.
#
# The age identity is §7's, and the last assertions decrypt what the seed left
# behind through the same sops stub, so one fixture carries the chain.
refresh_fixture() {
    dec=$work/sops
    install -d -m 0700 "$dec"
    printf 'AGE-SECRET-KEY-STUB\n' >"$dec/age"
    me=$(id -un)
    mg=$(id -gn)
    refresh=$work/refresh
    install -d -m 0700 "$refresh/host"
    install -d -m 0755 "$refresh/image" "$refresh/hosts/server/secrets"
    printf 'canary: baked\n' >"$refresh/hosts/server/secrets/canary.yaml"
    printf 'token: baked\n' >"$refresh/hosts/server/secrets/new-token.yaml"
    cat >"$refresh/hosts/server/secrets.manifest" <<EOF
canary.yaml      $me $mg 0600
new-token.yaml   $me $mg 0600 value
EOF
    # A host that predates the new image: the manifest it booted with, and one of
    # the two ciphertexts already rotated in place under it.
    printf 'canary.yaml  %s %s 0600\n' "$me" "$mg" >"$refresh/host/secrets.manifest"
    printf 'canary: rotated\n' >"$refresh/host/canary.yaml"
    export SMORTRESS_SECRETS_BAKED=$refresh/hosts/server/secrets \
        SMORTRESS_SECRETS_SRC=$refresh/host \
        SMORTRESS_SECRETS_IMAGE_MANIFEST=$refresh/hosts/server/secrets.manifest \
        SMORTRESS_SECRETS_IMAGE_INDEX=$refresh/image.index.json \
        SMORTRESS_INDEX_BIN=$repo_root/infra/scripts/secrets-index.py \
        SMORTRESS_SECRETS_RETIRED=$refresh/retired \
        HOMELAB_SECRETS_MANIFEST=$refresh/host/secrets.manifest
}
refresh_seeded() {
    refresh_fixture
    drive "$seeder"
}
refresh_decrypted() {
    refresh_seeded
    drive SMORTRESS_SECRETS_SRC="$refresh/host" SMORTRESS_SECRETS_DST="$refresh/run" \
        HOMELAB_SECRETS_MANIFEST="$refresh/host/secrets.manifest" \
        SMORTRESS_AGE_KEY="$dec/age" "$decrypt"
}
# A second boot of the same image is a no-op, not a rewrite: the inode survives.
refresh_reseeded() {
    refresh_seeded
    manifest_inode=$(stat -c %i "$refresh/host/secrets.manifest")
    drive "$seeder"
}
# An image that carries no manifest -- the release that drops the baked set, or a
# rollback to one that only ever had /etc -- must leave the host copy alone: the
# seed is not allowed to delete the only manifest a booting host has.
refresh_without_image_manifest() {
    refresh_fixture
    mv "$refresh/hosts/server/secrets.manifest" "$refresh/hosts/server/secrets.manifest.off"
    printf 'canary.yaml  %s %s 0600\n' "$me" "$mg" >"$refresh/host/secrets.manifest"
    drive "$seeder"
}
ordered_after_zfs_ready() { # instance
    grep -q "zfs-ready@$1.service" "$backup_service" ||
        fail "$backup_service does not order after zfs-ready@$1.service"
}
# A unit the image ships is enabled by the image; a unit the extension ships
# (SDLC #1239) is started by the tmpfiles symlink the image writes instead,
# because an image cannot enable a unit it no longer has. Reading only the
# Containerfile would pass a unit that ships nowhere, so both halves are asked.
unit_is_started() { # unit
    local unit=$1 dest=/usr/lib/systemd/system/$1 target
    if grep -qxF -- "$dest" <(awk -F'\t' '!/^[[:space:]]*(#|$)/ { print $2 }' hosts/server/sysext/payload.tsv); then
        target=$(sed -n 's/^WantedBy=//p' "hosts/server/units/systemd/$unit" | head -n1)
        [[ -n $target ]] || return 0
        grep -qxF "L /etc/systemd/system/$target.wants/$unit - - - - $dest" \
            hosts/server/rootfs/etc/tmpfiles.d/homelab.conf ||
            fail "the payload ships $unit but no tmpfiles symlink starts it"
        return 0
    fi
    grep -q "$unit" hosts/server/Containerfile || fail "hosts/server/Containerfile does not enable $unit"
}
# --- 9. first-upload sizing ---------------------------------------------
# A service's first upload has nothing deduplicated yet, so it is read, chunked
# and written in full: it gets its own deadline and a single attempt. A service
# with a success already recorded against the repository it writes keeps the
# routine bound and its retries. The state file itself says which of the two it
# is.
first_upload_failing() {
    export STUB_BACKUP_EXIT=1 STUB_BACKUP_ID=""
    drive RESTIC_ATTEMPTS=2 RESTIC_ATTEMPTS_FIRST=1 \
        "$driver" ssd --service photos --no-maintenance
}
# A real success first, so the second run is a routine increment of a service
# with a recovery point already recorded against this repository.
first_upload_then_failing_routine() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="first1" STUB_VERIFIED_ID="first1v"
    drive "$driver" ssd --service photos --no-maintenance
    : >"$log/restic"
    export STUB_BACKUP_EXIT=1 STUB_BACKUP_ID=""
    drive RESTIC_ATTEMPTS=2 RESTIC_ATTEMPTS_FIRST=1 \
        "$driver" ssd --service photos --no-maintenance
}
# The deadline varies per service, which is what the run is actually given: the
# slow first upload outlives the routine deadline, the same slowness afterwards
# does not.
slow_first_upload() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="slow1" STUB_VERIFIED_ID="slow1v" STUB_BACKUP_SLEEP=3
    drive RESTIC_DEADLINE_LOCAL=2 RESTIC_DEADLINE_FIRST_LOCAL=15 \
        "$driver" ssd --service photos --no-maintenance
}
# The agent's local state outgrew the hourly window, so that service alone gets
# the long local bound: a slow increment of it succeeds while every other service
# still keeps the tight one. Both services start with a recorded success, so both
# runs below are routine increments.
long_local_unit_seeded() {
    export STUB_BACKUP_EXIT=0 STUB_BACKUP_ID="slowagent" STUB_VERIFIED_ID="slowagentv"
    drive "$driver" ssd --service agent-local --no-maintenance
    drive "$driver" ssd --service photos --no-maintenance
    : >"$log/restic"
    export STUB_BACKUP_SLEEP=3
}