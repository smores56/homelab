#!/usr/bin/env bash
# Shared vocabulary for the smortress Restic plane (SDLC #706, T3).
#
# Sourced by restic-{backup,verify,init,restore-drill}; never run on
# its own. Every knob is environment-overridable so tests/core/restic-plane.bats
# can drive this exact code against stubs. Production sets none of them: the
# defaults are the host paths, and a wrong override is a wrong host path, not a
# way to skip a check.
#
# shellcheck disable=SC2034,SC2154  # sourced library: consumers use a subset

# The dataset and unit tables are the storage layout's, not a copy: a unit in
# this plane is exactly an entry there.
common_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$common_dir/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

restic_host=${RESTIC_HOST:-smortress}
backends=(ssd hdd r2)

restic_base=${RESTIC_BASE:-/var/lib/restic}
state_root=${RESTIC_STATE_ROOT:-/var/lib/homelab/restic}
run_state_dir=${RUN_STATE_DIR:-/var/lib/homelab/run}
run_lifecycle_bin=${RUN_LIFECYCLE_BIN:-/usr/libexec/run-lifecycle}
secrets_dir=${HOMELAB_SECRETS_DIR:-/run/homelab/secrets}
mountinfo=${RESTIC_MOUNTINFO:-/proc/self/mountinfo}

# The engine is the pinned restic container; the image comes from the unit
# (RESTIC_IMAGE), and a plane without it fails rather than guessing a tag.
podman_bin=${PODMAN_BIN:-podman}
restic_image=${RESTIC_IMAGE:-}
zfs_bin=${ZFS_BIN:-zfs}
zfs_ready_bin=${ZFS_READY_BIN:-/usr/libexec/zfs-ready}
curl_bin=${CURL_BIN:-curl}

password_file=${RESTIC_PASSWORD_FILE_PATH:-$secrets_dir/restic-password.yaml}
r2_secret=$secrets_dir/r2-credentials.yaml

# restic refuses to guess a cache directory, and a systemd unit has no HOME. The
# default is declared here, not only in load_backend_env, so a caller that starts
# the engine without loading a backend is not unbound under `set -u`.
cache_dir=${RESTIC_CACHE_DIR:-/var/cache/restic}

# The R2 bucket and repository path already exist. Only the write key pair is a
# secret, and it comes from SOPS (r2_access_key_id / r2_secret_access_key).
# The legacy migration repositories live elsewhere and are never referenced
# from this plane.
r2_repository='s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress'

# One row per backend: mount unit | device identity | repository path |
# maintenance cadence | capacity floor | repository id. A local repository's
# path is below $restic_base; r2 carries its full URI, because its repository
# is not a host path, and `-` is the same "not a host path" marker for its
# mount unit and its capacity floor (a remote repository has no local disk to
# measure). Every field is required: repository_field errors on a missing row
# or field instead of returning an empty path.
#
# `identity` is what the mount names itself -- the filesystem label or the
# bucket name. `repository_id` is restic's own id from the repository's
# `config`, a different fact: a reformatted disk keeps the label and changes
# the id. `-` there means the operator has not declared an id yet, so the
# verifier skips the comparison instead of inventing one. The suite proves the
# comparison by rewriting this row in a copy of the scripts, so no environment
# variable can stand in for a declared id.
#
# `cadence` is the maintenance cadence the verifier ages the check stamp
# against, not the backup timer: the timers and schedule_local/schedule_r2
# already carry the backup schedule, and run_maintenance re-checks the
# repository weekly. Twice the cadence is the point at which a missing check
# is a finding.
#
# capacity is a floor, not a forecast: `<free percent>%,<free GiB>GiB`. The
# verifier fails when either the free percentage or the free GiB is below it.
declare -A repository_inventory=(
  [ssd]='var-lib-restic-ssd.mount|restic-ssd|ssd/restic|weekly|10%,20GiB|-'
  [hdd]='var-lib-restic-hdd.mount|restic-hdd|hdd/restic|weekly|10%,20GiB|-'
  [r2]="-|homelab-restic|$r2_repository|weekly|-|-"
)

# Per-attempt deadlines, not per-job ones: every command gets its own bound so
# a hung zfs, restic or curl becomes a recorded failure instead of a wedged
# unit. A local attempt has to fit inside the hourly schedule; an R2 attempt has
# a whole day and a slower network, so it gets hours.
deadline_local=${RESTIC_DEADLINE_LOCAL:-1800}
deadline_r2=${RESTIC_DEADLINE_R2:-14400}
deadline_maintenance=${RESTIC_DEADLINE_MAINTENANCE:-14400}

