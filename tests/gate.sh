#!/bin/sh
# tests/gate.sh: the local gate's entry point -- which Pants targets run, in
# what order Pants schedules them, and what they cost last time.
#
# Selection and execution are Pants's: a diff's selected targets come from
# `pants --changed-since=<merge-base> --changed-dependents=transitive list`
# scoped to the machine roots, and the gate runs those targets through
# `pants test`. The ownership guard fails closed on an unowned existing path
# and reports deleted, renamed-away and Pants-invisible paths as a full-suite
# fallback with a recorded reason. The gate still owns the worktree and machine
# admission locks, per-target skip verification (through the target wrapper),
# the machine-local timing ledger, and result folding; Pants's scheduler
# replaces longest-first ordering.
#
# usage: tests/gate.sh plan [--base REF] [--full] [--suite FILE|TARGET]... [<path>...]
#        tests/gate.sh run  [--base REF] [--full] [--suite FILE|TARGET]... [<path>...]
#        tests/gate.sh status
#
# GATE_FULL=1        behave as --full (every machine target)
# BATS_JOBS=N        Pants local process parallelism (default from pants.toml)
# GATE_SLOTS=N       machine-wide concurrent gates allowed (default 2)
# GATE_LOCK_DIR=DIR  where the admission locks live (default below)
# GATE_LOCK_TIMEOUT  seconds to wait for the worktree lock (default 900)
# GATE_ADMIT_TIMEOUT seconds to wait for a machine slot (default 1800)
# GATE_CACHE=DIR     where the ledger and run output live (default below)
set -u

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root" || exit 1
# The ledger is machine-local and per checkout, never committed: it records
# this box's timings, not a fact about the tree. Worktrees share it, because
# they share the cores -- so every write to it is serialized below.
common=$(git -C "$root" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) ||
  common=$(git -C "$root" rev-parse --git-common-dir)
case $(basename -- "$common") in
  .git) repo_id=$(basename -- "$(dirname -- "$common")") ;;
  *) repo_id=$(basename -- "$common") ;;
esac
cache=${GATE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/homelab-gate/$repo_id}
ledger=$cache/timings.json
# Everything one invocation writes besides the ledger lives here: two gates run
# at once by design, so fixed names in the shared cache would hand one plan to
# the other's run. The Pants output dir and the workspace artifact symlink use
# fixed gitignored paths so a fresh run's scratch path never enters a cache key.
scratch=$(mktemp -d "${TMPDIR:-/tmp}/gate.XXXXXX") || exit 1
artifact_link=$root/.pants.d/gate-artifacts
dist_rel=.pants.d/gate-dist
dist_dir=$root/$dist_rel
PANTS_DISTDIR=$dist_rel
export PANTS_DISTDIR
cleanup() {
  rm -rf -- "$scratch"
  if [ -L "$artifact_link" ]; then rm -f -- "$artifact_link"; fi
}
trap cleanup EXIT HUP INT TERM

usage() {
  printf 'usage: %s plan|run|status [--base REF] [--full] [--suite FILE|TARGET] [<path>...]\n' "$0" >&2
  exit 2
}

cmd=${1:-plan}
case $cmd in
  plan | run | status) shift ;;
  *) usage ;;
esac

base=origin/main
full=false
paths=''
override=''
while [ $# -gt 0 ]; do
  case $1 in
    --base)
      base=${2:?--base needs a ref}
      shift
      ;;
    --full) full=true ;;
    --suite)
      override="$override$2
"
      shift
      ;;
    -*) usage ;;
    *) paths="$paths$1
" ;;
  esac
  shift
done

machine_roots='hosts:: apps:: infra:: tests:: docs::'
machine_regex='^(hosts|apps|infra|tests|docs)(/|:)'
test_types='python_test,test_shell_command'

pants_query() {
  out=$(pants "$@" 2>"$scratch/pants-query.err")
  status=$?
  if [ "$status" -ne 0 ]; then
    cat "$scratch/pants-query.err" >&2
    return "$status"
  fi
  printf '%s\n' "$out"
}

filter_machine() {
  awk -v re="$machine_regex" '$0 != "" && $0 ~ re { print }'
}

