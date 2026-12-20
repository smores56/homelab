#!/usr/bin/env bash
# The digest of everything a host's extension is built from (SDLC #1265).
#
#   units/hosts/laptop/state/sysext/payload-inputs.sh --host laptop
#
# The publish publishes this beside the resolved package set, in the same
# one-line `nevra` asset, so the next run can tell "nothing changed" from "the
# set did not move but a row, a recipe fix or the host facts did". Without it a
# change that reaches only the extension would compare equal to the published
# set and never ship: the image carries the extension's files, not its rows.
#
# What is in it, and why each is an input to the DDI:
#
#   * every file under units/hosts/<host>/state/sysext/ -- the manifest, the recipe
#     scripts, and the files it names (the package table too);
#   * every file the manifest's rows name as their source -- a Quadlet or unit
#     authored outside the tree above, e.g. under units/hosts/<host>/state/rootfs/;
#   * units/platform/state/hosts.d/<host>.env -- the release file's ID, version and the
#     capability the boot fetch waits for;
#   * the two definitions that build and publish it.
#
# Paths are deduplicated and sorted by path before hashing, so a row whose source
# lives inside the tree above is hashed once and the answer does not depend on
# readdir order.
set -euo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../../.." && pwd)

usage() {
  printf 'usage: %s --host <host>\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-inputs: %s\n' "$*" >&2
  exit 2
}

host=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $host ]] || {
  usage
  exit 2
}
[[ -d $repo/units/hosts/$host/state/sysext ]] || die "no payload tree: units/hosts/$host/state/sysext"
[[ -r $repo/units/platform/state/hosts.d/$host.env ]] || die "no host facts: units/platform/state/hosts.d/$host.env"

cd "$repo"
# shellcheck disable=SC1091
source units/platform/state/shell/payload.bash
files=()
while IFS= read -r -d '' path; do
  files+=("$path")
done < <(find "units/hosts/$host/state/sysext" -type f -print0)
files+=(
  "units/platform/state/hosts.d/$host.env"
  .github/workflows/publish-sysext.yml
  ".github/workflows/publish-$host-sysext.yml"
)
# The manifest's own source rows: a Quadlet the extension ships may be authored
# under units/ or a unit's rootfs/, outside the tree above, so without this a unit fix
# hashes equal to the release already published and the build never starts
# (2026-12-11). Missing is an error: a row naming a file that is not there is
# a broken extension, not an unchanged one.
while IFS=$'\t' read -r source _dest; do
  [[ -n $source ]] || continue
  files+=("$source")
done < <(payload_rows "units/hosts/$host/state/sysext/payload.tsv")
printf '%s\0' "${files[@]}" | LC_ALL=C sort -zu |
  xargs -0 sha256sum | LC_ALL=C sort -k2 | sha256sum | cut -d' ' -f1
