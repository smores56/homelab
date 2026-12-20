#!/usr/bin/env bash
# Stage the pinned Zellij release into a host's /usr payload.
#
# The payload manifest carries the repository's own files; a binary whose source
# is another repository's release is staged here, before units/hosts/laptop/state/sysext/stage.sh
# layers the rows over the same tree. The host's config names the repository,
# the release tag, the asset and the destination, so a bump is one line and a
# runtime publish, never an image rebuild.
#
#   units/hosts/laptop/state/sysext/zellij-payload.sh --config units/hosts/laptop/state/sysext/zellij.env \
#     --payload <dir> [--base <url>] [--check]
#
# `--check` validates the config without fetching, which is what a pull request
# can run. `--base` is the test seam: it replaces the release download root.
# The checksum beside the tarball is the release's own, and the tag is the one
# the config pins, so a retagged release or a truncated download fails here.
set -euo pipefail

usage() {
  printf 'usage: %s --config <file> --payload <dir> [--base <url>] [--check]\n' "${0##*/}" >&2
}

die() {
  printf 'zellij-payload: %s\n' "$*" >&2
  exit 2
}

config='' payload='' base='' check_only=0
while (($#)); do
  case $1 in
    --config)
      config=${2:-}
      shift 2
      ;;
    --payload)
      payload=${2:-}
      shift 2
      ;;
    --base)
      base=${2:-}
      shift 2
      ;;
    --check)
      check_only=1
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      die "unknown argument: $1"
      ;;
  esac
done
[[ -n $config && -n $payload ]] || {
  usage
  exit 2
}
[[ -r $config ]] || die "no release config: $config"
[[ -d $payload ]] || die "no payload tree: $payload"

# shellcheck source=/dev/null
source "$config"
: "${ZELLIJ_REPO:?$config must name ZELLIJ_REPO}"
: "${ZELLIJ_TAG:?$config must name ZELLIJ_TAG}"
: "${ZELLIJ_ASSET:?$config must name ZELLIJ_ASSET}"
: "${ZELLIJ_DEST:?$config must name ZELLIJ_DEST}"

[[ $ZELLIJ_REPO =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] ||
  die "not a repository: $ZELLIJ_REPO"
# Accept an upstream release tag (vX.Y.Z) and the older zellij-build pin
# (zellij-<sha7>-pN). A tag nobody published is a typo the publish job would
# otherwise turn into a 404.
[[ $ZELLIJ_TAG =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ||
  $ZELLIJ_TAG =~ ^zellij-[0-9a-f]{7}-p[1-9][0-9]*$ ]] ||
  die "not a Zellij release tag: $ZELLIJ_TAG"
[[ $ZELLIJ_ASSET =~ ^[A-Za-z0-9_.-]+$ ]] ||
  die "not an asset name: $ZELLIJ_ASSET"
[[ $ZELLIJ_DEST == /usr/* && $ZELLIJ_DEST != *..* ]] ||
  die "the payload holds /usr only: $ZELLIJ_DEST"

((check_only)) && exit 0

base=${base:-https://github.com/$ZELLIJ_REPO/releases/download/$ZELLIJ_TAG}
work=$(mktemp -d "${TMPDIR:-/tmp}/zellij-release.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

for asset in "$ZELLIJ_ASSET.tar.gz" "$ZELLIJ_ASSET.sha256sum"; do
  curl -fsSL --retry 3 --connect-timeout 10 -o "$work/$asset" "$base/$asset"
done
expected=$(awk 'NR == 1 { print $1 }' "$work/$ZELLIJ_ASSET.sha256sum")
tarball_sha=$(sha256sum "$work/$ZELLIJ_ASSET.tar.gz" | awk '{ print $1 }')
if [[ $expected != "$tarball_sha" ]]; then
  # Upstream's .sha256sum names the binary inside the tarball; the older
  # zellij-build assets name the tarball itself.
  binary_sha=$(tar -xOf "$work/$ZELLIJ_ASSET.tar.gz" zellij |
    sha256sum | awk '{ print $1 }')
  [[ $expected == "$binary_sha" ]] ||
    die "checksum mismatch for $ZELLIJ_ASSET"
fi
tar -xzf "$work/$ZELLIJ_ASSET.tar.gz" -C "$work" zellij
install -D -m 0755 "$work/zellij" "$payload$ZELLIJ_DEST"
printf '%s\t%s\n' "$ZELLIJ_DEST" \
  "$(sha256sum "$payload$ZELLIJ_DEST" | cut -d' ' -f1)"