list_full_targets() {
  # Machine roots are explicit here, and the address filter keeps the scope
  # away from `user::` even if a root ever expands across domains.
  # shellcheck disable=SC2086  # machine_roots is a list of root target specs
  pants_query list --filter-target-type="$test_types" \
    --filter-address-regex="$machine_regex" $machine_roots | filter_machine
}

list_full_shell_targets() {
  # shellcheck disable=SC2086  # machine_roots is a list of root target specs
  pants_query list --filter-target-type=test_shell_command \
    --filter-address-regex="$machine_regex" $machine_roots | filter_machine
}

list_changed_targets() { # <merge-base>
  pants_query --changed-since="$1" --changed-dependents=transitive list \
    --filter-target-type="$test_types" \
    --filter-address-regex="$machine_regex" | filter_machine
}

list_dependents_targets() { # <paths-file>
  paths_file=$1
  all_targets=$(list_full_targets) || return 1
  printf '%s\n' "$all_targets" >"$scratch/all-targets"
  set --
  while IFS= read -r path; do
    [ -n "$path" ] || continue
    set -- "$@" "$path"
  done <"$paths_file"
  [ "$#" -gt 0 ] || return 0
  deps=$(pants_query --dependents-transitive dependents "$@") || return 1
  printf '%s\n' "$deps" >"$scratch/dependents"
  awk 'NR == FNR { wanted[$1] = 1; next } ($1 in wanted) { print }' \
    "$scratch/dependents" "$scratch/all-targets" | filter_machine
}

suite_map=''
suite_map_ready=0
load_suite_map() {
  [ "$suite_map_ready" -eq 1 ] && return 0
  suite_map=$scratch/suite-map.tsv
  : >"$suite_map"
  shell_targets=$(list_full_shell_targets) || return 1
  if [ -n "$shell_targets" ]; then
    # shellcheck disable=SC2086  # one target address per line
    peek=$(pants_query peek $shell_targets) || return 1
    printf '%s\n' "$peek" | jq -r '
      .[] | select(.target_type == "test_shell_command") |
      .address as $a | (.command // "") as $c |
      select($c | startswith("tests/bats-target.sh ")) |
      [$a, ($c | split(" ")[1])] | @tsv
    ' >"$suite_map" || return 1
  fi
  suite_map_ready=1
}

target_suite() {
  awk -F '\t' -v t="$1" '$1 == t { print $2; exit }' "$suite_map"
}

suite_target() {
  awk -F '\t' -v s="$1" '$2 == s { print $1; exit }' "$suite_map"
}

plan_targets=''
plan_source=''
plan_reason=''
ownership_fallback=''

run_ownership() {
  ownership_fallback=''
  own_out=$(python3 "$root/infra/scripts/check/pants-ownership.py" \
    --root "$root" --scope machine "$@" 2>&1)
  rc=$?
  if [ "$rc" -ne 0 ]; then
    printf '%s\n' "$own_out" >&2
    return "$rc"
  fi
  ownership_fallback=$(printf '%s\n' "$own_out" | sed -n 's/^fallback: //p' | sed '/^$/d')
  return 0
}

join_reasons() {
  awk 'NF { if (n++) printf "; "; printf "%s", $0 } END { printf "\n" }'
}

run_target_policy() {
  script=$root/infra/scripts/check/pants-target-policy.py
  [ -f "$script" ] || return 0
  if ! python3 "$script" --root "$root" >"$scratch/target-policy.log" 2>&1; then
    cat "$scratch/target-policy.log" >&2
    printf 'gate: Pants target policy check failed\n' >&2
    return 1
  fi
}

build_plan() {
  plan_targets=''
  plan_source=''
  plan_reason=''
  run_target_policy || return 1
  if $full || [ "${GATE_FULL:-0}" = 1 ]; then
    plan_source=full
    plan_targets=$(list_full_targets) || return 1
    return 0
  fi
  if [ -n "$override" ]; then
    plan_source=explicit
    resolved=''
    if printf '%s' "$override" | grep -q '^[^:]*$'; then
      load_suite_map || return 1
    fi
    while IFS= read -r arg; do
      [ -n "$arg" ] || continue
      case $arg in
        *:*) target=$arg ;;
        *) target=$(suite_target "$arg") ;;
      esac
      if [ -z "$target" ]; then
        printf 'gate: no Pants target for suite: %s\n' "$arg" >&2
        return 1
      fi
      resolved="$resolved$target
