#!/usr/bin/env bash
# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint when sourced
# The operator's session state (features/home-state). `/var/home` has no dataset
# and no quota, so the class is what bounds it: every row lands under the pooled
# state root, a path the class refuses cannot be a row, and a row present on this
# machine is measured against its bound. A user unit's XDG state root must have a
# declared row beneath it -- a root with none is the unlisted path the capture
# would miss. A host without either tree has nothing to measure, which is the CI
# case, not a skip: the class shape above still runs.
#
# HOME_STATE_ROOT and HOME_STATE_UNITS_DIR root a test's scratch home and unit
# directory, exactly as STORAGE_MOUNT_ROOT roots the dataset tables; nothing on
# the host sets either.
#
# Sourced by hosts/server/check.sh for the full server check; also runnable on
# its own so hosts/server/tests/home-state.bats stays hermetic.

storage_layout() {
  local repo_root=${repo:-}
  if [[ -z $repo_root ]]; then
    repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
  fi
  PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

home_state_check() {
  local hpath hrefusal hbytes hfinding hunit hline hroot home_state_units_dir
  home_state_units_dir=${HOME_STATE_UNITS_DIR:-hosts/server/rootfs/usr/lib/systemd/user}
  while IFS= read -r hpath; do
    hrefusal=$(storage_layout home_state_refusal "$hpath")
    if [[ -n $hrefusal ]]; then
      bad "home_state names $hpath, which is $hrefusal"
      continue
    fi
    case $(storage_layout home_state_capture_for "$hpath") in
      /var/lib/state/home/*) ok "home_state captures $hpath under the state root" ;;
      *) bad "home_state captures $hpath outside /var/lib/state/home" ;;
    esac
    [[ -e $hpath ]] || continue
    if hbytes=$(du -sb -- "$hpath" 2>/dev/null | cut -f1) && [[ -n $hbytes ]]; then
      hfinding=$(storage_layout home_state_finding "$hpath" "$hbytes")
      if [[ -n $hfinding ]]; then
        bad "$hfinding"
      else
        ok "$hpath is within its $(storage_layout home_state_bound_for "$hpath") bound"
      fi
    fi
  done < <(storage_layout home_state_sources)

  # Every user unit's XDG roots name the parent of the heap, so the row is beneath
  # the root rather than equal to it. A root with no row under it is the unlisted
  # path the capture would miss.
  for hunit in "$home_state_units_dir"/*.service; do
    [[ -e $hunit ]] || continue
    while IFS= read -r hline; do
      hroot=${hline#Environment=}
      hroot=${hroot#*=}
      hroot=${hroot//%h/$home_state_root}
      if storage_layout home_state_covered_by "$hroot" >/dev/null; then
        ok "$hunit: $hroot has a declared home_state path"
      else
        bad "$(storage_layout home_state_finding "$hroot")"
      fi
    done < <(grep -E '^Environment=XDG_(CACHE|DATA)_HOME=' "$hunit" || true)
  done
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -euo pipefail
  repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
  cd "$repo"
  home_state_root=${HOME_STATE_ROOT:-/var/home/smores}
  fail=0
  ok() { printf 'ok   %s\n' "$1"; }
  bad() {
    printf 'FAIL %s\n' "$1" >&2
    fail=1
  }
  home_state_check
  if ((fail)); then
    echo "home-state static checks failed" >&2
    exit 1
  fi
  echo "home-state static checks passed"
else
  home_state_check
fi
