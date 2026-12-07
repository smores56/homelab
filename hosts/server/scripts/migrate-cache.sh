#!/usr/bin/env bash
# Move rebuildable data onto the cache root (SDLC #1380 T2).
#
# The cache root is `tank/cache` at /var/lib/cache. This is the one-time move
# from the old per-dataset/per-directory locations, in the documented order:
#
#   1. the model blob          /var/lib/agent/model      -> /var/lib/cache/agent/model
#   2. Immich derived media   /var/lib/immich/media     -> /var/lib/cache/immich/media
#   3. Valkey's AOF           /var/lib/immich/valkey    -> /var/lib/cache/immich/valkey
#   4. Immich ML cache        /var/lib/immich/ml-cache  -> /var/lib/cache/immich/ml-cache
#   5. tenant Podman storage  <tenant home>/.local/share/containers/storage
#                                                     -> /var/lib/cache/apps/containers
#
# The tenant storage is last: the converge writes the tenant's storage.conf, and
# a store recreated before that config lands would hide the move. Cache is
# rebuildable and never enters a snapshot; the runbook says what to re-fetch or
# re-pull instead of pretending this is a backup.
#
#   migrate-cache.sh --dry-run     # the plan, nothing created or moved (default)
#   migrate-cache.sh --apply       # create tank/cache if absent, then move
#   migrate-cache.sh --verify      # after the boot; sources empty, targets present
#   migrate-cache.sh --rollback    # move every tree back for the previous image
#
# A source that is already empty is a previous run, not an error. A destination
# that already holds different bytes while the source is not empty is refused:
# choosing one is a human decision, never this script's.
#
# The dataset and the paths are overridable so the suite can run the same code
# against a scratch tree with no pool, mount or systemd.
# shellcheck disable=SC2154  # the table and its helpers come from storage-layout.sh
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$here/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

zfs_bin=${ZFS:-zfs}
systemctl_bin=${SYSTEMCTL_BIN:-systemctl}
cache_root=${CACHE_ROOT:-${lifecycle_mount[cache]}}
dataset=${CACHE_DATASET:-$(dataset_name cache)}
create_dataset=${MIGRATE_DATASET:-1}
allow_active=${MIGRATE_ALLOW_ACTIVE:-0}
tenant_user=${TENANT_USER:-apps}

model_source=${MODEL_SOURCE:-$(cache_source_for model)}
immich_media_source=${IMMICH_MEDIA_SOURCE:-$(cache_source_for immich-media)}
valkey_source=${VALKEY_SOURCE:-$(cache_source_for valkey)}
ml_cache_source=${ML_CACHE_SOURCE:-$(cache_source_for ml-cache)}

if [[ -n ${TENANT_STORAGE_SOURCE:-} ]]; then
  tenant_home=${TENANT_HOME:-}
  tenant_source=$TENANT_STORAGE_SOURCE
else
  tenant_home=${TENANT_HOME:-$(getent passwd "$tenant_user" 2>/dev/null | cut -d: -f6)}
  tenant_home=${tenant_home:-${DEPLOY_APPS_HOME:-/var/home/apps}}
  tenant_source=$tenant_home/.local/share/containers/storage
fi

die() {
  printf 'migrate-cache: %s\n' "$*" >&2
  exit 1
}
say() { printf '%s\n' "$*"; }

# A table target rooted through CACHE_ROOT for the suite, or the real path.
cache_target_live() { # key
  local target
  target=$(cache_target_for "$1")
  if [[ -n ${CACHE_ROOT:-} ]]; then
    printf '%s%s\n' "$CACHE_ROOT" "${target#"${lifecycle_mount[cache]}"}"
  else
    printf '%s\n' "$target"
  fi
}

dir_empty() { # dir
  [[ -d $1 ]] && [[ -z $(find "$1" -mindepth 1 -maxdepth 1 -print -quit) ]]
}

# Create the destination with the owner and mode the storage table gives it. A
# root run applies both; a non-root suite gets the mode only, which is enough to
# prove the path the script would stamp.
ensure_dir() { # path table-path
  local path=$1 table=$2
  install -d -m "$(path_mode_for "$table")" "$path" ||
    die "could not create $path"
  if ((EUID == 0)); then
    chown "$(path_owner_for "$table")" "$path" ||
      die "could not chown $path"
  fi
}