# The timers are the schedule; naming the two intervals here keeps max_age_for's
# freshness budget and those timer units edited with the same number in view.
schedule_local=3600
schedule_r2=86400

# The retention policy for verified snapshots, one set per unit. Kept with the
# rest of the backup policy rather than inline in the driver.
retention_args=(--keep-daily 14 --keep-weekly 8 --keep-monthly 12)

# One local dataset outgrew the hourly window: the agent's state is tens of GiB
# and a routine increment of it has been timing out at 1800 s since 2026-11-24.
# That unit alone gets the R2-sized bound, so the other eight keep the tight
# hourly guarantee. The freshness and expiry budgets derive from the deadline a
# unit actually gets, so they widen with it.
long_local_units=${RESTIC_LONG_LOCAL_UNITS:-agent-local}
deadline_local_long=${RESTIC_DEADLINE_LOCAL_LONG:-14400}
attempts=${RESTIC_ATTEMPTS:-2}
retry_sleep_local=${RESTIC_RETRY_SLEEP_LOCAL:-60}
retry_sleep_r2=${RESTIC_RETRY_SLEEP_R2:-600}
lock_wait=${RESTIC_LOCK_WAIT:-300}
kill_after=${RESTIC_KILL_AFTER:-60}

# A unit's first upload is not a routine increment: nothing is deduplicated yet,
# so every byte is read, chunked and written, which takes orders of magnitude
# longer than a routine increment. Sizing it with the incremental deadline
# records a real first upload as a timeout and retries work that was never going
# to fit. First attempts therefore get their own bound and a single try: a
# first attempt that used its whole window has already spent the day's budget,
# and restic resumes from what it wrote, so the next scheduled run continues
# instead of restarting.
#
# Invariant: attempts_first * deadline_first_r2 must stay strictly below the
# backup unit's TimeoutStartSec (50400), which is only a safety net — a run
# that dies inside it is recorded as a failure, a run killed by it is not. The
# first-upload deadlines are not capped by max_age_*: those count from a first
# success, which by definition does not exist yet.
deadline_first_local=${RESTIC_DEADLINE_FIRST_LOCAL:-14400}
deadline_first_r2=${RESTIC_DEADLINE_FIRST_R2:-32400}
attempts_first=${RESTIC_ATTEMPTS_FIRST:-1}

# Freshness and expiry budgets are derived in max_age_for and run_expiry_for
# below: schedule + every bounded retry + grace. keep-in-sync with
# hosts/server/runbook.md and the numbers asserted by tests/core/restic-plane.bats.

say() { printf '%s\n' "$*"; }
warn() { printf '%s: %s\n' "${0##*/}" "$*" >&2; }

now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }
now_epoch() { date -u +%s; }
iso_epoch() { date -u -d "$1" +%s 2>/dev/null; }

# An unparsable timestamp is infinitely old, never "now": freshness fails
# closed on a state file it cannot understand.
age_seconds() {
  local ts=${1-} epoch
  if [[ -z $ts ]]; then
    printf '999999999\n'
    return 0
  fi
  if ! epoch=$(iso_epoch "$ts"); then
    printf '999999999\n'
    return 0
  fi
  printf '%s\n' "$(($(now_epoch) - epoch))"
}

