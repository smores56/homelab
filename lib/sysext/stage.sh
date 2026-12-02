#!/usr/bin/env bash
# Assemble a host's runtime /usr payload from the authored trees.
#
# The payload is a manifest, not a directory: every unit and program the sysext
# ships is still authored where the image authors it, so the two cannot drift
# into different copies. A row whose name the image also installs is refused by
# lib/sysext/check-boundary.sh, because the merge would prefer the extension and
# a rollback would then leave /etc pointing at a file that no longer exists.
#
#   lib/sysext/stage.sh --host server --out <dir>
#   lib/sysext/stage.sh --manifest <path> --out <dir>     (a replacement table)
#
# The manifest is tab-separated: <source path from the repository root> <path in
# the payload>. A destination ending in `/` keeps the source's basename.
#
# The staged tree also names what it ships as units. `systemctl daemon-reload`
# after a merge makes a new unit visible and starts nothing, so the updater has
# to know which names to start; deriving that list from the payload rows is what
# keeps it from being a second table to maintain.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)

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
  manifest=$repo/hosts/$host/sysext/payload.tsv
fi
[[ -r $manifest ]] || die "no payload manifest: $manifest"

units=/usr/lib/systemd/system
shipped=()
install -d "$out/usr"
while IFS=$'\t' read -r source dest; do
  case $source in '' | '#'*) continue ;; esac
  [[ -n $dest ]] || die "row without a destination: $source"
  path=$repo/$source
  [[ $source == /* ]] && path=$source
  [[ -e $path ]] || die "missing source: $source"
  [[ $dest == /usr/* ]] || die "the payload holds /usr only: $dest"
  [[ $dest == */ ]] && dest+=$(basename -- "$path")
  install -D -m "$(stat -c %a -- "$path")" "$path" "$out$dest"
  # A direct child of the unit directory is a unit; a drop-in below it is not.
  if [[ $dest == "$units"/* && ${dest#"$units"/} != */* ]]; then
    shipped+=("${dest#"$units"/}")
  fi
done <"$manifest"

install -d "$out/usr/share/smortress"
if ((${#shipped[@]})); then
  printf '%s\n' "${shipped[@]}" | sort >"$out/usr/share/smortress/sysext-units.txt"
else
  : >"$out/usr/share/smortress/sysext-units.txt"
fi
