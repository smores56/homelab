#!/usr/bin/env bash
# The run-id snapshot lifecycle (SDLC #1380, T5).
#
# A backup run is one consistency boundary: every service in the run is read
# from one recursive `tank@run-<id>` snapshot. This program owns that snapshot's
# life and nothing else: it runs the service hooks that make the trees
# consistent, takes the recursive snapshot, holds it against a mistaken destroy,
# tracks which services have finished inside the retry window, and destroys it
# exactly once on success, failure or stop.
#
#   run-lifecycle id <scope> [<epoch>]        deterministic run id for a slot
#   run-lifecycle begin <scope> [<epoch>]     resume a running run; refuse a closed one
#   run-lifecycle complete <run-id> <service>  mark one service finished
#   run-lifecycle wait <scope>                hold until done or the window ends
#   run-lifecycle stop <scope>                destroy after a stop; idempotent
#   run-lifecycle finish <run-id> <outcome> [<scope>]  destroy one named run; idempotent
#   run-lifecycle status <scope>              the active (or last) run state
#
# <scope> is a backup source, ssd, hdd or r2. The slot id is
# `<scope>-<UTC slot>`; a retry after a failed attempt is a NEW run
# `<slot-id>-r<N>` with its own snapshot and hold, so a writer still holding the
# dead attempt's id cannot touch the retry.
#
# The per-service backup itself is not this program's job: a service marks
# itself with `complete`, and `wait` turns the absence of marks at the deadline
# into a failed run. A service that fails retries from the same snapshot while
# the window is open, so every service in the run shares one point in time.
#
# environment (the defaults are the host contract):
#   RUN_STATE_DIR          the run records (default /var/lib/homelab/run)
#   RUN_RETRY_WINDOW       one window for every source; otherwise
#   RUN_RETRY_WINDOW_LOCAL (1800) and RUN_RETRY_WINDOW_R2 (14400)
#   RUN_SERVICES           space-separated service override (a cadence test)
#   ZFS_BIN                the zfs binary (default zfs)
#
# Tests root the hooks with RUN_HOOK_ROOT, exactly as they root the dataset
# table with STORAGE_MOUNT_ROOT. Nothing on the host sets it.
#
# shellcheck disable=SC2034,SC2154  # sourced layout variables consumers use a subset
# shellcheck disable=SC2016  # jq programs are single-quoted on purpose: jq expands $name, not the shell
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$here/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

zfs_bin=${ZFS_BIN:-zfs}
pool=${RUN_POOL:-$pool}
state_dir=${RUN_STATE_DIR:-/var/lib/homelab/run}
poll=${RUN_POLL_SECONDS:-15}
retry_window_local=${RUN_RETRY_WINDOW_LOCAL:-1800}
retry_window_r2=${RUN_RETRY_WINDOW_R2:-14400}
slot_local=${RUN_SLOT_LOCAL:-3600}
slot_r2=${RUN_SLOT_R2:-86400}
lock_wait=${RUN_LOCK_WAIT:-120}

# Everything this program writes is private to root by default.
umask 0077

say() { printf '%s\n' "$*" >&2; }
warn() { printf 'run-lifecycle: %s\n' "$*" >&2; }
usage() {
  cat >&2 <<'EOF'
usage: run-lifecycle <id|begin|complete|wait|stop|finish|status> <scope|run-id> [args]

  id <scope> [<epoch>]        print the deterministic id for the slot
  begin <scope> [<epoch>]     resume a running run; refuse a closed one
  complete <run-id> <service>  mark one service finished (idempotent)
  wait <scope>                destroy on completion or at the window's end
  stop <scope>                destroy after a stop (idempotent)
  finish <run-id> <outcome> [<scope>]
                              destroy one named run: success, failure or stop
                              (<scope> is required while the run is active)
  status <scope>              print the active (or last) run state
EOF
  exit 2
}

