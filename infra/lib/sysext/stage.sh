#!/usr/bin/env bash
# Assemble a host's runtime /usr payload from the authored trees.
#
# The payload is a manifest, not a directory: every unit and program the sysext
# ships is still authored where the image authors it, so the two cannot drift
# into different copies. A row whose name the image also installs is refused by
# infra/lib/sysext/check-boundary.sh, because the merge would prefer the extension and
# a rollback would then leave /etc pointing at a file that no longer exists.
#
#   infra/lib/sysext/stage.sh --host server --out <dir>
#   infra/lib/sysext/stage.sh --manifest <path> --out <dir>     (a replacement table)
#
# The manifest is tab-separated: <source path from the repository root> <path in
# the payload>. A destination ending in `/` keeps the source's basename.
#
# A host that carries an RPM payload (hosts/<host>/sysext/packages.txt, extracted
# by infra/lib/sysext/terra-pair.sh) has that /usr tree in --out already, and
# the same RPM layer may carry /opt alongside it: rows stay under /usr to layer
# over that tree, so the repository's file wins where the two name the same
# path, every row is compared byte for byte after it lands, and the /opt
# hierarchy keeps the package's modes and symlinks.
#
# The staged tree also names what it ships as units. `systemctl daemon-reload`
# after a merge makes a new unit visible and starts nothing, so the updater has
# to know which names to start; deriving that list from the payload rows is what
# keeps it from being a second table to maintain. A Quadlet row names the unit the
# generator will write for it, not the file: the file is not a unit and nothing
# starts it. Two files, not one with a kind column: `sysext-units.txt` is the bare
# list an updater from before the split still reads, and `sysext-quadlets.txt` is
# the generated subset, which has no file for `systemd-analyze verify` to read.
# `foo.service` is a unit file in one row and a Quadlet's output in the next,
# which is why the split is a file and not a guess from the name. A template unit
# file (`foo@.service`) ships and is not listed: nothing starts one by its own
# name. A user unit (`/usr/lib/systemd/user/...`) cannot be started by PID 1, so
# it gets its own list, `sysext-user-units.txt`, and the updater's user pass is
# what reads it.
#
# A Quadlet row also gets a digest: `<path in the payload>\t<sha256>`, sorted, one
# line per row that generates a unit (a drop-in below the Quadlet directory
# changes the generated unit but is not a row the generator names, so it is not
# listed). The updater must copy the installed manifest aside before the merge:
# the merge replaces /usr, so after it the installed copy is the release's own.
# Present and empty means no Quadlet rows; absent means an extension from before
# this file existed. Written .new then renamed, like the updater's other installs,
# so an interrupted stage leaves the previous manifest rather than half of one
# (SDLC #1286).
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
source "$self_dir/../shell/tsv.bash"
# shellcheck source=/dev/null
source "$self_dir/../shell/payload.bash"

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)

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
user_units=/usr/lib/systemd/user
quadlets=/usr/share/containers/systemd
shipped=()             # every name the updater starts, bare
user_shipped=()        # the user manager's, which PID 1 cannot start
generated=()           # the subset that is a Quadlet's output, which systemd-analyze cannot read
digests=()             # the Quadlet rows' payload paths, each with the staged file's sha256
declare -A digested=() # a destination the digest already names: two rows are ambiguous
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
rows=$(payload_rows "$manifest") || die "malformed manifest: $manifest"
while IFS=$'\t' read -r source dest; do
  # The empty table's here-string still reads one empty row.
  [[ -n $source ]] || continue
  # A tab or newline in the destination would forge the digest's field boundary;
  # the exact arity in payload_rows refuses it as a third field before this loop.
  path=$repo/$source
  [[ $source == /* ]] && path=$source
  [[ -e $path ]] || die "missing source: $source"
  [[ $dest == /usr/* ]] || die "the payload holds /usr only: $dest"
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
  # A user unit is the owner's manager's, not PID 1's: it goes in its own list
  # for the updater's user pass. A template is started only through an instance,
  # like the system one.
  elif [[ $dest == "$user_units"/* && ${dest#"$user_units"/} != */* ]]; then
    name=${dest#"$user_units"/}
    if [[ $name != *@.* ]]; then
      user_shipped+=("$name")
    fi
  # A direct child of the Quadlet directory is a generated unit, so the name the
  # updater starts is the one the generator will write, not the file's, and the
  # kind is what tells it not to hand that name to systemd-analyze.
  elif [[ $dest == "$quadlets"/* && ${dest#"$quadlets"/} != */* ]] &&
    unit=$(generated_unit "${dest##*/}"); then
    # Two rows for one path would file two hashes for one file and the diff would
    # depend on the sort order; the sibling lists tolerate a repeated name, a
    # content-addressed one cannot.
    if [[ -n ${digested["$dest"]:-} ]]; then
      die "duplicate payload row: $dest"
    fi
    digested["$dest"]=1
    shipped+=("$unit")
    generated+=("$unit")
    # Hash from stdin: sha256sum escapes a file name and would prefix the hash.
    digests+=("$dest"$'\t'"$(sha256sum <"$out$dest" | cut -d' ' -f1)")
  fi
done <<<"$rows"

install -d "$out/usr/share/homelab"
# Two files, not one with a kind column: `sysext-units.txt` is read by the
# updater that shipped before the kinds existed, which assigns the whole line to
# one variable. A tab would make that version verify "name<TAB>quadlet" and
# start nothing, so the bare list stays exactly what it was and the generated
# subset is a second, additive file -- absent from an older extension, which a
# reader treats as "no generated units".
if ((${#shipped[@]})); then
  printf '%s\n' "${shipped[@]}" | LC_ALL=C sort >"$out/usr/share/homelab/sysext-units.txt"
else
  : >"$out/usr/share/homelab/sysext-units.txt"
fi
if ((${#generated[@]})); then
  printf '%s\n' "${generated[@]}" | LC_ALL=C sort >"$out/usr/share/homelab/sysext-quadlets.txt"
else
  : >"$out/usr/share/homelab/sysext-quadlets.txt"
fi
if ((${#user_shipped[@]})); then
  printf '%s\n' "${user_shipped[@]}" | LC_ALL=C sort >"$out/usr/share/homelab/sysext-user-units.txt"
else
  : >"$out/usr/share/homelab/sysext-user-units.txt"
fi
# The paths and digests are the release's baseline for the live apply; the third
# list is separate for the same reason as the second, an older updater reads only
# the bare one. Written beside the live file and renamed over it: an interrupted
# stage leaves the previous manifest, not half of one for the next diff to read.
digest_file=$out/usr/share/homelab/sysext-quadlet-digests.txt
if ((${#digests[@]})); then
  printf '%s\n' "${digests[@]}" | LC_ALL=C sort >"$digest_file.new"
else
  : >"$digest_file.new"
fi
mv -f -- "$digest_file.new" "$digest_file"
