#!/usr/bin/env bash
# Retire the apps account and the two trees it owned (2026-12-07).
#
# The tenant plane is gone. What remained on a host installed before that date
# was the account, the `state/apps` child dataset, the tenant's cache tree and
# the `zfs-ready@state-apps` instance that proved it. `systemd-sysusers` never
# removes an account, so an existing host needs this one-time migration; a fresh
# install has none of it and verifies clean.
#
#   migrate-apps-removal.sh            # plan only, nothing changes
#   migrate-apps-removal.sh --apply    # remove the account and delete both trees
#   migrate-apps-removal.sh --reown    # remove the account, keep the bytes root-owned
#   migrate-apps-removal.sh --verify   # fail unless the account and trees are gone
#
# The script fails closed: a process running as the account, an active user
# manager, a child dataset or a snapshot hold under `state/apps`, a mountpoint
# where a plain directory belongs, or an enabled readiness instance that cannot
# be disabled stops it before anything changes. It never reuses the uid.
#
# The account, dataset, paths and project id are overridable so the migration
# can be exercised against a scratch tree with no pool, account or systemd.
set -euo pipefail

user=${APPS_USER:-apps}
state_dataset=${APPS_STATE_DATASET:-tank/state/apps}
state_mount=${APPS_STATE_MOUNT:-/var/lib/state/apps}
cache_root=${CACHE_ROOT:-/var/lib/cache}
cache_tree=${APPS_CACHE_TREE:-$cache_root/apps}
cache_dataset=${CACHE_DATASET:-tank/cache}
cache_project=${APPS_CACHE_PROJECT:-7002}
sysusers_dir=${SYSUSERS_DIR:-/etc/sysusers.d}
sysusers_unit=$sysusers_dir/smortress-apps.conf
zfs_bin=${ZFS:-zfs}
systemctl_bin=${SYSTEMCTL_BIN:-systemctl}
userdel_bin=${USERDEL:-userdel}
getent_bin=${GETENT:-getent}
allow_active=${MIGRATE_ALLOW_ACTIVE:-0}

apply=0
reown=0
verify=0
for arg in "$@"; do
  case $arg in
    --apply) apply=1 ;;
    --reown) reown=1 ;;
    --verify) verify=1 ;;
    --dry-run | -n) ;;
    -h | --help)
      printf 'usage: %s [--apply|--reown|--verify]\n' "${0##*/}"
      exit 0
      ;;
    *)
      printf 'migrate-apps-removal: unknown argument: %s\n' "$arg" >&2
      exit 2
      ;;
  esac
done
((apply + reown <= 1)) || {
  printf 'migrate-apps-removal: --apply and --reown are mutually exclusive\n' >&2
  exit 2
}

die() {
  printf 'migrate-apps-removal: %s\n' "$*" >&2
  exit 1
}
say() { printf '%s\n' "$*"; }

user_exists() { "$getent_bin" passwd "$user" >/dev/null 2>&1; }
user_uid() { "$getent_bin" passwd "$user" 2>/dev/null | cut -d: -f3; }
dataset_exists() { "$zfs_bin" list -H -o name "$state_dataset" >/dev/null 2>&1; }
cache_dataset_exists() { "$zfs_bin" list -H -o name "$cache_dataset" >/dev/null 2>&1; }
readiness_enabled() {
  command -v "$systemctl_bin" >/dev/null 2>&1 &&
    "$systemctl_bin" is-enabled --quiet zfs-ready@state-apps.service 2>/dev/null
}

# An account with a live process or user manager still names the tree it owns.
require_quiescent() {
  user_exists || return 0
  ((${allow_active:-0} == 1)) && return 0
  local uid
  uid=$(user_uid)
  [[ -n $uid ]] || die "cannot resolve the uid of $user"
  if command -v pgrep >/dev/null 2>&1; then
    if pgrep -u "$uid" >/dev/null 2>&1; then
      die "processes still run as $user; stop user@$uid.service and loginctl disable-linger $user"
    fi
  elif command -v ps >/dev/null 2>&1; then
    if [[ -n $(ps -u "$uid" -o pid= 2>/dev/null) ]]; then
      die "processes still run as $user; stop user@$uid.service and loginctl disable-linger $user"
    fi
  else
    die "neither pgrep nor ps is installed; cannot prove $user is idle"
  fi
  if command -v "$systemctl_bin" >/dev/null 2>&1 &&
    "$systemctl_bin" is-active --quiet "user@$uid.service" 2>/dev/null; then
    die "user@$uid.service is active"
  fi
}

