#!/usr/bin/env bash
# Run every due service backup for one backend (SDLC #706 T3, #1380 T6).
#
#   restic-backup ssd|hdd|r2 [--service <name>]... [--no-maintenance]
#
# One invocation is a driver: it backs up every due service from the run
# snapshot T5's `run-lifecycle` created, records each result independently, and
# only then reports an aggregate failure. A failed service never stops the next
# one, and a destination with no usable credentials records failures instead of
# disappearing.
#
# A service is one row in the storage table: its stable snapshot paths are read
# from the recursive tank@run-<id> snapshot, and one Restic snapshot carries
# `run:<id>` and `unit:<service>` (plus `host:<host>`, `verified` once it has
# passed). Staging binds only the three lifecycle roots at /raw, /state and
# /state/apps; there is no per-dataset bind and the driver never creates or
# destroys the run snapshot. A successful service is marked complete with
# `run-lifecycle complete`, and the unit's `wait` closes the run.
# shellcheck disable=SC2154  # variables and helpers come from restic-plane-common
# shellcheck disable=SC2016  # jq programs are single-quoted on purpose: jq expands $name, not the shell
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
common=$here/restic-plane-common
[[ -r $common ]] || common=$common.sh
# shellcheck source=/dev/null
source "$common"

# Everything this plane creates (lock files, journals, maintenance logs) is
# private to root by default; explicit modes are set on top of this.
umask 0077

usage() {
  cat >&2 <<'EOF'
usage: restic-backup <ssd|hdd|r2> [--service <name>]... [--no-maintenance]

  --service          back up only this service; repeatable (tests and a manual
                     single-service run; the run is not closed in this mode)
  --no-maintenance   skip forget/prune/check (tests and manual single jobs)

environment (defaults are the host contract):
  RESTIC_IMAGE (required), RESTIC_DEADLINE_LOCAL, RESTIC_DEADLINE_R2,
  RESTIC_ATTEMPTS, RESTIC_DEADLINE_FIRST_LOCAL, RESTIC_DEADLINE_FIRST_R2,
  RESTIC_ATTEMPTS_FIRST, RESTIC_RETRY_SLEEP_LOCAL, RESTIC_RETRY_SLEEP_R2,
  RESTIC_LOCK_WAIT, RUN_STATE_DIR, RUN_LIFECYCLE_BIN, RUN_ID

  RESTIC_IMAGE is the pinned image every restic command runs in; the units set
  it, a repin updates all of them, and this plane never uses a host restic.
EOF
}

backend=${1-}
[[ -n $backend ]] || {
  usage
  exit 2
}
shift
case $backend in ssd | hdd | r2) ;; *)
  usage
  exit 2
  ;;
esac

service_filter=()
maintenance=1
while (($#)); do
  case $1 in
    --service)
      [[ -n ${2-} ]] || {
        usage
        exit 2
      }
      service_filter+=("$2")
      shift 2
      ;;
    --no-maintenance)
      maintenance=0
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      usage
      exit 2
      ;;
  esac
done
for s in "${service_filter[@]}"; do
  printf '%s\n' "${services[@]}" | grep -qx -- "$s" || {
    warn "unknown service: $s"
    exit 2
  }
done

state=""
journal=""
lock=""
service_snapshot_paths=()
repo=""
attempt_log=""
attempt_err=""
paths_json="[]"
attempt_start=""
run_id=""
# Sized per service inside the loop: a first upload and a routine increment are
# not the same job. Empty until a service is known.
deadline=""
sleep_time=""

# A stop must reach the container the runner owns. The run snapshot belongs to
# `run-lifecycle`, not this driver: stopping the unit destroys it through the
# unit's ExecStopPost, never here.
restic_install_stop_trap

