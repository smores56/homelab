#!/usr/bin/env bats
# bats file_tags=core
# The Immich dump lands in the photos unit and completes before the R2 job,
# and the storage table is the only list of datasets.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# hosts/server/tests/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats hosts/server/tests/app-quadlets-datasets.bats
load ../../../tests/helpers
load ../../../tests/helpers-register
load ./app-quadlets-lib

load ./app-quadlets-register-lib
setup_file() { aq_setup_file; }
setup() { aq_setup; }

layout() {
  PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

# 6. The logical Immich dump lands in the photos unit's dump dataset and
#    completes before the daily offsite snapshot.
@test "immich dump writes inside the photos unit" {
  grep -q '/var/lib/state/immich/dumps' apps/materia/components/immich/immich-dump.sh
}

@test "the photos backup service runs the dump hook before its snapshot" {
  for target in ssd hdd r2; do
    service=apps/materia/components/immich/photos-backup-$target.service
    grep -qF 'ExecStartPre=/usr/bin/env /var/lib/materia/scripts/immich-dump.sh' "$service"
    hook=$(grep -nF 'ExecStartPre=/usr/bin/env /var/lib/materia/scripts/immich-dump.sh' "$service" | cut -d: -f1)
    snap=$(grep -nF 'ExecStartPre=/usr/sbin/zfs snapshot tank/raw@resticprofile-photos-' "$service" | cut -d: -f1)
    [[ -n $hook && -n $snap && $hook -lt $snap ]]
    grep -qE '^Requires=.*immich-postgres\.service' "$service"
  done
}

@test "the standalone dump timer still fires before the daily backup window" {
  grep -qxF 'OnCalendar=*-*-* 21:00:00' apps/materia/components/immich/immich-dump.timer
  timer=apps/materia/components/immich/immich-backup@.timer
  grep -qxF 'OnCalendar=daily' "$timer"
  grep -qxF 'Persistent=true' "$timer"
  grep -qxF 'RandomizedDelaySec=900' "$timer"
  grep -qxF 'Unit=%i.service' "$timer"
  for target in ssd hdd r2; do
    grep -qF "Service = \"immich-backup@photos-backup-$target.timer\"" \
      apps/materia/components/immich/MANIFEST.toml
  done
}

@test "immich dump requires its dataset" {
  grep -q 'Requires=.*zfs-ready@raw-photos.service' apps/materia/components/immich/immich-dump.service
}

# 6b. The dump is the whole database, and OPDShelf must not share Immich's
#    bridge; Syncthing must let its entrypoint do the privilege drop.
@test "immich dump is root-only" {
  grep -q '^UMask=0077' apps/materia/components/immich/immich-dump.service
}

@test "opdshelf is a Materia component, not a static Quadlet" {
  assert [ -f apps/materia/components/opdshelf/opdshelf.container ]
  refute [ -e hosts/server/units/quadlet/opdshelf.container ]
  refute [ -e hosts/server/units/quadlet/opdshelf.network ]
}

@test "immich and syncthing are Materia components, not static Quadlets" {
  assert [ -f apps/materia/components/immich/immich-server.container ]
  assert [ -f apps/materia/components/syncthing/syncthing.container ]
  refute [ -e hosts/server/units/quadlet/immich-server.container ]
  refute [ -e hosts/server/units/quadlet/syncthing.container ]
  refute [ -e hosts/server/units/systemd/syncthing-gui-proxy.service ]
}

@test "syncthing lets its entrypoint drop privileges" {
  ! grep -q '^User=' apps/materia/components/syncthing/syncthing.container
}

# 7. The storage table is the only list: the pool and the readiness check read
#    it rather than restating dataset names, and a dataset root belongs to the uid
#    the applications run as, which is what lets a restored tree be written
#    without a manual chown.
@test "the pool and readiness commands read the storage table" {
  test -f units/tooling/src/homelab/tooling/storage_zfs.py
  grep -q 'StorageTable.from_env()' units/tooling/src/homelab/tooling/storage_zfs.py &&
    grep -q 'from .storage import' units/tooling/src/homelab/tooling/storage_zfs.py &&
    grep -q 'units/tooling/src/ /usr/lib/homelab/tooling-src/' hosts/server/Containerfile
}

@test "the pool unit takes each dataset root owner from the table" {
  grep -q 'table.dataset_owner_for(key)' units/tooling/src/homelab/tooling/storage_zfs.py
}

# Quadlet drops an empty Exec argument, so valkey's `--save ""` must stay inside
# a shell command or the container refuses to start on the host only.
@test "valkey disables snapshots through a shell wrapper" {
  grep -q "Exec=/bin/sh -c 'exec valkey-server" apps/materia/components/immich/immich-valkey.container &&
    grep -qF -- '--save ""' apps/materia/components/immich/immich-valkey.container
}

@test "valkey keeps its AOF in the dataset root" {
  grep -q -- '--dir /data --appendonly yes' apps/materia/components/immich/immich-valkey.container
}

# The readiness instances the image has to enable and the generated backup
# services have to wait for. The shell suite read this list off init-zpool's plan; the plan is
# printed from the storage table, so the table answers the same. T4 probes each
# raw group rather than the raw root, because zfs-ready maps the group's
# instance onto the merged `tank/raw` and the root's own instance is never used.
instances=$( (
  for key in $(layout array dataset_roots); do
    if [[ $key == raw ]]; then
      for group in $(layout array dataset_order); do
        [[ $group == raw/* ]] && layout readiness_instance "$group"
      done
    else
      layout readiness_instance "$key"
    fi
  done
) | sort -u)

image_enables_readiness_instance() { # instance
  grep -q "zfs-ready@$1.service" hosts/server/Containerfile
}

backup_service_waits_for_readiness_instance() { # service instance
  grep -qE "^Requires=.*zfs-ready@$2\.service" "$1"
}

for _instance in $instances; do
  registered "image enables zfs-ready@$_instance" image_enables_readiness_instance "$_instance"
done
unset _instance
for _service in apps/materia/components/*/*-backup-*.service; do
  while IFS= read -r _instance; do
    _instance=${_instance#zfs-ready@}
    _instance=${_instance%.service}
    registered "$(basename "$_service") requires zfs-ready@$_instance" \
      backup_service_waits_for_readiness_instance "$_service" "$_instance"
  done < <(grep -oE 'zfs-ready@[A-Za-z0-9_-]+\.service' "$_service" | sort -u)
done
unset _service _instance

# Derived media is rebuildable, so it lives in its own unrestored dataset and
# never in the raw snapshot. The raw tree sits exactly where the storage
# template expects the library directory, so every original keeps its path.
@test "immich keeps derived media on the cache root and out of the raw library" {
  grep -q '^Environment=IMMICH_MEDIA_LOCATION=/data$' apps/materia/components/immich/immich-server.container &&
    grep -q '^Volume=/var/lib/cache/immich/media:/data:z$' apps/materia/components/immich/immich-server.container &&
    grep -q '^Volume=/srv/photos:/data/library:z$' apps/materia/components/immich/immich-server.container &&
    grep -q '^Requires=.*zfs-ready@cache.service' apps/materia/components/immich/immich-server.container
}
