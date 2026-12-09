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
# Two backends can fire this hook in the same minute, so each invocation stages
# under its own name: a shared one let one run's rename or EXIT trap delete the
# file the other was still validating.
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
trap - EXIT
echo "immich-dump: wrote $final ($(stat -c %s "$final") bytes)"