# Move entries, not a mountpoint root: the source of the model and media is a
# mounted dataset and cannot itself be renamed. Each top-level entry is moved,
# which is also what makes a second run see an empty source.
move_entries() { # source destination
  find "$1" -mindepth 1 -maxdepth 1 -exec mv -t "$2" -- {} + ||
    die "could not move the entries of $1 to $2"
}

# The affected services must be stopped: a writer that opens the old tree while
# its bytes move is how a database or AOF ends up half in both places.
require_stopped() {
  if ((${allow_active:-0} == 1)); then
    return 0
  fi
  command -v "$systemctl_bin" >/dev/null 2>&1 || return 0
  local unit bad=''
  for unit in immich-server.service immich-machine-learning.service \
    immich-valkey.service agent-model.service agent-local.service \
    apps.timer apps.service platform-update.timer; do
    "$systemctl_bin" is-active --quiet "$unit" 2>/dev/null && bad="$bad $unit"
  done
  if id -u "$tenant_user" >/dev/null 2>&1; then
    "$systemctl_bin" is-active --quiet "user@$(id -u "$tenant_user").service" 2>/dev/null &&
      bad="$bad user@$(id -u "$tenant_user").service"
  fi
  [[ -z $bad ]] || die "still active:$bad; stop them before the move"
}

preflight_dataset() {
  if ((${create_dataset:-1} == 1)); then
    if ! "$zfs_bin" list -H -o name "$dataset" >/dev/null 2>&1; then
      "$zfs_bin" create -o canmount=on -o mountpoint="$cache_root" "$dataset" ||
        die "could not create $dataset at $cache_root"
      say "created $dataset at $cache_root"
    else
      "$zfs_bin" mount "$dataset" 2>/dev/null || true
    fi
    if [[ -z ${CACHE_ROOT:-} ]] && ! mountpoint -q "$cache_root"; then
      die "$cache_root is not a mountpoint after creating $dataset"
    fi
  fi
  ensure_dir "$cache_root" "${lifecycle_mount[cache]}"
}

# One tree, in one direction. src is the side that is drained and dst the side
# that receives. When both hold data the script refuses instead of guessing.
move_tree() { # label src dst table-src table-dst
  local label=$1 src=$2 dst=$3 table_src=$4 table_dst=$5
  : "$table_src"
  if [[ ! -e $src ]]; then
    say "$label: nothing at $src (already moved)"
    return 0
  fi
  [[ -d $src ]] || die "$label: $src is not a directory"
  if dir_empty "$src"; then
    say "$label: source is empty at $src (already moved)"
    return 0
  fi
  if [[ -d $dst ]] && ! dir_empty "$dst"; then
    die "$label: both $src and $dst hold data; move one aside first"
  fi
  # A destination that already exists (an empty tree from an interrupted run)
  # keeps its ownership: only a new directory is stamped from the table.
  if [[ ! -d $dst ]]; then
    ensure_dir "$dst" "$table_dst"
  fi
  move_entries "$src" "$dst"
  say "moved $label: $src -> $dst"
}

# Refuse before any move when a pair holds data on both sides. A partial move
# stopped by a later collision would be harder to reason about than one that
# stopped before touching anything.
preflight_moves() {
  local label src dst
  while IFS='|' read -r label src dst; do
    [[ -n $label ]] || continue
    if [[ -d $src ]] && ! dir_empty "$src" && [[ -d $dst ]] && ! dir_empty "$dst"; then
      die "$label: both $src and $dst hold data; move one aside first"
    fi
  done <<EOF
model|$model_source|$(cache_target_live model)
immich-media|$immich_media_source|$(cache_target_live immich-media)
valkey|$valkey_source|$(cache_target_live valkey)
ml-cache|$ml_cache_source|$(cache_target_live ml-cache)
containers|$tenant_source|$(cache_target_live containers)
EOF
}

# The forward move, in the order the design names.
apply_forward() {
  require_stopped
  preflight_dataset
  preflight_moves
  move_tree model "$model_source" "$(cache_target_live model)" \
    "$model_source" "$(cache_target_for model)"
  move_tree immich-media "$immich_media_source" "$(cache_target_live immich-media)" \
    "$immich_media_source" "$(cache_target_for immich-media)"
  move_tree valkey "$valkey_source" "$(cache_target_live valkey)" \
    "$valkey_source" "$(cache_target_for valkey)"
  move_tree ml-cache "$ml_cache_source" "$(cache_target_live ml-cache)" \
    "$ml_cache_source" "$(cache_target_for ml-cache)"
  move_tree containers "$tenant_source" "$(cache_target_live containers)" \
    "$tenant_source" "$(cache_target_for containers)"
  say "migrate-cache: forward move complete; apply the cache quotas next"
}

