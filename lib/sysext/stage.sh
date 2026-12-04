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
# A host that carries an RPM payload (hosts/<host>/sysext/packages.txt, extracted
# by lib/sysext/terra-pair.sh) has that /usr tree in --out already: the rows are
# layered over it, so the repository's file wins where the two name the same
# path, and every row is compared byte for byte after it lands.
#
# The staged tree also names what it ships as units. `systemctl daemon-reload`
# after a merge makes a new unit visible and starts nothing, so the updater has
# to know which names to start; deriving that list from the payload rows is what
# keeps it from being a second table to maintain. A Quadlet row names the unit the
# generator will write for it, not the file: the file is not a unit and nothing
# starts it. Each row therefore carries the kind as well -- `<name>\t<unit|quadlet>`
# -- because a generated unit has no file for `systemd-analyze verify` to read and
# the updater cannot tell the two apart from the name alone: `foo.service` is a
# unit file in one row and a Quadlet's output in the next. A template unit file
# (`foo@.service`) ships and is not listed: nothing starts one by its own name.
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
quadlets=/usr/share/containers/systemd
shipped=()   # every name the updater starts, bare
generated=() # the subset that is a Quadlet's output, which systemd-analyze cannot read
# generated_unit <quadlet file name>: the unit the generator writes for it.
#
# A Quadlet is a unit by another name, and the updater starts units. Podman's
# naming is the whole rule: foo.container becomes foo.service, and every other
# kind inserts itself -- foo.network becomes foo-network.service, foo.volume
# foo-volume.service, and so on. Anything else under the directory generates
# nothing and is not listed.
generated_unit() {
  local stem=${1%.*} kind=${1##*.}
  case $kind in
    container) printf '%s.service\n' "$stem" ;;
    build | image | kube | network | pod | volume) printf '%s-%s.service\n' "$stem" "$kind" ;;
    *) return 1 ;;
  esac
}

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
  # The row is the repository's copy, not whatever an earlier layer left there:
  # the pair's RPM also ships /usr/share/umbriel/config.toml, and a row that did
  # not win would ship the upstream default (SDLC #1265).
  cmp -s -- "$path" "$out$dest" || die "the row did not land: $dest"
  # A direct child of the unit directory is a unit; a drop-in below it is not.
  if [[ $dest == "$units"/* && ${dest#"$units"/} != */* ]]; then
    name=${dest#"$units"/}
    # A template has no [Install] and is started only through an instance:
    # `systemctl start foo@.service` refuses its own name with "missing the
    # instance name", which the updater counted as a failed start and paged for
    # (2026-12-03, extension af338d0a). The file still ships; nothing starts it.
    if [[ $name != *@.* ]]; then
      shipped+=("$name")
    fi
  # A direct child of the Quadlet directory is a generated unit, so the name the
  # updater starts is the one the generator will write, not the file's, and the
  # kind is what tells it not to hand that name to systemd-analyze.
  elif [[ $dest == "$quadlets"/* && ${dest#"$quadlets"/} != */* ]] &&
    unit=$(generated_unit "${dest##*/}"); then
    shipped+=("$unit")
    generated+=("$unit")
  fi
done <"$manifest"

install -d "$out/usr/share/smortress"
# Two files, not one with a kind column: `sysext-units.txt` is read by the
# updater that shipped before the kinds existed, which assigns the whole line to
# one variable. A tab would make that version verify "name<TAB>quadlet" and
# start nothing, so the bare list stays exactly what it was and the generated
# subset is a second, additive file -- absent from an older extension, which a
# reader treats as "no generated units".
if ((${#shipped[@]})); then
  printf '%s\n' "${shipped[@]}" | LC_ALL=C sort >"$out/usr/share/smortress/sysext-units.txt"
else
  : >"$out/usr/share/smortress/sysext-units.txt"
fi
if ((${#generated[@]})); then
  printf '%s\n' "${generated[@]}" | LC_ALL=C sort >"$out/usr/share/smortress/sysext-quadlets.txt"
else
  : >"$out/usr/share/smortress/sysext-quadlets.txt"
fi