# A child dataset, a snapshot hold, or a mountpoint that is not the dataset
# itself would be destroyed or left behind by a plain `zfs destroy`.
require_dataset_removable() {
  dataset_exists || return 0
  local children holds source
  children=$("$zfs_bin" list -H -o name -r "$state_dataset" | tail -n +2)
  [[ -z $children ]] || die "$state_dataset has child datasets: $children"
  holds=$("$zfs_bin" holds -H -r "$state_dataset" 2>/dev/null || true)
  [[ -z $holds ]] || die "$state_dataset has snapshot holds: $holds"
  if command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$state_mount"; then
    source=$("$zfs_bin" list -H -o name "$state_mount" 2>/dev/null || true)
    [[ $source == "$state_dataset" ]] ||
      die "$state_mount is not $state_dataset (it is ${source:-unknown})"
  fi
}

require_cache_removable() {
  [[ -e $cache_tree ]] || return 0
  if command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$cache_tree"; then
    die "$cache_tree is a mountpoint; unmount it before retiring the tree"
  fi
}

# The old image left the instance enabled in /etc, which bootc does not overlay.
disable_readiness() {
  command -v "$systemctl_bin" >/dev/null 2>&1 || return 0
  "$systemctl_bin" stop zfs-ready@state-apps.service 2>/dev/null || true
  "$systemctl_bin" disable zfs-ready@state-apps.service 2>/dev/null || true
  if readiness_enabled; then
    die "could not disable zfs-ready@state-apps.service"
  fi
  return 0
}

remove_user() {
  user_exists || return 0
  "$userdel_bin" "$user" || die "could not remove the $user account"
  say "removed the $user account"
}

sysusers_present() {
  local path
  if [[ -e $sysusers_unit ]]; then
    printf '%s\n' "$sysusers_unit"
  fi
  shopt -s nullglob
  for path in "$sysusers_unit".bak-*; do
    printf '%s\n' "$path"
  done
  shopt -u nullglob
}

