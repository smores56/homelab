#!/usr/bin/env bash
# The owner guard for the code that decides what CI runs.
#
#   git diff --name-only <base>...HEAD | ci-owner-guard.sh <actor> <owner>
#
# `.github/workflows/` decides which jobs run, `.github/actions/` decides what
# those jobs install, and the root/unit `mise.toml`, `mise.lock` and the guarded
# check scripts decide what the one required `check` job runs and checks. A
# same-repo pull request runs the head's copy of the workflow file, so a diff
# that edits any of them is judged by the code it ships; only the repository
# owner may edit them (docs/kanbei-critical.md). The guard reads the diff, not
# the selection: a dispatch or a fresh branch has no diff and passes, and so
# does a diff that touches none of them.
#
# Exit codes: 0 no guarded path, or the actor is the owner; 1 a guarded path and
# another actor; 2 usage.
set -euo pipefail

if (($# != 2)); then
  printf 'usage: %s <actor> <owner> < <changed paths>\n' "$0" >&2
  exit 2
fi
actor=$1
owner=$2
status=0

while IFS= read -r path; do
  [[ -n $path ]] || continue
  case $path in
    .github/workflows/* | .github/actions/* | mise.toml | mise.lock | units/*/mise.toml | \
      infra/scripts/check/ci-owner-guard.sh | infra/scripts/check/action-pins.sh | \
      infra/scripts/check/pr-secret-boundary.sh | infra/scripts/check/sops-drift.sh | \
      infra/scripts/check/plane-graph.sh | infra/scripts/check/lib-drift.sh) ;;
    *) continue ;;
  esac
  if [[ $actor != "$owner" ]]; then
    printf 'ci-owner-guard: %s decides this check, and %s is not %s\n' "$path" "$actor" "$owner" >&2
    status=1
  fi
done

exit "$status"
