#!/usr/bin/env bash
# Remove a payload's files from an image tree.
#
# The extension merges above the image, so a name the image also installs is the
# extension silently winning and a /etc symlink outliving a rollback
# (infra/lib/sysext/check-boundary.sh). The image therefore has to stop shipping what
# the payload ships, and a whole-directory COPY cannot leave one file out: this
# is the step that takes the payload's rows back out of the staged tree.
#
# It names no unit itself. The manifest is the only list, so the Containerfile
# never mentions a pruned name and check-boundary.sh keeps its meaning -- a row
# whose name the image still mentions is still refused.
#
#   infra/lib/sysext/prune-image.sh --manifest hosts/server/sysext/payload.tsv --root /
#
# The manifest is tab-separated: <source path from the repository root> <path in
# the payload>. A destination ending in `/` keeps the source's basename, as
# infra/lib/sysext/stage.sh reads it. A row whose file the image does not have is
# tolerated: the payload may ship something the image never did.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
source "$self_dir/../shell/tsv.bash"
# shellcheck source=/dev/null
source "$self_dir/../shell/payload.bash"

usage() {
  printf 'usage: %s --manifest <path> --root <dir>\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-prune: %s\n' "$*" >&2
  exit 2
}

manifest='' root=''
while (($#)); do
  case $1 in
    --manifest)
      manifest=${2:-}
      shift 2
      ;;
    --root)
      root=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $manifest && -n $root ]] || {
  usage
  exit 2
}
[[ -r $manifest ]] || die "no payload manifest: $manifest"
[[ -d $root ]] || die "no image root: $root"

rows=$(payload_rows "$manifest") || die "malformed manifest: $manifest"
while IFS=$'\t' read -r source dest; do
  # The empty table's here-string still reads one empty row.
  [[ -n $source ]] || continue
  [[ $dest == /usr/* ]] || die "the image holds /usr only: $dest"
  rm -f -- "${root%/}$dest"
  # A drop-in row is one file in a directory the image ships whole, and an empty
  # `*.service.d/` left behind is a directory the next image's fragments would
  # land in beside a payload-owned unit (SDLC #1335). It is removed only when the
  # row's file was its last content: a sibling the image still owns is the image's.
  parent=$(dirname -- "${root%/}$dest")
  if [[ $parent == *.d ]]; then
    rmdir -- "$parent" 2>/dev/null || true
  fi
done <<<"$rows"