now_epoch() { date -u +%s; }
now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# A scope is a backup source, not an arbitrary name: it names the slot size and
# the run id, and a value with a slash or an @ would be a second snapshot path
# the table never declared.
valid_scope() { [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; }
valid_id() { [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; }
valid_service() {
  local service=$1 known
  for known in "${services[@]}"; do
    [[ $known == "$service" ]] && return 0
  done
  return 1
}

slot_seconds() {
  if [[ $1 == r2 ]]; then
    printf '%s\n' "$slot_r2"
  else
    printf '%s\n' "$slot_local"
  fi
}

# The slot id is a pure function of the scope and the UTC slot: two invocations
# inside one slot name the same slot (the first attempt), and the same inputs
# reproduce it byte for byte.
run_id_for() { # <scope> <epoch>
  local scope=$1 epoch=$2 slot seconds
  seconds=$(slot_seconds "$scope")
  slot=$((epoch - epoch % seconds))
  printf '%s-%s\n' "$scope" "$(date -u -d "@$slot" +%Y%m%dT%H%M%SZ)"
}

window_for() {
  if [[ -n ${RUN_RETRY_WINDOW:-} ]]; then
    printf '%s\n' "$RUN_RETRY_WINDOW"
    return 0
  fi
  if [[ $1 == r2 ]]; then
    printf '%s\n' "$retry_window_r2"
  else
    printf '%s\n' "$retry_window_local"
  fi
}

# The services a source backs up. A daily service is skipped by an hourly local
# run: its scan does not fit the hourly bound, and the daily r2 run covers it
# from its own snapshot.
services_for() { # <scope>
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

ensure_dirs() {
  install -d -m 0700 "$state_dir" "$state_dir/state" "$state_dir/active" \
    "$state_dir/last"
}

state_file() { printf '%s/state/%s.json\n' "$state_dir" "$1"; }
active_file() { printf '%s/active/%s\n' "$state_dir" "$1"; }
last_file() { printf '%s/last/%s\n' "$state_dir" "$1"; }

write_atomic() { # <file> <content>
  local file=$1 tmp
  tmp=$(mktemp "$(dirname -- "$file")/.write.XXXXXX") || return 1
  printf '%s' "$2" >"$tmp" || {
    rm -f "$tmp"
    return 1
  }
  chmod 0600 "$tmp" || {
    rm -f "$tmp"
    return 1
  }
  mv -f "$tmp" "$file"
}

state_write() { # <file> <jq program> [jq args...]
  local file=$1 program=$2 tmp
  shift 2
  tmp=$(mktemp "$(dirname -- "$file")/.state.XXXXXX") || return 1
  if ! jq "$@" "$program" "$file" >"$tmp"; then
    rm -f "$tmp"
    return 1
  fi
  chmod 0600 "$tmp" || {
    rm -f "$tmp"
    return 1
  }
  mv -f "$tmp" "$file"
}

# Take the scope lock for the duration of one command. `finish` is the only
# writer a stop and a wait can race on, so every mutation passes through here.
# A timeout runs no command at all: the state is untouched, so a finish that
# times out leaves record, pointer and snapshot intact -- a resumable run,
# never a destroyed snapshot beside a record that still says running.
with_lock() { # <scope> <command...>
  local scope=$1
  shift
  local fd
  exec {fd}>"$state_dir/$scope.lock"
  if ! flock -w "$lock_wait" "$fd"; then
    exec {fd}>&-
    warn "cannot lock $scope within ${lock_wait}s"
    return 1
  fi
  local rc=0
  "$@" || rc=$?
  exec {fd}>&-
  return "$rc"
}

snapshot_exists() { "$zfs_bin" list -H -o name -t snapshot "$1" >/dev/null 2>&1; }

# Every snapshot below the pool that carries this run's suffix. The suffix is
# the whole id, so `run-hdd-...` never matches `run-hdd-...-extra`.
list_run_snapshots() { # <run-id>
  "$zfs_bin" list -H -o name -t snapshot -r "$pool" 2>/dev/null |
    awk -v s="@run-$1" 'substr($0, length($0) - length(s) + 1) == s' | sort || true
}

held() { # <snapshot> <tag>
  "$zfs_bin" holds -H "$1" 2>/dev/null |
    awk -v t="$2" '$2 == t { found = 1 } END { exit !found }'
}

# Create the one recursive snapshot and hold every name in it. Every step is a
# no-op when it is already true, so resuming an attempt never takes a second
# point in time. A retry has a new id and therefore its own snapshot.
ensure_snapshot_and_holds() { # <run-id>
  local id=$1 tag="run-$1" snapshot="$pool@run-$1" snap
  if ! snapshot_exists "$snapshot"; then
    if ! "$zfs_bin" snapshot -r "$snapshot"; then
      warn "cannot snapshot $snapshot"
      return 1
    fi
  fi
  while IFS= read -r snap; do
    [[ -n $snap ]] || continue
    if held "$snap" "$tag"; then
      continue
    fi
    if ! "$zfs_bin" hold "$tag" "$snap"; then
      warn "cannot hold $snap"
      return 1
    fi
  done < <(list_run_snapshots "$id")
}

# Release every hold this run owns, then destroy the recursive snapshot. A held
# snapshot is the only thing ZFS refuses to destroy, so a failed release is what
# a failed destroy would report as EBUSY; releasing is best effort because an
# already-released tag is the idempotent case, not an error.
destroy_run() { # <run-id>
  local id=$1 tag="run-$1" snapshot="$pool@run-$1" snap
  while IFS= read -r snap; do
    [[ -n $snap ]] || continue
    "$zfs_bin" release "$tag" "$snap" >/dev/null 2>&1 || true
  done < <(list_run_snapshots "$id")

  if snapshot_exists "$snapshot"; then
    if ! "$zfs_bin" destroy -r "$snapshot"; then
      # EBUSY while the .zfs automount is releasing is transient; one retry
      # separates it from a real refusal.
      sleep 2
      if ! "$zfs_bin" destroy -r "$snapshot"; then
        warn "cannot destroy $snapshot"
        return 1
      fi
    fi
  else
    # The root is gone but a descendant survived an interrupted destroy.
    # Destroy children first; nothing else carries this exact suffix.
    while IFS= read -r snap; do
      [[ -n $snap ]] || continue
      "$zfs_bin" destroy "$snap" || {
        warn "cannot destroy $snap"
        return 1
      }
    done < <(list_run_snapshots "$id" | sort -r)
  fi

  if [[ -n $(list_run_snapshots "$id") ]]; then
    warn "run $id still has snapshots after destroy"
    return 1
  fi
}

clear_active() { # <run-id>
  local id=$1 file
  for file in "$state_dir"/active/*; do
    [[ -s $file ]] || continue
    [[ $(cat "$file") == "$id" ]] || continue
    rm -f -- "$file"
  done
}

# The one destroy path. Success, failure and stop differ in the outcome they
# record, not in what they leave behind: nothing.
finish_run() { # <run-id> <success|failure|stopped>
  local id=$1 outcome=$2 file
  valid_id "$id" || {
    warn "invalid run id: $id"
    return 2
  }
  case $outcome in
    success | failure | stopped) ;;
    *)
      warn "invalid outcome: $outcome"
      return 2
      ;;
  esac
  ensure_dirs
  file=$(state_file "$id")

  finish_locked() {
    local rc=0
    if [[ -s $file ]]; then
      # The verdict must be durable before anything is destroyed. If it cannot
      # be written, leave the run fully resumable on purpose: record running,
      # pointer and snapshot all intact. Destroying here would leave a running
      # record with no snapshot, which the next begin would resume across two
      # points in time.
      if ! state_write "$file" \
        '.status = $o | .outcome = $o | .finished = $t' \
        --arg o "$outcome" --arg t "$(now_iso)"; then
        warn "cannot record the $outcome outcome for $id"
        return 1
      fi
    fi
    destroy_run "$id" || rc=1
    # The pointer is cleared under the same lock, after the terminal verdict is
    # on disk; a failed destroy still leaves a closed run behind.
    clear_active "$id"
    return "$rc"
  }

  with_lock "${id%%-*}" finish_locked
}

resolve_active() { # <scope>
  local file
  file=$(active_file "$1")
  [[ -s $file ]] || return 1
  cat "$file"
}

resolve_last() { # <scope>
  local file
  file=$(last_file "$1")
  [[ -s $file ]] || return 1
  cat "$file"
}

missing_services() { # <state file>
  jq -r '.services - .completed - .hook_failed | .[]' "$1" 2>/dev/null || true
}

# A retry is a new run, `<slot-id>-r<N>`, with its own record. The highest
# existing N names the current attempt and decides the next one, so a number is
# never reused: a stale writer keeps the id it was started with.
retry_number() { # <state file> <slot-id>
  local name=${1##*/} slot=$2 n
  name=${name%.json}
  [[ $name == "$slot"-r* ]] || return 1
  n=${name#"$slot"-r}
  [[ $n =~ ^[1-9][0-9]*$ ]] || return 1
  printf '%s\n' "$n"
}

# Every retry number the slot has already used, from its records and from any
# surviving @run-<slot>-r<N> snapshot. A lost record must not let begin re-mint
# an id and reuse the point in time its hold still pins.
slot_retry_numbers() { # <slot-id>
  local slot=$1 file snap n
  for file in "$state_dir"/state/"$slot"-r*.json; do
    [[ -e $file ]] || continue
    retry_number "$file" "$slot" || continue
  done
  while IFS= read -r snap; do
    [[ $snap == *"@run-$slot"-r* ]] || continue
    n=${snap##*"@run-$slot"-r}
    [[ $n =~ ^[1-9][0-9]*$ ]] || continue
    printf '%s\n' "$n"
  done < <("$zfs_bin" list -H -o name -t snapshot -r "$pool" 2>/dev/null || true)
}

latest_attempt_id() { # <slot-id>
  local slot=$1 n max=0
  while IFS= read -r n; do
    [[ $n =~ ^[1-9][0-9]*$ ]] || continue
    ((n > max)) && max=$n
  done < <(slot_retry_numbers "$slot")
  if ((max > 0)); then
    printf '%s-r%s\n' "$slot" "$max"
  else
    printf '%s\n' "$slot"
  fi
}

next_attempt_number() { # <slot-id>
  local slot=$1 latest n
  latest=$(latest_attempt_id "$slot")
  if [[ $latest == "$slot" ]]; then
    printf '1\n'
    return 0
  fi
  n=${latest#"$slot"-r}
  printf '%s\n' $((n + 1))
}

# The pointer is the only authority on which attempt a waiting writer owns.
active_matches() { # <scope> <run-id>
  local active
  active=$(resolve_active "$1") || return 1
  [[ $active == "$2" ]]
}

cmd_id() {
  local scope=${1-} epoch=${2:-$(now_epoch)}
  [[ -n $scope ]] || usage
  valid_scope "$scope" || {
    warn "invalid scope: $scope"
    return 2
  }
  run_id_for "$scope" "$epoch"
}

cmd_begin() {
  local scope=${1-} epoch=${2:-$(now_epoch)}
  [[ -n $scope ]] || usage
  valid_scope "$scope" || {
    warn "invalid scope: $scope"
    return 2
  }
  ensure_dirs
  local slot_id id file pointer last active attempt
  slot_id=$(run_id_for "$scope" "$epoch")
  pointer=$(active_file "$scope")
  last=$(last_file "$scope")

  begin_locked() {
    local st latest
    # One active run per source: a second snapshot in the same scope would pin
    # the same blocks twice and split one consistency boundary into two.
    if active=$(resolve_active "$scope"); then
      file=$(state_file "$active")
      if [[ -s $file ]]; then
        st=$(jq -r .status "$file" 2>/dev/null) || st=""
        if [[ $st == running ]]; then
          ensure_snapshot_and_holds "$active" || return 1
          write_atomic "$last" "$active" || return 1
          printf '%s\n' "$active"
          return 0
        fi
      else
        # The pointer outlived its record: destroy the snapshot it names rather
        # than leave a held run behind, then start the new slot.
        destroy_run "$active" || return 1
      fi
      rm -f -- "$pointer"
    fi

    # The slot's latest attempt decides what this timer may do. A failed
    # attempt is replaced by a new run id, never reopened: a stale wait or
    # finish holds the old id and cannot reach the retry's snapshot.
    latest=$(latest_attempt_id "$slot_id")
    id=$latest
    attempt=0
    file=$(state_file "$id")
    if [[ $latest != "$slot_id" && ! -s $file ]]; then
      # The retry survives only as a held snapshot: start past its number
      # rather than re-mint the id and reuse the old point in time.
      attempt=$(next_attempt_number "$slot_id")
      id="$slot_id-r$attempt"
      file=$(state_file "$id")
    elif [[ -s $file ]]; then
      st=$(jq -r .status "$file" 2>/dev/null) || st=""
      case $st in
        running)
          # A running attempt whose pointer was lost: resume it rather than
          # snap a second point in time.
          ensure_snapshot_and_holds "$id" || return 1
          write_atomic "$pointer" "$id" || return 1
          write_atomic "$last" "$id" || return 1
          printf '%s\n' "$id"
          return 0
          ;;
        failure)
          attempt=$(next_attempt_number "$slot_id")
          id="$slot_id-r$attempt"
          file=$(state_file "$id")
          ;;
        *)
          # Success and a deliberate stop are closed slots: the next timer slot
          # is the next run, and a stop is not undone by the timer. Fail the
          # precondition so the unit names the real reason instead of starting a
          # driver that then reports "no active run".
          warn "run $id is already $st; the next slot starts a new run"
          return 1
          ;;
      esac
    fi

    local -a svcs=()
    local service services_json
    mapfile -t svcs < <(services_for "$scope")
    ((${#svcs[@]} > 0)) || {
      warn "no services due for $scope"
      return 1
    }
    for service in "${svcs[@]}"; do
      valid_service "$service" || {
        warn "unknown service: $service"
        return 1
      }
    done
    services_json=$(jq -cn --args '$ARGS.positional' -- "${svcs[@]}")

    local started deadline
    started=$(now_epoch)
    deadline=$((started + $(window_for "$scope")))
    jq -n --arg id "$id" --arg scope "$scope" --arg start "$(now_iso)" \
      --argjson deadline "$deadline" --argjson services "$services_json" \
      --argjson attempt "$attempt" \
      --arg snapshot "$pool@run-$id" --arg hold "run-$id" \
      '{schema: 1, run_id: $id, scope: $scope, attempt: $attempt, started: $start,
        deadline: $deadline, status: "running", snapshot: $snapshot,
        hold: $hold, services: $services, hooks_done: false,
        hook_failed: [], completed: [], outcome: null, finished: null}' \
      >"$file.tmp" || {
      rm -f "$file.tmp"
      return 1
    }
    chmod 0600 "$file.tmp" && mv -f "$file.tmp" "$file" || return 1
    # The pointer precedes the snapshot so a stop that arrives between the two
    # still finds the run and destroys whatever exists.
    write_atomic "$pointer" "$id" && write_atomic "$last" "$id" || return 1

    run_hooks "$file" "$id" "${svcs[@]}" || return 1

    if ! ensure_snapshot_and_holds "$id"; then
      state_write "$file" \
        '.status = "failure" | .outcome = "failure" | .finished = $t' \
        --arg t "$(now_iso)" || true
      rm -f -- "$pointer"
      return 1
    fi
    printf '%s\n' "$id"
  }

  with_lock "$scope" begin_locked
}

run_hooks() { # <state file> <run-id> <service...>
  local file=$1 id=$2
  shift 2
  local service hook
  local -a failed=()
  for service in "$@"; do
    hook=$(service_hook_for "$service")
    [[ -n $hook ]] || continue
    hook=${RUN_HOOK_ROOT:-}$hook
    if [[ ! -x $hook ]]; then
      warn "hook for $service is not executable: $hook"
      failed+=("$service")
      continue
    fi
    if ! RUN_ID=$id RUN_SERVICE=$service RUN_SNAPSHOT="$pool@run-$id" "$hook"; then
      warn "hook for $service failed; the snapshot is the fallback"
      failed+=("$service")
    fi
  done
  local failed_json
  failed_json=$(jq -cn --args '$ARGS.positional' -- "${failed[@]}")
  state_write "$file" '.hooks_done = true | .hook_failed = $f' --argjson f "$failed_json" ||
    return 1
}

cmd_complete() {
  local id=${1-} service=${2-} scope file active
  [[ -n $id && -n $service ]] || usage
  valid_id "$id" || {
    warn "invalid run id: $id"
    return 2
  }
  valid_service "$service" || {
    warn "unknown service: $service"
    return 2
  }
  ensure_dirs
  scope=${id%%-*}
  file=$(state_file "$id")
  [[ -s $file ]] || {
    warn "no state for run $id"
    return 1
  }
  if [[ $(jq -r --arg s "$service" '.services | index($s) != null' "$file") != true ]]; then
    warn "$service is not due in run $id"
    return 1
  fi
  complete_locked() {
    # The mark names the attempt it belongs to. A driver that was superseded
    # while it read still holds the dead id: that mark is not the live run's.
    active=$(resolve_active "$scope") || {
      warn "no active run for $scope"
      return 1
    }
    if [[ $active != "$id" ]]; then
      warn "run $id is not active; ignoring the mark"
      return 1
    fi
    state_write "$file" '.completed = ((.completed + [$s]) | unique)' --arg s "$service"
  }
  with_lock "$scope" complete_locked
}

interrupt_run() { # <scope> <run-id>
  if active_matches "$1" "$2"; then
    warn "interrupted; destroying run $2"
    finish_run "$2" stopped || true
  else
    warn "interrupted; run $2 is no longer active"
  fi
  exit 143
}

cmd_wait() {
  local scope=${1-} id file status deadline now missing sleep_for hook_failed
  [[ -n $scope ]] || usage
  valid_scope "$scope" || {
    warn "invalid scope: $scope"
    return 2
  }
  if ! id=$(resolve_active "$scope"); then
    if id=$(resolve_last "$scope") && [[ -s $(state_file "$id") ]]; then
      # A finished run reports the verdict it recorded instead of waiting a
      # second window.
      case $(jq -r .status "$(state_file "$id")") in
        success) return 0 ;;
        failure | stopped) return 1 ;;
      esac
    fi
    say "no active run for $scope"
    return 0
  fi
  file=$(state_file "$id")
  [[ -s $file ]] || {
    warn "no state for run $id"
    return 1
  }
  status=$(jq -r .status "$file")
  if [[ $status != running ]]; then
    case $status in
      success) return 0 ;;
      *) return 1 ;;
    esac
  fi

  # shellcheck disable=SC2064  # the scope and id are this run's, expanded once here
  trap "interrupt_run '$scope' '$id'" TERM INT HUP
  deadline=$(jq -r .deadline "$file")
  while :; do
    # The pointer may have moved to a retry while this process slept. Read it
    # every poll: a wait that no longer owns the active run destroys nothing.
    if ! active_matches "$scope" "$id"; then
      say "run $id is no longer active; leaving the current run alone"
      trap - TERM INT HUP
      return 0
    fi
    missing=$(missing_services "$file")
    [[ -z $missing ]] && break
    now=$(now_epoch)
    ((now >= deadline)) && break
    sleep_for=$((deadline - now))
    ((sleep_for > poll)) && sleep_for=$poll
    ((sleep_for > 0)) || sleep_for=1
    sleep "$sleep_for"
  done
  trap - TERM INT HUP

  if ! active_matches "$scope" "$id"; then
    say "run $id is no longer active; leaving the current run alone"
    return 0
  fi
  missing=$(missing_services "$file")
  hook_failed=$(jq -r '.hook_failed | length' "$file")
  if [[ -z $missing ]] && ((hook_failed == 0)); then
    finish_run "$id" success || return 1
    return 0
  fi
  if [[ -n $missing ]]; then
    warn "run $id expired; not complete: $(printf '%s\n' "$missing" | tr '\n' ' ')"
  fi
  if ((hook_failed > 0)); then
    warn "run $id: hooks failed for $(jq -r '.hook_failed | join(" ")' "$file")"
  fi
  finish_run "$id" failure
  return 1
}

