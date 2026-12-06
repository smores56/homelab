#!/usr/bin/env bash
# Hold a host's sysext manifest to the image boundary.
#
# The boundary is the line the design draws (SDLC #1234): anything a healthy
# boot needs before the extension merges stays in the image, everything else may
# ride the extension. Two ways to cross it, both fatal:
#
#   * a name the image also installs. The extension merges above the image, so
#     two copies mean the sysext silently wins, and the /etc symlink the image's
#     `systemctl enable` wrote outlives a rollback that removes the file it
#     points at.
#   * a name in the host's deploy-units.txt, the units greenboot requires before
#     it marks a boot good. Those are the boot contract; they cannot live in a
#     plane the updater replaces at runtime.
#   * an image Quadlet that is not the boot contract, and a payload Quadlet whose
#     generated unit the image ships. A Quadlet is a unit by another name
#     (`foo.container` generates `foo.service`), and the generator's output in
#     /run/systemd/generator outranks /usr/lib, so the file name is not the
#     collision to look for. The installed set is derived from the image's
#     final stage with directory COPYs expanded, not from its text (SDLC #1286).
#   * a unit under the host's units/systemd that has no single owner. Every unit
#     file there is the image's (a line in boot-units.list beside the manifest)
#     or the payload's (a row), never both and never neither: both is the
#     overwrite above, neither is a file nobody ships and a start nobody
#     performs (SDLC #1335, T4). The host directory is read from the manifest
#     path, so a host with no allowlist is not judged.
#
# The image's comment lines are prose, not instructions: they explain a file the
# payload owns without installing it, so only an instruction line that names the
# row is a duplicate.
#
#   lib/sysext/check-boundary.sh --manifest hosts/server/sysext/payload.tsv \
#     --image hosts/server/Containerfile \
#     --boundary hosts/server/rootfs/usr/share/homelab/deploy-units.txt
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
source "$self_dir/../shell/tsv.bash"

usage() {
  printf 'usage: %s --manifest <path> --image <path> [--boundary <path>]\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-boundary: %s\n' "$*" >&2
  exit 2
}

manifest='' image='' boundary=''
while (($#)); do
  case $1 in
    --manifest)
      manifest=${2:-}
      shift 2
      ;;
    --image)
      image=${2:-}
      shift 2
      ;;
    --boundary)
      boundary=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $manifest && -n $image ]] || {
  usage
  exit 2
}
[[ -r $manifest ]] || die "no payload manifest: $manifest"
[[ -r $image ]] || die "no image definition: $image"
# A boundary that was named but cannot be read is a silent hole: every row would
# pass. A host with no list passes nothing and says so by omitting the flag.
[[ -z $boundary || -r $boundary ]] || die "no boundary list: $boundary"

quadlets=/usr/share/containers/systemd
# The podman rule is lib/sysext/stage.sh's generated_unit: the file name is not
# the unit, and a kind added there has to be added here. A test in
# tests/image/sysext-boundary.bats holds the three copies together.
generated_unit() {
  local stem=${1%.*} kind=${1##*.}
  case $kind in
    container) printf '%s.service\n' "$stem" ;;
    build | image | kube | network | pod | volume) printf '%s-%s.service\n' "$stem" "$kind" ;;
    *) return 1 ;;
  esac
}

# normpath <path>: collapse repeated separators and `.` segments.
normpath() {
  printf '%s' "$1" | sed -e 's#//*#/#g' -e 's#/\./#/#g' -e 's#/\.$##'
}

# copy_rows <image>: "<stage>\t<destination>\t<source>" for every COPY and ADD
# source, continuation lines joined and comment lines dropped. The stage number
# makes the final image's instructions distinguishable from a builder's.
copy_rows() {
  awk '
    BEGIN { stage = -1; buf = "" }
    /^[[:space:]]*#/ { next }
    {
      line = $0
      sub(/[[:space:]]+$/, "", line)
      if (line ~ /\\$/) {
        sub(/\\$/, "", line)
        buf = buf line " "
        next
      }
      buf = buf line
      text = buf
      buf = ""
      kw = toupper(text)
      if (kw ~ /^[[:space:]]*FROM([[:space:]]|$)/) { stage++; next }
      if (kw !~ /^[[:space:]]*(COPY|ADD)([[:space:]]|$)/) next
      n = split(text, t, /[[:space:]]+/)
      for (i = 1; i <= n; i++) gsub(/^"|"$/, "", t[i])
      dest = t[n]
      for (i = 2; i < n; i++) {
        if (t[i] == "" || t[i] ~ /^--/) continue
        printf "%d\t%s\t%s\n", stage, dest, t[i]
      }
    }' "$1"
}