"
    done <<EOF
$override
EOF
    plan_targets=$(printf '%s' "$resolved" | sed '/^$/d')
    return 0
  fi
  if [ -n "$paths" ]; then
    printf '%s' "$paths" >"$scratch/paths"
    run_ownership --paths-file "$scratch/paths" || return 1
    if [ -n "$ownership_fallback" ]; then
      plan_source=fallback
      plan_reason=$(printf '%s\n' "$ownership_fallback" | join_reasons)
      plan_targets=$(list_full_targets) || return 1
      return 0
    fi
    plan_source=affected
    plan_targets=$(list_dependents_targets "$scratch/paths") || return 1
    return 0
  fi
  merge=$(git -C "$root" merge-base "$base" HEAD 2>/dev/null)
  if [ -z "$merge" ]; then
    printf 'gate: %s is not a ref with a merge base; running everything\n' "$base" >&2
    plan_source=fallback
    plan_reason="no merge base with $base"
    plan_targets=$(list_full_targets) || return 1
    return 0
  fi
  run_ownership --base "$base" || return 1
  if [ -n "$ownership_fallback" ]; then
    plan_source=fallback
    plan_reason=$(printf '%s\n' "$ownership_fallback" | join_reasons)
    plan_targets=$(list_full_targets) || return 1
    return 0
  fi
  plan_source=affected
  plan_targets=$(list_changed_targets "$merge") || return 1
  return 0
}

serial_seconds() { # targets on stdin -> sum of their last recorded seconds
  mkdir -p "$cache" || exit 1
  work=$scratch/serial
  cat >"$work.targets" || exit 1
  if [ -s "$ledger" ]; then
    jq -r '.suites // {} | to_entries[] | "\(.key)\t\(.value.seconds // 0)"' "$ledger" \
      >"$work.known" 2>/dev/null || : >"$work.known"
  else
    : >"$work.known"
  fi
  [ -s "$work.known" ] || printf '__none__\t0\n' >"$work.known"
  awk -F'\t' 'NR == FNR { sec[$1] = $2; next }
        { total += ($1 in sec ? sec[$1] : 0) } END { printf "%d", total }' \
    "$work.known" "$work.targets"
}

lock_dir() {
  printf '%s\n' "${GATE_LOCK_DIR:-${XDG_RUNTIME_DIR:-/tmp}/homelab-gate}"
}

lock_worktree() {
  lockdir=$(lock_dir)
  mkdir -p "$lockdir" || exit 1
  id=$(printf '%s' "$root" | cksum | cut -d' ' -f1)
  exec 9>"$lockdir/worktree-$id.lock" || exit 1
  if ! flock -w "${GATE_LOCK_TIMEOUT:-900}" 9; then
    printf 'gate: another run holds this worktree (%s); waited %ss\n' \
      "$root" "${GATE_LOCK_TIMEOUT:-900}" >&2
    exit 3
  fi
}

admit() {
  lockdir=$(lock_dir)
  mkdir -p "$lockdir" || exit 1
  slots=${GATE_SLOTS:-2}
  case $slots in '' | *[!0-9]*) slots=2 ;; esac
  [ "$slots" -ge 1 ] || slots=1
  take_slot() {
    i=1
    while [ "$i" -le "$slots" ]; do
      exec 8>"$lockdir/slot-$i.lock" || return 1
      if flock -n 8; then return 0; fi
      exec 8>&-
      i=$((i + 1))
    done
    return 1
  }
  take_slot && return 0
  printf 'gate: all %s machine slots busy; waiting\n' "$slots" >&2
  waited=0
  while [ "$waited" -lt "${GATE_ADMIT_TIMEOUT:-1800}" ]; do
    sleep 2
    waited=$((waited + 2))
    take_slot && return 0
  done
  printf 'gate: no machine slot within %ss\n' "${GATE_ADMIT_TIMEOUT:-1800}" >&2
  exit 4
}

