#!/usr/bin/env bash
# shellcheck disable=SC2154  # the table and its variables come from storage-layout.sh
# Merge the per-group raw datasets into the one `tank/raw` dataset (SDLC #1380
# T4).
#
# `tank/raw` mounts at /var/srv, and every raw/<group> is a directory inside it.
# Before this migration each group is its own dataset mounted at /var/srv/<group>.
# The move is one group at a time, smallest first and largest last, so the two
# biggest trees -- music and photos, with the photo library last -- take the
# window the shortest. The order is `raw_merge_order` in storage-layout.sh; the
# script measures each dataset's live `used` and uses that list only to break a
# tie, so a host whose sizes disagree still moves its largest dataset last.
#
# The script never destroys a legacy dataset. It copies the group into the parent
# from the recursive snapshot, verifies the copy, then sets the old dataset
# `canmount=off` and leaves it, and its snapshot, for the restore drill. Rollback
# turns those datasets back on, which is why the copied directories are left in
# place under the remounted trees rather than deleted.
#
#   migrate-raw-root.sh             plan: the measured order and each move
#   migrate-raw-root.sh --apply     take the snapshot, copy, verify, turn off
#   migrate-raw-root.sh --verify    after the boot: the root is mounted, every
#                                   legacy dataset is off, every group exists
#   migrate-raw-root.sh --rollback  remount the legacy datasets
#
# Every mutating mode refuses to run while an application can still write the
# trees unless MIGRATE_ALLOW_ACTIVE=1 is set for a fixture.
#
# The ZFS, mountinfo and path roots are overridable so the suite can exercise
# the copy and its idempotence against a scratch tree with no pool or mount.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$here/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

zfs_bin=${ZFS:-zfs}
mountinfo=${MIGRATE_MOUNTINFO:-/proc/self/mountinfo}
fixture=${MIGRATE_FIXTURE:-0}
allow_active=${MIGRATE_ALLOW_ACTIVE:-0}
raw_root=${RAW_ROOT:-${lifecycle_mount[raw]}}
raw_dataset=${RAW_DATASET:-$(dataset_name raw)}
legacy_root=${MIGRATE_LEGACY_ROOT:-$raw_root}
state_root=${MIGRATE_STATE_ROOT:-/var/lib/homelab/migrate/raw-t4}
snapshot=${RAW_MERGE_SNAPSHOT:-pre-t4-merge}

die() {
  printf 'migrate-raw-root: %s\n' "$*" >&2
  exit 1
}
say() { printf '%s\n' "$*"; }

is_mountpoint() { # path
  [[ -r $mountinfo ]] || return 1
  awk -v p="$1" '$5 == p { found = 1 } END { exit !found }' "$mountinfo"
}

dataset_exists() { "$zfs_bin" list -H -o name "$1" >/dev/null 2>&1; }
dataset_value() { "$zfs_bin" get -H -o value "$1" "$2" 2>/dev/null || true; }
legacy_dataset() { printf '%s/%s\n' "$pool" "$1"; }
group_name() { printf '%s\n' "${1#raw/}"; }

source_path() { # key
  local key=$1 name
  name=$(group_name "$key")
  if ((${fixture:-0} == 1)); then
    printf '%s/%s\n' "$legacy_root" "$name"
  else
    printf '%s/.zfs/snapshot/%s\n' "$(mountpoint_for "$key")" "$snapshot"
  fi
}

target_path() { # key
  printf '%s/%s\n' "$raw_root" "$(group_name "$1")"
}

staging_path() { # key
  printf '%s/.raw-merge/%s\n' "$raw_root" "$(group_name "$1")"
}

started_for() { printf '%s/%s.started\n' "$state_root" "$(group_name "$1")"; }
done_for() { printf '%s/%s.done\n' "$state_root" "$(group_name "$1")"; }

dir_empty() { # dir
  [[ ! -d $1 ]] || [[ -z $(find "$1" -mindepth 1 -maxdepth 1 -print -quit) ]]
}

# Live `used` per group, smallest first, then the declared order as the tie
# break. A missing dataset is a group already merged (or a fresh host) and sorts
# first with zero.
merge_order() {
  local key size index=0
  if [[ -n ${RAW_MERGE_ORDER:-} ]]; then
    local -a order
    read -ra order <<<"${RAW_MERGE_ORDER//,/ }"
    printf '%s\n' "${order[@]}"
    return 0
  fi
  for key in "${raw_merge_order[@]}"; do
    index=$((index + 1))
    if ((${fixture:-0} == 1)); then
      size=$(du -sb "$(source_path "$key")" 2>/dev/null | cut -f1) || size=0
    else
      if dataset_exists "$(legacy_dataset "$key")"; then
        size=$("$zfs_bin" list -H -p -o used "$(legacy_dataset "$key")" 2>/dev/null) || size=0
      else
        size=0
      fi
    fi
    printf '%s\t%s\t%s\n' "${size:-0}" "$index" "$key"
  done | LC_ALL=C sort -t $'\t' -k1,1n -k2,2n | cut -f3
}

