#!/usr/bin/env bash
# Move the per-service state datasets into the state root (SDLC #1380 T3).
#
# Before T3 every state service was its own ZFS dataset. The state root,
# tank/state, is now one dataset at /var/lib/state; each service's contents are
# a directory below it, and only state/apps stays a child dataset because the
# tenant's ownership and quota are a hard boundary.
#
# The script copies contents, never moves the source datasets: the old datasets
# and their snapshots stay in place for the rollback. It records one completion
# marker per service so a second run skips a tree already copied instead of
# refusing a non-empty destination.
#
# Documented order (hosts/server/runbook.md, "Migrate the state root"):
#   1. stop every writer and take a recursive snapshot
#   2. make tank/state the mounted state root and move state/apps under it
#   3. run this script --apply
#   4. verify, disable the old readiness instances, reboot into the new image
# The cache-bound state datasets (Immich derived media and the model blob) are
# T2's migration and are deliberately absent here.
#
#   migrate-state-root.sh            # plan only, nothing changes
#   migrate-state-root.sh --apply    # copy each service's contents
#   migrate-state-root.sh --verify   # fail unless every existing source is migrated
#
# The host paths default to the real ones. STATE_ROOT and MIGRATE_ROOT let the
# tests run against a scratch tree; MIGRATE_ALLOW_UNMOUNTED lets the fixture use
# a plain directory where the host has the state dataset mounted.
set -euo pipefail

state_root=${STATE_ROOT:-/var/lib/state}
host=${MIGRATE_ROOT:-}
marker_dir=${MIGRATE_MARKER_DIR:-$state_root/.migrate}
allow_unmounted=${MIGRATE_ALLOW_UNMOUNTED:-0}
apply=0
verify=0

for arg in "$@"; do
  case $arg in
    --apply) apply=1 ;;
    --dry-run | -n) apply=0 ;;
    --verify) verify=1 ;;
    -h | --help)
      printf 'usage: %s [--apply|--verify]\n' "${0##*/}"
      exit 0
      ;;
    *)
      printf 'migrate-state-root: unknown argument: %s\n' "$arg" >&2
      exit 2
      ;;
  esac
done

die() {
  printf 'migrate-state-root: %s\n' "$*" >&2
  exit 1
}
say() { printf '%s\n' "$*"; }

# target-relative-path:legacy-host-path. state/apps is a child dataset, not a
# copied directory, so it is absent; the two cache-bound trees are T2's.
mappings=(
  "immich/postgres:/var/lib/immich/postgres"
  "immich/dumps:/var/lib/immich/dumps"
  "syncthing/config:/var/lib/syncthing/config"
  "opdshelf:/var/lib/opdshelf"
  "navidrome:/var/lib/navidrome"
  "agent/local:/var/lib/agent/local"
  "agent/general:/var/lib/agent/general"
  "agent/feeds:/var/lib/agent/feeds"
  "agent/media:/var/lib/agent/media"
)

has_entries() { # directory
  [[ -d $1 ]] && [[ -n $(find "$1" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null) ]]
}

legacy_path() { printf '%s%s\n' "$host" "$1"; }
target_path() { printf '%s/%s\n' "$state_root" "$1"; }
marker_for() { printf '%s/%s.complete\n' "$marker_dir" "${1//\//-}"; }

[[ -d $state_root ]] || die "$state_root does not exist; create tank/state first"
if [[ $allow_unmounted != 1 ]] && command -v mountpoint >/dev/null; then
  mountpoint -q "$state_root" ||
    die "$state_root is not a mountpoint; mount tank/state first"
fi
if [[ $apply == 1 ]]; then
  install -d -m 0755 "$marker_dir"
fi

failed=0
for mapping in "${mappings[@]}"; do
  relative=${mapping%%:*}
  source=$(legacy_path "${mapping#*:}")
  destination=$(target_path "$relative")
  marker=$(marker_for "$relative")
  if [[ ! -d $source ]] || ! has_entries "$source"; then
    say "skip $relative: no legacy contents at $source"
    continue
  fi
  if [[ -f $marker ]] && has_entries "$destination"; then
    say "already migrated $relative"
    continue
  fi
  if has_entries "$destination"; then
    die "$destination holds files but $marker is missing; move it aside before retrying"
  fi
  if [[ $apply == 0 ]]; then
    say "would copy $source -> $destination"
    [[ $verify == 0 ]] || failed=1
    continue
  fi
  install -d -m 0750 -- "$destination"
  cp -a -- "$source/." "$destination/"
  printf 'source=%s\ndestination=%s\n' "$source" "$destination" >"$marker"
  say "copied $relative"
done

if [[ $verify == 1 && $failed == 1 ]]; then
  die "one or more state services are not migrated"
fi
[[ $apply == 1 ]] || say "run with --apply to copy them"