parse_results() { # <pants log> <results tsv>
  LC_ALL=C awk '
    {
      line = $0
      gsub(/\033\[[0-9;]*m/, "", line)
      sub(/^[ \t]+/, "", line)
      n = split(line, f, /[ \t]+/)
      for (i = 2; i <= n; i++) {
        if ((f[i] == "succeeded" || f[i] == "failed") && f[i + 1] == "in" && f[i + 2] ~ /^[0-9.]+s/) {
          addr = f[i - 1]
          status = f[i]
          time = f[i + 2]
          sub(/s.*/, "", time)
          cached = (index(line, "(memoized") > 0 || index(line, "(cached") > 0) ? 1 : 0
          print addr "\t" status "\t" time "\t" cached
          break
        }
      }
    }
  ' "$1" >"$2"
}

write_result_maps() { # selected targets -> result address, expected address
  load_suite_map || return 1
  : >"$scratch/result-map.tsv"
  : >"$scratch/expected-results.tsv"
  : >"$scratch/non-suite-targets"
  while IFS= read -r target; do
    [ -n "$target" ] || continue
    if [ -n "$(target_suite "$target")" ]; then
      printf '%s\t%s\n' "$target" "$target" >>"$scratch/result-map.tsv"
      printf '%s\t%s\n' "$target" "$target" >>"$scratch/expected-results.tsv"
    else
      printf '%s\n' "$target" >>"$scratch/non-suite-targets"
    fi
  done <<EOF
$plan_targets
EOF
  [ -s "$scratch/non-suite-targets" ] || return 0

  # A test target generator (python_tests) expands into one generated test
  # target per source file. Normal selection already gets generated targets
  # from Pants; an explicit generator address (--suite apps:foo-tests) is
  # expanded here so its ledger entry still covers every generated test.
  set --
  while IFS= read -r target; do
    [ -n "$target" ] && set -- "$@" "$target"
  done <"$scratch/non-suite-targets"
  peek=$(pants_query peek "$@") || return 1
  printf '%s\n' "$peek" >"$scratch/peek-targets.json"
  jq -r '.[] | select(.target_type == "python_tests") | .address' \
    "$scratch/peek-targets.json" >"$scratch/generator-targets" || return 1
  jq -r '.[] | .address as $a | (.sources // [])[] | "\($a)\t\(.)"' \
    "$scratch/peek-targets.json" >"$scratch/target-sources.tsv" || return 1
  while IFS= read -r target; do
    [ -n "$target" ] || continue
    if ! grep -qxF -- "$target" "$scratch/generator-targets"; then
      printf '%s\t%s\n' "$target" "$target" >>"$scratch/result-map.tsv"
      printf '%s\t%s\n' "$target" "$target" >>"$scratch/expected-results.tsv"
    fi
  done <"$scratch/non-suite-targets"
  if [ -s "$scratch/generator-targets" ]; then
    awk -F'\t' 'NR == FNR { gen[$1] = 1; next }
      ($1 in gen) { print }' "$scratch/generator-targets" \
      "$scratch/target-sources.tsv" >"$scratch/generator-sources.tsv"
    cut -f2 "$scratch/generator-sources.tsv" | sort -u >"$scratch/source-files"
  else
    : >"$scratch/source-files"
  fi
  if [ -s "$scratch/source-files" ]; then
    set --
    while IFS= read -r source; do
      [ -n "$source" ] && set -- "$@" "$source"
    done <"$scratch/source-files"
    generated=$(pants_query peek "$@") || return 1
    printf '%s\n' "$generated" >"$scratch/peek-sources.json"
    jq -r '.[] | .address as $a | (.sources // [])[] | "\($a)\t\(.)"' \
      "$scratch/peek-sources.json" >"$scratch/generated-sources.tsv" || return 1
    awk -F'\t' 'NR == FNR { owner[$2] = $1; next }
      ($2 in owner) { print $1 "\t" owner[$2] }' \
      "$scratch/generator-sources.tsv" "$scratch/generated-sources.tsv" \
      >>"$scratch/result-map.tsv"
    awk -F'\t' 'NR == FNR { owner[$2] = $1; next }
      ($2 in owner) { print owner[$2] "\t" $1 }' \
      "$scratch/generator-sources.tsv" "$scratch/generated-sources.tsv" \
      >>"$scratch/expected-results.tsv"
    while IFS= read -r target; do
      [ -n "$target" ] || continue
      if ! cut -f2 "$scratch/result-map.tsv" | grep -qxF -- "$target"; then
        printf '%s\t%s\n' "$target" "$target" >>"$scratch/result-map.tsv"
        printf '%s\t%s\n' "$target" "$target" >>"$scratch/expected-results.tsv"
      fi
    done <"$scratch/generator-targets"
  elif [ -s "$scratch/generator-targets" ]; then
    while IFS= read -r target; do
      [ -n "$target" ] || continue
      printf '%s\t%s\n' "$target" "$target" >>"$scratch/result-map.tsv"
      printf '%s\t%s\n' "$target" "$target" >>"$scratch/expected-results.tsv"
    done <"$scratch/generator-targets"
  fi
  sort -u -o "$scratch/result-map.tsv" "$scratch/result-map.tsv"
  sort -u -o "$scratch/expected-results.tsv" "$scratch/expected-results.tsv"
}

aggregate_results() { # Pants summary lines -> one result row per selected target
  awk -F'\t' '
    NR == FNR { map[$1] = $2; next }
    {
      target = ($1 in map) ? map[$1] : $1
      print target "\t" $1 "\t" $2 "\t" $3 "\t" $4
    }
  ' "$scratch/result-map.tsv" "$scratch/results" >"$scratch/mapped-results.tsv"
  awk -F'\t' '
    FNR == NR {
      if (!($1 in seen)) {
        seen[$1] = 1
        order[++n] = $1
      }
      if ($1 in expected) {
        expected[$1] = expected[$1] "\n" $2
      } else {
        expected[$1] = $2
      }
      next
    }
    {
      res_status[$2] = $3
      res_seconds[$2] = $4
      res_cached[$2] = $5
    }
    END {
      for (i = 1; i <= n; i++) {
        target = order[i]
        complete = 1
        failed = 0
        all_cached = 1
        total = 0
        rows = 0
        status = ""
        count = split(expected[target], addrs, "\n")
        for (j = 1; j <= count; j++) {
          addr = addrs[j]
          if (!(addr in res_status)) {
            complete = 0
            continue
          }
          rows++
          total += res_seconds[addr]
          if (res_status[addr] != "succeeded") {
            failed = 1
            status = res_status[addr]
          }
          if (res_cached[addr] != "1") all_cached = 0
        }
        if (failed) {
          if (status == "") status = "failed"
        } else if (rows > 0) {
          status = "succeeded"
        } else {
          complete = 0
        }
        cached = (status == "succeeded" && complete && all_cached) ? 1 : 0
        printf "%s\t%s\t%.3f\t%s\t%s\t%s\n", target, status, total, cached,
          complete, rows
      }
    }
  ' "$scratch/expected-results.tsv" "$scratch/mapped-results.tsv" \
    >"$scratch/target-results.tsv"
}

collect_artifacts() {
  : >"$scratch/artifact-files"
  if [ -d "$scratch/artifacts" ]; then
    find "$scratch/artifacts" -maxdepth 1 -type f -name '*.json' \
      >>"$scratch/artifact-files" 2>/dev/null || :
  fi
  if [ -d "$dist_dir" ]; then
    find "$dist_dir" -type f -name 'gate-artifact.json' \
      >>"$scratch/artifact-files" 2>/dev/null || :
  fi
  : >"$scratch/artifact-map"
  while IFS= read -r file; do
    [ -n "$file" ] || continue
    if jq -e 'type == "object" and (.suite | type == "string") and
        (.seconds | type == "number") and (.skipped | type == "number")' \
      "$file" >/dev/null 2>&1; then
      jq -r '[.suite, (.seconds | tostring), (.skipped | tostring), ((.exit // 0) | tostring)] | @tsv' \
        "$file" >>"$scratch/artifact-map"
    else
      printf '__invalid__\t%s\n' "$file" >>"$scratch/artifact-map"
    fi
  done <"$scratch/artifact-files"
}

build_run_json() {
  jq -R -s '
    split("\n") | map(select(length > 0) | split("\t") |
      {key: .[0], seconds: (.[1] | tonumber), failed: (.[2] == "1"),
       skipped: (.[3] | tonumber), cached: (.[4] == "1"),
       kind: .[5], suite: .[6]})
    | reduce .[] as $e ({}; .[$e.key] = {
        seconds: $e.seconds, failed: $e.failed, skipped: $e.skipped,
        cached: $e.cached, kind: $e.kind, suite: $e.suite})
  ' <"$scratch/run.tsv"
}

build_live_json() {
  load_suite_map || return 1
  cut -f1 "$suite_map" | sed '/^$/d' >"$scratch/suite-targets"
  : >"$scratch/live-keys"
  cat "$scratch/suite-targets" >>"$scratch/live-keys"
  printf '%s\n' "$plan_targets" | sed '/^$/d' >>"$scratch/live-keys"
  if [ -s "$ledger" ]; then
    tab=$(printf '\t')
    jq -r '.suites // {} | to_entries[] | [.key, (.value.kind // "")] | @tsv' \
      "$ledger" >"$scratch/old-keys" 2>/dev/null || : >"$scratch/old-keys"
    while IFS=$tab read -r key kind; do
      [ -n "$key" ] || continue
      case $key in
        *:*)
          # Live shell targets come from the checked-in Pants target graph; a
          # stale one is dropped instead of carried forward. Non-shell Pants
          # targets stay while the tree's Python graph owns them.
          [ "$kind" = shell ] || printf '%s\n' "$key" >>"$scratch/live-keys"
          ;;
        *)
          if [ -f "$root/$key" ]; then
            printf '%s\n' "$key" >>"$scratch/live-keys"
          fi
          ;;
      esac
    done <"$scratch/old-keys"
    unset tab
  fi
  sort -u "$scratch/live-keys" | jq -R -s 'split("\n") | map(select(length > 0))'
}