manifest() { # dir
  find "$1" -mindepth 1 -printf '%P\t%y\t%s\n' 2>/dev/null | LC_ALL=C sort
}

copy_tree() { # source destination
  cp -a -- "$1"/. "$2"/ || die "copy failed: $1 -> $2"
  say "copied $(printf '%s\n' "$1")"
}

verify_tree() { # source destination key
  local diff_file
  diff_file=$(mktemp) || die "cannot create a scratch file"
  if ! diff -u <(manifest "$1") <(manifest "$2") >"$diff_file"; then
    head -n 20 "$diff_file" >&2
    rm -f -- "$diff_file"
    die "$3: the copy does not match its source"
  fi
  rm -f -- "$diff_file"
}

ensure_target() { # key
  local target
  target=$(target_path "$1")
  install -d -m "$(dataset_mode_for "$1")" -- "$target" ||
    die "could not create $target"
  if ((EUID == 0)); then
    chown "$(dataset_owner_for "$1")" -- "$target" ||
      die "could not chown $target"
  fi
}

backup_component_for() { # service
  case $1 in
    files) printf 'syncthing' ;;
    photos) printf 'immich' ;;
    books) printf 'opdshelf' ;;
    beszel) printf 'beszel' ;;
    music) printf 'navidrome' ;;
    wallpapers | github | home) printf 'host-jobs' ;;
    feeds | agent-media | agent-local) printf 'agent' ;;
    *) return 1 ;;
  esac
}

require_stopped() {
  if ((${allow_active:-0} == 1)); then
    return 0
  fi
  command -v systemctl >/dev/null 2>&1 || return 0
  local unit bad=''
  for unit in \
    immich-server.service immich-machine-learning.service immich-postgres.service \
    immich-valkey.service navidrome.service opdshelf.service pattern.service \
    syncthing.service agent-local.service agent-config.service \
    source-watch.service github-capture.service tailscale-serve.service \
    image-update.timer; do
    systemctl is-active --quiet "$unit" 2>/dev/null && bad="$bad $unit"
  done
  local service target component
  for service in "${services[@]}"; do
    component=$(backup_component_for "$service") ||
      die "no Materia component owns backup service $service"
    for target in ssd hdd r2; do
      for unit in \
        "$service-backup-$target.service" \
        "$component-backup@$service-backup-$target.timer"; do
        systemctl is-active --quiet "$unit" 2>/dev/null && bad="$bad $unit"
      done
    done
  done
  [[ -z $bad ]] || die "still active:$bad; stop them before the move"
}

preflight() {
  if ((${fixture:-0} == 1)); then
    install -d -m 0700 -- "$state_root"
    [[ -d $raw_root ]] || die "raw root $raw_root does not exist"
    return 0
  fi
  dataset_exists "$raw_dataset" ||
    die "$raw_dataset does not exist; boot the T4 image (init-zpool creates it) first"
  [[ $(dataset_value mounted "$raw_dataset") == yes ]] ||
    die "$raw_dataset is not mounted"
  [[ $(dataset_value mountpoint "$raw_dataset") == "$raw_root" ]] ||
    die "$raw_dataset mountpoint is not $raw_root"
  is_mountpoint "$raw_root" ||
    die "$raw_root is not a mountpoint; refusing to copy onto the root filesystem"
  install -d -m 0700 -- "$state_root"
  local available used needed=0 key
  available=$("$zfs_bin" get -H -p -o value available "$pool" 2>/dev/null) ||
    die "cannot read the pool's available space"
  for key in "${raw_merge_order[@]}"; do
    dataset_exists "$(legacy_dataset "$key")" || continue
    used=$("$zfs_bin" list -H -p -o used "$(legacy_dataset "$key")" 2>/dev/null) || used=0
    needed=$((needed + used))
  done
  ((available >= needed)) ||
    die "the raw groups need ${needed} bytes and the pool has ${available}; the copy needs room for every source and its target"
}

take_snapshot() {
  if ((${fixture:-0} == 1)); then
    return 0
  fi
  local name="$raw_dataset@$snapshot"
  if "$zfs_bin" list -H -o name -t snapshot "$name" >/dev/null 2>&1; then
    say "reusing the migration snapshot $name"
  else
    "$zfs_bin" snapshot -r "$name" || die "could not snapshot $name"
    say "took the migration snapshot $name"
  fi
}

mount_legacy() { # key
  local dataset
  dataset=$(legacy_dataset "$1")
  if [[ $(dataset_value mounted "$dataset") == yes ]]; then
    return 0
  fi
  "$zfs_bin" mount "$dataset" || die "could not mount $dataset"
}