# installed_paths <image>: the paths the final stage installs, with directory
# sources expanded against the build context. A source that is not in the
# context is a `COPY --from` stage path: this build does not carry it, and the
# image build resolves it.
installed_paths() {
  local stage dest source dirflag f rel rows last
  rows=$(copy_rows "$image")
  last=$(printf '%s\n' "$rows" | awk -F'\t' 'NF == 3 && $1 + 0 > m { m = $1 } END { print m + 0 }')
  while IFS=$'\t' read -r stage dest source; do
    [[ $stage == "$last" && -e $source ]] || continue
    source=${source%/}
    dirflag=0
    [[ $dest == */ ]] && dirflag=1
    dest=$(normpath "${dest%/}")
    if [[ -d $source ]]; then
      while IFS= read -r f; do
        printf '%s/%s\n' "$dest" "${f#"$source"/}"
      done < <(find "$source" -type f)
    elif ((dirflag)); then
      printf '%s/%s\n' "$dest" "${source##*/}"
    else
      printf '%s\n' "$dest"
    fi
  done <<<"$rows"
}

installed_names=$(installed_paths | awk -F/ 'NF { print $NF }' | LC_ALL=C sort -u)
installs_name() { # <name>
  grep -qxF -- "$1" <<<"$installed_names"
}

status=0
# The image keeps a Quadlet only when the boot contract names its generated
# unit; every other Quadlet is a payload row. `/etc` and `/run` are not payload
# destinations (the extension holds /usr only), so an image Quadlet there is
# refused outright.
while IFS= read -r path; do
  case $path in
    "$quadlets"/*) ;;
    /etc/containers/systemd/* | /run/containers/systemd/*)
      printf 'sysext-boundary: the image ships %s, outside /usr: move it to a payload row\n' "$path" >&2
      status=1
      continue
      ;;
    *) continue ;;
  esac
  rel=${path#"$quadlets"/}
  # A drop-in is not a unit: the stager names only direct children.
  [[ $rel == */* ]] && continue
  unit=$(generated_unit "$rel") || continue
  if [[ -z $boundary ]] || ! grep -qxF -- "$unit" "$boundary"; then
    printf 'sysext-boundary: the image ships %s (%s) and it is not the boot path: move it to a payload row\n' \
      "$rel" "$unit" >&2
    status=1
  fi
done < <(installed_paths)

