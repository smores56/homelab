#!/bin/sh
# tests/gate.sh: the local gate's entry point -- which suites run, in what
# order, and what they cost last time.
#
# Selection stays in tests/tags.sh for bats and tests/pytest-dirs.sh for pytest;
# this adds three things they do not: a plan you can print before running it,
# length-first ordering from a machine-local ledger of what each suite cost, and
# admission so two gates on this machine do not fight over the same cores or
# worktree.
#
# There is no skip path and no cache of results: every suite a plan prints is
# executed, and a plan that fell open (a changed path no row claims) says so.
#
# usage: tests/gate.sh plan [--base REF] [--full] [--suite FILE]... [<path>...]
#        tests/gate.sh run  [--base REF] [--full] [--suite FILE]... [<path>...]
#        tests/gate.sh status
#
# GATE_FULL=1        behave as --full (every suite)
# BATS_JOBS=N        the pool bats sizes itself to (default nproc)
# GATE_SLOTS=N       machine-wide concurrent gates allowed (default 2)
# GATE_LOCK_DIR=DIR  where the admission locks live (default below)
# GATE_LOCK_TIMEOUT  seconds to wait for the worktree lock (default 900)
# GATE_ADMIT_TIMEOUT seconds to wait for a machine slot (default 1800)
# GATE_CACHE=DIR     where the ledger, run output and pytest venv live (default below)
# GATE_PYTEST_PYTHON python that runs pytest (default: the cached uv venv)
# GATE_PYTEST_VENV   explicit pytest venv to use
set -u

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root" || exit 1
tab=$(printf '\t')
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
# the other's bats.
scratch=$(mktemp -d "${TMPDIR:-/tmp}/gate.XXXXXX") || exit 1
trap 'rm -rf -- "$scratch"' EXIT HUP INT TERM

usage() {
  printf 'usage: %s plan|run|status [--base REF] [--full] [--suite FILE] [<path>...]\n' "$0" >&2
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

all_suites() { # every suite in the worktree, the set AGENTS.md names
  # A staged deletion still sits in the index, and bats aborts the whole run
  # on one missing file, so the index alone is not the answer.
  git ls-files --cached --others --exclude-standard |
    awk '/^tests\/.*\.bats$/ { print }' |
    while IFS= read -r file; do
      [ -f "$root/$file" ] && printf '%s\n' "$file"
    done
}

all_patterns=$(awk -F'\t' '$1 == "all" { print $2 }' "$root/tests/tags.tsv")

path_in_all() {
  for pattern in $all_patterns; do
    # shellcheck disable=SC2254  # the pattern is data from tags.tsv
    case $1 in $pattern) return 0 ;; esac
  done
  return 1
}

changed_paths() {
  merge=$(git -C "$root" merge-base "$base" HEAD 2>/dev/null) || return 1
  git -C "$root" diff --name-only "$merge"
  git -C "$root" ls-files --others --exclude-standard
}

plan_suites=''
plan_pytest=''
plan_source=''

# unclaimed <path>: does this one path select every suite without the `all` row?
# That is the table's fail-open, and it is the thing the plan must label.
unclaimed() {
  count=$(printf '%s\n' "$1" | tests/tags.sh | wc -l)
  [ "$count" -eq "$all_count" ] && ! path_in_all "$1"
}

