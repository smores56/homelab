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
#
# The image's comment lines are prose, not instructions: they explain a file the
# payload owns without installing it, so only an instruction line that names the
# row is a duplicate.
#
#   lib/sysext/check-boundary.sh --manifest hosts/server/sysext/payload.tsv \
#     --image hosts/server/Containerfile \
#     --boundary hosts/server/rootfs/usr/share/homelab/deploy-units.txt
set -euo pipefail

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

status=0
while IFS=$'\t' read -r source dest; do
  case $source in '' | '#'*) continue ;; esac
  name=$(basename -- "${dest%/}")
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
done <"$manifest"
exit "$status"
