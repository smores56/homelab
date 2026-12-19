#!/usr/bin/env bash
# Run one bats suite, hold its JUnit skip accounting to tests/skips.tsv, and
# emit the timing/accounting artifact the local gate folds into its ledger.
#
# usage: tests/bats-target.sh <suite>
#
# This is the command wrapper for a bats Pants target. In a hermetic target
# workdir="/" puts the process at the sandbox root, CHROOT={chroot} names that
# root, and tests/helpers.bash resolves the repository from it; the artifact is
# written at that root as gate-artifact.json and declared as an output_file so
# Pants restores it beside the target's test result. In a workspace target the
# artifact goes to the fixed .pants.d/gate-artifacts directory, which the gate
# points at its fresh per-run scratch directory through a symlink; no per-run
# path or environment value is part of the target's cache key. The target
# declares this script, tests/skips.sh, tests/skips.tsv, the suite, its data and
# helpers, the vendored libraries under tests/vendor/bats, and every executable
# its command path uses in `tools`: bats, bash, env and the coreutils, grep,
# sed and awk binaries the runner, suite and skip check call. The report is
# checked before exit so a cached success only reuses a valid skip budget.
set -u

suite=${1:?usage: tests/bats-target.sh <suite>}
if [[ -n ${CHROOT:-} ]]; then
  root=$CHROOT
else
  root=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P) || exit 1
fi
cd "$root" || exit 1

now() {
  if [[ -n ${EPOCHREALTIME:-} ]]; then
    printf '%s\n' "$EPOCHREALTIME"
  else
    date +%s
  fi
}

if [[ -n ${CHROOT:-} ]]; then
  artifact=$root/gate-artifact.json
else
  artifact_dir=$root/.pants.d/gate-artifacts
  id=$(printf '%s' "$suite" | cksum | cut -d' ' -f1)
  artifact=$artifact_dir/$id.json
fi

report=$(mktemp -d) || exit 1
trap 'rm -rf -- "$report"' EXIT HUP INT TERM

started=$(now)
rc=0
bats --report-formatter junit -o "$report" "$suite" || rc=$?
skipped=0
if [[ -r $report/report.xml ]]; then
  skipped=$(sed -n 's/.*<testsuite[^>]*skipped="\([0-9]*\)".*/\1/p' \
    "$report/report.xml" | awk '{ sum += $1 } END { printf "%d", sum + 0 }')
fi
tests/skips.sh "$report/report.xml" "$suite" || rc=1
finished=$(now)
seconds=$(awk -v start="$started" -v end="$finished" \
  'BEGIN { printf "%.3f", end - start }')

mkdir -p "$(dirname -- "$artifact")" || exit 1
tmp=$artifact.tmp.$$
if ! printf '{"version":1,"suite":"%s","seconds":%s,"skipped":%s,"exit":%s,"started_at":%s,"finished_at":%s}\n' \
  "$suite" "$seconds" "$skipped" "$rc" "$started" "$finished" >"$tmp"; then
  rm -f -- "$tmp"
  printf 'bats-target: could not write the timing artifact %s\n' "$artifact" >&2
  exit 1
fi
if ! mv -- "$tmp" "$artifact"; then
  rm -f -- "$tmp"
  printf 'bats-target: could not write the timing artifact %s\n' "$artifact" >&2
  exit 1
fi
exit "$rc"