# A sysusers unit recreates the account on the next boot, so removing the
# account alone is not a retirement: the unit and every dated backup of it go
# too, or systemd-sysusers puts the account back at the reboot.
remove_sysusers_unit() {
  local stale=()
  if [[ -e $sysusers_unit ]]; then
    stale+=("$sysusers_unit")
  fi
  shopt -s nullglob
  stale+=("$sysusers_unit".bak-*)
  shopt -u nullglob
  if ((${#stale[@]} == 0)); then
    return 0
  fi
  rm -f -- "${stale[@]}" || die "could not remove $sysusers_unit"
  say "removed $sysusers_unit"
}

# A destroy takes the dataset but leaves its mountpoint as a plain directory.
# Remove that directory only when it is empty: a live mount, a non-directory or
# any entry under it means the path is not the retired dataset's own, so fail
# and keep the bytes rather than deleting what a wrong mount filled in.
remove_state_mountpoint() {
  [[ -e $state_mount || -L $state_mount ]] || return 0
  if [[ ! -d $state_mount || -L $state_mount ]]; then
    die "$state_mount is not a plain directory; refusing to remove it"
  fi
  if command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$state_mount"; then
    die "$state_mount is still a mountpoint"
  fi
  if [[ -n $(find "$state_mount" -mindepth 1 -print -quit 2>/dev/null) ]]; then
    die "$state_mount is not empty; refusing to remove it"
  fi
  rmdir -- "$state_mount" || die "could not remove $state_mount"
  say "removed $state_mount"
}

delete_state_dataset() {
  if dataset_exists; then
    if command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$state_mount"; then
      "$zfs_bin" unmount "$state_dataset" || die "could not unmount $state_dataset"
    fi
    "$zfs_bin" destroy "$state_dataset" || die "could not destroy $state_dataset"
    say "destroyed $state_dataset"
  fi
  remove_state_mountpoint
}

delete_cache_tree() {
  local quota
  if cache_dataset_exists; then
    # A project quota is a user property with no inheritable parent, so
    # `zfs inherit` refuses it as invalid; only an explicit `=none` clears it.
    quota=$("$zfs_bin" get -H -o value "projectquota@$cache_project" "$cache_dataset" 2>/dev/null || true)
    if [[ -n $quota && $quota != '-' ]]; then
      "$zfs_bin" set "projectquota@$cache_project=none" "$cache_dataset" ||
        die "could not clear projectquota@$cache_project on $cache_dataset"
    fi
  fi
  [[ -e $cache_tree ]] || return 0
  rm -rf -- "$cache_tree" || die "could not remove $cache_tree"
  say "removed $cache_tree"
}

# Keep the bytes and hand them to root: the account is gone, and no other live
# account may inherit its id or its access.
reown_state_dataset() {
  dataset_exists || return 0
  if command -v mountpoint >/dev/null 2>&1 && ! mountpoint -q "$state_mount"; then
    "$zfs_bin" mount "$state_dataset" || die "could not mount $state_dataset"
  fi
  chown -R root:root -- "$state_mount" || die "could not re-own $state_mount"
  chmod 0700 -- "$state_mount" || die "could not set the mode on $state_mount"
  say "re-owned $state_mount to root"
}

reown_cache_tree() {
  [[ -e $cache_tree ]] || return 0
  chown -R root:root -- "$cache_tree" || die "could not re-own $cache_tree"
  say "re-owned $cache_tree to root"
}

verify_absence() {
  local bad=0 path
  if user_exists; then
    say "$user still exists"
    bad=1
  fi
  while IFS= read -r path; do
    say "$path still exists"
    bad=1
  done < <(sysusers_present)
  if readiness_enabled; then
    say "zfs-ready@state-apps.service is still enabled"
    bad=1
  fi
  if dataset_exists; then
    say "$state_dataset still exists"
    bad=1
  fi
  if [[ -e $state_mount || -L $state_mount ]]; then
    say "$state_mount still exists"
    bad=1
  fi
  if [[ -e $cache_tree ]]; then
    say "$cache_tree still exists"
    bad=1
  fi
  ((bad == 0)) || die "the apps retirement is incomplete"
  say "migrate-apps-removal: verify passed"
}

verify_reown() {
  local bad=0 path
  if user_exists; then
    say "$user still exists"
    bad=1
  fi
  while IFS= read -r path; do
    say "$path still exists"
    bad=1
  done < <(sysusers_present)
  if readiness_enabled; then
    say "zfs-ready@state-apps.service is still enabled"
    bad=1
  fi
  if dataset_exists; then
    if [[ ! -d $state_mount ]]; then
      say "$state_mount is missing"
      bad=1
    else
      if [[ $(stat -c %U:%G -- "$state_mount" 2>/dev/null) != root:root ]]; then
        say "$state_mount is not root-owned"
        bad=1
      fi
      if [[ -n $(find "$state_mount" ! -user root ! -group root -print -quit 2>/dev/null) ]]; then
        say "$state_mount still holds files owned by another account"
        bad=1
      fi
    fi
  fi
  if [[ -e $cache_tree ]] &&
    [[ -n $(find "$cache_tree" ! -user root ! -group root -print -quit 2>/dev/null) ]]; then
    say "$cache_tree still holds files owned by another account"
    bad=1
  fi
  ((bad == 0)) || die "the apps re-own is incomplete"
  say "migrate-apps-removal: verify passed"
}

plan() {
  if readiness_enabled; then
    say "plan: disable zfs-ready@state-apps.service"
  fi
  if ((reown)); then
    if dataset_exists; then
      say "plan: keep $state_dataset and re-own $state_mount to root"
    else
      say "plan: $state_dataset is absent"
    fi
    if [[ -e $cache_tree ]]; then
      say "plan: keep $cache_tree and re-own it to root"
    else
      say "plan: $cache_tree is absent"
    fi
  else
    if [[ -e $cache_tree ]]; then
      say "plan: remove $cache_tree and clear projectquota@$cache_project"
    else
      say "plan: $cache_tree is absent"
    fi
    if dataset_exists; then
      say "plan: destroy $state_dataset at $state_mount"
    else
      say "plan: $state_dataset is absent"
    fi
    if [[ -e $state_mount || -L $state_mount ]]; then
      say "plan: remove the $state_mount mountpoint when it is empty"
    fi
  fi
  if user_exists; then
    say "plan: remove the $user account"
  else
    say "plan: the $user account is absent"
  fi
  if [[ -n $(sysusers_present) ]]; then
    say "plan: remove $sysusers_unit and its dated backups"
  else
    say "plan: $sysusers_unit is absent"
  fi
  say "run with --apply to delete, or --reown to keep the bytes"
}

if ((verify)); then
  if ((reown)); then
    verify_reown
  else
    verify_absence
  fi
  exit 0
fi

if ((apply || reown)); then
  require_quiescent
  require_dataset_removable
  require_cache_removable
  disable_readiness
  if ((reown)); then
    reown_state_dataset
    reown_cache_tree
  else
    delete_cache_tree
    delete_state_dataset
  fi
  remove_sysusers_unit
  remove_user
  say "migrate-apps-removal: done; verify with --verify (or --reown --verify)"
  exit 0
fi

plan
