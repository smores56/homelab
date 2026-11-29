#!/usr/bin/env bash
# Static checks for the laptop image. No container build, no registry, no
# credentials: everything here reads files.
#
#   hosts/laptop/check.sh
#
# The tree this reads is hosts/laptop/; the one file outside it is the workflow
# that publishes the image, which lives at the repository root with every other
# workflow. Each check/<subject>.sh holds one subject's assertions and runs in
# this file's context: `host`, `repo`, `publish_workflow`, the `ok`/`bad`
# counters below, and `directives` where a stack is compared row for row.
set -uo pipefail

host=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$host" || exit 1
repo=$(cd -- "$host/../.." && pwd)
# shellcheck disable=SC2034 # every check/*.sh section reads it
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

# directives: a config file's lines without comments and blanks. The sudo stack
# and the bootc drop-ins are compared directive for directive, so the same
# reader serves both.
directives() { grep -vE '^[[:space:]]*(#|$)' "$1"; }

for section in "$host"/check/*.sh; do
  # shellcheck source=/dev/null
  source "$section"
done

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[[ $fail -eq 0 ]]