# yaml_value <file> <key>: one scalar from the decrypted YAML. sops-decrypt
# writes plain YAML; the plane only ever reads simple top-level scalars, so a
# multi-key or malformed file fails instead of silently yielding a partial
# value.
yaml_value() {
  local file=$1 key=$2
  [[ -r $file ]] || return 1
  awk -v want="$key" '
    /^[[:space:]]*(#|$)/ { next }
    {
      i = index($0, ":")
      if (i == 0) next
      name = substr($0, 1, i - 1)
      val = substr($0, i + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      if (name != want) next
      if (val ~ /^".*"$/ || val ~ /^\047.*\047$/) val = substr(val, 2, length(val) - 2)
      found = 1
      out = val
    }
    END { if (!found || out == "") exit 1; print out }
  ' "$file"
}

# repository_field <backend> <field>: the only reader of the inventory above. An
# unknown backend or field is an error, never an empty value: a caller that got
# "" would go on to spell a repository path that writes somewhere wrong.
repository_field() {
  local backend=${1-} field=${2-} row part
  local -a fields
  if [[ -z ${repository_inventory[$backend]+set} ]]; then
    warn "unknown repository backend: $backend"
    return 2
  fi
  case $field in
    mount_unit | identity | path | cadence | capacity | repository_id) ;;
    *)
      warn "$backend: unknown repository field: $field"
      return 2
      ;;
  esac
  row=${repository_inventory[$backend]}
  IFS='|' read -r -a fields <<<"$row"
  case $field in
    mount_unit) part=${fields[0]-} ;;
    identity) part=${fields[1]-} ;;
    path) part=${fields[2]-} ;;
    cadence) part=${fields[3]-} ;;
    capacity) part=${fields[4]-} ;;
    repository_id) part=${fields[5]-} ;;
  esac
  if [[ ${#fields[@]} -ne 6 || -z $part ]]; then
    warn "$backend: repository row has no $field"
    return 2
  fi
  printf '%s\n' "$part"
}

# A local repository is a path below $restic_base; a row whose mount unit is `-`
# is remote and already carries its full repository URI.
repo_for() {
  local backend=$1 path mount
  path=$(repository_field "$backend" path 2>/dev/null) || return 2
  mount=$(repository_field "$backend" mount_unit 2>/dev/null) || return 2
  if [[ $mount == - ]]; then
    printf '%s\n' "$path"
  else
    printf '%s/%s\n' "$restic_base" "$path"
  fi
}

# Credentials reach restic through the environment, never argv or the journal.
load_backend_env() {
  local backend=$1 id secret region
  export RESTIC_PASSWORD_FILE=$password_file
  # systemd units have no HOME, and restic refuses to guess a cache directory.
  # An explicit cache also keeps the repository lock and index cache off /tmp.
  # The verifier points RESTIC_CACHE_DIR at its own directory after sourcing, so
  # the environment is read again here; the common file holds the default.
  cache_dir=${RESTIC_CACHE_DIR:-$cache_dir}
  # A cache that cannot be created is a backend failure, not a warning: restic
  # refuses to run without one, and the caller must record the destination as
  # unusable rather than let a stderr line leak into whatever it prints.
  if ! mkdir -p "$cache_dir" 2>/dev/null; then
    warn "$backend: cannot create the restic cache $cache_dir"
    return 1
  fi
  export RESTIC_CACHE_DIR=$cache_dir
  case $backend in
    r2)
      id=$(yaml_value "$r2_secret" r2_access_key_id) || return 1
      secret=$(yaml_value "$r2_secret" r2_secret_access_key) || return 1
      [[ -n $id && -n $secret ]] || return 1
      export AWS_ACCESS_KEY_ID=$id AWS_SECRET_ACCESS_KEY=$secret
      region=$(yaml_value "$r2_secret" r2_region 2>/dev/null) || region=auto
      export AWS_DEFAULT_REGION=$region
      ;;
  esac
  return 0
}

# Exact field-5 match, like zfs-ready: a directory that merely exists at the
# mountpoint is how a repository would be written into the root filesystem.
is_mountpoint() {
  local path=$1
  [[ -r $mountinfo ]] || return 1
  awk -v p="$path" '$5 == p { found = 1 } END { exit !found }' "$mountinfo"
}

# Where a recorded snapshot path lives on the host: the snapshot names the
# service directory (`/raw/...`, `/state/...`), while a legacy .zfs/snapshot
# path carries its mountpoint and an old dataset-stage path maps through the
# table.
live_mount_for_snapshot_path() { # <snapshot path>
  local key
  case $1 in
    */.zfs/snapshot/*) printf '%s\n' "${1%%/.zfs/snapshot/*}" ;;
    /raw | /raw/* | /state | /state/*) snapshot_path_live "$1" ;;
    *)
      key=$(dataset_for_stage_path "$1") || return 1
      mountpoint_for "$key"
      ;;
  esac
}

# --- services and run snapshots (SDLC #1380, T6) ---------------------------
#
# A service, not a dataset, is the backup unit now. Every service reads one
# recursive `tank@run-<id>` snapshot through the dataset that holds each of its
# recorded paths; the driver records only the service's stable snapshot paths and
# tags the restic snapshot with the run and the service. The run itself is T5's
# `run-lifecycle.sh`: this plane consumes the id it wrote and marks each
# service complete, never creating or destroying the run snapshot.

valid_run_id() { [[ ${1-} =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; }

# The run a backend is backing up. The unit starts `run-lifecycle begin %i`,
# which writes active/<scope>; RUN_ID is the test and manual-single-service
# override so a caller that is already inside a run need not re-read the slot.
resolve_run_id() { # <scope>
  local scope=$1 file id
  if [[ -n ${RUN_ID:-} ]]; then
    valid_run_id "$RUN_ID" || {
      warn "invalid RUN_ID: $RUN_ID"
      return 1
    }
    printf '%s\n' "$RUN_ID"
    return 0
  fi
  file=$run_state_dir/active/$scope
  [[ -s $file ]] || return 1
  id=$(cat -- "$file") || return 1
  valid_run_id "$id" || return 1
  printf '%s\n' "$id"
}

# The services a backend backs up, the same rule run-lifecycle used to open the
# run: an hourly source takes hourly services, r2 takes every service, and a
# daily service is skipped by the hourly local run because its scan does not fit
# that window. RUN_SERVICES is the test cadence override.
services_for_scope() { # <scope>
  local scope=$1 service
  if [[ -n ${RUN_SERVICES:-} ]]; then
    for service in $RUN_SERVICES; do
      printf '%s\n' "$service"
    done
    return 0
  fi
  for service in "${services[@]}"; do
    if [[ $scope == r2 || $(service_cadence_for "$service") == hourly ]]; then
      printf '%s\n' "$service"
    fi
  done
}

service_paths_json() { # <service>
  local -a paths=()
  local path
  while IFS= read -r path; do
    paths+=("$path")
  done < <(service_paths_for "$1")
  jq -cn --args '$ARGS.positional' -- "${paths[@]}"
}

# Where a stable snapshot path lives in the run snapshot on the host. State is
# one dataset, so every /state path sits under its root. The raw groups are still
# child datasets until T4 merges them into tank/raw: the parent dataset's
# snapshot holds an empty directory where a child is mounted, so a mounted group
# reads its own snapshot root and only the post-T4 layout uses the raw root.
run_snapshot_host_path() { # <run-id> <stable path>
  local id=$1 path=$2 key live root
  case $path in
    /raw | /raw/*)
      if [[ $path != /raw ]]; then
        key=$(dataset_for_stage_path "${path#/raw}") || return 1
        live=$(mountpoint_for "$key") || return 1
        if [[ -d $live/.zfs/snapshot/run-$id ]]; then
          printf '%s/.zfs/snapshot/run-%s\n' "$live" "$id"
          return 0
        fi
      fi
      root=${lifecycle_mount[raw]:?unknown lifecycle root: raw}/.zfs/snapshot/run-$id
      printf '%s%s\n' "$root" "${path#/raw}"
      ;;
    /state | /state/*)
      root=${lifecycle_mount[state]:?unknown lifecycle root: state}/.zfs/snapshot/run-$id
      printf '%s%s\n' "$root" "${path#/state}"
      ;;
    *) return 1 ;;
  esac
}

# Bind the run snapshot behind each recorded path. A bind per path is what makes
# a raw child dataset visible: binding the lifecycle roots alone would hand
# restic the parent's empty group directory, and --one-file-system would then
# archive a snapshot that only looks complete.
stage_run_roots() { # <run-id>
  local id=$1 path source
  for path in "${service_snapshot_paths[@]}"; do
    source=$(run_snapshot_host_path "$id" "$path") || return 1
    if [[ ! -d $source ]]; then
      warn "run snapshot is missing at $source"
      return 1
    fi
    if ! with_deadline 60 ls -A "$source" >/dev/null 2>&1; then
      warn "cannot read the run snapshot at $source"
      return 1
    fi
    stage_bind_args "$path" "$source"
  done
}

state_file_for() { printf '%s/state/%s-%s.json\n' "$state_root" "$1" "$2"; }
journal_for() { printf '%s/journal/%s-%s.jsonl\n' "$state_root" "$1" "$2"; }
lock_for() { printf '%s/locks/%s-%s.lock\n' "$state_root" "$1" "$2"; }
maintenance_stamp() { printf '%s/maintenance/%s.%s\n' "$state_root" "$1" "$2"; }

ensure_state_dirs() {
  install -d -m 0700 "$state_root" "$state_root/state" "$state_root/journal" \
    "$state_root/locks" "$state_root/maintenance"
}

# Every external command goes through this, local disk included.
with_deadline() {
  local secs=$1
  shift
  timeout --signal=TERM --kill-after="$kill_after" "$secs" "$@"
}

job_deadline() { # <backend> [unit]
  if [[ $1 == r2 ]]; then
    printf '%s\n' "$deadline_r2"
  elif [[ -n ${2-} && " ${long_local_units} " == *" $2 "* ]]; then
    printf '%s\n' "$deadline_local_long"
  else
    printf '%s\n' "$deadline_local"
  fi
}
job_deadline_first() { if [[ $1 == r2 ]]; then printf '%s\n' "$deadline_first_r2"; else printf '%s\n' "$deadline_first_local"; fi; }
job_retry_sleep() { if [[ $1 == r2 ]]; then printf '%s\n' "$retry_sleep_r2"; else printf '%s\n' "$retry_sleep_local"; fi; }
# A snapshot older than the schedule interval plus every bounded retry cannot be
# a current recovery point.
max_age_for() { # <backend> [unit]
  local schedule=$schedule_local grace=1080
  if [[ $1 == r2 ]]; then
    schedule=$schedule_r2
    grace=2400
  fi
  printf '%s\n' "$((schedule + attempts * ($(job_deadline "$1" "${2-}") + $(job_retry_sleep "$1")) + grace))"
}
# An attempt that is still running is legal for as long as its own retries plus
# grace after the run started.
run_expiry_for() { # <backend> [unit]
  local grace=600
  if [[ $1 == r2 ]]; then grace=1800; fi
  printf '%s\n' "$((attempts * ($(job_deadline "$1" "${2-}") + $(job_retry_sleep "$1")) + grace))"
}

# Same shape as run_expiry_for, sized with the first-upload bound, so a unit that
# has never succeeded is not called dead while its first attempt is still legal.
run_expiry_first_for() {
  local grace=600 deadline sleep_time
  if [[ $1 == r2 ]]; then grace=1800; fi
  deadline=$(job_deadline_first "$1")
  sleep_time=$(job_retry_sleep "$1")
  printf '%s\n' "$((attempts_first * (deadline + sleep_time) + grace))"
}

# Fail-closed state writes. jq writes a sibling, the file is fsynced, then
# renamed; a caller that cannot persist the result treats the run as failed.
state_write() {
  local file=$1 program=$2
  shift 2
  local tmp
  tmp=$(mktemp "$state_root/state/.write.XXXXXX") || return 1
  if ! jq "$@" "$program" "$file" >"$tmp"; then
    rm -f "$tmp"
    return 1
  fi
  chmod 0600 "$tmp" || {
    rm -f "$tmp"
    return 1
  }
  if ! mv -f "$tmp" "$file"; then
    rm -f "$tmp"
    return 1
  fi
  sync "$file" 2>/dev/null || true
  sync "$state_root/state" 2>/dev/null || true
  return 0
}

journal_append() {
  local file=$1 line=$2
  printf '%s\n' "$line" >>"$file" || return 1
  sync "$file" 2>/dev/null || true
  return 0
}

state_init() {
  local file=$1 backend=$2 service=$3 repo=$4 paths_json=$5
  [[ -s $file ]] && return 0
  local tmp
  tmp=$(mktemp "$state_root/state/.init.XXXXXX") || return 1
  if ! jq -n --arg b "$backend" --arg s "$service" --arg h "$restic_host" \
    --arg r "$repo" --argjson p "$paths_json" \
    '{schema:3,backend:$b,service:$s,host:$h,repository:$r,paths:$p,run:null,
      last_attempt:null,last_success:null,final:null,pending_reap:[]}' >"$tmp"; then
    rm -f "$tmp"
    return 1
  fi
  chmod 0600 "$tmp"
  mv -f "$tmp" "$file" || {
    rm -f "$tmp"
    return 1
  }
  sync "$file" 2>/dev/null || true
  return 0
}

# Paths the container provides itself. A dataset must not claim one as its
# snapshot root, and `lib` is reserved for the /var/lib namespace. The list is
# the restic image's: Alpine, so /lib is a real directory. /lib64 is reserved
# anyway -- one flag against a base image that grows a glibc loader, where a
# dataset mounted there would shadow it for restic and every helper it starts.
stage_reserved_paths=(usr etc bin sbin lib lib64 run proc sys dev tmp var home root)
stage_path_reserved() { # stage path
  local path=$1 reserved
  for reserved in "${stage_reserved_paths[@]}"; do
    [[ $path == "/$reserved" ]] && return 0
  done
  return 1
}
stage_path_valid() { # key
  local path
  path=$(dataset_stage_path "$1") || return 1
  ! stage_path_reserved "$path"
}

# The engine is the upstream restic reference through the Zot cache, always.
# hosts/server/Containerfile still
# installs /usr/bin/restic on the host -- a later slice removes it -- but nothing
# in this plane runs it: every command is `podman run` of RESTIC_IMAGE, and a
# plane with no image fails instead of falling back to it. `--pull=always`
# re-resolves the long-lived `:latest` tag on every run, so a rebuild of the
# image is what the next backup executes. The container is also
# the sandbox the bwrap root used to be -- each dataset's staging tree is
# bind-mounted at the path the snapshot must record (/photos,
# /lib/immich/postgres), so a snapshot still names the stage path instead of the
# host's absolute ZFS path.
#
# `--security-opt label=disable` is deliberate. The bind sources are
# .zfs/snapshot trees of tens of GiB, and giving the container a label of its
# own would relabel every file in them twice per run. The boundary is the mounts
# (the staging trees, the cache, the repository, the password file), plus
# --cap-drop=all, no-new-privileges, a read-only root and a private /tmp.
#
# One capability is added back to that boundary, because without it the boundary
# breaks the read rather than protecting it: the stage binds are dataset roots
# owned by their service account at 0750, and a uid 0 whose DAC_OVERRIDE is
# dropped is subject to the mode like any other user. Every scan then dies on
# `open /lib/immich/postgres: permission denied`, restic exits 3 with
# `error_count: 1`, and the plane records an empty snapshot (extension
# d13fb9ed). DAC_OVERRIDE is the one capability the read path needs -- it covers
# the directory search and the file open together -- so DAC_READ_SEARCH is not
# added beside it.

# The one piece of state shared between calls: the mount set the next staged call
# consumes. A backup appends a bind per dataset and then its backup call consumes
# and clears them; the unstaged calls around it -- the reap before it, a listing
# after it -- run with the fixed flags alone and leave the set untouched.
stage_binds=()

# The container and scratch directory of the call in flight, as a driver's stop
# trap has to see them. bash defers a trap until the interrupted pipeline
# returns, so a stop cannot preempt a restic run -- but a run is usually one
# element of a pipeline (the backup pipes restic's status records into jq) or
# inside a command substitution, and both are subshells: a variable set there is
# gone by the time the driver's trap runs, and the trap a subshell inherits is
# reset to the default. The handle therefore travels through a file whose path
# every subshell inherits even though it cannot hand a value back, and the trap
# reads it. restic_install_stop_trap creates it.
current_file=''
current_container=''
current_cidfile=''
current_tmp=''
# What restic_install_stop_trap found installed before it took the EXIT trap.
restic_previous_exit=''

# record_handle <name> <cidfile> <tmp>: the call in flight. The last call's handle
# stays in the file: a stop that arrives while the driver waits for a pipeline
# only runs after that pipeline returned, and killing a container that has already
# exited is a no-op -- but the driver must have tried.
record_handle() {
  current_container=$1 current_cidfile=$2 current_tmp=$3
  [[ -n $current_file ]] || return 0
  printf '%s\n%s\n%s\n' "$1" "$2" "$3" >"$current_file" || true
}

read_handle() {
  local lines=()
  [[ -s $current_file ]] || return 0
  mapfile -t lines <"$current_file" 2>/dev/null || return 0
  current_container=${lines[0]-} current_cidfile=${lines[1]-} current_tmp=${lines[2]-}
}

# container_args <array name> <backend> <name> <cidfile>: the fixed flags every
# restic call gets, in one place so no caller can start the engine outside the
# boundary. The name and the cidfile belong to one call: the ssd, hdd and r2
# units run concurrently, and a killed podman client leaves the container running
# because conmon is its parent.
container_args() {
  local -n args=$1
  local backend=$2 name=$3 cidfile=$4 var
  # shellcheck disable=SC2054  # the comma in --tmpfs is podman's own flag syntax
  args=(
    run --rm
    --pull=always
    --name "$name"
    --cidfile "$cidfile"
    --read-only
    --security-opt label=disable
    --cap-drop=all
    --cap-add=DAC_OVERRIDE
    --security-opt no-new-privileges
    --tmpfs /tmp:rw,size=1g
  )
  if [[ $backend == r2 ]]; then
    # The S3 endpoint is remote, so this run gets the host's network -- and with
    # it the host's resolver: the image cannot write its own under a read-only
    # root, and a systemd-resolved stub is not reachable from a bare namespace.
    args+=(--network host)
    if [[ -e /run/systemd/resolve/resolv.conf ]]; then
      args+=(--volume /run/systemd/resolve/resolv.conf:/etc/resolv.conf:ro)
    fi
  else
    # A local repository needs no network at all; the image ships its
    # ca-certificates, so nothing else is fetched.
    args+=(--network none)
  fi
  args+=(-e RESTIC_PASSWORD_FILE -e RESTIC_CACHE_DIR)
  if [[ $backend == r2 ]]; then
    for var in AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION; do
      [[ -n ${!var:-} ]] && args+=(-e "$var")
    done
  fi
  # The password file itself, never the directory that holds it: the container
  # needs this one file, and the R2 keys already arrived through the environment.
  args+=(--volume "$password_file:$password_file:ro" --volume "$cache_dir:$cache_dir:rw")
  if [[ $backend != r2 ]]; then
    args+=(--volume "$restic_base/$backend:$restic_base/$backend:rw")
  fi
}

# The image is `:latest` in the units (RESTIC_IMAGE), and `--pull=always` in the
# flag set below is what makes the tag move; a plane with no image, or a host
# with no podman, fails the run instead of falling back to the host binary this
# engine never starts.
restic_engine_ready() {
  [[ -n $restic_image ]] && command -v "$podman_bin" >/dev/null 2>&1
}

# backend_for_repo <repo>: which destination this repository is. R2 is the only
# remote one, so a repository the plane did not build for ssd or hdd is treated
# as remote: host networking and no local mount, which fails closed.
backend_for_repo() {
  local backend
  for backend in ssd hdd; do
    if [[ $1 == "$(repo_for "$backend")" ]]; then
      printf '%s\n' "$backend"
      return 0
    fi
  done
  printf 'r2\n'
}

stage_bind_args() { # <stage path> <snapshot source>; appends a read-only bind
  stage_binds+=(--volume "$2:$1:ro")
}

# stage_binds_clear: drop a set nobody consumed. An attempt that failed between
# its binds -- a readiness or snapshot gate on a later dataset -- would otherwise
# hand another unit's mounts to the next staged call in the same process.
stage_binds_clear() { stage_binds=(); }

# The one caller allowed a writable mount: the restore drill writes the snapshot
# into its target, at the same path inside the container as on the host.
stage_rw_bind_args() { # <container path> <host path>
  stage_binds+=(--volume "$2:$1:rw")
}

# container_kill <cidfile>: SIGKILL whatever container that call recorded, if
# any. Best effort by design -- the caller is already reporting the failure --
# and there is nothing to kill when the container never started.
#
# The id is the handle while the run is in flight, which is what the deadline
# has. A trap runs after the interrupted pipeline has already finished and
# removed its scratch directory, so the id is gone by then: the container's name
# is the same container, and podman accepts it in the same place.
container_kill() {
  local cidfile=${1:-} id=''
  if [[ -s $cidfile ]]; then
    id=$(cat "$cidfile" 2>/dev/null) || id=''
  fi
  [[ -n $id ]] || id=$current_container
  [[ -n $id ]] || return 0
  timeout 30 "$podman_bin" kill --signal=KILL "$id" >/dev/null 2>&1 || true
}

# restic_stop [<hook>] [<status>]: the shared stop handling. It kills the
# container the runner currently owns and removes that call's scratch directory,
# then runs <hook> by name -- the caller's own cleanup, a backup's staging
# snapshots -- and exits. Without it a `systemctl stop` drops the podman client
# and leaves a rootful restic holding the repository lock until its deadline.
restic_stop() {
  local hook=${1-} status=${2:-143}
  read_handle
  warn "interrupted, stopping the restic container"
  container_kill "$current_cidfile"
  [[ -z $current_tmp ]] || rm -rf -- "$current_tmp"
  [[ -z $hook ]] || "$hook"
  exit "$status"
}

# restic_exit: the handle file belongs to this process, so its removal is this
# process's exit -- and a shell has one EXIT trap, so restic_install_stop_trap
# composes whatever the driver had already installed rather than dropping it.
restic_exit() {
  local status=$?
  rm -f -- "$current_file" 2>/dev/null || true
  [[ -z $restic_previous_exit ]] || eval "$restic_previous_exit"
  return "$status"
}

# restic_install_stop_trap [<hook>]: every driver installs the same handling, so
# a stop anywhere in the plane reaches the container instead of orphaning it.
# <hook> is the caller's own cleanup, run by name.
restic_install_stop_trap() {
  local hook=${1-} previous
  # mktemp, not a path built from $$: the file is written by root in a
  # world-writable /tmp, and a predictable name is a symlink to write through.
  if ! current_file=$(mktemp "${TMPDIR:-/tmp}/restic-current.XXXXXX"); then
    current_file=''
    warn "cannot create the restic handle file; a stop will not reach the container"
  fi
  # `trap -p EXIT` prints `trap -- '<command>' EXIT`; the command is a driver's
  # own, and none of them carries a single quote.
  previous=$(trap -p EXIT) || previous=''
  if [[ $previous == *" '"*"' EXIT" ]]; then
    previous=${previous#* \'}
    restic_previous_exit=${previous%\' EXIT}
  fi
  trap restic_exit EXIT
  # shellcheck disable=SC2064  # the hook name is expanded once, here
  trap "restic_stop '$hook' 143" TERM INT HUP
}

# with_deadline_container <secs> <cidfile> <cmd...>: the deadline, plus the kill
# the deadline cannot deliver. `timeout` stops the podman client, and conmon
# keeps the container -- and the restic holding the repository lock -- running
# after it, so a timed-out attempt is killed by id.
with_deadline_container() {
  local secs=$1 cidfile=$2 rc=0
  shift 2
  timeout --signal=TERM --kill-after="$kill_after" "$secs" "$@" || rc=$?
  if ((rc == 124 || rc == 137)); then
    container_kill "$cidfile"
  fi
  return "$rc"
}

# restic_exec <deadline> <cidfile> <flags array> <repo> <restic args...>: one
# containerised restic command. The array is that run's `podman run` flags.
restic_exec() {
  local deadline=$1 cidfile=$2
  local -n flags=$3
  local repo=$4 rc=0
  shift 4
  # podman refuses a cidfile it already has, and a retry reuses this one.
  rm -f -- "$cidfile"
  with_deadline_container "$deadline" "$cidfile" "$podman_bin" "${flags[@]}" \
    --entrypoint /usr/bin/restic "$restic_image" -r "$repo" --retry-lock 2m "$@" || rc=$?
  return "$rc"
}

# restic_run <deadline> <repo> <staged 0|1> <restic args...>: the one place the
# engine is started, and the only place a container is named. Every call creates
# its own name, cidfile and scratch directory and removes them again, so a call
# made between a backup's stage binds and its backup cannot disturb either.
#
# <staged> says whether this call consumes stage_binds -- a backup's dataset
# mounts, a drill's restore target -- or runs with the fixed flags alone and
# leaves the set for the staged call that follows.
#
# Restic write commands need a lock. A stale lock from a killed job or a reboot
# surfaces as exit 11; `restic unlock` removes only locks whose process is gone,
# so retrying once after that is safe even while another group is backing up.
restic_run() {
  local deadline=$1 repo=$2 staged=$3 rc=0
  shift 3
  local -a run=()
  local backend name cidfile tmp
  if ! restic_engine_ready; then
    warn "the restic engine is not configured: RESTIC_IMAGE must be set and $podman_bin installed"
    return 125
  fi
  backend=$(backend_for_repo "$repo")
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/restic.XXXXXX") || {
    warn "cannot create a scratch directory for $repo"
    return 1
  }
  cidfile=$tmp/cid
  # shellcheck disable=SC2154  # service or unit is the driver's, empty in verify/init/drill
  name="restic-$backend-${service:-${unit:-driver}}-$$-${tmp##*.}"
  if ! container_args run "$backend" "$name" "$cidfile"; then
    rm -rf -- "$tmp"
    warn "cannot prepare a restic container for $repo"
    return 1
  fi
  if ((staged == 1)); then
    run+=("${stage_binds[@]}")
    stage_binds=()
  fi
  # A restore writes each node's owner, mode and timestamps back onto the
  # target, and the shared cap-drop turns those calls into EPERM: restic then
  # exits 1 having written the bytes (seen restoring the feeds unit on
  # 2026-12-04, 74925 of 74962 paths written). CHOWN is the lchown, and FOWNER
  # is the utimensat and chmod on a file this uid no longer owns -- the same
  # pair the agent Quadlets carry for the trees they write. A restore run's only
  # writable mount is the drill's target, so every other call keeps the boundary
  # below unchanged.
  if [[ ${1-} == restore ]]; then
    run+=(--cap-add=CHOWN --cap-add=FOWNER)
  fi
  record_handle "$name" "$cidfile" "$tmp"
  restic_exec "$deadline" "$cidfile" run "$repo" "$@" || rc=$?
  if ((rc == 11)) && [[ ${1-} != unlock ]]; then
    restic_unlock "$repo" || true
    # The unlock ran a container of its own and left its handle behind.
    record_handle "$name" "$cidfile" "$tmp"
    rc=0
    restic_exec "$deadline" "$cidfile" run "$repo" "$@" || rc=$?
  fi
  rm -rf -- "$tmp"
  return "$rc"
}

# restic_unlock <repo>: the stale-lock retry above, outside any caller's mount
# set. Its own run, its own container, and it consumes no stage binds.
restic_unlock() { # <repo>
  restic_run 120 "$1" 0 unlock
}

# The lock retry and the deadline live in restic_run, so these two differ only
# in whether the caller has staged a mount set.
restic_staged_with_lock() { # <deadline> <repo> <restic args...>
  local deadline=$1 repo=$2
  shift 2
  restic_run "$deadline" "$repo" 1 "$@"
}

restic_with_lock() { # <deadline> <repo> <restic args...>
  local deadline=$1 repo=$2
  shift 2
  restic_run "$deadline" "$repo" 0 "$@"
}
