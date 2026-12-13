#!/usr/bin/env bash
# shellcheck disable=SC2016,SC2034,SC2154  # the storage table's values and the source text the sections quote are literal
# Static checks for the server image, its Ignition template, its Quadlets and its
# SOPS layout. No registry, no cosign key and no operator secret is required.
#
#   hosts/server/check.sh
#
# This file is the driver and the only entry point: it derives the repository
# root, sources the storage table and the pins every section reads, defines the
# `ok`/`FAIL` helpers, sources each `check/` section in the order below and
# exits on their verdict. An assertion lives in the section that owns it --
# image and Containerfile in image.sh, the sudo and access surface in access.sh,
# the secrets layout in secrets.sh, the egress policy in agent-egress.sh and the
# deploy plane in deploy.sh -- and this file holds only the verdict.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
# The storage table is the only list of datasets: a volume is a dataset iff its
# mountpoint is in the table, and the readiness instance is derived from it.
# shellcheck source=/dev/null
source "$repo/hosts/server/scripts/storage-layout.sh"
# shellcheck source=/dev/null
source "$repo/infra/lib/shell/payload.bash"
declare -A mount_to_instance=()
for _key in "${dataset_order[@]}"; do
  for _alias in $(mountpoint_aliases "$_key"); do
    mount_to_instance[$_alias]=$(readiness_instance "$_key")
  done
done
unset _key
cd "$repo"
# shellcheck source=../../infra/lib/pins.env disable=SC1091
source infra/lib/pins.env
# The repository this host publishes to is the host's own fact, not a pin.
# shellcheck source=../../infra/lib/hosts.d/server.env disable=SC1091
source infra/lib/hosts.d/server.env

# The boot plane is rendered into the image at build time: the repository
# holds the templates and this host's values, not the unit text. Render the set
# the build would install, once, for every section that reads a unit.
plane_units=$(mktemp -d)
trap 'rm -rf "$plane_units"' EXIT
python3 infra/lib/systemd/render-units.py --facts infra/lib/hosts.d/server.env \
  --templates infra/lib/systemd/units --out "$plane_units"

fail=0
ok() { printf 'ok   %s\n' "$1"; }
bad() {
  printf 'FAIL %s\n' "$1" >&2
  fail=1
}
check() {
  local name=$1
  shift
  if "$@"; then ok "$name"; else bad "$name"; fi
}
has() { grep -rqF -- "$1" "$2"; }
lacks() { ! grep -rqF -- "$1" "$2"; }
# A name one list line is: `lacks` is a substring test, and a type name a host
# also spells as a dataset alias (`immich-media.service` inside
# `zfs-ready@state-immich-media.service`) would read as the unit it is not.
lacks_line() { ! grep -qxF -- "$1" "$2"; }
count() { grep -cF -- "$1" "$2" || true; }
# The runtime extension's payload is the other half of the image's file list
# (SDLC #1234, #1239): a unit or program there is shipped by infra/lib/sysext/stage.sh
# instead of this image, and infra/lib/sysext/prune-image.sh takes the image's copy
# back out. Every section that asks where a name comes from reads the same table,
# and the destination may end in `/` to keep the source's basename, exactly as
# the stager reads it.
sysext_manifest=hosts/server/sysext/payload.tsv
sysext_tmpfiles=hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
probe() {
  local name=$1
  shift
  if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi
}
no_file_exists() { [[ ! -e $1 ]]; }

# shellcheck source=/dev/null
source "$repo/hosts/server/check/image.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/access.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/secrets.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/deploy.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/registry.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/agent-egress.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/agent-opencode.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/assistant-image.sh"
# shellcheck source=/dev/null
source "$repo/hosts/server/check/assistant-server.sh"

# The verdict belongs to the entry point: an assertion in a section sourced
# after the deploy section would print FAIL and still leave the exit status
# zero, because deploy's verdict ran before it. Every section above has run by
# the time these two lines decide the gate.
if ((fail)); then
  echo "server image static checks failed" >&2
  exit 1
fi
echo "server image static checks passed"