fold_ledger() { # <wall> <exit> <count> <serial>
  wall=$1
  rc=$2
  count=$3
  serial=$4
  mkdir -p "$cache" || return 1
  run_json=$(build_run_json) || return 1
  live_json=$(build_live_json) || return 1
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  head=$(git -C "$root" rev-parse HEAD)
  dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
  # Two admitted gates in different worktrees fold into the same ledger, so
  # the read-modify-write happens under its own lock.
  exec 7>"$cache/ledger.lock" || return 1
  flock -w 30 7 || {
    printf 'gate: could not lock the ledger; this run is not recorded\n' >&2
    exec 7>&-
    return 1
  }
  [ -s "$ledger" ] || printf '{"version":1,"suites":{}}\n' >"$ledger"
  jq --argjson run "$run_json" --argjson live "$live_json" \
    --arg at "$now" --argjson wall "$wall" --argjson exit "$rc" \
    --arg source "$plan_source" --argjson count "$count" \
    --argjson serial "$serial" --arg head "$head" --arg dirty "$dirty" \
    --arg reason "$plan_reason" '
      .version = 1
      | (.suites // {}) as $old
      | (reduce ($run | to_entries[]) as $e ({};
          if $e.value.cached then
            .[$e.key] = {
              seconds: ($old[$e.key].seconds // 0),
              at: $at,
              failed: false,
              skipped: (if (($old[$e.key] // {}).failed // false) then 0 else ($old[$e.key].skipped // 0) end),
              cached: true,
              kind: $e.value.kind,
              suite: $e.value.suite
            }
          elif $e.value.failed then
            .[$e.key] = {
              seconds: (if (($old[$e.key] // {}).seconds) != null then $old[$e.key].seconds else $e.value.seconds end),
              at: $at,
              failed: true,
              skipped: $e.value.skipped,
              cached: false,
              kind: $e.value.kind,
              suite: $e.value.suite
            }
          else
            .[$e.key] = {
              seconds: $e.value.seconds,
              at: $at,
              failed: false,
              skipped: $e.value.skipped,
              cached: false,
              kind: $e.value.kind,
              suite: $e.value.suite
            }
          end)) as $updated
      | .suites = (($old | with_entries(select(.key as $k | ($live | index($k)) != null))) + $updated)
      | .last = {
          at: $at,
          source: $source,
          suites: $count,
          targets: $count,
          serial: $serial,
          wall: $wall,
          exit: $exit,
          head: $head,
          dirty: $dirty,
          skipped: ([$updated | to_entries[] | .value.skipped // 0] | add // 0),
          cached: ([$updated | to_entries[] | select(.value.cached)] | length),
          fallback_reason: (if $reason == "" then null else $reason end)
        }
      | del(.pytest)
    ' "$ledger" >"$scratch/ledger.tmp" &&
    mv "$scratch/ledger.tmp" "$ledger"
  rc_fold=$?
  exec 7>&-
  return "$rc_fold"
}

print_plan() {
  printf 'source: %s\n' "$plan_source"
  if [ -n "$plan_reason" ]; then
    printf 'reason: %s\n' "$plan_reason"
  fi
  count=$(printf '%s\n' "$plan_targets" | sed '/^$/d' | wc -l | tr -d ' ')
  # Keep the historical count label beside the Pants-target view so callers
  # that read `suites:` still get the planned count.
  printf 'targets: %s\n' "$count"
  printf 'suites: %s\n' "$count"
  if [ "$count" -gt 0 ]; then
    printf '%s\n' "$plan_targets" | sed '/^$/d'
  fi
}

do_plan() {
  build_plan || return $?
  print_plan
}

pants_test_command() { # <targets-file>
  targets_file=$1
  set --
  while IFS= read -r target; do
    [ -n "$target" ] || continue
    set -- "$@" "$target"
  done <"$targets_file"
  if [ -n "${BATS_JOBS:-}" ]; then
    pants --pants-distdir="$dist_rel" \
      --process-execution-local-parallelism="$BATS_JOBS" test "$@"
  else
    pants --pants-distdir="$dist_rel" test "$@"
  fi
}

do_run() {
  build_plan || return $?
  count=$(printf '%s\n' "$plan_targets" | sed '/^$/d' | wc -l | tr -d ' ')
  if [ "$count" -eq 0 ]; then
    printf 'gate: %s plan, nothing to run\n' "$plan_source"
    return 0
  fi
  serial=$(printf '%s\n' "$plan_targets" | sed '/^$/d' | serial_seconds)
  if [ "$plan_source" = fallback ]; then
    printf 'gate: FALLBACK plan -- %s; running every target\n' "$plan_reason" >&2
  fi
  printf 'gate: %s plan, %s targets, %ss of recorded suite time\n' \
    "$plan_source" "$count" "$serial"
  # Resolve the Pants-generated result addresses before taking the locks: a
  # pantsd spawned here would otherwise inherit the lock file descriptors and
  # keep the worktree locked after this process exits.
  write_result_maps || return $?
  lock_worktree
  admit
  mkdir -p "$cache/runs" || exit 1
  rundir=$(mktemp -d "$cache/runs/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX") || exit 1
  mkdir -p "$scratch/artifacts" "$root/.pants.d" || exit 1
  rm -rf -- "$artifact_link" "$dist_dir" || exit 1
  ln -s "$scratch/artifacts" "$artifact_link" || exit 1
  printf '%s\n' "$plan_targets" | sed '/^$/d' >"$scratch/targets"
  start=$(date +%s)
  rc=0
  (
    exec 8>&- 9>&-
    pants_test_command "$scratch/targets"
    status=$?
    printf '%s\n' "$status" >"$scratch/pants.rc"
    exit "$status"
  ) 2>&1 | tee "$rundir/pants.log"
  pants_rc=$(cat "$scratch/pants.rc" 2>/dev/null || printf '1')
  [ "$pants_rc" -ne 0 ] && rc=1
  parse_results "$rundir/pants.log" "$scratch/results"
  aggregate_results
  collect_artifacts
  : >"$scratch/run.tsv"
  while IFS= read -r target; do
    [ -n "$target" ] || continue
    suite=$(target_suite "$target")
    kind=python
    [ -n "$suite" ] && kind=shell
    res=$(awk -F'\t' -v t="$target" '$1 == t {
      print $2 "\t" $3 "\t" $4 "\t" $5 "\t" $6; exit
    }' "$scratch/target-results.tsv")
    status=$(printf '%s' "$res" | cut -f1)
    res_sec=$(printf '%s' "$res" | cut -f2)
    res_cached=$(printf '%s' "$res" | cut -f3)
    complete=$(printf '%s' "$res" | cut -f4)
    rows=$(printf '%s' "$res" | cut -f5)
    [ -n "$res_sec" ] || res_sec=0
    art=''
    art_sec=''
    art_skip=''
    art_exit=''
    if [ -n "$suite" ]; then
      art=$(awk -F'\t' -v s="$suite" '$1 == s { print $2 "\t" $3 "\t" $4; exit }' \
        "$scratch/artifact-map")
      if [ -n "$art" ]; then
        art_sec=$(printf '%s' "$art" | cut -f1)
        art_skip=$(printf '%s' "$art" | cut -f2)
        art_exit=$(printf '%s' "$art" | cut -f3)
      fi
    fi
    seconds=0
    skipped=0
    failed=0
    cached=0
    if [ "$status" = succeeded ] && [ "$complete" = 1 ] && [ "$res_cached" = 1 ]; then
      cached=1
    elif [ "$status" = succeeded ] && [ "$complete" = 1 ]; then
      if [ -n "$suite" ]; then
        if [ -n "$art" ] && [ "$art_exit" = 0 ]; then
          seconds=$art_sec
          skipped=$art_skip
        else
          if [ -n "$art" ]; then
            printf 'gate: invalid timing artifact for %s (%s)\n' "$target" "$suite" >&2
          else
            printf 'gate: missing timing artifact for %s (%s)\n' "$target" "$suite" >&2
          fi
          failed=1
          rc=1
          seconds=${art_sec:-0}
          skipped=${art_skip:-0}
        fi
      else
        seconds=$res_sec
      fi
    else
      failed=1
      rc=1
      if [ -z "$status" ] || [ "${rows:-0}" = 0 ]; then
        printf 'gate: no Pants result for %s\n' "$target" >&2
      fi
      seconds=${art_sec:-$res_sec}
      skipped=${art_skip:-0}
    fi
    [ -n "$seconds" ] || seconds=0
    [ -n "$skipped" ] || skipped=0
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$target" "$seconds" "$failed" "$skipped" "$cached" "$kind" "$suite" \
      >>"$scratch/run.tsv"
  done <<EOF
$plan_targets
EOF
  bats_wall=$(($(date +%s) - start))
  fold_ledger "$bats_wall" "$rc" "$count" "$serial" ||
    printf 'gate: the ledger was not updated for this run\n' >&2
  wall=$(($(date +%s) - start))
  printf 'gate: %ss wall, exit %s\n' "$wall" "$rc"
  return "$rc"
}

do_status() {
  if [ ! -s "$ledger" ]; then
    printf 'gate: no run recorded yet (%s)\n' "$ledger"
    return 0
  fi
  if ! jq -e .last "$ledger" >/dev/null 2>&1; then
    printf 'gate: the ledger at %s is not readable; delete it to start over\n' "$ledger"
    return 1
  fi
  jq -r '.last |
        "last run  \(.at)  \(.source) plan  \(.suites // .targets // 0) targets  recorded suite time \(.serial // 0)s  wall \(.wall // 0)s  exit \(.exit)  skipped \(.skipped // 0)  cached \(.cached // 0)"' \
    "$ledger"
  if jq -e '.last.fallback_reason // empty' "$ledger" >/dev/null 2>&1; then
    jq -r '.last.fallback_reason | "fallback reason: \(.)"' "$ledger"
  fi
  head=$(git -C "$root" rev-parse HEAD)
  dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
  if [ "$(jq -r '.last.exit' "$ledger")" = 0 ] &&
    [ "$(jq -r '.last.head' "$ledger")" = "$head" ] &&
    [ "$(jq -r '.last.dirty' "$ledger")" = "$dirty" ]; then
    printf 'same tree as the last green run at %s (information only; cached targets reuse recorded results)\n' \
      "$(jq -r '.last.at' "$ledger")"
  fi
  printf 'slowest suites recorded:\n'
  jq -r '.suites | to_entries | sort_by(-(.value.seconds // 0)) | .[:10][] |
        "  \(.value.seconds // 0)s  \(.key)\(if .value.failed then "  (last run failed)" else "" end)\(if .value.cached then "  (last run cached)" else "" end)"' \
    "$ledger"
}

case $cmd in
  plan) do_plan ;;
  run) do_run ;;
  status) do_status ;;
esac
