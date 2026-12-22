#!/usr/bin/env bash
# Stage the pinned Zen Browser release into a host's payload.
#
# Zen ships a self-contained release tarball, not an RPM, so its /opt tree
# arrives outside the package table: the host's pin names the version, tarball
# URL and sha256, and this recipe verifies the archive, unpacks it under
# /opt/zen, creates the /usr/bin launcher, installs the desktop icons and
# lays the force-install policy beside the browser. The payload manifest rows
# layer the repository's desktop entry and native-messaging manifests over the
# same tree afterwards.
#
#   units/hosts/laptop/state/sysext/zen-payload.sh --config units/hosts/laptop/state/sysext/layers/laptop-credential-apps/zen.env \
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
  printf 'zen-payload: %s\n' "$*" >&2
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
: "${ZEN_VERSION:?$config must name ZEN_VERSION}"
: "${ZEN_URL:?$config must name ZEN_URL}"
: "${ZEN_SHA256_AMD64:?$config must name ZEN_SHA256_AMD64}"

[[ $ZEN_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+[a-z]?$ ]] ||
  die "not a Zen version: $ZEN_VERSION"
[[ $ZEN_URL == https://* ]] ||
  die "not an https tarball URL: $ZEN_URL"
[[ $ZEN_SHA256_AMD64 =~ ^[0-9a-f]{64}$ ]] ||
  die "not a sha256: $ZEN_SHA256_AMD64"
asset=${ZEN_URL##*/}
[[ $asset == "zen.linux-x86_64.tar.xz" ]] ||
  die "the URL does not name zen.linux-x86_64.tar.xz: $ZEN_URL"
[[ $ZEN_URL == "https://github.com/zen-browser/desktop/releases/download/${ZEN_VERSION}/${asset}" ]] ||
  die "the URL does not name release ${ZEN_VERSION}: $ZEN_URL"

policy=$(dirname -- "$config")/zen/distribution/policies.json
if [[ ! -r $policy ]]; then
  policy=$repo/units/hosts/laptop/state/sysext/layers/laptop-credential-apps/zen/distribution/policies.json
fi
[[ -r $policy ]] || die "no force-install policy: $policy"
grep -qF '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' "$policy" ||
  die "the policy does not name the 1Password extension: $policy"
grep -qE '"installation_mode"[[:space:]]*:[[:space:]]*"force_installed"' "$policy" ||
  die "the policy does not force-install the 1Password extension: $policy"

((check_only)) && exit 0

base=${base:-${ZEN_URL%/*}}
base=${base%/}
url="$base/$asset"
work=$(mktemp -d "${TMPDIR:-/tmp}/zen-release.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

curl -fsSL --retry 3 --connect-timeout 10 --max-time 600 \
  -o "$work/$asset" "$url"
actual=$(sha256sum -- "$work/$asset" | cut -d' ' -f1)
[[ $actual == "$ZEN_SHA256_AMD64" ]] ||
  die "sha256 mismatch: wanted $ZEN_SHA256_AMD64, got $actual"

# Preserve the archive's modes: a publisher umask must not strip the
# world-readable and executable bits the browser binaries ship with.
tar -xJpf "$work/$asset" -C "$work"
root=$work/zen
[[ -x $root/zen && -x $root/zen-bin ]] ||
  die "the tarball does not carry the Zen binaries under zen/"
[[ ! -e $payload/opt/zen ]] ||
  die "the output already carries /opt/zen: $payload/opt/zen"

install -d "$payload/opt/zen"
cp -a "$root/." "$payload/opt/zen/"
install -d "$payload/usr/bin"
ln -sfn /opt/zen/zen "$payload/usr/bin/zen"
for size in 16 32 48 64 128; do
  icon=$payload/opt/zen/browser/chrome/icons/default/default${size}.png
  [[ -f $icon ]] || die "missing Zen icon: default${size}.png"
  install -D -m 0644 "$icon" \
    "$payload/usr/share/icons/hicolor/${size}x${size}/apps/zen.png"
done
install -D -m 0644 "$policy" \
  "$payload/opt/zen/distribution/policies.json"
printf 'zen-payload: %s -> %s\n' "$asset" "$payload"