cmd_stop() {
  local scope=${1-} id
  [[ -n $scope ]] || usage
  valid_scope "$scope" || {
    warn "invalid scope: $scope"
    return 2
  }
  if ! id=$(resolve_active "$scope"); then
    say "no active run for $scope"
    return 0
  fi
  if ! finish_run "$id" stopped; then
    warn "stop for $id did not complete; check status $scope before the next timer"
    return 1
  fi
}

cmd_finish() {
  local id=${1-} outcome=${2-} asked=${3-} scope file record_scope record_status active
  [[ -n $id && -n $outcome ]] || usage
  case $outcome in
    success | failure | stop | stopped) ;;
    *)
      warn "invalid outcome: $outcome"
      return 2
      ;;
  esac
  valid_id "$id" || {
    warn "invalid run id: $id"
    return 2
  }
  scope=${id%%-*}
  if [[ -n $asked ]]; then
    valid_scope "$asked" || {
      warn "invalid scope: $asked"
      return 2
    }
    if [[ $asked != "$scope" ]]; then
      warn "run $id does not belong to scope $asked"
      return 2
    fi
  fi
  file=$(state_file "$id")
  if [[ -s $file ]]; then
    record_scope=$(jq -r '.scope // ""' "$file" 2>/dev/null) || record_scope=""
    if [[ -n $record_scope && $record_scope != "$scope" ]]; then
      warn "run $id is recorded under scope $record_scope, not $scope"
      return 2
    fi
  fi
  # A live run is stopped by scope. Finishing it by id needs the caller to
  # name that scope, so a driver holding another source's RUN_ID cannot quietly
  # destroy that source's live run.
  if active=$(resolve_active "$scope") && [[ $active == "$id" && -z $asked ]]; then
    # The pointer alone does not make a run live: a driver killed after it
    # wrote the verdict leaves the pointer but a terminal record. Only a
    # record that still says running needs the caller to name its scope.
    record_status=$(jq -r '.status // ""' "$file" 2>/dev/null) || record_status=""
    if [[ $record_status == running ]]; then
      warn "run $id is the active $scope run; pass the scope to finish it"
      return 1
    fi
  fi
  [[ $outcome == stop ]] && outcome=stopped
  finish_run "$id" "$outcome"
}

cmd_status() {
  local scope=${1-} id
  [[ -n $scope ]] || usage
  id=$(resolve_active "$scope") || id=$(resolve_last "$scope") || {
    say "no active run for $scope"
    return 1
  }
  jq . "$(state_file "$id")"
}

main() {
  local command=${1-}
  [[ -n $command ]] || usage
  shift
  case $command in
    id) cmd_id "$@" ;;
    begin) cmd_begin "$@" ;;
    complete) cmd_complete "$@" ;;
    wait) cmd_wait "$@" ;;
    stop) cmd_stop "$@" ;;
    finish) cmd_finish "$@" ;;
    status) cmd_status "$@" ;;
    -h | --help) usage ;;
    *)
      usage
      ;;
  esac
}

main "$@"