build_plan() {
  all_count=$(find "$root/tests" -name '*.bats' -type f | wc -l)
  plan_pytest=''
  if $full || [ "${GATE_FULL:-0}" = 1 ]; then
    plan_suites=$(all_suites)
    plan_pytest=$(tests/pytest-dirs.sh --all)
    plan_source=full
    return 0
  fi
  if [ -n "$override" ]; then
    plan_suites=$(printf '%s' "$override" | sed '/^$/d')
    plan_pytest=''
    plan_source=explicit
    return 0
  fi
  if [ -n "$paths" ]; then
    changed=$paths
  elif ! changed=$(changed_paths); then
    printf 'gate: %s is not a ref with a merge base; running everything\n' "$base" >&2
    plan_suites=$(all_suites)
    plan_pytest=$(tests/pytest-dirs.sh --all)
    plan_source=fallback
    return 0
  fi
  changed=$(printf '%s\n' "$changed" | sed '/^$/d')
  plan_source=affected
  if [ -z "$changed" ]; then
    plan_suites=''
    plan_pytest=''
    return 0
  fi
  plan_suites=$(printf '%s\n' "$changed" | tests/tags.sh)
  plan_pytest=$(printf '%s\n' "$changed" | tests/pytest-dirs.sh)
  if [ -n "$plan_suites" ] &&
    [ "$(printf '%s\n' "$plan_suites" | wc -l)" -eq "$all_count" ]; then
    while IFS= read -r path; do
      [ -n "$path" ] || continue
      unclaimed "$path" && {
        plan_source=fallback
        plan_pytest=$(tests/pytest-dirs.sh --all)
        break
      }
    done <<EOF
$changed
EOF
  fi
}

order_suites() { # suites on stdin -> slowest first, unknown suites last
  mkdir -p "$cache" || exit 1
  work=$scratch/order
  cat >"$work.suites" || exit 1
  if [ -s "$ledger" ]; then
    jq -r '.suites | to_entries[] | "\(.key)\t\(.value.seconds // 0)"' "$ledger" \
      >"$work.known" 2>/dev/null || : >"$work.known"
  else
    : >"$work.known"
  fi
  # An empty first file defeats awk's NR == FNR join: a placeholder keeps the
  # two-pass rule honest.
  [ -s "$work.known" ] || printf '__none__\t0\n' >"$work.known"
  awk -F'\t' 'NR == FNR { sec[$1] = $2; next }
        { printf "%s\t%s\n", ($1 in sec ? sec[$1] : 0), $1 }' "$work.known" "$work.suites" |
    sort -t"$tab" -k1,1gr -k2,2 | cut -f2-
}

