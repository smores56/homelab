#!/usr/bin/env bash
# Run one bats suite and hold its JUnit skip accounting to tests/skips.tsv.
#
# usage: tests/bats-target.sh <suite>
#
# This is the command wrapper for a bats Pants target. In a hermetic target
# workdir="/" puts the process at the sandbox root, CHROOT={chroot} names that
# root, and tests/helpers.bash resolves the repository from it. The target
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

report=$(mktemp -d) || exit 1
trap 'rm -rf -- "$report"' EXIT HUP INT TERM

rc=0
bats --report-formatter junit -o "$report" "$suite" || rc=$?
tests/skips.sh "$report/report.xml" "$suite" || rc=1
exit "$rc"
