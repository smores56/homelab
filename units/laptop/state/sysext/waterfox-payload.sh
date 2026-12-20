#!/usr/bin/env bash
# Stage the pinned Waterfox release into a host's payload.
#
# Waterfox ships a self-contained release tarball, not an RPM, so its /opt tree
# arrives outside the package table: the host's pin names the version, tarball
# URL and sha256, and this recipe verifies the archive, unpacks it under
# /opt/waterfox, creates the /usr/bin launcher, installs the desktop icons and
# lays the force-install policy beside the browser. The payload manifest rows
# layer the repository's desktop entry and native-messaging manifests over the
# same tree afterwards.
#
#   units/laptop/state/sysext/waterfox-payload.sh --config units/laptop/state/sysext/waterfox.env \
#     --payload <dir> [--base <url>] [--check]
#
# `--check` validates the config and policy without fetching, which is what a
# pull request can run. `--base` is the test seam: it replaces the tarball's
# download directory while keeping the pinned asset name.
set -euo pipefail

usage() {
  printf 'usage: %s --config <file> --payload <dir> [--base <url>] [--check]\n' "${0##*/}" >&2
}

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../.." && pwd)

die() {
  printf 'waterfox-payload: %s\n' "$*" >&2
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
: "${WATERFOX_VERSION:?$config must name WATERFOX_VERSION}"
: "${WATERFOX_URL:?$config must name WATERFOX_URL}"
: "${WATERFOX_SHA256_AMD64:?$config must name WATERFOX_SHA256_AMD64}"

[[ $WATERFOX_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
  die "not a Waterfox version: $WATERFOX_VERSION"
[[ $WATERFOX_URL == https://* ]] ||
  die "not an https tarball URL: $WATERFOX_URL"
[[ $WATERFOX_SHA256_AMD64 =~ ^[0-9a-f]{64}$ ]] ||
  die "not a sha256: $WATERFOX_SHA256_AMD64"
asset=${WATERFOX_URL##*/}
[[ $asset == "waterfox-${WATERFOX_VERSION}.tar.bz2" ]] ||
  die "the URL does not name waterfox-${WATERFOX_VERSION}.tar.bz2: $WATERFOX_URL"

policy=$(dirname -- "$config")/waterfox/distribution/policies.json
if [[ ! -r $policy ]]; then
  policy=$repo/units/laptop/state/sysext/waterfox/distribution/policies.json
fi
[[ -r $policy ]] || die "no force-install policy: $policy"
grep -qF '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' "$policy" ||
  die "the policy does not name the 1Password extension: $policy"
grep -qE '"installation_mode"[[:space:]]*:[[:space:]]*"force_installed"' "$policy" ||
  die "the policy does not force-install the 1Password extension: $policy"

((check_only)) && exit 0

base=${base:-${WATERFOX_URL%/*}}
base=${base%/}
url="$base/$asset"
work=$(mktemp -d "${TMPDIR:-/tmp}/waterfox-release.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

curl -fsSL --retry 3 --connect-timeout 10 --max-time 600 \
  -o "$work/$asset" "$url"
actual=$(sha256sum -- "$work/$asset" | cut -d' ' -f1)
[[ $actual == "$WATERFOX_SHA256_AMD64" ]] ||
  die "sha256 mismatch: wanted $WATERFOX_SHA256_AMD64, got $actual"

# Preserve the archive's modes: a publisher umask must not strip the
# world-readable and executable bits the browser binaries ship with.
tar -xjpf "$work/$asset" -C "$work"
root=$work/waterfox
[[ -x $root/waterfox && -x $root/waterfox-bin ]] ||
  die "the tarball does not carry the Waterfox binaries under waterfox/"
[[ ! -e $payload/opt/waterfox ]] ||
  die "the output already carries /opt/waterfox: $payload/opt/waterfox"

install -d "$payload/opt/waterfox"
cp -a "$root/." "$payload/opt/waterfox/"
install -d "$payload/usr/bin"
ln -sfn /opt/waterfox/waterfox "$payload/usr/bin/waterfox"
for size in 16 22 24 32 48 64 128 256; do
  icon=$payload/opt/waterfox/browser/chrome/icons/default/default${size}.png
  [[ -f $icon ]] || die "missing Waterfox icon: default${size}.png"
  install -D -m 0644 "$icon" \
    "$payload/usr/share/icons/hicolor/${size}x${size}/apps/waterfox.png"
done
install -D -m 0644 "$policy" \
  "$payload/opt/waterfox/distribution/policies.json"
printf 'waterfox-payload: %s -> %s\n' "$asset" "$payload"