serial_seconds() { # suites on stdin -> sum of their last recorded seconds
  mkdir -p "$cache" || exit 1
  work=$scratch/serial
  cat >"$work.suites" || exit 1
  if [ -s "$ledger" ]; then
    jq -r '.suites | to_entries[] | "\(.key)\t\(.value.seconds // 0)"' "$ledger" \
      >"$work.known" 2>/dev/null || : >"$work.known"
  else
    : >"$work.known"
  fi
  [ -s "$work.known" ] || printf '__none__\t0\n' >"$work.known"
  awk -F'\t' 'NR == FNR { sec[$1] = $2; next }
        { total += ($1 in sec ? sec[$1] : 0) } END { printf "%d", total }' \
    "$work.known" "$work.suites"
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

fold_ledger() { # <junit xml> <wall> <exit> <suites>
  xml=$1
  wall=$2
  rc=$3
  first=$(printf '%s\n' "$4" | head -n1)
  first_dir=$(dirname -- "$first")
  mkdir -p "$cache" || exit 1
  # testsuite attributes are name, tests, failures, errors, skipped, time: the
  # failure counts are what tell a cost from the seconds a red suite reached.
  sed -n 's/.*<testsuite name="\([^"]*\)"[^>]*failures="\([0-9]*\)"[^>]*errors="\([0-9]*\)"[^>]*skipped="\([0-9]*\)"[^>]*time="\([0-9.]*\)".*/\1\t\2\t\3\t\4\t\5/p' \
    "$xml" >"$scratch/xml" 2>/dev/null || : >"$scratch/xml"
  # bats' junit formatter emits names relative to the first suite's directory
  # and absolute paths for anything outside it.
  awk -F'\t' -v dir="$first_dir" -v root="$root" '{
            path = ($1 ~ /^\//) ? $1 : dir "/" $1
            if (index(path, root "/") == 1) path = substr(path, length(root) + 2)
            print path "\t" $5 "\t" (($2 + $3) > 0 ? "1" : "0") "\t" $4
        }' "$scratch/xml" >"$scratch/mapped"
  run_json=$(jq -R -s '
        split("\n") | map(select(length > 0) | split("\t") |
            {(.[0]): {seconds: (.[1] | tonumber), failed: (.[2] == "1"),
                       skipped: (.[3] | tonumber)}}) |
            add // {}' <"$scratch/mapped")
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  head=$(git -C "$root" rev-parse HEAD)
  dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
  # Two admitted gates in different worktrees fold into the same ledger, so
  # the read-modify-write happens under its own lock.
  exec 7>"$cache/ledger.lock" || return 1
  flock -w 30 7 || {
    printf 'gate: could not lock the ledger; this run is not recorded\n' >&2
    return 1
  }
  [ -s "$ledger" ] || printf '{"version":1,"suites":{}}\n' >"$ledger"
  # The ledger is machine-local and nothing ever pruned it: it held 179 entries
  # for 81 suites, every one of them for a file that no longer exists. An entry
  # is kept only while its suite is still on disk — a renamed or deleted suite
  # left its cost behind, and the plan then ordered by suites that run nothing.
  jq -r '.suites | keys[]' "$ledger" >"$scratch/keys" 2>/dev/null || : >"$scratch/keys"
  : >"$scratch/live"
  while IFS= read -r suite; do
    case $suite in
      /*) [ -f "$suite" ] && printf '%s\n' "$suite" >>"$scratch/live" ;;
      *) [ -f "$root/$suite" ] && printf '%s\n' "$suite" >>"$scratch/live" ;;
    esac
  done <"$scratch/keys"
  live_json=$(jq -R -s 'split("\n") | map(select(length > 0))' <"$scratch/live")
  jq --argjson run "$run_json" --arg at "$now" --argjson wall "$wall" \
    --argjson exit "$rc" --arg source "$plan_source" --argjson count "$count" \
    --argjson serial "$serial" --arg head "$head" --arg dirty "$dirty" \
    --argjson live "$live_json" '
            .version = 1
            | .suites = ((.suites // {})
                | with_entries(select(.key as $k | ($live | index($k)) != null))
                | reduce ($run | to_entries[]) as $e (.;
                    # A red suite records the junit time of the tests bats
                    # reached, and one that dies early records ~0.06s. That is
                    # not the cost of the suite, so a failure keeps the number
                    # the last pass recorded and says the run was red.
                    if $e.value.failed and ((.[$e.key].seconds) != null)
                    then .[$e.key] = {seconds: .[$e.key].seconds,
                                      at: $at, failed: true,
                                      skipped: $e.value.skipped}
                    else .[$e.key] = {seconds: $e.value.seconds,
                                      at: $at, failed: $e.value.failed,
                                      skipped: $e.value.skipped}
                    end))
            | .last = {at: $at, source: $source, suites: $count, serial: $serial,
                       wall: $wall, exit: $exit, head: $head, dirty: $dirty,
                       skipped: ([$run[] | .skipped] | add // 0)}
            | .last.pytest_seconds = null
            | .last.pytest_dirs = 0
            | .last.pytest_exit = null' \
    "$ledger" >"$scratch/ledger.tmp" &&
    mv "$scratch/ledger.tmp" "$ledger"
  rc_fold=$?
  exec 7>&-
  return "$rc_fold"
}

print_pytest_plan() {
  if [ -z "$(printf '%s' "$plan_pytest" | tr -d '[:space:]')" ]; then
    printf 'pytest: none\n'
    return 0
  fi
  n=$(printf '%s\n' "$plan_pytest" | sed '/^$/d' | wc -l)
  if [ "$n" -eq 1 ]; then
    printf 'pytest: 1 directory\n'
  else
    printf 'pytest: %s directories\n' "$n"
  fi
  printf '%s\n' "$plan_pytest"
}

print_plan() {
  printf 'source: %s\n' "$plan_source"
  # Before "suites:" so the existing plan parser still reads exactly the bats
  # list that follows it.
  print_pytest_plan
  printf 'suites: %s\n' "$(printf '%s\n' "$ordered" | wc -l)"
  printf '%s\n' "$ordered"
}

do_plan() {
  build_plan
  if [ -z "$(printf '%s' "$plan_suites" | tr -d '[:space:]')" ] &&
    [ -z "$(printf '%s' "$plan_pytest" | tr -d '[:space:]')" ]; then
    printf 'source: %s\npytest: none\nsuites: 0\n' "$plan_source"
    return 0
  fi
  ordered=''
  if [ -n "$(printf '%s' "$plan_suites" | tr -d '[:space:]')" ]; then
    ordered=$(printf '%s\n' "$plan_suites" | order_suites)
  fi
  print_plan
}

pytest_venv_usable() { # <venv>: the interpreter exists and can import pytest
  [ -x "$1/bin/python" ] &&
    "$1/bin/python" -c 'import pytest' >/dev/null 2>&1
}

ensure_pytest() { # print the python that runs pytest, preparing the venv once
  if [ -n "${GATE_PYTEST_PYTHON:-}" ]; then
    if [ -x "$GATE_PYTEST_PYTHON" ]; then
      printf '%s\n' "$GATE_PYTEST_PYTHON"
      return 0
    fi
    printf 'gate: GATE_PYTEST_PYTHON is not executable: %s\n' "$GATE_PYTEST_PYTHON" >&2
    return 1
  fi
  venv=${GATE_PYTEST_VENV:-$cache/pytest-venv}
  # An explicit venv is an operator override: a usable one is trusted as is.
  if [ -n "${GATE_PYTEST_VENV:-}" ] && pytest_venv_usable "$venv"; then
    printf '%s\n' "$venv/bin/python"
    return 0
  fi
  stamp=$venv/.homelab-requirements
  # The lock file is the package set. Stamp the interpreter target with it so a
  # requirements bump rebuilds the venv instead of running a stale package set
  # the local gate would call green.
  want=$(
    {
      sha256sum "$root/infra/lib/python/recovery/requirements.lock" || exit 1
      printf 'python-3.14\n'
    } | sha256sum | cut -d' ' -f1
  ) || return 1
  if pytest_venv_usable "$venv" && [ "$(cat "$stamp" 2>/dev/null)" = "$want" ]; then
    printf '%s\n' "$venv/bin/python"
    return 0
  fi
  if ! command -v uv >/dev/null 2>&1; then
    if python3 -m pytest --version >/dev/null 2>&1; then
      printf 'python3\n'
      return 0
    fi
    printf 'gate: pytest is unavailable; install uv or pytest\n' >&2
    return 1
  fi
  mkdir -p "$cache" || return 1
  exec 6>"$cache/pytest-venv.lock" || return 1
  if ! flock -w 600 6; then
    printf 'gate: timed out waiting for the pytest environment lock\n' >&2
    exec 6>&-
    return 1
  fi
  if ! pytest_venv_usable "$venv" || [ "$(cat "$stamp" 2>/dev/null)" != "$want" ]; then
    printf 'gate: preparing the pytest environment in %s\n' "$venv" >&2
    # A rebuild without a stamp is never trusted, even if --clear leaves a
    # dotfile behind.
    rm -f "$stamp"
    # 3.14, as ci.yml's setup-python: the tree's except clauses use its grammar.
    if [ -d "$venv" ]; then
      if ! uv venv --clear "$venv" --python 3.14 >/dev/null; then
        exec 6>&-
        return 1
      fi
    else
      if ! uv venv "$venv" --python 3.14 >/dev/null; then
        exec 6>&-
        return 1
      fi
    fi
    if ! uv pip install --python "$venv/bin/python" pytest \
      -r "$root/infra/lib/python/recovery/requirements.lock" >/dev/null; then
      exec 6>&-
      return 1
    fi
    # Written only after a full install: a partial venv has no stamp and is
    # rebuilt on the next run rather than reported as ready.
    if ! printf '%s\n' "$want" >"$stamp"; then
      exec 6>&-
      return 1
    fi
  fi
  exec 6>&-
  printf '%s\n' "$venv/bin/python"
}

run_pytest() { # <python> <directories>
  pytest_python=$1
  pytest_dirs=$2
  pytest_rc=0
  for dir in $pytest_dirs; do
    # One invocation per tests directory, like CI: two apps ship a tests/
    # test_proxy.py, and a multi-directory invocation maps both to the same
    # module name.
    printf 'gate: pytest %s\n' "$dir" >&2
    "$pytest_python" -m pytest -q "$dir" || pytest_rc=1
  done
  return "$pytest_rc"
}

fold_pytest() { # <seconds> <exit> <directories> <total wall>
  py_seconds=$1
  py_exit=$2
  py_dirs=$3
  total_wall=$4
  mkdir -p "$cache" || return 1
  exec 7>"$cache/ledger.lock" || return 1
  if ! flock -w 30 7; then
    printf 'gate: could not lock the ledger; the pytest run is not recorded\n' >&2
    exec 7>&-
    return 1
  fi
  [ -s "$ledger" ] || printf '{"version":1,"suites":{}}\n' >"$ledger"
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  head=$(git -C "$root" rev-parse HEAD)
  dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
  dirs_json=$(printf '%s\n' "$py_dirs" | sed '/^$/d' |
    jq -R -s 'split("\n") | map(select(length > 0))')
  jq --arg at "$now" --argjson seconds "$py_seconds" --argjson exit "$py_exit" \
    --argjson dirs "$dirs_json" --argjson wall "$total_wall" \
    --arg head "$head" --arg dirty "$dirty" '
        .pytest = {last: {at: $at, seconds: $seconds, dirs: $dirs, exit: $exit}}
        | .last = ((.last // {at: $at, source: "pytest", suites: 0, serial: 0})
            | .at = $at
            | .wall = $wall
            | .exit = (if ($exit != 0 or ((.exit // 0) != 0)) then 1 else 0 end)
            | .head = $head
            | .dirty = $dirty
            | .pytest_seconds = $seconds
            | .pytest_dirs = ($dirs | length)
            | .pytest_exit = $exit)' \
    "$ledger" >"$scratch/ledger.tmp" &&
    mv "$scratch/ledger.tmp" "$ledger"
  py_fold=$?
  exec 7>&-
  return "$py_fold"
}

do_run() {
  build_plan
  bats_plan=$(printf '%s' "$plan_suites" | tr -d '[:space:]')
  py_plan=$(printf '%s' "$plan_pytest" | tr -d '[:space:]')
  if [ -z "$bats_plan" ] && [ -z "$py_plan" ]; then
    printf 'gate: %s plan, nothing to run\n' "$plan_source"
    return 0
  fi
  ordered=''
  count=0
  serial=0
  if [ -n "$bats_plan" ]; then
    ordered=$(printf '%s\n' "$plan_suites" | order_suites)
    count=$(printf '%s\n' "$ordered" | wc -l)
    serial=$(printf '%s\n' "$ordered" | serial_seconds)
  fi
  if [ "$plan_source" = fallback ]; then
    printf 'gate: FALLBACK plan -- a changed path no row claims; running every suite\n' >&2
  fi
  printf 'gate: %s plan, %s suites, %ss of recorded suite time' \
    "$plan_source" "$count" "$serial"
  if [ -n "$py_plan" ]; then
    printf ', %s pytest directories' \
      "$(printf '%s\n' "$plan_pytest" | sed '/^$/d' | wc -l)"
  fi
  printf '\n'
  lock_worktree
  admit
  mkdir -p "$cache/runs" || exit 1
  rundir=$(mktemp -d "$cache/runs/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX") || exit 1
  jobs=${BATS_JOBS:-$(nproc)}
  case $jobs in '' | *[!0-9]*) jobs=$(nproc) ;; esac
  set -- --report-formatter junit -o "$rundir" --jobs "$jobs"
  # bats refuses --no-parallelize-within-files below two jobs.
  [ "$jobs" -ge 2 ] && set -- "$@" --no-parallelize-within-files
  # Apt's and npm's installs both put a `bats` on PATH whose own directory
  # holds the runner's helpers (`bats-exec-file`, `bats-exec-test`), but the
  # script finds that directory through `bats_readlinkf`, which the wrapper
  # *exports as a shell function*. A nested run reaches the inner script
  # directly -- gate.bats drives this program from inside bats -- and whether
  # an exported function survives that many shells is a property of the
  # environment, not of the gate: the CI runner lost it and every nested run
  # died at line 120 with "bats_readlinkf: command not found" (3348 of 3362
  # tests, exit 123). An executable answers the same lookup for every caller.
  bats_readlinkf=$scratch/bats_readlinkf
  # shellcheck disable=SC2016  # the $1 is the child script's, not this one's
  printf '#!/bin/sh\nexec readlink -f "$1"\n' >"$bats_readlinkf"
  chmod 0755 "$bats_readlinkf"
  PATH=$scratch:$PATH
  export PATH
  start=$(date +%s)
  rc=0
  if [ -n "$bats_plan" ]; then
    # The lock descriptors are ours, not the suites': a test that leaves a
    # daemon behind must not hold the worktree or a machine slot for it.
    # shellcheck disable=SC2086  # one suite path per line, deliberately unquoted
    (
      exec 8>&- 9>&-
      exec bats "$@" $ordered
    )
    bats_rc=$?
    # The skip verdict is part of the bats verdict: fold the combined result,
    # or the ledger records a green run for a gate that exited red.
    # Fail closed when bats wrote no report: a run with no skip verdict is not
    # a green run.
    tests/skips.sh "$rundir/report.xml" "$(printf '%s\n' "$ordered" | head -n1)" ||
      {
        printf 'gate: the skip budget failed\n' >&2
        bats_rc=1
      }
    [ "$bats_rc" -ne 0 ] && rc=1
    bats_wall=$(($(date +%s) - start))
    fold_ledger "$rundir/report.xml" "$bats_wall" "$bats_rc" "$ordered" ||
      printf 'gate: the ledger was not updated for the bats run\n' >&2
  fi
  if [ -n "$py_plan" ]; then
    if ! pytest_python=$(ensure_pytest); then
      fold_pytest 0 1 "$plan_pytest" "$(($(date +%s) - start))" ||
        printf 'gate: the ledger was not updated for the pytest run\n' >&2
      rc=1
    else
      py_start=$(date +%s)
      py_rc=0
      run_pytest "$pytest_python" "$plan_pytest" || py_rc=$?
      [ "$py_rc" -ne 0 ] && rc=1
      fold_pytest "$(($(date +%s) - py_start))" "$py_rc" "$plan_pytest" \
        "$(($(date +%s) - start))" ||
        printf 'gate: the ledger was not updated for the pytest run\n' >&2
    fi
  fi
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
        "last run  \(.at)  \(.source) plan  \(.suites) suites  recorded suite time \(.serial)s  wall \(.wall)s  exit \(.exit)  skipped \(.skipped // 0)"' \
    "$ledger"
  if jq -e '.pytest.last' "$ledger" >/dev/null 2>&1; then
    jq -r '.pytest.last |
          "pytest    \(.at)  \(.dirs | length) directories  \(.seconds)s  exit \(.exit)"' \
      "$ledger"
  else
    printf 'pytest    no run recorded\n'
  fi
  head=$(git -C "$root" rev-parse HEAD)
  dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
  if [ "$(jq -r '.last.exit' "$ledger")" = 0 ] &&
    [ "$(jq -r '.last.head' "$ledger")" = "$head" ] &&
    [ "$(jq -r '.last.dirty' "$ledger")" = "$dirty" ]; then
    printf 'same tree as the last green run at %s (information only; every planned suite ran)\n' \
      "$(jq -r '.last.at' "$ledger")"
  fi
  printf 'slowest suites recorded:\n'
  jq -r '.suites | to_entries | sort_by(-.value.seconds) | .[:10][] |
        "  \(.value.seconds)s  \(.key)\(if .value.failed then "  (last run failed)" else "" end)"' "$ledger"
}

case $cmd in
  plan) do_plan ;;
  run) do_run ;;
  status) do_status ;;
esac
