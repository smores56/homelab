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
# The publish check calls the unit CLI from this checkout or fixture copy.
tooling() { PYTHONPATH="$repo/units/tooling/src" python3 -m homelab.tooling.cli "$@"; }
# shellcheck disable=SC2034 # every check/*.sh section reads it
# The trigger is this host's; the build, push, sign and verify live in the one
# definition every bootc host calls.
publish_workflow=$repo/.github/workflows/publish-laptop-image.yml
# shellcheck disable=SC2034 # every check/*.sh section reads it
bootc_workflow=$repo/.github/workflows/publish-bootc.yml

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

# section <file>: source one check/ section. This file cannot use `set -e` (a
# section runs commands whose failure is the row's answer), so the load is what
# fails loudly: a driver that cannot read a section would otherwise report a
# green run with the assertions it never ran.
section() {
  # shellcheck source=/dev/null
  source "$1" || {
    printf 'FAIL %s does not load\n' "${1#"$host"/}" >&2
    exit 1
  }
}

sections=("$host"/check/*.sh)
if [[ ! -e ${sections[0]} ]]; then
  printf 'FAIL hosts/laptop/check/ holds no section\n' >&2
  exit 1
fi
for file in "${sections[@]}"; do
  section "$file"
done

# The publish trigger is derived, not trusted (SDLC #1234, T9):
# homelab-tooling publish-scope reads this host's Containerfile, its
# payload table and the definitions that build and sign, and fails when the
# caller does not delegate its trigger to classify-push.yml.
# The derivation reads git's index, so a fixture copy of the tree --
# what the mutation suite builds -- is not a checkout it can speak for, and says
# so rather than reporting a verdict it cannot mean.
checkout=$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null || true)
if [[ $checkout == "$repo" ]]; then
  if out=$(tooling publish-scope --host laptop --check 2>&1); then
    ok 'the caller delegates the trigger and the boot set still derives'
  else
    bad 'the caller delegates the trigger and the boot set still derives' "$out"
  fi
else
  printf 'skip %s (no checkout at %s: the derivation reads git)\n' \
    'the caller delegates the trigger and the boot set still derives' "$repo"
fi

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[[ $fail -eq 0 ]]
