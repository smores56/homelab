#!/usr/bin/env bash
# The restore point an application image update is allowed to make (SDLC #1282).
#
# Every application Quadlet runs a floating reference with `AutoUpdate=registry`,
# so the host follows its row without a commit here: an upstream reference
# through Zot, or a built image's published `:latest`. What makes that safe is
# this run, which happens first: one snapshot of every `state/*` dataset,
# held and kept for three nights, and a record of the reference and digest each
# container was running before the update. A bad migration is then `zfs rollback`
# plus starting the recorded image, in seconds, instead of the restore drill the
# backup plane needs (units/server/runbook.md, "Roll back an app update").
#
# `raw/*` is outside the snapshot on purpose: those datasets are the files the
# system exists to serve, an application image cannot rewrite them, and a nightly
# snapshot of the photo library is a second copy with no use.
#
# Nightly and non-persistent: a host that was off is not owed an update, and a
# missed snapshot must never fire during a restore drill.
set -euo pipefail

zfs_bin=${ZFS_BIN:-zfs}
podman_bin=${PODMAN_BIN:-podman}
# The state root dataset init-zpool mounts at /var/lib/state
# (units/boot-helper/src/homelab/boot_helper/storage.py): every state service is a
# directory in it, so `-r` is one point in time across all of them.
state_dataset=${STATE_DATASET:-tank/state}
hold=${SNAPSHOT_HOLD:-autoupdate}
keep=${SNAPSHOT_KEEP:-3}
record_dir=${APP_UPDATE_RECORD_DIR:-/var/lib/homelab/app-update}
# A test fixes the stamp; the unit takes today's date in the host's own zone,
# which is the zone the timer's calendar is written in.
stamp=${SNAPSHOT_DATE:-$(date +%Y%m%d)}
prefix=preupdate
root_snapshot=$state_dataset@$prefix-$stamp

die() {
  printf 'state-snapshot: %s\n' "$*" >&2
  exit 1
}

list_snapshots() {
  "$zfs_bin" list -H -o name -t snapshot -r "$state_dataset" 2>/dev/null || true
}

# 1. The point in time. `-r` on the parent is the snapshot the runbook restores
#    from, and it fails loudly when the namespace dataset is missing rather than
#    snapshotting part of the tree. A second run on the same night reuses the
#    snapshot the first one took: the timer is daily, but an operator retrying a
#    failed update must not be the one case that cannot.
"$zfs_bin" list -H -o name "$state_dataset" >/dev/null 2>&1 ||
  die "$state_dataset is not a dataset; the state tree cannot be snapshotted"
snapshots=$(list_snapshots)
if grep -qxF "$root_snapshot" <<<"$snapshots"; then
  printf 'state-snapshot: %s is already the restore point; keeping it\n' "$stamp" >&2
else
  "$zfs_bin" snapshot -r "$root_snapshot"
  snapshots=$(list_snapshots)
  # 2. Hold what this run created. The hold is the reason beside the pin a
  #    restore point keeps: it is what a mistaken `zfs destroy` or a second prune
  #    job has to work through, and the release below is the only thing that
  #    drops it.
  while IFS= read -r snapshot; do
    [[ -n $snapshot ]] || continue
    "$zfs_bin" hold "$hold" "$snapshot" || die "cannot hold $snapshot"
  done < <(grep -E "@$prefix-$stamp\$" <<<"$snapshots" | sort)
fi

# 3. Release and destroy everything older than the last `keep` nights. The dates
#    are the unit of retention, not the snapshots: one night is one snapshot per
#    dataset, so keeping the newest N dates keeps whole nights. Only this script's
#    own name is matched, so a `pre-tank` snapshot or a Restic one is never seen.
mapfile -t dates < <(sed -n "s/.*@$prefix-//p" <<<"$snapshots" | sort -u)
if ((${#dates[@]} > keep)); then
  drop=$(printf '%s\n' "${dates[@]:0:${#dates[@]}-keep}")
  while IFS= read -r snapshot; do
    [[ -n $snapshot ]] || continue
    grep -qxF "${snapshot##*@"$prefix"-}" <<<"$drop" || continue
    # Release before destroy: ZFS refuses to destroy a held snapshot, and an
    # unreleased one is what the next prune would report instead of freeing space.
    "$zfs_bin" release "$hold" "$snapshot"
    "$zfs_bin" destroy "$snapshot"
  done < <(grep -E "@$prefix-" <<<"$snapshots" | sort)
fi

# 4. What ran, before anything moves. The reference is what the Quadlet names and
#    the digest is what that reference resolved to on this host: the two together
#    are the rollback target once `:latest` has moved past it.
install -d -m 0700 "$record_dir"
record=$record_dir/$stamp.tsv
printf '# name\timage\tdigest\n' >"$record.tmp"
"$podman_bin" ps -a --format '{{.Names}} {{.Image}}' |
  while read -r name ref; do
    [[ -n $name ]] || continue
    digest=$("$podman_bin" image inspect --format '{{.Digest}}' "$ref" 2>/dev/null) || digest=unknown
    printf '%s\t%s\t%s\n' "$name" "$ref" "$digest"
  done >>"$record.tmp"
mv -f "$record.tmp" "$record"

# 5. The update itself. A failure exits non-zero into the unit's `OnFailure=`
#    page, and the snapshot taken above stays: the night that broke something is
#    exactly the one that must not be pruned.
"$podman_bin" auto-update
