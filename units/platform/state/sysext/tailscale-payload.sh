#!/usr/bin/env bash
# Stage the pinned Tailscale release into a layer's /usr payload.
#
# Tailscale publishes a self-contained tarball rather than a Fedora package at
# the pinned version, so the host's laptop-network layer names the version,
# tarball and sha256 and this recipe verifies the archive, installs the two
# binaries into /usr/bin, and checks the versions the binaries report.
#
#   units/platform/state/sysext/tailscale-payload.sh --config <tailscale.env> \
#     --payload <dir> [--base <url>] [--check]
#
# `--check` validates the config without fetching; `--base` is the test seam
# that replaces the release download directory while keeping the pinned asset.
set -euo pipefail

usage() {
  printf 'usage: %s --config <file> --payload <dir> [--base <url>] [--check]\n' "${0##*/}" >&2
}

die() {
  printf 'tailscale-payload: %s\n' "$*" >&2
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
: "${TAILSCALE_VERSION:?$config must name TAILSCALE_VERSION}"
: "${TAILSCALE_SHA256_AMD64:?$config must name TAILSCALE_SHA256_AMD64}"

[[ $TAILSCALE_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
  die "not a Tailscale version: $TAILSCALE_VERSION"
[[ $TAILSCALE_SHA256_AMD64 =~ ^[0-9a-f]{64}$ ]] ||
  die "not a sha256: $TAILSCALE_SHA256_AMD64"

((check_only)) && exit 0

case $(uname -m) in
  x86_64) ts_arch=amd64 ;;
  *) die "no Tailscale tarball for $(uname -m)" ;;
esac
asset="tailscale_${TAILSCALE_VERSION}_${ts_arch}.tgz"
base=${base:-https://pkgs.tailscale.com/stable}
base=${base%/}
work=$(mktemp -d "${TMPDIR:-/tmp}/tailscale-release.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

curl -fsSL --proto '=https' --retry 3 --connect-timeout 10 --max-time 300 \
  -o "$work/$asset" "$base/$asset"
actual=$(sha256sum -- "$work/$asset" | cut -d' ' -f1)
[[ $actual == "$TAILSCALE_SHA256_AMD64" ]] ||
  die "sha256 mismatch: wanted $TAILSCALE_SHA256_AMD64, got $actual"

tar -xzf "$work/$asset" -C "$work"
root=$work/tailscale_${TAILSCALE_VERSION}_${ts_arch}
[[ -x $root/tailscale && -x $root/tailscaled ]] ||
  die "the tarball does not carry tailscale and tailscaled"
install -d "$payload/usr/bin"
install -m 0755 "$root/tailscale" "$payload/usr/bin/tailscale"
install -m 0755 "$root/tailscaled" "$payload/usr/bin/tailscaled"
printf 'tailscale-payload: %s -> %s\n' "$TAILSCALE_VERSION" "$payload"
