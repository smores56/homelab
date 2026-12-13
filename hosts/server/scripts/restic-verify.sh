#!/usr/bin/env bash
# Hourly freshness verifier and deploy-gate query for the smortress Restic plane
# (SDLC #706 T3, #1380 T6; the local mode is SDLC #798 T3).
#
#   restic-verify [--no-ping]
#   restic-verify --local --json
#
# The aggregate mode joins the durable attempt results under
# /var/lib/homelab/restic to what the repositories actually contain, then pings
# one Healthchecks.io check only when every destination is current; the page's
# failure body names each service that failed. Missing state, an in-progress
# attempt past its retry window, a failed latest attempt, a snapshot that is not
# the recorded one, a missing run or service tag, the wrong host or an
# unexpected source path all fail closed. An older successful snapshot never
# excuses a newer failed run: the latest recorded attempt is authoritative. Each
# backend's snapshots are listed once and every service partitions that listing
# by its `unit:` tag, so the verdicts do not multiply with the size of the
# service table.
#
# Each backend is also judged once before its services: free space below the
# row's capacity floor, a maintenance check stamp older than twice the row's
# cadence, a maintenance result that recorded failure, and a repository id that
# is not the one the row declares. These are destination facts, so one page
# names them once instead of once per service. The checks are read-only (df,
# stat, `restic cat config --no-lock`); the verifier writes nothing to the
# repository, the state tree or /var/cache and runs where the cache is not
# writable.
#
# The local mode answers a pre-update freshness question: per service, per local
# repository, is the newest snapshot for this host and this service's path set
# tagged `verified` and inside the max age. It is read-only -- no ping, no
# restic lock, no writes -- and it does not judge the plane: freshness and
# unusability are payload, because the caller owns the fallback from the SSD to
# the HDD. Only a query that cannot run at all (no durable state to join
# against) is an error exit.
#
# Operator-only: no unit, timer or check calls `--local`. The pre-update
# freshness gate that used it went with the old deploy plane (#798 T3), so the
# mode is kept for the rollback drill and for a hand question, and nothing
# automated depends on its answer.
# shellcheck disable=SC2154  # variables and helpers come from restic-plane-common
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
common=$here/restic-plane-common
[[ -r $common ]] || common=$common.sh
# shellcheck source=/dev/null
source "$common"
# The one sender, shared with the deploy plane: a page here and a page there
# differ in the key they name, never in how they reach the network.
repo=$(cd -- "$here/../../.." && pwd)
notify_lib=${NOTIFY_LIB:-}
[[ -n $notify_lib ]] || notify_lib=$here/infra/lib/notify.sh
[[ -r $notify_lib ]] || notify_lib=$repo/infra/scripts/lib/notify.sh
[[ -r $notify_lib ]] || notify_lib=/usr/libexec/lib/notify.sh
# shellcheck source=/dev/null
source "$notify_lib"

# Everything this plane creates (lock files, journals, maintenance logs) is
# private to root by default; explicit modes are set on top of this.
umask 0077

# The gate's read-only probe of a repository: far shorter than a job deadline
# because it only proves the repository answers at all, and a gate that waits
# out a dead mount is a deploy that never happens.
local_probe_deadline=${RESTIC_PROBE_DEADLINE:-120}

usage() {
  cat >&2 <<'EOF'
usage: restic-verify [--no-ping]
       restic-verify --local --json

  --no-ping  evaluate and report only; never contact Healthchecks
  --local    report per service, for the ssd and hdd repositories only,
             whether the newest snapshot for this host and path set is
             verified and fresh; read-only, never pings (requires --json)
  --json     print the local verdict object instead of a human report

exit: 0 the verdict was produced (freshness is in the payload), 2 usage,
      4 the query cannot run (no durable state to join against)

environment:
  DEPLOY_PING_SECRET      the notifications document (tests point it at a fixture)
  RESTIC_IMAGE            required: the pinned restic image every command runs in
                          (the units set it; a repin updates all of them)
EOF
}

mode=aggregate
want_json=0
ping=1
while (($#)); do
  case $1 in
    --no-ping)
      ping=0
      shift
      ;;
    --local)
      mode=local
      shift
      ;;
    --json)
      want_json=1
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
if [[ $mode == local && $want_json == 0 ]] || [[ $mode == aggregate && $want_json == 1 ]]; then
  usage
  exit 2
