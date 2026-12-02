#!/usr/bin/env bash
# Shared vocabulary for the smortress Restic plane (SDLC #706, T3).
#
# Sourced by smortress-restic-{backup,verify,init,restore-drill}; never run on
# its own. Every knob is environment-overridable so tests/core/restic-plane.bats
# can drive this exact code against stubs. Production sets none of them: the
# defaults are the host paths, and a wrong override is a wrong host path, not a
# way to skip a check.
#
# shellcheck disable=SC2034  # sourced library: consumers use a subset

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
secrets_dir=${SMORTRESS_SECRETS_DIR:-/run/smortress/secrets}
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

# The R2 bucket and repository path already exist. Only the write key pair is a
# secret, and it comes from SOPS (r2_access_key_id / r2_secret_access_key).
# The legacy migration repositories live elsewhere and are never referenced
# from this plane.
r2_repository='s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress'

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

repo_for() {
  case $1 in
    ssd) printf '%s/ssd/restic\n' "$restic_base" ;;
    hdd) printf '%s/hdd/restic\n' "$restic_base" ;;
    r2) printf '%s\n' "$r2_repository" ;;
    *) return 2 ;;
  esac
}

# Credentials reach restic through the environment, never argv or the journal.
load_backend_env() {
  local backend=$1 id secret region
  export RESTIC_PASSWORD_FILE=$password_file
  # systemd units have no HOME, and restic refuses to guess a cache directory.
  # An explicit cache also keeps the repository lock and index cache off /tmp.
  cache_dir=${RESTIC_CACHE_DIR:-/var/cache/smortress-restic}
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

# The paths a snapshot records: one per dataset in table order, raw data at the
# root and service state under /lib. The backup passes these to restic and a
# restore reads the same list back. The backend is accepted but unused: the
# recorded name no longer carries the repository it landed in.
unit_recorded_paths() { # unit backend
  local key
  for key in $(unit_keys "$1"); do
    dataset_stage_path "$key"
  done
}

# Where a recorded snapshot path lives on the host: a current stage path maps
# through the table, a legacy .zfs/snapshot path carries its mountpoint.
live_mount_for_snapshot_path() { # <snapshot path>
  local key
  case $1 in
    */.zfs/snapshot/*) printf '%s\n' "${1%%/.zfs/snapshot/*}" ;;
    *)
      key=$(dataset_for_stage_path "$1") || return 1
      mountpoint_for "$key"
      ;;
  esac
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
  local file=$1 backend=$2 unit=$3 repo=$4 paths_json=$5
  [[ -s $file ]] && return 0
  local tmp
  tmp=$(mktemp "$state_root/state/.init.XXXXXX") || return 1
  if ! jq -n --arg b "$backend" --arg u "$unit" --arg h "$restic_host" \
    --arg r "$repo" --argjson p "$paths_json" \
    '{schema:2,backend:$b,unit:$u,host:$h,repository:$r,paths:$p,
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
# the restic image's: Alpine, so /lib is a real directory and there is no /lib64.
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

# restic is not installed in the bootc image any more: every call runs the
# pinned restic/restic image and the drivers stay on the host. The container is
# also the sandbox the bwrap root used to be -- each dataset's staging tree is
# bind-mounted at the path the snapshot must record (/photos,
# /lib/immich/postgres), so a snapshot still names the stage path instead of the
# host's absolute ZFS path.
#
# `--security-opt label=disable` is deliberate. The bind sources are
# .zfs/snapshot trees of tens of GiB, and giving the container a label of its
# own would relabel every file in them twice per run. The boundary is the mounts
# (the staging trees, the cache, the repository, the password file), plus
# --cap-drop=all, no-new-privileges, a read-only root and a private /tmp.
stage_args=()    # the `podman run` flags for the current attempt
stage_cidfile='' # where that run's container id lands
stage_tmp=''     # the directory the cidfile lives in
stage_name=''    # the container's name, the handle a dead cidfile has lost

# container_args <array name> <backend>: the fixed flags every restic call gets,
# in one place so no caller can start the engine outside the boundary.
container_args() {
  local -n args=$1
  local backend=$2 dir var
  # A unique name and a cidfile are what lets a stop and a deadline reach the
  # container: the ssd, hdd and r2 units run concurrently, and a killed podman
  # client leaves the container running because conmon is its parent. The run
  # counter keeps the name unique inside one process, where verify and the drill
  # start many containers in a row.
  stage_seq=$((${stage_seq:-0} + 1))
  stage_tmp=$(mktemp -d "${TMPDIR:-/tmp}/smortress-restic.XXXXXX") || return 1
  stage_cidfile=$stage_tmp/cid
  # shellcheck disable=SC2154  # unit is the driver's, empty in verify/init/drill
  stage_name="smortress-restic-$backend-${unit:-driver}-$$-$stage_seq"
  # shellcheck disable=SC2054  # the comma in --tmpfs is podman's own flag syntax
  args=(
    run --rm
    --name "$stage_name"
    --cidfile "$stage_cidfile"
    --read-only
    --security-opt label=disable
    --cap-drop=all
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
  # The password file, not the password: the container reads it from the one
  # directory that holds it.
  dir=$(dirname -- "$password_file")
  args+=(--volume "$dir:$dir:ro" --volume "$cache_dir:$cache_dir:rw")
  if [[ $backend != r2 ]]; then
    args+=(--volume "$restic_base/$backend:$restic_base/$backend:rw")
  fi
}

# The image is pinned by digest in the units (RESTIC_IMAGE); a plane with no
# image, or a host with no podman, fails the run instead of falling back to a
# tag or to a restic that is no longer installed.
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

stage_run_args() { # backend; sets stage_args, stage_cidfile, stage_tmp
  container_args stage_args "$1"
}

stage_bind_args() { # <stage path> <snapshot source>; appends a read-only bind
  stage_args+=(--volume "$2:$1:ro")
}

# The one caller allowed a writable mount: the restore drill writes the snapshot
# into its target, at the same path inside the container as on the host.
stage_rw_bind_args() { # <container path> <host path>
  stage_args+=(--volume "$2:$1:rw")
}

# container_kill <cidfile>: SIGKILL whatever container that run recorded, if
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
  [[ -n $id ]] || id=$stage_name
  [[ -n $id ]] || return 0
  timeout 30 "$podman_bin" kill --signal=KILL "$id" >/dev/null 2>&1 || true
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
# engine is started. <staged> says whether stage_args already carries the mount
# set this call needs -- a backup's dataset binds, a drill's target -- or
# whether the fixed flags for this repository alone are all it gets.
#
# Restic write commands need a lock. A stale lock from a killed job or a reboot
# surfaces as exit 11; `restic unlock` removes only locks whose process is gone,
# so retrying once after that is safe even while another group is backing up.
restic_run() {
  local deadline=$1 repo=$2 staged=$3 rc=0
  shift 3
  local -a run
  local cidfile tmp
  if ! restic_engine_ready; then
    warn "the restic engine is not configured: RESTIC_IMAGE must be set and $podman_bin installed"
    return 125
  fi
  if ((staged == 0)); then
    stage_run_args "$(backend_for_repo "$repo")" || {
      warn "cannot prepare a restic container for $repo"
      return 1
    }
  fi
  run=("${stage_args[@]}")
  cidfile=$stage_cidfile
  tmp=$stage_tmp
  restic_exec "$deadline" "$cidfile" run "$repo" "$@" || rc=$?
  if ((rc == 11)); then
    restic_unlock "$repo" || true
    rc=0
    restic_exec "$deadline" "$cidfile" run "$repo" "$@" || rc=$?
  fi
  [[ -n $tmp ]] && rm -rf -- "$tmp"
  return "$rc"
}

# restic_unlock <repo>: the stale-lock retry above, outside any caller's mount
# set. Its own flags, its own container.
restic_unlock() {
  local repo=$1 rc=0
  stage_run_args "$(backend_for_repo "$repo")" || return 1
  restic_exec 120 "$stage_cidfile" stage_args "$repo" unlock || rc=$?
  [[ -n $stage_tmp ]] && rm -rf -- "$stage_tmp"
  return "$rc"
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
