#!/usr/bin/env bash
# shellcheck disable=SC2154  # the table and its helpers come from storage-layout.sh
# Create the single-vdev pool on first boot, or import it afterwards, then make
# every dataset in the storage table present at its mountpoint.
#
# The pool deliberately keeps cachefile=none: the encrypted device name is
# stable and a stale cache would point at a device that no longer exists.
#
#   init-zpool              create or reconcile the pool and its datasets
#   init-zpool --print-plan print "<dataset> <mountpoint>" per dataset, no side effects
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$here/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

readonly device=${ZPOOL_DEVICE:-/dev/mapper/data}

if [[ ${1:-} == --print-plan ]]; then
  for key in "${dataset_roots[@]}"; do
    printf '%s %s\n' "$(dataset_name "$key")" "$(dataset_root_mountpoint "$key")"
  done
  exit 0
fi
[[ -z ${1:-} ]] || {
  echo "usage: init-zpool [--print-plan]" >&2
  exit 2
}

if [[ ! -e $device ]]; then
  echo "init-zpool: $device is missing; data LUKS was not opened" >&2
  exit 1
fi

if ! zpool list -H -o name "$pool" >/dev/null 2>&1; then
  # A device with a ZFS label already holds a pool: import it. Creating over it
  # would either fail confusingly or, with a damaged label, produce an empty
  # pool that looks like data loss.
  if blkid -o value -s TYPE "$device" 2>/dev/null | grep -q zfs_member; then
    zpool import -d /dev/mapper "$pool" || {
      echo "init-zpool: $device holds a pool that will not import; refusing to create" >&2
      exit 1
    }
  else
    zpool create -o cachefile=none -o ashift=12 \
      -O mountpoint=none -O canmount=off \
      -O compression=zstd -O atime=off -O xattr=sa -O acltype=posixacl \
      -O aclmode="$dataset_acl_mode" \
      "$pool" "$device"
  fi
fi

zpool set cachefile=none "$pool"
# Both paths converge here: a freshly created pool inherits it from the create
# above, a pool imported from disk does not. Children inherit either way.
zfs set "aclmode=$dataset_acl_mode" "$pool"

# Parents of state datasets that are plain directories: a cache or a version
# history is rebuilt, not restored, so it gets no dataset and no snapshot.
install -d -m 0755 /var/srv "${state_parents[@]}"

# A namespace parent has no mountpoint of its own. A parent that is also a
# dataset root is skipped here and created by the loop below, so the real
# `state` dataset is never made a namespace first.
for parent in "${dataset_parents[@]}"; do
  if printf '%s\n' "${dataset_roots[@]}" | grep -qx -- "$parent"; then
    continue
  fi
  if ! zfs list -H -o name "$pool/$parent" >/dev/null 2>&1; then
    zfs create -o mountpoint=none -o canmount=off "$pool/$parent"
  fi
done

# The roots only: a raw group is a directory inside `tank/raw`, and the legacy
# per-group datasets are not created (or re-enabled) any more. A legacy dataset
# that already exists keeps its own canmount until the T4 migration turns it off.
for key in "${dataset_roots[@]}"; do
  dataset=$(dataset_name "$key")
  mountpoint=$(dataset_root_mountpoint "$key")
  if ! zfs list -H -o name "$dataset" >/dev/null 2>&1; then
    if [[ $key == cache ]]; then
      # Cache holds content-addressed blobs whose last access drives
      # systemd-tmpfiles cleanup; the pool root is created with atime=off, so
      # turn access-time tracking back on for this dataset.
      zfs create -o canmount=on -o mountpoint="$mountpoint" -o atime=on "$dataset"
    else
      zfs create -o canmount=on -o mountpoint="$mountpoint" "$dataset"
    fi
  else
    zfs set canmount=on "$dataset"
    zfs set mountpoint="$mountpoint" "$dataset"
  fi
  if [[ $key == cache ]]; then
    # Re-assert on an imported pool too, before the mount serves blob reads.
    zfs set atime=on "$dataset"
  fi
  zfs mount "$dataset" 2>/dev/null || true
  # An unmounted dataset leaves an empty directory on the root filesystem; give
  # it the application's ownership only when the dataset really is mounted under
  # it, so nothing here can carry a permission onto the wrong tree.
  if mountpoint -q "$mountpoint"; then
    # A core dataset belongs to uid 1000: it is what lets a restored tree be
    # written without a manual chown. Restic still reads as root. The mode is
    # 0750 so an unprivileged account cannot read it, and the raw root is
    # root:root 0700 so the whole /srv tree needs sudo on the host.
    chown "$(dataset_owner_for "$key")" "$mountpoint"
    chmod "$(dataset_mode_for "$key")" "$mountpoint"
    # Only now, and never before: chmod re-derives the ACL mask, so a grant
    # applied above it would survive as an entry with no effect. `set -e` is on,
    # so a failure here stops the boot rather than leaving a tree a consumer
    # cannot use while everything still looks healthy.
    if acl=$(dataset_acl_for "$key") && [[ -n $acl ]]; then
      def=$(dataset_acl_default_for "$key")
      [[ -n $def ]] || {
        echo "init-zpool: no default ACL for $key" >&2
        exit 1
      }
      setfacl -R -P -m "$acl" -d -m "$def" -- "$mountpoint"
    fi
    # A dataset with a quota in the table gets it at first boot; the applier
    # re-asserts it at every deploy.
    if [[ -n ${dataset_quota[$key]:-} ]]; then
      zfs set "quota=${dataset_quota[$key]}" "$dataset"
    fi
  else
    echo "init-zpool: $dataset is not mounted at $mountpoint" >&2
    exit 1
  fi