fi

failures=0
fail_body=''
fail() {
  warn "FAIL $*"
  failures=$((failures + 1))
  if [[ -z $fail_body ]]; then
    fail_body=$(mktemp "${TMPDIR:-/tmp}/restic-verify.XXXXXX") || fail_body=''
  fi
  [[ -z $fail_body ]] || printf '%s\n' "$*" >>"$fail_body"
}
ok() { say "ok   $*"; }

# --- one listing per backend ---------------------------------------------------
#
# restic answers a listing from the repository's whole index whatever tag filter
# it carries, so a query per service costs exactly what the whole backend's costs
# and repeats it: a dozen services times three destinations of the same read,
# every hour (SDLC #1193). The verifier therefore lists a backend's snapshots
# once, for this host, and every service partitions that one listing with the
# `unit:` tag its snapshots carry — the partition restic's own
# `--tag unit:<s>` filter made, at one read instead of a dozen.
listing_backend=''
listing=''
listing_readable=0

# load_listing <backend> <repo>: put that backend's snapshot list in `listing`,
# or record that it could not be read. At most one attempt per backend, whatever
# the number of services that go on to judge it: a repository that does not
# answer costs one failed read, not one per service.
load_listing() {
  [[ $listing_backend == "$1" ]] && return 0
  listing_backend=$1
  listing=''
  listing_readable=0
  if listing=$(restic_run "$(job_deadline "$1")" "$2" 0 \
    snapshots --json --no-lock --host "$restic_host" 2>/dev/null); then
    listing_readable=1
  fi
}

