#!/usr/bin/env bash
# Assemble one named layer's runtime /usr and /opt payload from its authored rows.
#
# Each layer manifest declares where its payload.tsv and the repository rows live;
# a replacement table can still be passed directly for tests.
#
#   hosts/shared/sysext/stage.sh --host laptop --layer laptop-session-apps --out <dir>
#   hosts/shared/sysext/stage.sh --manifest <path> --out <dir>
#
# A destination must be under /usr or /opt (a sysext merges those trees and never
# /etc); a destination ending in `/` keeps the source's basename. A host that
# carries an RPM payload has that tree in --out already, so rows layer over it
# and every row is compared byte for byte after it lands.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../.." && pwd)
# shellcheck source=/dev/null
source "$repo/hosts/shared/shell/payload.bash"

usage() {
  printf 'usage: %s --host <host> [--layer <layer>] --out <dir>\n       %s --manifest <path> --out <dir>\n' \
    "${0##*/}" "${0##*/}" >&2
}

die() {
  printf 'sysext-stage: %s\n' "$*" >&2
  exit 2
}

host='' layer='' out='' manifest=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    --layer)
      layer=${2:-}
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
  resolve_args=(resolve --repo "$repo" --host "$host")
  [[ -n $layer ]] && resolve_args+=(--layer "$layer")
  resolved=$(python3 "$self_dir/layer.py" "${resolve_args[@]}") || exit 2
  eval "$resolved"
  manifest=$PAYLOAD_MANIFEST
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
  if [[ $dest == /etc || $dest == /etc/* ]]; then
    die "the payload forbids /etc: $dest"
  fi
  if [[ $dest != /usr/* && $dest != /opt/* ]]; then
    die "the payload holds /usr and /opt only: $dest"
  fi
  # A destination ending in `/` keeps the source's basename.
  [[ $dest == */ ]] && dest=$dest$(basename -- "$path")
  install -D -m "$(stat -c %a -- "$path")" "$path" "$out$dest"
  # The row is the repository's copy, not whatever an earlier layer left there:
  # the pair's RPM also ships /usr/share/umbriel/config.toml, and a row that did
  # not win would ship the upstream default (SDLC #1265).
  cmp -s -- "$path" "$out$dest" || die "the row did not land: $dest"
done <<<"$rows"
# RPM scriptlets do not run for an extracted payload, so the schemas its
# packages ship are compiled here. GSettings reads only the compiled file;
# without it every GLib app falls back to defaults, including light mode.
schemas=$out/usr/share/glib-2.0/schemas
if compgen -G "$schemas/*.gschema.xml" >/dev/null; then
  command -v glib-compile-schemas >/dev/null || die "glib-compile-schemas is missing"
  glib-compile-schemas "$schemas"
  chmod 0644 "$schemas/gschemas.compiled"
fi
if [[ -e $out/etc ]]; then
  die "the payload carries /etc"
fi
