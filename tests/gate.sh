#!/bin/sh
# tests/gate.sh: the local gate's entry point -- which suites run, in what
# order, and what they cost last time.
#
# Selection stays in tests/tags.sh and Bats stays the executor; this adds three
# things they do not: a plan you can print before running it, length-first
# ordering from a machine-local ledger of what each suite cost, and admission
# so two gates on this machine do not fight over the same cores or worktree.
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
# GATE_LOCK_TIMEOUT  seconds to wait for the worktree lock (default 900)
# GATE_ADMIT_TIMEOUT seconds to wait for a machine slot (default 1800)
# GATE_CACHE=DIR     where the ledger and run output live (default below)
set -u

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
tab=$(printf '\t')
# The ledger is machine-local and per checkout, never committed: it records
# this box's timings, not a fact about the tree. Worktrees share it, because
# they share the cores.
common=$(git -C "$root" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) ||
    common=$(git -C "$root" rev-parse --git-common-dir)
case $(basename -- "$common") in
    .git) repo_id=$(basename -- "$(dirname -- "$common")") ;;
    *) repo_id=$(basename -- "$common") ;;
esac
cache=${GATE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/homelab-gate/$repo_id}
ledger=$cache/timings.json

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

all_suites() {
    git -C "$root" ls-files --cached --others --exclude-standard |
        awk '/^tests\/.*\.bats$/'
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
plan_source=''

build_plan() {
    total=$(all_suites | wc -l)
    if $full || [ "${GATE_FULL:-0}" = 1 ]; then
        plan_suites=$(all_suites)
        plan_source=full
        return 0
    fi
    if [ -n "$override" ]; then
        plan_suites=$(printf '%s' "$override" | sed '/^$/d')
        plan_source=explicit
        return 0
    fi
    if [ -n "$paths" ]; then
        changed=$paths
    elif ! changed=$(changed_paths); then
        printf 'gate: %s is not a ref with a merge base; running everything\n' "$base" >&2
        plan_suites=$(all_suites)
        plan_source=fallback
        return 0
    fi
    changed=$(printf '%s\n' "$changed" | sed '/^$/d')
    plan_source=affected
    if [ -z "$changed" ]; then
        plan_suites=''
        return 0
    fi
    plan_suites=$(printf '%s\n' "$changed" | (cd "$root" && tests/tags.sh))
    [ -n "$plan_suites" ] || return 0
    # Fail-open is the table's own safety net: a path no row claims selects
    # every suite. It must never look like an ordinary affected plan, or the
    # next unclaimed path costs a full run silently.
    if [ "$(printf '%s\n' "$plan_suites" | wc -l)" -eq "$total" ]; then
        for path in $changed; do
            path_in_all "$path" && continue
            plan_source=fallback
            break
        done
    fi
}

order_suites() {  # suites on stdin -> slowest first, unknown suites last
    work=$cache/.order
    mkdir -p "$cache" || exit 1
    cat >"$work.suites"
    if [ -s "$ledger" ]; then
        jq -r '.suites | to_entries[] | "\(.key)\t\(.value.seconds // 0)"' "$ledger" \
            >"$work.known" 2>/dev/null || : >"$work.known"
    else
        : >"$work.known"
    fi
    # An empty first file defeats awk's NR == FNR join: one placeholder keeps
    # the two-pass rule honest.
    [ -s "$work.known" ] || printf '__none__\t0\n' >"$work.known"
    awk -F'\t' 'NR == FNR { sec[$1] = $2; next }
        { printf "%s\t%s\n", ($1 in sec ? sec[$1] : 0), $1 }' "$work.known" "$work.suites" |
        sort -t"$tab" -k1,1gr -k2,2 | cut -f2-
}

predicted_seconds() {  # suites on stdin -> sum of their last recorded seconds
    work=$cache/.predicted
    mkdir -p "$cache" || exit 1
    cat >"$work.suites"
    if [ -s "$ledger" ]; then
        jq -r '.suites | to_entries[] | "\(.key)\t\(.value.seconds // 0)"' "$ledger" \
            >"$work.known" 2>/dev/null || : >"$work.known"
    else
        : >"$work.known"
    fi
    # An empty first file defeats awk's NR == FNR join: one placeholder keeps
    # the two-pass rule honest.
    [ -s "$work.known" ] || printf '__none__\t0\n' >"$work.known"
    awk -F'\t' 'NR == FNR { sec[$1] = $2; next }
        { total += ($1 in sec ? sec[$1] : 0) } END { printf "%d", total }' \
        "$work.known" "$work.suites"
}

lock_worktree() {
    lockdir=${XDG_RUNTIME_DIR:-/tmp}/homelab-gate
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
    lockdir=${XDG_RUNTIME_DIR:-/tmp}/homelab-gate
    mkdir -p "$lockdir" || exit 1
    slots=${GATE_SLOTS:-2}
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

fold_ledger() {  # <junit xml> <wall> <exit> <suites>
    xml=$1
    wall=$2
    rc=$3
    first=$(printf '%s\n' "$4" | head -n1)
    first_dir=$(dirname -- "$first")
    mkdir -p "$cache" || exit 1
    sed -n 's/.*<testsuite name="\([^"]*\)"[^>]* time="\([0-9.]*\)".*/\1\t\2/p' \
        "$xml" >"$cache/.xml" 2>/dev/null || : >"$cache/.xml"
    # bats' junit formatter strips the first suite's directory from every
    # name, so a name without a leading slash is relative to it.
    awk -F'\t' -v dir="$first_dir" -v root="$root" '{
            path = ($1 ~ /^\//) ? $1 : dir "/" $1
            if (index(path, root "/") == 1) path = substr(path, length(root) + 2)
            print path "\t" $2
        }' "$cache/.xml" >"$cache/.mapped"
    run_json=$(jq -R -s '
        split("\n") | map(select(length > 0) | split("\t") |
            {(.[0]): {seconds: (.[1] | tonumber)}}) | add // {}' <"$cache/.mapped")
    now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    head=$(git -C "$root" rev-parse HEAD)
    dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
    [ -s "$ledger" ] || printf '{"version":1,"suites":{}}\n' >"$ledger"
    jq --argjson run "$run_json" --arg at "$now" --argjson wall "$wall" \
        --argjson exit "$rc" --arg source "$plan_source" --argjson count "$count" \
        --argjson predicted "$predicted" --arg head "$head" --arg dirty "$dirty" '
            .version = 1
            | .suites = ((.suites // {}) + $run)
            | .last = {at: $at, source: $source, suites: $count, predicted: $predicted,
                       wall: $wall, exit: $exit, head: $head, dirty: $dirty}' \
        "$ledger" >"$ledger.tmp" && mv "$ledger.tmp" "$ledger"
}

print_plan() {
    printf 'source: %s\n' "$plan_source"
    printf 'suites: %s\n' "$(printf '%s\n' "$ordered" | wc -l)"
    printf '%s\n' "$ordered"
}

do_plan() {
    build_plan
    if [ -z "$(printf '%s' "$plan_suites" | tr -d '[:space:]')" ]; then
        printf 'source: %s\nsuites: 0\n' "$plan_source"
        return 0
    fi
    ordered=$(printf '%s\n' "$plan_suites" | order_suites)
    print_plan
}

do_run() {
    build_plan
    if [ -z "$(printf '%s' "$plan_suites" | tr -d '[:space:]')" ]; then
        printf 'gate: %s plan, nothing to run\n' "$plan_source"
        return 0
    fi
    ordered=$(printf '%s\n' "$plan_suites" | order_suites)
    count=$(printf '%s\n' "$ordered" | wc -l)
    predicted=$(printf '%s\n' "$ordered" | predicted_seconds)
    if [ "$plan_source" = fallback ]; then
        printf 'gate: FALLBACK plan -- a changed path no row claims; running every suite\n' >&2
    fi
    printf 'gate: %s plan, %s suites, predicted %ss\n' "$plan_source" "$count" "$predicted"
    mkdir -p "$cache/runs" || exit 1
    rundir=$(mktemp -d "$cache/runs/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX") || exit 1
    lock_worktree
    admit
    start=$(date +%s)
    # shellcheck disable=SC2086  # one suite path per line, deliberately unquoted
    bats --report-formatter junit -o "$rundir" \
        --jobs "${BATS_JOBS:-$(nproc)}" --no-parallelize-within-files $ordered
    rc=$?
    wall=$(($(date +%s) - start))
    fold_ledger "$rundir/report.xml" "$wall" "$rc" "$ordered"
    printf 'gate: %ss wall, exit %s\n' "$wall" "$rc"
    return "$rc"
}

do_status() {
    if [ ! -s "$ledger" ]; then
        printf 'gate: no run recorded yet (%s)\n' "$ledger"
        return 0
    fi
    jq -r '.last |
        "last run  \(.at)  \(.source) plan  \(.suites) suites  predicted \(.predicted)s  actual \(.wall)s  exit \(.exit)"' \
        "$ledger"
    head=$(git -C "$root" rev-parse HEAD)
    dirty=$(git -C "$root" status --porcelain | cksum | cut -d' ' -f1)
    if [ "$(jq -r '.last.exit' "$ledger")" = 0 ] &&
        [ "$(jq -r '.last.head' "$ledger")" = "$head" ] &&
        [ "$(jq -r '.last.dirty' "$ledger")" = "$dirty" ]; then
        printf 'same tree as the last green run at %s (information only; nothing is skipped)\n' \
            "$(jq -r '.last.at' "$ledger")"
    fi
    printf 'slowest suites recorded:\n'
    jq -r '.suites | to_entries | sort_by(-.value.seconds) | .[:10][] |
        "  \(.value.seconds)s  \(.key)"' "$ledger"
}

case $cmd in
    plan) do_plan ;;
    run) do_run ;;
    status) do_status ;;
esac