check_service() {
  local backend=$1 service=$2 repo=$3
  local failures_before=$failures
  local state journal max_age expiry line result start end reason snap final_snap succ_end succ_snap succ_run n
  local jline jatt jresult jsnap
  local service_json
  state=$(state_file_for "$backend" "$service")
  journal=$(journal_for "$backend" "$service")
  service_json=$(service_paths_json "$service")
  max_age=$(max_age_for "$backend" "$service")
  expiry=$(run_expiry_for "$backend" "$service")

  if [[ ! -s $state ]]; then
    fail "$backend/$service: no status state at $state"
    return
  fi
  if [[ ! -s $journal ]]; then
    fail "$backend/$service: no attempt journal at $journal"
    return
  fi
  if ! line=$(jq -r '[.last_attempt.n // 0, .last_attempt.result // "",
        .last_attempt.start // "", .last_attempt.end // "",
        .last_attempt.reason // "", .last_attempt.snapshot // "",
        .final.snapshot // "", .last_success.end // "",
        .last_success.snapshot // "", .last_success.run // ""]
        | join("\u001f")' "$state" 2>/dev/null); then
    fail "$backend/$service: unreadable status state"
    return
  fi
  # Unit separator, not a tab: IFS whitespace collapses empty fields, and an
  # empty reason would silently shift every later field.
  IFS=$'\x1f' read -r n result start end reason snap final_snap succ_end succ_snap succ_run <<<"$line"

  # The journal is the durable completion trail. A state file that claims an
  # attempt the journal never saw means the persistence step failed and the
  # run is not proven.
  jline=$(tail -n1 "$journal" 2>/dev/null) || jline=""
  [[ -n $jline ]] || jline='{}'
  jatt=$(jq -r '.attempt // 0' <<<"$jline" 2>/dev/null) || jatt=0
  jresult=$(jq -r '.result // ""' <<<"$jline" 2>/dev/null) || jresult=""
  jsnap=$(jq -r '.snapshot // ""' <<<"$jline" 2>/dev/null) || jsnap=""
  if [[ $result == running ]]; then
    if ((jatt != n - 1)); then
      fail "$backend/$service: attempt $n is running but the journal ends at attempt $jatt"
    fi
  else
    if ((jatt != n)); then
      fail "$backend/$service: attempt $n is not durably journaled (journal ends at $jatt)"
    elif [[ $jresult != "$result" || $jsnap != "$snap" ]]; then
      fail "$backend/$service: journal and state disagree for attempt $n"
    fi
  fi

  local age

  # A run that is still in flight is fine only inside its retry/deadline
  # window; a run that died without recording completion (SIGKILL, power loss)
  # leaves `running` behind and expires here. A service with no success yet is
  # in its first upload, which is bounded by the first-upload deadline and its
  # single attempt: the routine window would expire a run that is still legal.
  if [[ $result == running ]]; then
    age=$(age_seconds "$start")
    if [[ -z $succ_end ]]; then expiry=$(run_expiry_first_for "$backend"); fi
    if ((age > expiry)); then
      fail "$backend/$service: run started ${start:-unknown} never completed (${age}s, window ${expiry}s)"
    fi
  elif [[ $result != success ]]; then
    fail "$backend/$service: latest attempt is ${result:-missing}${reason:+ ($reason)}${end:+ at $end}"
  fi

  if [[ $result == success ]]; then
    [[ $snap == "$final_snap" ]] ||
      fail "$backend/$service: last attempt snapshot does not match the persisted final snapshot"
    [[ $succ_snap == "$final_snap" ]] ||
      fail "$backend/$service: last success snapshot does not match the persisted final snapshot"
  fi

  if [[ -z $final_snap || -z $succ_end ]]; then
    fail "$backend/$service: no persisted successful snapshot"
    return
  fi
  # A recovery point is also a member of one run. A snapshot with no run tag is
  # from before the service plane and cannot answer "which point in time?", so
  # the freshness verdict refuses it rather than aging it green.
  if [[ -z $succ_run ]]; then
    fail "$backend/$service: no run id recorded for the successful snapshot"
    return
  fi
  age=$(age_seconds "$succ_end")
  if ((age > max_age)); then
    fail "$backend/$service: last success is ${age}s old (maximum ${max_age}s)"
  fi

  local block verdict stime
  load_listing "$backend" "$repo"
  if ((! listing_readable)); then
    fail "$backend/$service: cannot read snapshots from $repo"
    return
  fi
  # The service's own snapshots are the ones its unit: tag names and that were
  # tagged verified — restic's `--tag unit:<s>,verified` filter, taken out of the
  # query and applied here. `newest` is the newest of that set, exactly the set
  # the per-service listing used to return. The run tag must be the one the
  # state recorded for the snapshot: a valid snapshot from another run does not
  # prove this service is current in the run the state says it finished.
  if ! block=$(jq -r --arg id "$final_snap" --arg s "$service" --arg h "$restic_host" \
    --arg r "$succ_run" --argjson p "$service_json" '
      ([.[] | select(((.tags // []) | index("unit:" + $s)) != null)
            | select(((.tags // []) | index("verified")) != null)]) as $us
      | ([$us[] | select(.id == $id)]) as $m
      | if ($m | length) != 1 then "missing"
        else ($m[0]) as $x
          | [(($x.tags // []) | index("verified") != null),
             (($x.tags // []) | index("unit:" + $s) != null),
             (($x.tags // []) | index("host:" + $h) != null),
             (($x.tags // []) | index("run:" + $r) != null),
             ($x.hostname == $h),
             ((($x.paths // []) | sort) == ($p | sort)),
             ($x.time == ([$us[] | .time] | max))]
          | map(if . then "1" else "0" end) | join("")
            + "\u001f" + ($x.time // "")
        end' <<<"$listing" 2>/dev/null); then
    fail "$backend/$service: unreadable snapshot list from $repo"
    return
  fi
  # Unit separator, not a tab, for the same reason the state fields use one: a
  # missing time would otherwise be read as a missing verdict.
  IFS=$'\x1f' read -r verdict stime <<<"$block"
  if [[ $verdict == missing ]]; then
    fail "$backend/$service: recorded snapshot $final_snap is not in $repo"
    return
  fi
  if [[ $verdict != 1111111 ]]; then
    fail "$backend/$service: snapshot $final_snap fails checks [tags,service,host,run,hostname,paths,newest]=$verdict"
  fi

  if [[ -n $stime ]]; then
    age=$(age_seconds "$stime")
    if ((age > max_age)); then
      fail "$backend/$service: repository snapshot is ${age}s old (maximum ${max_age}s)"
    fi
  fi

  if ((failures == failures_before)); then
    ok "$backend/$service snapshot $final_snap (run $succ_run)"
  fi
}

# --- the deploy gate's local query -------------------------------------------
#
# One restic listing per backend, no writing, no lock, and every service read out
# of that one listing by its `unit:` tag. A service's path set comes from
# the state file the backup driver wrote (that is the set it actually archived),
# but only while it still matches the storage table: a path that joined the
# service after the last run makes the recorded set stale, and accepting it
# would call a pre-change snapshot fresh while the new path has never been
# backed up. A mismatch falls back to the table, which matches no snapshot until
# the next successful run, so the gate fails closed and its own retry backs the
# service up. A service that has never run also answers from the table.
local_paths() { # <backend> <service>
  local file paths expected
  file=$(state_file_for "$1" "$2")
  expected=$(service_paths_json "$2")
  if [[ -s $file ]]; then
    paths=$(jq -c '.paths // empty | select(type == "array" and length > 0)' "$file" 2>/dev/null) || paths=""
    if [[ -n $paths ]] &&
      [[ $(jq -cn --argjson a "$paths" --argjson b "$expected" '($a | sort) == ($b | sort)') == true ]]; then
      printf '%s\n' "$paths"
      return 0
    fi
  fi
  printf '%s\n' "$expected"
}

local_service_verdict() { # <backend> <service> <listing> <paths-json> -> one object
  local backend=$1 service=$2 snaps=$3 want=$4 newest max_age id="" time="" verified="" run="" age reason
  max_age=$(max_age_for "$backend" "$service")
  # The newest matching snapshot decides: an older verified one does not excuse a
  # newer unverified run, which is the same rule the aggregate mode applies. The
  # match is the service's own snapshots — the ones its `unit:` tag names — of
  # this host and this path set.
  newest=$(jq -r --arg h "$restic_host" --arg s "$service" --argjson p "$want" '
      [.[] | select(((.tags // []) | index("unit:" + $s)) != null)
           | select(.hostname == $h)
           | select((((.paths // []) | sort) == ($p | sort)))]
      | sort_by(.time) | last
      | if . == null then ""
        else [.id, .time,
              (if ((.tags // []) | index("verified")) != null then "1" else "0" end),
              ([.tags[] | select(startswith("run:"))] | first // "")]
             | join("\u001f")
        end' <<<"$snaps" 2>/dev/null) || newest=""
  if [[ -n $newest ]]; then
    IFS=$'\x1f' read -r id time verified run <<<"$newest"
  fi
  if [[ -z $id ]]; then
    printf '{"fresh":false,"reason":"no-snapshot"}\n'
    return 0
  fi
  if [[ $verified != 1 ]]; then
    jq -cn --arg id "$id" '{fresh:false,reason:"unverified",snapshot:$id}'
    return 0
  fi
  if [[ -z $run ]]; then
    jq -cn --arg id "$id" '{fresh:false,reason:"no-run",snapshot:$id}'
    return 0
  fi
  age=$(age_seconds "$time")
  if ((age > max_age)); then reason=stale; else reason=ok; fi
  jq -cn --argjson age "$age" --arg id "$id" --arg run "$run" --arg reason "$reason" \
    '{fresh:($reason == "ok"),reason:$reason,snapshot:$id,run:$run,age:$age}'
}

# A repository the gate cannot write to is reported, never raised: with no SSD
# the HDD is the whole point of the fallback, and the caller decides what an
# unusable pair means (a hold).
local_backend_verdict() { # <backend> -> {"services":{...},"usable":bool}
  local backend=$1 repo services_doc='{}' service obj snaps='' readable=0
  if repo=$(repo_for "$backend" 2>/dev/null) &&
    load_backend_env "$backend" &&
    is_mountpoint "$restic_base/$backend" &&
    restic_run "$local_probe_deadline" "$repo" 0 cat config --no-lock >/dev/null 2>&1; then
    if snaps=$(restic_run "$(job_deadline "$backend")" "$repo" 0 \
      snapshots --json --no-lock --host "$restic_host" 2>/dev/null); then
      readable=1
    fi
    for service in $(services_for_scope "$backend"); do
      if ((readable)); then
        obj=$(local_service_verdict "$backend" "$service" "$snaps" "$(local_paths "$backend" "$service")")
        [[ -n $obj ]] || obj='{"fresh":false,"reason":"unreadable"}'
      else
        obj='{"fresh":false,"reason":"repository-unreadable"}'
      fi
      services_doc=$(jq -c --arg s "$service" --argjson o "$obj" '.[$s] = $o' <<<"$services_doc")
    done
    jq -cn --argjson s "$services_doc" '{services:$s,usable:true}'
    return 0
  fi
  for service in $(services_for_scope "$backend"); do
    services_doc=$(jq -c --arg s "$service" \
      '.[$s] = {fresh:false,reason:"repository-unusable"}' <<<"$services_doc")
  done
  jq -cn --argjson s "$services_doc" '{services:$s,usable:false}'
}

local_report() {
  local backend doc='{}'
  for backend in ssd hdd; do
    doc=$(jq -c --arg b "$backend" --argjson r "$(local_backend_verdict "$backend")" \
      '.[$b] = $r' <<<"$doc")
  done
  printf '%s\n' "$doc"
}

# The verifier is read-only and may run where /var/cache is not writable (a
# test runner, a hand-run check as an unprivileged user). It gets its own cache
# directory unless the caller named one, so a read-only query never depends on a
# host path it does not own.
if [[ -z ${RESTIC_CACHE_DIR:-} ]]; then
  RESTIC_CACHE_DIR=$(mktemp -d "${TMPDIR:-/tmp}/restic-cache.XXXXXX") || {
    warn "cannot create a restic cache directory"
    exit 4
  }
  export RESTIC_CACHE_DIR
  trap 'rm -rf -- "$RESTIC_CACHE_DIR"' EXIT
fi

# A stop has to reach the container: the aggregate mode lists every repository
# and a dropped podman client would leave restic holding a lock until its
# deadline. Installed after the cache directory's own EXIT trap, which the shared
# handling composes with instead of replacing.
restic_install_stop_trap

if [[ $mode == local ]]; then
  # The state tree is the join the aggregate mode uses; without it there is
  # nothing to read the services' path sets or attempt history from, and inventing
  # an answer is how a gate would wave through a host whose plane is gone.
  [[ -d $state_root ]] || {
    warn "no Restic plane state at $state_root; cannot answer the gate"
    exit 4
  }
  local_report
  exit 0
fi

# --- destination signals ------------------------------------------------------
#
# Free space, maintenance and the repository's own id are properties of the
# backend, not of a service: one evaluation per backend, before its service
# loop, so a full disk pages once with the measurement instead of once per
# service. Every read here is read-only -- df, stat and `restic cat config
# --no-lock` -- so the verifier still runs where /var/cache is not writable.

cadence_seconds() { # <hourly|daily|weekly>
  case $1 in
    hourly) printf '3600\n' ;;
    daily) printf '86400\n' ;;
    weekly) printf '604800\n' ;;
    *) return 1 ;;
  esac
}

# A stamp written by a previous maintenance run is aged from its mtime; an
# unreadable or empty stamp is "never ran", which the caller reports.
file_age_seconds() { # <file>
  local file=$1 mtime
  mtime=$(stat -c %Y "$file" 2>/dev/null) || return 1
  [[ $mtime =~ ^[0-9]+$ ]] || return 1
  printf '%s\n' "$(($(now_epoch) - mtime))"
}

check_capacity() { # <backend>
  local backend=$1 floor floor_pct floor_gib mountpoint out
  local avail capacity free_pct free_gib
  if ! floor=$(repository_field "$backend" capacity 2>/dev/null); then
    fail "$backend: repository row has no capacity floor"
    return
  fi
  # A remote repository has no host disk to measure.
  [[ $floor == - ]] && return 0
  floor_pct=${floor%%,*}
  floor_pct=${floor_pct%\%}
  floor_gib=${floor#*,}
  floor_gib=${floor_gib%GiB}
  if [[ ! $floor_pct =~ ^[0-9]+$ || ! $floor_gib =~ ^[0-9]+$ ]]; then
    fail "$backend: capacity floor '$floor' is not '<percent>%,<GiB>GiB'"
    return
  fi
  mountpoint=$restic_base/$backend
  # df on an unmounted path measures whatever filesystem holds the mountpoint,
  # which is how a missing disk would be reported as healthy capacity.
  if ! is_mountpoint "$mountpoint"; then
    fail "$backend: repository mount $mountpoint is not mounted"
    return
  fi
  if ! out=$(with_deadline 60 df -P -k "$mountpoint" 2>/dev/null); then
    fail "$backend: cannot measure free space at $mountpoint"
    return
  fi
  read -r _ _ _ avail capacity _ <<<"$(tail -n1 <<<"$out")"
  if [[ ! $avail =~ ^[0-9]+$ || ! $capacity =~ ^[0-9]+%$ ]]; then
    fail "$backend: unreadable df output for $mountpoint"
    return
  fi
  free_pct=$((100 - ${capacity%\%}))
  free_gib=$((avail / 1024 / 1024))
  if ((free_pct < floor_pct)); then
    fail "$backend: free space ${free_pct}% on $mountpoint is below the floor ${floor_pct}%"
  fi
  if ((free_gib < floor_gib)); then
    fail "$backend: free space ${free_gib} GiB on $mountpoint is below the floor ${floor_gib} GiB"
  fi
}

check_maintenance() { # <backend>
  local backend=$1 cadence cadence_s limit stamp result_file result end age
  if ! cadence=$(repository_field "$backend" cadence 2>/dev/null); then
    fail "$backend: repository row has no cadence"
    return
  fi
  if ! cadence_s=$(cadence_seconds "$cadence"); then
    fail "$backend: unknown maintenance cadence '$cadence'"
    return
  fi
  # The result says whether the run that checked the repository succeeded; the
  # stamp says whether that check has run recently. A failure is reported the
  # day it happens, a missing check when it is older than twice the cadence.
  result_file=$state_root/state/$backend-maintenance.json
  if [[ -r $result_file ]]; then
    result=$(jq -r '.result // ""' "$result_file" 2>/dev/null) || result=""
    end=$(jq -r '.end // "unknown"' "$result_file" 2>/dev/null) || end=unknown
    if [[ $result == failure ]]; then
      fail "$backend: maintenance recorded failure at $end"
    fi
  fi
  stamp=$(maintenance_stamp "$backend" check)
  if [[ ! -s $stamp ]] || ! age=$(file_age_seconds "$stamp"); then
    fail "$backend: no maintenance check stamp at $stamp"
    return
  fi
  limit=$((2 * cadence_s))
  if ((age > limit)); then
    fail "$backend: maintenance check stamp is ${age}s old (maximum ${limit}s)"
  fi
}

check_identity() { # <backend> <repo>
  local backend=$1 repo=$2 expected actual
  if ! expected=$(repository_field "$backend" repository_id 2>/dev/null); then
    fail "$backend: repository row has no repository id"
    return
  fi
  # `-` is "not declared yet": there is nothing to compare against, and
  # inventing an id is how a reformatted disk would pass.
  [[ $expected == - ]] && return 0
  if ! actual=$(restic_run "$(job_deadline "$backend")" "$repo" 0 \
    cat config --no-lock 2>/dev/null | jq -r '.id // empty' 2>/dev/null) ||
    [[ -z $actual ]]; then
    fail "$backend: cannot read the repository id from $repo"
    return
  fi
  if [[ $actual != "$expected" ]]; then
    fail "$backend: repository id $actual does not match the declared $expected"
  fi
}

for backend in "${backends[@]}"; do
  if ! repo=$(repo_for "$backend" 2>/dev/null); then
    fail "$backend: repository is not configured"
    continue
  fi
  if ! load_backend_env "$backend"; then
    fail "$backend: credentials are not configured"
    continue
  fi
  check_capacity "$backend"
  check_maintenance "$backend"
  check_identity "$backend" "$repo"
  for service in $(services_for_scope "$backend"); do
    check_service "$backend" "$service" "$repo"
  done
done

if ((failures)); then
  say "$failures freshness check(s) failed"
  if ((ping)); then
    # Report the failure now instead of waiting out the grace period; the body
    # names every failed service so one host-level page carries the detail the
    # design keeps instead of a page per service.
    if [[ -n $fail_body && -s $fail_body ]]; then
      notify_ping smortress-restic fail --body "$fail_body" --require ||
        warn "no 'smortress-restic' url in the notifications document; nothing was reported"
    else
      notify_ping smortress-restic fail --require ||
        warn "no 'smortress-restic' url in the notifications document; nothing was reported"
    fi
  fi
  [[ -z $fail_body ]] || rm -f -- "$fail_body"
  exit 1
fi

[[ -z $fail_body ]] || rm -f -- "$fail_body"
if ((ping)); then
  notify_ping smortress-restic success --require || {
    warn "no 'smortress-restic' url in the notifications document; refusing to claim freshness"
    exit 1
  }
  say "pinged Healthchecks"
fi
say "all destinations are fresh"
