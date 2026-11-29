#!/usr/bin/env bash
# Static checks for the laptop image. No container build, no registry, no
# credentials: everything here reads files.
#
#   hosts/laptop/check.sh
#
# This file is the driver and the only entry point: it fixes the tree the
# sections read -- hosts/laptop/ itself, plus the workflow that publishes it and
# the shared lib/ it installs -- defines the `ok`/`FAIL` helpers, and sources
# each `check/` section in the order below. An assertion lives in the section that
# owns it; this file holds the setup and the verdict, not the checks.
set -uo pipefail

host=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$host" || exit 1
repo=$(cd -- "$host/../.." && pwd)
# shellcheck disable=SC2034  # read by check/containerfile.sh
publish_workflow=$repo/.github/workflows/publish-laptop-image.yml

pass=0
fail=0
ok() {
  pass=$((pass + 1))
  printf 'ok   %s\n' "$1"
}
bad() {
  fail=$((fail + 1))
  printf 'FAIL %s\n' "$1"
  [[ -n ${2:-} ]] && printf '     %s\n' "${2//$'\n'/$'\n'     }"
  return 0
}

# section <name>: source one check/ section. This file cannot use `set -e` (a
# section runs commands whose failure is the row's answer), so the load is what
# fails loudly: a driver that cannot read a section would otherwise report a
# green run with the assertions it never ran.
section() {
  # shellcheck source=/dev/null
  source "$host/check/$1.sh" || {
    printf 'FAIL hosts/laptop/check/%s.sh does not load\n' "$1" >&2
    exit 1
  }
}
section pins
section containerfile
section signing
section session
section display
section nymvpn
section unlock
section escalation
section updates
section shell

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[[ $fail -eq 0 ]]
