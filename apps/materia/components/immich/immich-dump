#!/usr/bin/env bash
# Dump the Immich database into the photos recovery group, so the physical
# cluster and a logical restore point sit in the same snapshot.
#
# The dump is written to a temporary name and renamed, exactly as the legacy job
# did: a failed dump leaves yesterday's file in place instead of truncating it.
# Retention is Restic's history, not this job's; the file name is stable.
set -euo pipefail
# The dump file is root-only whatever umask the hook runs under.
umask 077

container=${IMMICH_PG_CONTAINER:-immich-postgres}
out_dir=${IMMICH_DUMP_DIR:-/var/lib/state/immich/dumps}
podman_bin=${PODMAN_BIN:-podman}

state_root=/var/lib/state
# The whole state root is one dataset (SDLC #1380), and immich/dumps is an
# ordinary directory inside it: a dump written while the pool is not mounted
# would land on the root filesystem, so the root's own mount is the proof.
if ! mountpoint -q "$state_root"; then
  echo "immich-dump: $state_root is not a mounted dataset; refusing to write the dump to the root filesystem" >&2
  exit 1
fi
if [[ ! -d $state_root/immich/postgres ]] || [[ ! -d $state_root/immich/dumps ]]; then
  echo "immich-dump: the immich postgres or dumps directory is missing under $state_root" >&2
  exit 1
fi
if ! "$podman_bin" container exists "$container"; then
  echo "immich-dump: container $container does not exist" >&2
  exit 1
fi

install -d -m 0700 "$out_dir"
final=$out_dir/immich.dump
# Both local backends fire this hook in the same wall-clock slot, so the pair
# races for one lock: the winner dumps, the loser waits and reuses the file the
# winner renames into place. The lock lives beside the dump (root-only, inside
# the mounted dataset) because the sibling it coordinates with reads that same
# dataset; /run would not be shared with a restore.
lock=$out_dir/immich.dump.lock
# A waiter may wait as long as the winner's own pg_dump deadline (1740 s): past
# that the sibling has failed, and a second dump would only overrun the unit.
# This leaves the unit's TimeoutStartSec=1800 s room to report the timeout.
lock_wait=${IMMICH_DUMP_LOCK_WAIT:-1740}
# The instant this run started waiting. A file whose mtime is at or after it was
# written by a sibling that finished while we waited; an older one is yesterday's
# dump and must not be reported as fresh.
wait_started=$(date +%s)
# The inherited descriptor holds the lock until this script exits; it is kept
# open across the rename below on purpose (see there).
exec {lock_fd}>"$lock"
if ! flock --exclusive --timeout "$lock_wait" "$lock_fd"; then
  echo "immich-dump: timed out after ${lock_wait}s waiting for the lock on $final; not dumping" >&2
  exit 1
fi
if [[ -e $final ]] && (($(stat -c %Y -- "$final") >= wait_started)); then
  echo "immich-dump: reusing $final written while this run waited"
  exit 0
fi
# Stage under a temporary name and rename only after validation: a failed
# attempt leaves yesterday's dump in place.
tmp=$(mktemp --tmpdir="$out_dir" immich.dump.XXXXXX)
trap 'rm -f "$tmp"' EXIT

# Per-attempt deadline; the unit's TimeoutStartSec is the outer bound.
if ! timeout 1740 "$podman_bin" exec "$container" \
  pg_dump -Fc --no-owner -U immich immich >"$tmp"; then
  echo "immich-dump: pg_dump failed; $final is unchanged" >&2
  exit 1
fi
# An empty or non-custom-format file is a failure, not a restore point.
if ! head -c 5 "$tmp" | grep -q PGDMP; then
  echo "immich-dump: pg_dump output is not a custom-format archive" >&2
  exit 1
fi
mv -f "$tmp" "$final"
# The lock is still held here: mv is atomic, so a waiter that acquires the lock
# after this rename sees the finished file and reuses it. Releasing it earlier
# would let that waiter test the previous file's mtime and start a second dump.
trap - EXIT
echo "immich-dump: wrote $final ($(stat -c %s "$final") bytes)"