done

# The raw groups are directories inside the one raw dataset now. Give each the
# ownership, mode and ACL its table row declares, whether it is the legacy
# dataset's mounted root before the T4 migration or a directory after it. A
# project quota is stamped on the directory only when the raw root is what is
# mounted; a legacy dataset keeps the dataset quota it already carries.
for key in "${raw_merge_order[@]}"; do
  path=$(mountpoint_for "$key")
  install -d -m "$(dataset_mode_for "$key")" -- "$path"
  chown "$(dataset_owner_for "$key")" -- "$path"
  chmod "$(dataset_mode_for "$key")" -- "$path"
  if acl=$(dataset_acl_for "$key") && [[ -n $acl ]]; then
    def=$(dataset_acl_default_for "$key")
    [[ -n $def ]] || {
      echo "init-zpool: no default ACL for $key" >&2
      exit 1
    }
    setfacl -R -P -m "$acl" -d -m "$def" -- "$path"
  fi
  if quota=$(project_quota_for "$path") && [[ -n $quota ]] && ! mountpoint -q "$path"; then
    project=$(project_id_for "$path")
    [[ -n $project ]] || {
      echo "init-zpool: no project id for $path" >&2
      exit 1
    }
    zfs project -p "$project" -r -s "$path"
    zfs set "projectquota@$project=$quota" "$(dataset_root_name "$key")"
  fi
done

# The state services are directories inside the state dataset, not datasets of
# their own (SDLC #1380 T3). Create only the ones that are not a dataset root;
# the state root is mounted by the loop above, so these land on it.
for key in "${dataset_order[@]}"; do
  [[ $(dataset_root_for "$key") != "$key" ]] || continue
  mountpoint=$(mountpoint_for "$key")
  install -d -m "$(dataset_mode_for "$key")" -- "$mountpoint"
  chown "$(dataset_owner_for "$key")" "$mountpoint"
done

# Per-path ACL overrides run after the dataset and raw-group loops: the
# assistant's writable children take rwX even though the parent file plane is
# read-only, and the owner keeps read on the assistant state.
for path in "${!path_acl[@]}"; do
  [[ -e $path ]] || continue
  if acl=$(path_acl_for "$path") && [[ -n $acl ]]; then
    def=$(path_acl_default_for "$path")
    [[ -n $def ]] || {
      echo "init-zpool: no default ACL for $path" >&2
      exit 1
    }
    setfacl -R -P -m "$acl" -d -m "$def" -- "$path"
  fi
done

# tmpfiles runs before the pool in the boot transaction, so a directory it
# creates inside /var/lib/state would be hidden by the state dataset's mount.
# Re-create the plain directories after the mount instead.
if ((${#state_plain_dirs[@]})); then
  install -d -m 0750 -- "${state_plain_dirs[@]}"
  chown "$dataset_root_owner_default" "${state_plain_dirs[@]}"
fi

echo "init-zpool: $pool is present with ${#dataset_roots[@]} datasets and ${#units[@]} restore units"