unmount_legacy() { # key
  local dataset
  dataset=$(legacy_dataset "$1")
  "$zfs_bin" unmount "$dataset" || die "could not unmount $dataset; stop its writers and retry"
}

move_staging() { # key
  local key=$1 target staging
  target=$(target_path "$key")
  staging=$(staging_path "$key")
  ensure_target "$key"
  if ! dir_empty "$target"; then
    # A previous run moved part of the tree before it stopped; the entries are
    # the same bytes because the source snapshot has not changed.
    say "$key: resuming a partial move into $target"
  fi
  if [[ -d $staging ]] && ! dir_empty "$staging"; then
    if dir_empty "$target"; then
      # First move: the staging area and the target are in the same dataset, so
      # every top-level entry is a rename, not a second copy.
      find "$staging" -mindepth 1 -maxdepth 1 -exec mv -t "$target" -- {} + ||
        die "could not move the staged entries into $target"
    else
      # A resumed move or a reapply after rollback: merge the same snapshot over
      # what is already there. Copying instead of `mv` is what keeps an existing
      # directory from being nested inside its own copy.
      cp -a -- "$staging"/. "$target"/ ||
        die "could not merge the staged entries into $target"
    fi
  fi
  rm -rf -- "$staging"
}

apply_one() { # key
  local key=$1 dataset target source staging started
  dataset=$(legacy_dataset "$key")
  target=$(target_path "$key")
  staging=$(staging_path "$key")
  started=$(started_for "$key")
  source=$(source_path "$key")

  if ((${fixture:-0} == 1)) && [[ ! -e $source ]]; then
    ensure_target "$key"
    say "$key: already a directory inside $raw_dataset"
    return 0
  fi
  if ((${fixture:-0} == 1)) && ! dir_empty "$target" &&
    [[ ! -f $started ]] && [[ ! -f $(done_for "$key") ]]; then
    die "$key: both $target and $source hold data; move one aside first"
  fi

  if ((${fixture:-0} == 0)); then
    if ! dataset_exists "$dataset" || [[ $(dataset_value canmount "$dataset") == off ]]; then
      # An interrupted run may have stopped after turning the dataset off and
      # before moving the staged tree; finish that move rather than losing it.
      move_staging "$key"
      rm -f -- "$started"
      say "$key: already a directory inside $raw_dataset"
      return 0
    fi
    mount_legacy "$key"
    # Unmount once to see the directory the child dataset has been hiding: a
    # target that already holds data and no marker from an interrupted run is a
    # human decision, not something this script overwrites.
    unmount_legacy "$key"
    if ! dir_empty "$target" && [[ ! -f $started ]] && [[ ! -f $(done_for "$key") ]]; then
      "$zfs_bin" mount "$dataset" || true
      die "$key: both $target and $dataset hold data; move one aside first"
    fi
    mount_legacy "$key"
  fi

  [[ -d $source ]] || die "$key: source $source is missing"
  install -d -m 0700 -- "$(dirname -- "$staging")" "$staging"
  : >"$started"
  copy_tree "$source" "$staging"
  verify_tree "$source" "$staging" "$key"

  if ((${fixture:-0} == 0)); then
    unmount_legacy "$key"
    "$zfs_bin" set canmount=off "$dataset" ||
      die "could not set canmount=off on $dataset"
  fi

  move_staging "$key"
  rm -f -- "$started"
  printf 'merged %s at %s\n' "$key" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$(done_for "$key")"
  if ((${fixture:-0} == 1)); then
    rm -rf -- "$source"
  fi
  say "$key: merged into $raw_root/$(group_name "$key")"
}

apply_layout() {
  local key path quota project bytes
  for key in "${raw_merge_order[@]}"; do
    path=$(target_path "$key")
    install -d -m "$(dataset_mode_for "$key")" -- "$path"
    if ((${fixture:-0} == 0)) && ((EUID == 0)); then
      chown "$(dataset_owner_for "$key")" -- "$path"
      chmod "$(dataset_mode_for "$key")" -- "$path"
      local acl default_acl
      acl=$(dataset_acl_for "$key")
      default_acl=$(dataset_acl_default_for "$key")
      if [[ -n $acl ]]; then
        setfacl -R -m "$acl" -- "$path"
        setfacl -R -m "$default_acl" -- "$path"
      fi
      quota=$(project_quota_for "$path")
      if [[ -n $quota ]]; then
        project=$(project_id_for "$path")
        [[ -n $project ]] || die "no project id for $path"
        bytes=$(quota_bytes "$quota") || die "invalid project quota for $path: $quota"
        "$zfs_bin" project -p "$project" -r -s "$path" ||
          die "could not assign project $project to $path"
        "$zfs_bin" set "projectquota@$project=$bytes" "$(dataset_root_name "$key")" ||
          die "could not set the project quota for $path"
      fi
    fi
  done
}

