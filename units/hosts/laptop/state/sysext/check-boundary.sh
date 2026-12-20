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
#   * a name in the host's deploy-units.txt, the deploy ordering and wait list
#     that carries greenboot's required set. Those are the boot contract; they
#     cannot live in a plane the updater replaces.
#   * an image Quadlet that is not the boot contract, and a payload Quadlet whose
#     generated unit the image ships. A Quadlet is a unit by another name
#     (`foo.container` generates `foo.service`), and the generator's output in
#     /run/systemd/generator outranks /usr/lib, so the file name is not the
#     collision to look for. The installed set is derived from the image's
#     final stage with directory COPYs expanded, not from its text (SDLC #1286).
#
# The image's comment lines are prose, not instructions: they explain a file the
# payload owns without installing it, so only an instruction line that names the
# row is a duplicate.
#
#   units/hosts/laptop/state/sysext/check-boundary.sh --manifest units/hosts/laptop/state/sysext/payload.tsv \
#     --image units/hosts/laptop/image/Containerfile
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
source "$self_dir/../../../../../units/platform/state/shell/tsv.bash"
# shellcheck source=/dev/null
source "$self_dir/../../../../../units/platform/state/shell/payload.bash"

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
# Podman's naming rule: foo.container becomes foo.service, and every other kind
# inserts itself -- foo.network becomes foo-network.service, foo.volume
# foo-volume.service, and so on. Anything else under the directory generates
# nothing.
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

manifest_rows=$(payload_rows "$manifest") || die "malformed manifest: $manifest"
while IFS=$'\t' read -r source dest; do
  [[ -n $source ]] || continue
  # A destination ending in `/` keeps the source's basename, as the stager
  # installs it.
  if [[ $dest == */ ]]; then
    dest=$(normpath "${dest%/}")/$(basename -- "$source")
  fi
  dest=$(normpath "$dest")
  name=$(basename -- "$dest")
  # The image's instructions, not its prose: a comment installs nothing, and a
  # host's build explains the config it no longer ships by naming it. A name on
  # an instruction line is still refused -- that is a file in both planes.
  # A name is a file, not a word: `-w` reads `@`, `-` and `.` as boundaries, so
  # `capture.service` would count as named by `github-capture.service`. A file
  # name begins and ends where nothing more of a file name continues.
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

exit "$status"
