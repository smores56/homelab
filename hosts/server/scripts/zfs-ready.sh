#!/usr/bin/env bash
# shellcheck disable=SC2154  # the table and its helpers come from storage-layout.sh
# Fail unless one childless dataset is actually mounted at its expected
# mountpoint. A directory that merely exists is not proof: it may be the empty
# root-filesystem path an application would write into.
#
#   zfs-ready raw-files
#   zfs-ready state-immich-postgres
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$here/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

instance=${1:-}
key=$(readiness_key "$instance") || {
  echo "usage: zfs-ready <raw|state>-<name> | cache" >&2
  exit 2
}
# This is the mountpoint the check below compares against, and it is never
# re-resolved: a lifecycle root (`cache`) is named by the lifecycle table alone,
# so a second lookup through `mountpoint_for` would fail the unit before the
# mount is ever checked.
mountpoint=$(readiness_mountpoint "$key") || {
  echo "zfs-ready: unknown dataset: $key" >&2
  exit 2
}

# The legacy per-group name is spelled here, not by dataset_name: T4 keeps
# `dataset_name` resolving through `dataset_root`, and the check below needs the
# dataset that actually exists to decide whether the merge has happened.
dataset=$(printf '%s/%s\n' "$pool" "$key")

# T4 merges each raw group into tank/raw. Before the migration the per-group
# dataset is mounted and is the thing to prove; after it the dataset is
# canmount=off and the group is a directory inside the raw root, so the root
# mount is the proof. A legacy dataset that is canmount=on but not mounted is
# still a fault and falls through to the check below.
if [[ $key == raw/* ]]; then
  legacy_canmount=''
  if zfs list -H -o name "$dataset" >/dev/null 2>&1; then
    legacy_canmount=$(zfs get -H -o value canmount "$dataset" 2>/dev/null || true)
  fi
  if [[ -z $legacy_canmount || $legacy_canmount == off ]]; then
    dataset=$(dataset_root_name "$key")
    mountpoint=$(dataset_mount_for "$key")
  fi
fi

if ! zfs list -H -o name "$dataset" >/dev/null 2>&1; then
  echo "zfs-ready: dataset $dataset does not exist" >&2
  exit 1
fi

if [[ $(zfs get -H -o value mounted "$dataset") != yes ]]; then
  echo "zfs-ready: dataset $dataset is not mounted" >&2
  exit 1
fi

if [[ $(zfs get -H -o value mountpoint "$dataset") != "$mountpoint" ]]; then
  echo "zfs-ready: $dataset mountpoint is not $mountpoint" >&2
  exit 1
fi

# /proc/self/mountinfo field 5 is the mount point. Compare it exactly so a
# bind mount or a same-named directory on the root filesystem cannot pass.
if ! awk -v mp="$mountpoint" '$5 == mp { found = 1 } END { exit !found }' "${ZFS_READY_MOUNTINFO:-/proc/self/mountinfo}"; then
  echo "zfs-ready: nothing is mounted at $mountpoint" >&2
  exit 1
fi

echo "zfs-ready: $dataset is mounted at $mountpoint"
