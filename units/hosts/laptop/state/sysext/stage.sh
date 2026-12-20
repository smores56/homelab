#!/usr/bin/env bash
# Assemble a host's runtime /usr payload from the authored trees.
#
# Only the laptop still carries a payload table; its rows are files under /usr
# layered over the package payload resolved at publish time. The manifest is
# tab-separated: <source path from the repository root> <path in the payload>.
# A destination ending in `/` keeps the source's basename.
#
#   units/hosts/laptop/state/sysext/stage.sh --host laptop --out <dir>
#   units/hosts/laptop/state/sysext/stage.sh --manifest <path> --out <dir>     (a replacement table)
#
# A host that carries an RPM payload (units/hosts/<host>/state/sysext/packages.txt, extracted
# by units/hosts/laptop/state/sysext/terra-pair.sh) has that /usr tree in --out already, and
# the same RPM layer may carry /opt alongside it: rows stay under /usr to layer
# over that tree, so the repository's file wins where the two name the same
# path, every row is compared byte for byte after it lands, and the /opt
# hierarchy keeps the package's modes and symlinks.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../../../.." && pwd)
# shellcheck source=/dev/null
source "$repo/units/platform/state/shell/payload.bash"

usage() {
  printf 'usage: %s --host <host> --out <dir>\n       %s --manifest <path> --out <dir>\n' \
    "${0##*/}" "${0##*/}" >&2
}

die() {
  printf 'sysext-stage: %s\n' "$*" >&2
  exit 2
}

host='' out='' manifest=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    --manifest)
      manifest=${2:-}
      shift 2
      ;;
    --out)
      out=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $out ]] || {
  usage
  exit 2
}
if [[ -z $manifest ]]; then
  [[ -n $host ]] || {
    usage
    exit 2
  }
  manifest=$repo/units/hosts/$host/state/sysext/payload.tsv
fi
[[ -r $manifest ]] || die "no payload manifest: $manifest"

install -d "$out/usr"
rows=$(payload_rows "$manifest") || die "malformed manifest: $manifest"
while IFS=$'\t' read -r source dest; do
  # The empty table's here-string still reads one empty row.
  [[ -n $source ]] || continue
  path=$repo/$source
  [[ $source == /* ]] && path=$source
  [[ -e $path ]] || die "missing source: $source"
  [[ $dest == /usr/* ]] || die "the payload holds /usr only: $dest"
  # A destination ending in `/` keeps the source's basename.
  [[ $dest == */ ]] && dest=$dest$(basename -- "$path")
  install -D -m "$(stat -c %a -- "$path")" "$path" "$out$dest"
  # The row is the repository's copy, not whatever an earlier layer left there:
  # the pair's RPM also ships /usr/share/umbriel/config.toml, and a row that did
  # not win would ship the upstream default (SDLC #1265).
  cmp -s -- "$path" "$out$dest" || die "the row did not land: $dest"
done <<<"$rows"