quota_bytes() { # 50G
  local value=$1 number unit
  [[ $value =~ ^([0-9]+)([KMGT])$ ]] || return 1
  number=${BASH_REMATCH[1]}
  unit=${BASH_REMATCH[2]}
  ((number > 0 && number <= 1024 * 1024)) || return 1
  case $unit in
    K) number=$((number * 1024)) ;;
    M) number=$((number * 1024 ** 2)) ;;
    G) number=$((number * 1024 ** 3)) ;;
    T) number=$((number * 1024 ** 4)) ;;
  esac
  printf '%s\n' "$number"
}

apply() {
  require_stopped
  preflight
  take_snapshot
  local key
  while IFS= read -r key; do
    apply_one "$key"
  done < <(merge_order)
  apply_layout
  say "migrate-raw-root: forward move complete; run --verify, then restart the writers"
}

verify() {
  local key target source bad=0
  if ((${fixture:-0} == 0)); then
    dataset_exists "$raw_dataset" || {
      say "$raw_dataset does not exist"
      bad=1
    }
    [[ $(dataset_value mounted "$raw_dataset") == yes ]] ||
      {
        say "$raw_dataset is not mounted"
        bad=1
      }
    [[ $(dataset_value mountpoint "$raw_dataset") == "$raw_root" ]] ||
      {
        say "$raw_dataset mountpoint is not $raw_root"
        bad=1
      }
    is_mountpoint "$raw_root" || {
      say "$raw_root is not a mountpoint"
      bad=1
    }
  fi
  while IFS= read -r key; do
    target=$(target_path "$key")
    [[ -d $target ]] || {
      say "$key: $target is missing"
      bad=1
    }
    if ((${fixture:-0} == 1)); then
      source=$(source_path "$key")
      [[ ! -e $source ]] || {
        say "$key: legacy source $source is still present"
        bad=1
      }
    else
      if dataset_exists "$(legacy_dataset "$key")" &&
        [[ $(dataset_value canmount "$(legacy_dataset "$key")") != off ]]; then
        say "$key: $(legacy_dataset "$key") is still canmount=$(dataset_value canmount "$(legacy_dataset "$key")")"
        bad=1
      fi
    fi
    if [[ $bad == 0 ]]; then
      say "$key: ok ($target)"
    fi
  done < <(merge_order)
  ((bad == 0)) || exit 1
  say "migrate-raw-root: every raw group is a directory inside $raw_dataset"
}

rollback() {
  require_stopped
  local key dataset target
  if ((${fixture:-0} == 1)); then
    while IFS= read -r key; do
      target=$(target_path "$key")
      source=$(source_path "$key")
      [[ -d $target ]] || continue
      install -d -m "$(dataset_mode_for "$key")" -- "$source"
      if ! dir_empty "$target"; then
        find "$target" -mindepth 1 -maxdepth 1 -exec mv -t "$source" -- {} + ||
          die "could not move $key back to $source"
      fi
    done < <(merge_order | tac)
    say "migrate-raw-root: fixture rollback complete"
    return 0
  fi
  while IFS= read -r key; do
    dataset=$(legacy_dataset "$key")
    dataset_exists "$dataset" || continue
    "$zfs_bin" set canmount=on "$dataset" || die "could not enable $dataset"
    if [[ $(dataset_value mounted "$dataset") != yes ]]; then
      "$zfs_bin" mount "$dataset" || die "could not mount $dataset"
    fi
    say "$key: $dataset is mounted again; the merged directory is shadowed"
  done < <(merge_order | tac)
  say "migrate-raw-root: rollback complete; stop and restart the writers"
}

plan() {
  local key source target size
  say "plan: merge the raw groups into $raw_dataset at $raw_root, smallest first"
  while IFS= read -r key; do
    source=$(source_path "$key")
    target=$(target_path "$key")
    if ((${fixture:-0} == 1)); then
      size=$(du -sb "$(source_path "$key")" 2>/dev/null | cut -f1) || size=0
    else
      if dataset_exists "$(legacy_dataset "$key")"; then
        size=$("$zfs_bin" list -H -p -o used "$(legacy_dataset "$key")" 2>/dev/null) || size=0
      else
        size=0
      fi
    fi
    printf '  %s\t%s bytes\t%s -> %s\n' "$key" "${size:-0}" "$source" "$target"
  done < <(merge_order)
  say "no dataset is destroyed; each legacy dataset is left canmount=off for rollback"
}

case ${1:-} in
  --apply) apply ;;
  --verify) verify ;;
  --rollback) rollback ;;
  --plan | --dry-run | '') plan ;;
  -h | --help)
    printf 'usage: %s [--apply|--verify|--rollback|--plan]\n' "${0##*/}"
    ;;
  *)
    die "unknown argument: $1"
    ;;
esac
