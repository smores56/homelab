#!/bin/sh
# tests/skips.sh reads a bats junit report and holds every skip to the budget
# in tests/skips.tsv: `suite<TAB>max<TAB>reason`. A suite that skipped more
# than its budget, or skipped at all without a row, fails; a skip is never a
# silent green.
#
# usage: tests/skips.sh <report.xml> <first-suite-path>
#
# The first suite is what bats names the report relative to: a testsuite name
# is relative to that suite's directory, and absolute outside it, exactly as
# tests/gate.sh's ledger maps it.
set -u

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cwd=$(pwd)

report=${1-}
first=${2-}
if [ -z "$report" ] || [ -z "$first" ]; then
  printf 'usage: %s <report.xml> <first-suite-path>\n' "$0" >&2
  exit 2
fi
# Resolve against the caller before the cd, or a relative report passes the
# readability check and then reads nothing from the repository root.
case $report in /*) ;; *) report=$cwd/$report ;; esac
budget=${SKIPS_TSV:-$root/tests/skips.tsv}
case $budget in /*) ;; *) budget=$cwd/$budget ;; esac
cd "$root" || exit 1
if [ ! -r "$report" ]; then
  printf 'skips: no report at %s\n' "$report" >&2
  exit 2
fi
[ -r "$budget" ] || {
  printf 'skips: no budget at %s\n' "$budget" >&2
  exit 2
}
first=${first#"$root"/}
first_dir=$(dirname -- "$first")

mapped=$(mktemp "${TMPDIR:-/tmp}/skips.XXXXXX") || exit 1
summed=$(mktemp "${TMPDIR:-/tmp}/skips-sum.XXXXXX") || exit 1
trap 'rm -f "$mapped" "$summed"' EXIT HUP INT TERM
sed -n 's/.*<testsuite[^>]*name="\([^"]*\)"[^>]*skipped="\([0-9]*\)".*/\1\t\2/p' \
  "$report" |
  awk -F'\t' -v dir="$first_dir" -v root="$root" '{
        path = ($1 ~ /^\//) ? $1 : dir "/" $1
        if (index(path, root "/") == 1) path = substr(path, length(root) + 2)
        if ($2 + 0 > 0) print path "\t" $2
    }' >"$mapped"

# Duplicate testsuite rows are one suite: sum them before the budget check.
awk -F'\t' '{ sum[$1] += $2 } END { for (s in sum) print s "\t" sum[s] }' \
  "$mapped" | sort >"$summed"

if [ ! -s "$summed" ]; then
  printf 'skips: none\n'
  exit 0
fi

awk -F'\t' '
    function has(a, k) { return k in a }
    FILENAME == ARGV[1] {
        if ($0 == "" || $0 ~ /^#/) next
        max[$1] = $2 + 0
        why[$1] = $3
        next
    }
    {
        suite = $1
        n = $2 + 0
        total += n
        count++
        if (!has(max, suite)) {
            printf "skips: %s has %d skipped but no budget row\n", suite, n
            bad = 1
            next
        }
        if (n > max[suite]) {
            printf "skips: %s has %d skipped, budget %d (%s)\n", suite, n, max[suite], why[suite]
            bad = 1
            next
        }
        printf "skips: %s has %d/%d (%s)\n", suite, n, max[suite], why[suite]
    }
    END {
        printf "skips: %d total across %d suites\n", total, count
        exit bad
    }
' "$budget" "$summed"
