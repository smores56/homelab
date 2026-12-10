#!/usr/bin/env bash
# The digest of everything a host's extension is built from (SDLC #1265).
#
#   lib/sysext/payload-inputs.sh --host laptop
#
# The publish publishes this beside the resolved package set, in the same
# one-line `nevra` asset, so the next run can tell "nothing changed" from "the
# set did not move but a row, a recipe fix or the host facts did". Without it a
# change that reaches only the extension would compare equal to the published
# set and never ship: the image prunes the payload rows, so nothing else carries
# them.
#
# What is in it, and why each is an input to the DDI:
#
#   * every file under hosts/<host>/sysext/ -- the manifest and the files it
#     names (the package table too);
#   * lib/sysext/*.sh -- the stager, the resolver, the builder and the labeler;
#   * lib/hosts.d/<host>.env -- the release file's ID, version and the
#     capability the boot fetch waits for;
#   * the two definitions that build and publish it.
#
# Sorted by path before hashing, so the answer does not depend on readdir order.
set -euo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)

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
[[ -d $repo/hosts/$host/sysext ]] || die "no payload tree: hosts/$host/sysext"
[[ -r $repo/lib/hosts.d/$host.env ]] || die "no host facts: lib/hosts.d/$host.env"

cd "$repo"
{
  sha256sum lib/sysext/*.sh "lib/hosts.d/$host.env" \
    .github/workflows/publish-sysext.yml \
    ".github/workflows/publish-$host-sysext.yml"
  find "hosts/$host/sysext" -type f -exec sha256sum {} +
} | LC_ALL=C sort -k2 | sha256sum | cut -d' ' -f1