finish_attempt() {
  local result=$1 exitcode=$2 reason=$3 snapshot=$4
  local end n line
  end=$(now_iso)
  n=$(jq -r '.last_attempt.n // 0' "$state" 2>/dev/null) || return 1
  state_write "$state" '
      .last_attempt.end = $end
    | .last_attempt.exit = $exit
    | .last_attempt.result = $result
    | .last_attempt.reason = $reason
    | .last_attempt.run = $run
    | .last_attempt.snapshot = (if $snap == "" then null else $snap end)
    | (if ($result == "failure" and $snap != "") then
         .pending_reap = ((.pending_reap + [$snap]) | unique)
       else . end)' \
    --arg end "$end" --argjson exit "$exitcode" --arg result "$result" \
    --arg reason "$reason" --arg snap "$snapshot" --arg run "$run_id" || return 1

  line=$(jq -cn --argjson n "$n" --argjson exit "$exitcode" \
    --arg result "$result" --arg reason "$reason" --arg snap "$snapshot" \
    --arg start "${attempt_start:-}" --arg end "$end" \
    --arg backend "$backend" --arg service "$service" --arg run "$run_id" \
    --arg host "$restic_host" --arg repo "$repo" --argjson paths "$paths_json" '
    {schema: 3, attempt: $n, result: $result, exit: $exit, reason: $reason,
     snapshot: (if $snap == "" then null else $snap end),
     start: $start, end: $end, run: $run,
     backend: $backend, service: $service, host: $host, repository: $repo,
     paths: $paths}') || return 1
  journal_append "$journal" "$line" || return 1

  if [[ $result == success ]]; then
    # The state records the set this run actually archived and the run id it
    # came from. A service's path set can change when the table changes, and
    # the local query prefers this file while it still matches the table;
    # leaving the old set here would keep it on the previous family.
    state_write "$state" \
      '.last_success = {end: $end, snapshot: $snap, run: $run} | .final = {end: $end, snapshot: $snap} | .paths = $paths | .run = $run' \
      --arg end "$end" --arg snap "$snapshot" --arg run "$run_id" \
      --argjson paths "$paths_json" || return 1
  fi
  return 0
}

fail_attempt() {
  local reason=$1 exitcode=${2:-0} snapshot=${3:-}
  warn "$backend/$service: attempt failed: $reason${snapshot:+ (snapshot $snapshot)}"
  finish_attempt failure "$exitcode" "$reason" "$snapshot" ||
    warn "$backend/$service: could not persist the failure record"
  if [[ -n ${attempt_log:-} ]]; then
    rm -f "$attempt_log"
    attempt_log=""
  fi
  if [[ -n ${attempt_err:-} ]]; then
    rm -f "$attempt_err"
    attempt_err=""
  fi
  return 0
}

# Reap only snapshots whose IDs this job recorded: an untagged snapshot is not
# automatically a failure (a good one is untagged between backup and tag), so a
# bulk "delete everything unverified" is exactly the wrong move.
reap_pending() {
  local ids id list
  ids=$(jq -r '.pending_reap[]?' "$state" 2>/dev/null) || return 0
  [[ -n $ids ]] || return 0
  list=$(restic_run "$deadline" "$repo" 0 snapshots --json --no-lock \
    --host "$restic_host" --tag "unit:$service" 2>/dev/null) || return 0
  while IFS= read -r id; do
    [[ -n $id ]] || continue
    if jq -e --arg id "$id" 'any(.[]; .id == $id)' >/dev/null 2>&1 <<<"$list"; then
      if ! restic_with_lock "$deadline" "$repo" forget "$id" >/dev/null 2>&1; then
        continue
      fi
      say "$backend/$service: reaped recorded failed snapshot $id"
    fi
    state_write "$state" '.pending_reap -= [$id]' --arg id "$id" || return 0
  done <<<"$ids"
}

# staged_tree_has_entries: whether any path this service archives actually has
# files in it. The run root binds are still mounted while the attempt is in
# flight -- the runner consumes them at the backup call -- so a genuinely empty
# service is the only tree that may legitimately archive no file at all. Files,
# not entries: restic's summary counts files, and the tenant tree holds one
# empty directory per app before anything writes, so an entry-only check called
# every such capture an empty snapshot.
staged_tree_has_entries() {
  local path host
  for path in "${service_snapshot_paths[@]}"; do
    host=$(run_snapshot_host_path "$run_id" "$path") || continue
    if [[ -n $(with_deadline 60 find "$host" -type f -print -quit 2>/dev/null) ]]; then
      return 0
    fi
  done
  return 1
}

attempt_locked() {
  local rc=0 sid="" reason=""
  # restic's own `--json` records are filtered into this per-attempt scratch
  # file: the summary carries the snapshot id the run then tags, and the last
  # status record carries the id an incomplete run left behind. Truncated per
  # attempt, and removed with the attempt below.
  attempt_log=$(mktemp) || {
    warn "$backend/$service: cannot create a scratch file"
    attempt_log=""
    return 1
  }
  attempt_err=$(mktemp) || {
    warn "$backend/$service: cannot create a scratch error file"
    rm -f "$attempt_log"
    attempt_log=""
    return 1
  }
  # The expected set, so a failure before the staging loop (engine, mount)
  # journals this service's paths rather than whatever the previous service left
  # in the variable.
  paths_json=$(service_paths_json "$service")
  mapfile -t service_snapshot_paths < <(service_paths_for "$service")
  for path in "${service_snapshot_paths[@]}"; do
    if stage_path_reserved "$path" || [[ $path != /raw/* && $path != /state/* ]]; then
      fail_attempt stage-path-reserved
      return 1
    fi
  done
  stage_binds_clear
  # The engine is the pinned restic container, and this plane never falls back to
  # the host's restic: an unpinned image or a host without podman must fail every
  # run loudly instead of running something else.
  if ! restic_engine_ready; then
    fail_attempt engine-missing
    return 1
  fi
  if [[ $backend != r2 ]] && ! is_mountpoint "$restic_base/$backend"; then
    fail_attempt repo-not-mounted
    return 1
  fi

  reap_pending || true

  # The run snapshot is the one consistency boundary: bind its three lifecycle
  # roots at /raw, /state and /state/apps and record only this service's paths.
  if ! stage_run_roots "$run_id"; then
    fail_attempt run-snapshot-missing
    return 1
  fi

  # Only status and summary records are kept: error and verbose records carry
  # the path of the file that failed or was being read, which this log has no
  # use for. `--unbuffered` keeps the summary line current for the id read back
  # below. The run and service tags are what the verifier and a restore select
  # on; `verified` is added only after the summary passes.
  if restic_staged_with_lock "$deadline" "$repo" backup \
    --host "$restic_host" --tag "run:$run_id" --tag "unit:$service" \
    --tag "host:$restic_host" \
    --one-file-system --json "${service_snapshot_paths[@]}" 2>"$attempt_err" |
    jq -c --unbuffered \
      'select(.message_type == "status" or .message_type == "summary")
       | del(.current_files)' >"$attempt_log"; then
    rc=0
  else
    # The first stage is restic; a filter failure is reported as what it is
    # instead of being read off jq's exit status.
    rc=${PIPESTATUS[0]}
    if ((rc == 0)); then
      rc=1
      warn "$backend/$service: cannot read restic's status records; treating the attempt as failed"
    fi
  fi
  sid=$(jq -r 'select(.message_type == "summary") | .snapshot_id // empty' \
    "$attempt_log" 2>/dev/null | tail -n1)

  if ((rc != 0)); then
    if ((rc == 124 || rc == 137)); then reason=timeout; else reason="exit-$rc"; fi
    tail -n 20 "$attempt_err" >&2 || true
    fail_attempt "$reason" "$rc" "$sid"
    return 1
  fi
  if [[ -z $sid ]]; then
    fail_attempt no-snapshot-id 0
    return 1
  fi

  # An exit 0 is not an account of the run. The summary is: `error_count` counts
  # what restic could not read, and the file counts say whether the snapshot
  # records anything at all.
  #
  # This is the 2026-12 empty-snapshot failure (extension d13fb9ed). Restic was
  # running as root with DAC_OVERRIDE dropped, so every dataset root at 0750 was
  # unreadable to it; the scan resolved its paths, archived nothing, reported
  # `error_count: 1` and the run still produced an id an operator could restore
  # an empty tree from. A snapshot in either state is not a recovery point: it
  # fails with its own reason and its id goes on the reap list instead of the
  # verified tag.
  summary_errors=$(jq -r 'select(.message_type == "summary") | .error_count // 0' \
    "$attempt_log" 2>/dev/null | tail -n1) || summary_errors=0
  summary_files=$(jq -r 'select(.message_type == "summary") |
      (.files_new // 0) + (.files_changed // 0) + (.files_unmodified // 0)' \
    "$attempt_log" 2>/dev/null | tail -n1) || summary_files=0
  # A summary this cannot read is a failure, never a pass: restic always writes
  # both counts, so a missing one is a record this driver does not understand.
  [[ $summary_errors =~ ^[0-9]+$ ]] || summary_errors=1
  [[ $summary_files =~ ^[0-9]+$ ]] || summary_files=0
  if ((summary_errors != 0)); then
    # restic's own message names the file it could not read; the exit status did
    # not, because there was none.
    tail -n 20 "$attempt_err" >&2 || true
    fail_attempt summary-errors 0 "$sid"
    return 1
  fi
  if ((summary_files == 0)) && staged_tree_has_entries; then
    fail_attempt empty-snapshot 0 "$sid"
    return 1
  fi

  # Only an exit 0 snapshot becomes eligible; tagging is a separate command
  # with its own deadline, and its failure makes the run failed.
  #
  # `restic tag` rewrites the snapshot, so its id changes: the id from the
  # backup summary is dead the moment tagging succeeds. The post-tag id is read
  # back from the repository and must be the same snapshot (same tree and time),
  # otherwise nothing is recorded.
  # The tree identifies the snapshot content independently of its id, which
  # tagging rewrites. The backup summary does not carry it; the snapshot does.
  backup_tree=$(restic_run "$deadline" "$repo" 0 cat snapshot \
    "$sid" 2>/dev/null | jq -r '.tree // empty' 2>/dev/null) || backup_tree=""
  if [[ -z $backup_tree ]]; then
    fail_attempt no-snapshot-id 0 "$sid"
    return 1
  fi
  if ! restic_with_lock "$deadline" "$repo" tag --add verified \
    "$sid" >/dev/null 2>&1; then
    fail_attempt tag-failed 0 "$sid"
    return 1
  fi
  # Select by tree, not by "latest": two verified snapshots for the same service
  # and path set are normal (a retry, or a second successful run), and asking
  # for the latest returns one of them by time rather than the one this attempt
  # just created. The tree is what tagging does not change, so it identifies the
  # snapshot independently of its id.
  verified_json=$(restic_run "$deadline" "$repo" 0 snapshots \
    --json --no-lock --host "$restic_host" --tag "unit:$service,verified" 2>/dev/null) || verified_json=""
  verified_sid=$(printf '%s' "$verified_json" |
    jq -r --arg tree "$backup_tree" '[.[] | select(.tree == $tree)] | sort_by(.time) | last | .id // empty' 2>/dev/null) || verified_sid=""
  verified_tree=$(printf '%s' "$verified_json" |
    jq -r --arg tree "$backup_tree" '[.[] | select(.tree == $tree)] | last | .tree // empty' 2>/dev/null) || verified_tree=""
  if [[ -z $verified_sid || -z $verified_tree || $verified_tree != "$backup_tree" ]]; then
    fail_attempt tag-failed 0 "$sid"
    return 1
  fi
  sid=$verified_sid
  if ! finish_attempt success 0 "" "$sid"; then
    warn "$backend/$service: snapshot $sid verified but the result was not persisted; treating the run as failed"
    rm -f "$attempt_log" "$attempt_err"
    attempt_log=""
    attempt_err=""
    return 1
  fi

  rm -f "$attempt_log" "$attempt_err"
  attempt_log=""
  attempt_err=""
  say "$backend/$service: ok (snapshot $sid, run $run_id)"
  return 0
}

run_attempt() {
  local start lock_fd rc=0
  start=$(now_iso)
  state_write "$state" '
      .last_attempt = {n: ((.last_attempt.n // 0) + 1), start: $start,
                       end: null, exit: null, result: "running",
                       reason: "", snapshot: null}' \
    --arg start "$start" || {
    warn "$backend/$service: cannot record a running attempt"
    return 1
  }

  attempt_start=$start
  exec {lock_fd}>"$lock"
  if flock -w "$lock_wait" "$lock_fd"; then
    if ! attempt_locked; then rc=1; fi
  else
    fail_attempt lock-timeout
    rc=1
  fi
  exec {lock_fd}>&-
  return "$rc"
}

write_maintenance_result() {
  local result=$1 exitcode=$2 end=$3 file
  file="$state_root/state/$backend-maintenance.json"
  jq -n --arg backend "$backend" --arg end "$end" --argjson exit "$exitcode" \
    --arg result "$result" '
    {schema: 1, backend: $backend, end: $end, exit: $exit, result: $result}' \
    >"$file.tmp" && chmod 0600 "$file.tmp" && mv -f "$file.tmp" "$file" &&
    sync "$file" 2>/dev/null || true
}

# Repository-wide maintenance: forget per service with the verified filter, one
# prune for the repository, and a weekly read-data-subset check. Restic's own
# lock is what serializes this against a running backup.
run_maintenance() {
  local stamp check_stamp now rc=0 service log
  stamp=$(maintenance_stamp "$backend" daily)
  check_stamp=$(maintenance_stamp "$backend" check)
  log=$state_root/maintenance/$backend.log
  now=$(now_epoch)
  local due=1 check_due=0
  if [[ -s $stamp ]] && ((now - $(stat -c %Y "$stamp") < 86400)); then due=0; fi
  if [[ ! -s $check_stamp ]] || ((now - $(stat -c %Y "$check_stamp") >= 604800)); then
    check_due=1
  fi
  if ((due == 0 && check_due == 0)); then
    say "$backend: maintenance not due"
    return 0
  fi

  if ((due)); then
    for service in "${services[@]}"; do
      if ! restic_with_lock "$deadline_maintenance" "$repo" forget \
        --host "$restic_host" \
        --tag "unit:$service,verified" \
        "${retention_args[@]}" >>"$log" 2>&1; then
        rc=1
      fi
    done
    restic_with_lock "$deadline_maintenance" "$repo" prune \
      >>"$log" 2>&1 || rc=1
    # The stamp's content is the epoch it records: the gate reads it with `-s`,
    # so an empty file is "never ran" and every hourly run would maintain the
    # repository again -- which is what the host did until this was written.
    printf '%s\n' "$now" >"$stamp"
    chmod 0600 "$stamp"
  fi

  if ((check_due)); then
    if restic_with_lock "$deadline_maintenance" "$repo" \
      check --read-data-subset=1/30 >>"$log" 2>&1; then
      printf '%s\n' "$now" >"$check_stamp"
      chmod 0600 "$check_stamp"
    else
      rc=1
    fi
  fi

  if ((rc == 0)); then
    write_maintenance_result success 0 "$(now_iso)"
    say "$backend: maintenance ok"
  else
    write_maintenance_result failure 1 "$(now_iso)"
    warn "$backend: maintenance failed; last log lines:"
    tail -n 20 "$log" >&2 || true
  fi
  return "$rc"
}

main() {
  ensure_state_dirs || {
    warn "cannot create $state_root"
    exit 1
  }

  # A backup runs inside one snapshot; the unit starts `run-lifecycle begin`
  # before this driver. Reading the pointer T5 wrote is what keeps the id and
  # the slot from disagreeing at a boundary.
  if ! run_id=$(resolve_run_id "$backend"); then
    warn "$backend: no active run; start run-lifecycle begin $backend (or set RUN_ID)"
    exit 1
  fi

  local resolved=0
  repo=$(repo_for "$backend" 2>/dev/null) && resolved=1
  if ((resolved == 0)) || ! load_backend_env "$backend"; then
    warn "$backend: repository or credentials are not configured (see hosts/server/runbook.md)"
    repo=${repo:-unconfigured}
    local service
    for service in $(services_for_scope "$backend"); do
      state=$(state_file_for "$backend" "$service")
      journal=$(journal_for "$backend" "$service")
      lock=$(lock_for "$backend" "$service")
      paths_json=$(service_paths_json "$service")
      state_init "$state" "$backend" "$service" "$repo" "$paths_json" || continue
      state_write "$state" '
          .last_attempt = {n: ((.last_attempt.n // 0) + 1), start: $start,
                           end: null, exit: null, result: "running",
                           reason: "", snapshot: null}' --arg start "$(now_iso)" || continue
      fail_attempt not-configured 0 ""
    done
    exit 1
  fi

  local -a due=()
  local service job_ok attempt in_filter filter job_attempts
  mapfile -t due < <(services_for_scope "$backend")
  if ((${#service_filter[@]} > 0)); then
    local -a selected=()
    for service in "${due[@]}"; do
      in_filter=0
      for filter in "${service_filter[@]}"; do [[ $filter == "$service" ]] && in_filter=1; done
      ((in_filter)) && selected+=("$service")
    done
    due=("${selected[@]}")
  fi
  if ((${#due[@]} == 0)); then
    warn "$backend: no services due"
    exit 1
  fi

  local failed=0
  for service in "${due[@]}"; do
    state=$(state_file_for "$backend" "$service")
    journal=$(journal_for "$backend" "$service")
    lock=$(lock_for "$backend" "$service")
    paths_json=$(service_paths_json "$service")
    if ! state_init "$state" "$backend" "$service" "$repo" "$paths_json"; then
      warn "$backend/$service: cannot initialise status state"
      failed=1
      continue
    fi

    job_ok=0
    attempt=0
    # Which kind of run this is comes from state this script already writes: a
    # service that has no success against the repository it is writing has never
    # uploaded this set, so it is sized for the full read, not the increment.
    if [[ $(jq -r '(.last_success == null) or (.repository != $r)' \
      --arg r "$repo" "$state" 2>/dev/null) == true ]]; then
      deadline=$(job_deadline_first "$backend")
      job_attempts=$attempts_first
    else
      deadline=$(job_deadline "$backend" "$service")
      job_attempts=$attempts
    fi
    sleep_time=$(job_retry_sleep "$backend")
    while ((attempt < job_attempts)); do
      attempt=$((attempt + 1))
      if run_attempt; then
        job_ok=1
        break
      fi
      if ((attempt < job_attempts)); then
        warn "$backend/$service: retrying in ${sleep_time}s (attempt $attempt/$job_attempts)"
        sleep "$sleep_time"
      fi
    done
    if ((job_ok == 0)); then
      failed=1
      continue
    fi
    if ! "$run_lifecycle_bin" complete "$backend" "$service"; then
      warn "$backend/$service: snapshot recorded but run-lifecycle did not accept it"
      failed=1
    fi
  done

  # A filtered run is one service out of a run another caller owns, so it must
  # not close the run. The unit's unfiltered run does: wait closes a complete run
  # at once and records a hook failure, while finish destroys a run whose service
  # already failed instead of sitting out the rest of the retry window.
  if ((${#service_filter[@]} == 0)); then
    if ((failed)); then
      "$run_lifecycle_bin" finish "$run_id" failure || failed=1
    else
      "$run_lifecycle_bin" wait "$backend" || failed=1
    fi
  fi

  if ((maintenance)); then
    run_maintenance || failed=1
  fi

  if ((failed)); then
    warn "$backend: at least one service or maintenance step failed"
    exit 1
  fi
  say "$backend: all due services succeeded"
}

main "$@"