manifest_rows=$(tsv_rows "$manifest" 2) || die "malformed manifest: $manifest"
while IFS=$'\t' read -r source dest; do
  [[ -n $source ]] || continue
  name=$(basename -- "$(normpath "${dest%/}")")
  # The image's instructions, not its prose: a comment installs nothing, and a
  # host's build explains the config it no longer ships by naming it. A name on
  # an instruction line is still refused -- that is a file in both planes.
  # A name is a file, not a word: `-w` reads `@`, `-` and `.` as boundaries, so
  # `repo-archive.service` would count as named by
  # `zfs-ready@raw-repo-archive.service`. A file name begins and ends where
  # nothing more of a file name continues.
  escaped=$(printf '%s' "$name" | sed 's/[.[*^$+|()?\\]/\\&/g')
  pattern="(^|[^[:alnum:]_.@-])${escaped}([^[:alnum:]_.@-]|$)"
  # A process substitution, not a pipe: a `grep -q` that matches early closes the
  # pipe, and pipefail would read the producer's SIGPIPE as "not found".
  if grep -qE -- "$pattern" <(grep -vE '^[[:space:]]*#' -- "$image"); then
    printf 'sysext-boundary: %s is in the payload and in %s: drop it from the image first\n' \
      "$name" "$image" >&2
    status=1
  fi
  if [[ -n $boundary ]] && grep -qxF -- "$name" "$boundary"; then
    printf 'sysext-boundary: %s is in the payload and in %s: the boot path cannot ride the extension\n' \
      "$name" "$boundary" >&2
    status=1
  fi
  # The generated name is what systemd sees; the file name is not.
  if [[ $(normpath "${dest%/}") == "$quadlets"/* ]] && unit=$(generated_unit "$name"); then
    if installs_name "$unit"; then
      printf 'sysext-boundary: %s generates %s, which the image installs: drop it from the image first\n' \
        "$name" "$unit" >&2
      status=1
    fi
    if [[ -n $boundary ]] && grep -qxF -- "$unit" "$boundary"; then
      printf 'sysext-boundary: %s generates %s, which is in %s: the boot path cannot ride the extension\n' \
        "$name" "$unit" "$boundary" >&2
      status=1
    fi
  fi
done <<<"$manifest_rows"

# Every unit the host authors has exactly one owner (SDLC #1335, T4). The host
# directory comes from the manifest path, so the edge and the laptop -- which
# carry no allowlist -- are not judged by this rule.
host_dir=$(dirname -- "$(dirname -- "$(normpath "$manifest")")")
unit_dir=$host_dir/units/systemd
boot_list=$host_dir/boot-units.list
retire_list=$host_dir/sysext/retire.list

# The payload's unit rows by the file name they install: a template, a timer and
# a drop-in's fragment are each a name a unit file has.
declare -A row_unit=()
while IFS=$'\t' read -r _source dest; do
  [[ -n $_source ]] || continue
  # A destination ending in `/` keeps the source's basename, exactly as
  # lib/sysext/prune-image.sh resolves it: the owner is the file the row
  # installs, not the directory it names.
  [[ $dest == */ ]] && dest="${dest}${_source##*/}"
  [[ $(normpath "$dest") == /usr/lib/systemd/system/* ]] || continue
  row_unit[${dest##*/}]=1
done <<<"$manifest_rows"

if [[ -r $boot_list && -d $unit_dir ]]; then
  declare -A owned=()
  # A line is a unit name optionally followed by `#` and its reason.
  while IFS= read -r unit; do
    [[ -n $unit ]] && owned[$unit]=1
  done < <(awk '{ sub(/#.*/, ""); gsub(/[[:space:]]+$/, ""); if ($0 != "") print }' "$boot_list")
  # A line no file backs is the stale half of a move: the allowlist would claim
  # a unit the image no longer ships.
  for unit in "${!owned[@]}"; do
    [[ -f $unit_dir/$unit ]] || {
      printf 'sysext-boundary: %s lists %s, which the host does not ship\n' "$boot_list" "$unit" >&2
      status=1
    }
  done
  while IFS= read -r file; do
    unit=${file##*/}
    if [[ -n ${owned[$unit]:-} && -n ${row_unit[$unit]:-} ]]; then
      printf 'sysext-boundary: %s is in %s and a payload row: give it one owner\n' \
        "$unit" "$boot_list" >&2
      status=1
    elif [[ -z ${owned[$unit]:-} && -z ${row_unit[$unit]:-} ]]; then
      printf 'sysext-boundary: %s is neither in %s nor a payload row: classify it\n' \
        "$unit" "$boot_list" >&2
      status=1
    fi
  done < <(find "$unit_dir" -maxdepth 1 -type f | LC_ALL=C sort)
fi

# A retired name is no unit file in the tree and no payload row (SDLC #1335, §4):
# it is a link the host still carries for a unit no artifact ships. A name that
# comes back is a rename that did not finish, or a retired unit revived by
# accident.
if [[ -r $retire_list ]]; then
  retire_rows=$(tsv_rows "$retire_list" 2 2) || die "malformed retire list: $retire_list"
  while IFS=$'\t' read -r retired _since; do
    [[ -n $retired ]] || continue
    if [[ -f $unit_dir/$retired || -n ${row_unit[$retired]:-} ]]; then
      printf 'sysext-boundary: %s is retired and still shipped: %s\n' \
        "$retired" "$retire_list" >&2
      status=1
    fi
  done <<<"$retire_rows"
fi

exit "$status"