# The reverse move, for booting the previous image. The empty destination
# directory is left in place: it is a cache, and the next forward run finds it
# empty rather than missing.
apply_reverse() {
  require_stopped
  preflight_moves
  move_tree containers "$(cache_target_live containers)" "$tenant_source" \
    "$(cache_target_for containers)" "$(cache_target_for containers)"
  move_tree ml-cache "$(cache_target_live ml-cache)" "$ml_cache_source" \
    "$(cache_target_for ml-cache)" "$ml_cache_source"
  move_tree valkey "$(cache_target_live valkey)" "$valkey_source" \
    "$(cache_target_for valkey)" "$valkey_source"
  move_tree immich-media "$(cache_target_live immich-media)" "$immich_media_source" \
    "$(cache_target_for immich-media)" "$immich_media_source"
  move_tree model "$(cache_target_live model)" "$model_source" \
    "$(cache_target_for model)" "$model_source"
  # The previous image does not read a tenant storage config, and leaving the
  # cache path behind would send the old converge's podman at an empty tree.
  if [[ -n $tenant_home && -e $tenant_home/.config/containers/storage.conf ]]; then
    if ((EUID == 0)) && id -u "$tenant_user" >/dev/null 2>&1 && command -v runuser >/dev/null 2>&1; then
      runuser -u "$tenant_user" -- rm -f -- "$tenant_home/.config/containers/storage.conf"
    else
      rm -f -- "$tenant_home/.config/containers/storage.conf"
    fi
    say "removed the tenant storage config at $tenant_home/.config/containers/storage.conf"
  fi
  say "migrate-cache: rollback move complete; boot the previous image next"
}

plan() {
  say "plan: create $dataset at $cache_root when absent"
  say "plan: model $model_source -> $(cache_target_live model)"
  say "plan: immich-media $immich_media_source -> $(cache_target_live immich-media)"
  say "plan: valkey $valkey_source -> $(cache_target_live valkey)"
  say "plan: ml-cache $ml_cache_source -> $(cache_target_live ml-cache)"
  say "plan: containers $tenant_source -> $(cache_target_live containers)"
}

# A source that still holds bytes is a move that did not finish; an absent
# source and absent target is a tree this host never had, which is also fine.
verify_one() { # label src dst
  local label=$1 src=$2 dst=$3 bad=0
  if [[ -d $src ]] && ! dir_empty "$src"; then
    say "$label: source still holds data at $src"
    bad=1
  fi
  if [[ ! -e $dst && -e $src ]]; then
    say "$label: destination $dst is missing"
    bad=1
  fi
  ((bad == 0)) || return 1
  say "$label: ok ($dst)"
}

verify() {
  local bad=0
  verify_one model "$model_source" "$(cache_target_live model)" || bad=1
  verify_one immich-media "$immich_media_source" "$(cache_target_live immich-media)" || bad=1
  verify_one valkey "$valkey_source" "$(cache_target_live valkey)" || bad=1
  verify_one ml-cache "$ml_cache_source" "$(cache_target_live ml-cache)" || bad=1
  verify_one containers "$tenant_source" "$(cache_target_live containers)" || bad=1
  if [[ -n $tenant_home ]]; then
    local conf=$tenant_home/.config/containers/storage.conf
    if [[ -e $conf ]]; then
      if ! grep -qF "graphroot = \"$(cache_target_for containers)\"" "$conf"; then
        say "containers: $conf does not point at $(cache_target_for containers)"
        bad=1
      fi
    else
      say "containers: warning: $conf is absent; the converge writes it at the next sync"
    fi
  fi
  ((bad == 0)) || die "verify found an unfinished move"
  say "migrate-cache: verify passed"
}

case ${1:---dry-run} in
  --dry-run | -n) plan ;;
  --apply) apply_forward ;;
  --verify) verify ;;
  --rollback) apply_reverse ;;
  *)
    echo "usage: migrate-cache.sh [--dry-run|--apply|--verify|--rollback]" >&2
    exit 2
    ;;
esac
