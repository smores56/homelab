#!/usr/bin/env bash
# Build an unsigned system-extension DDI for one named layer of a host.
#
#   units/platform/state/sysext/build.sh --host laptop --layer laptop-session-apps \
#     --source <dir> --out <dir> --release-image <ref>
#
# The layer manifest under units/hosts/<host>/state/sysext/layers/<layer>/
# names the layer: its host-qualified name becomes the asset
# <host>-<layer>.sysext.raw and the matching extension-release.<name>, and its
# declared unit lifecycle metadata is written into that release file
# (EXTENSION_RELOAD_MANAGER, EXTENSION_RESTART_UNITS,
# EXTENSION_RELOAD_OR_RESTART_UNITS).
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../../.." && pwd)

usage() {
  printf 'usage: %s --host <host> [--layer <layer>] --source <dir> --out <dir> --release-image <ref> [--file-contexts <path>]\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-build: %s\n' "$*" >&2
  exit 2
}

host='' layer='' source='' out='' file_contexts='' release_image=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    --layer)
      layer=${2:-}
      shift 2
      ;;
    --source)
      source=${2:-}
      shift 2
      ;;
    --out)
      out=${2:-}
      shift 2
      ;;
    --file-contexts)
      file_contexts=${2:-}
      shift 2
      ;;
    --release-image)
      release_image=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $host && -n $source && -n $out && -n $release_image ]] || {
  usage
  exit 2
}

resolve_args=(resolve --repo "$repo" --host "$host")
[[ -n $layer ]] && resolve_args+=(--layer "$layer")
resolved=$(python3 "$self_dir/layer.py" "${resolve_args[@]}") || exit 2
eval "$resolved"

case $host in
  laptop) ;;
  *) die "only the laptop host carries sysext layers: $host" ;;
esac
[[ -d $source/usr ]] || die "source is not a /usr tree: $source"
[[ ! -e $source/etc ]] || die "the payload carries /etc: $source/etc"
[[ ! -e $source/var ]] || die "the payload carries /var: $source/var"
[[ ! -e $source/run ]] || die "the payload carries /run: $source/run"
# The release file must match the target's os-release, and systemd ignores a
# mismatch at log_debug rather than refusing it. The release is the tag of the
# image the payload and the target policy are resolved from, so the version is
# that tag, and a reference without a numeric tag is refused here.
release_name=${release_image##*/}
release_version=${release_name##*:}
[[ $release_name != "$release_version" && $release_version =~ ^[0-9]+$ ]] ||
  die "release image has no numeric release tag: $release_image"
if command -v systemd-repart >/dev/null; then
  repart=$(command -v systemd-repart)
elif [[ -x /usr/lib/systemd/systemd-repart ]]; then
  repart=/usr/lib/systemd/systemd-repart
else
  die 'systemd-repart is missing'
fi
command -v mkfs.erofs >/dev/null || die 'mkfs.erofs is missing; install erofs-utils'

# The only layered host is the uCore minimal laptop; its os-release ID is
# fedora (VARIANT_ID is ucore, which systemd-sysext does not match on). The
# release image names the matching Fedora release number used as VERSION_ID.
release_id=fedora

install -d "$out"
stage=$(mktemp -d "$out/.stage.XXXXXX")
trap 'find "$stage" -mindepth 1 -delete' EXIT
install -d "$stage/usr"
cp -a "$source/usr/." "$stage/usr/"
if [[ -d $source/opt ]]; then
  install -d "$stage/opt"
  cp -a "$source/opt/." "$stage/opt/"
fi
# The payload is the package set built for the architecture it was downloaded
# on, so a DDI built here is for this machine's architecture and says so.
case $(uname -m) in
  x86_64) architecture=x86-64 ;;
  aarch64) architecture=arm64 ;;
  *) die "no systemd architecture name for $(uname -m)" ;;
esac

install -d "$stage/usr/lib/extension-release.d"
release_file=$stage/usr/lib/extension-release.d/$LAYER_EXTENSION_RELEASE
{
  printf 'ID=%s\nVERSION_ID=%s\nARCHITECTURE=%s\n' \
    "$release_id" "$release_version" "$architecture"
  if [[ $RELOAD_MANAGER == 1 ]]; then
    printf 'EXTENSION_RELOAD_MANAGER=1\n'
  fi
  if [[ -n $RESTART_UNITS ]]; then
    printf 'EXTENSION_RESTART_UNITS=%s\n' "$RESTART_UNITS"
  fi
  if [[ -n $RELOAD_OR_RESTART_UNITS ]]; then
    printf 'EXTENSION_RELOAD_OR_RESTART_UNITS=%s\n' "$RELOAD_OR_RESTART_UNITS"
  fi
} >"$release_file"

# Merged files keep the xattr they were shipped with, so the whole payload --
# each layer's /usr and /opt alike -- is labeled before it is packed (T3b).
label_args=(--root "$stage")
if [[ -n $file_contexts ]]; then
  label_args+=(--file-contexts "$file_contexts")
fi
"$self_dir/label.sh" "${label_args[@]}"

# systemd-repart's --make-ddi=sysext always signs the verity image and requires
# signing material. A layer is unsigned, so define just the erofs root
# partition instead; Type=root resolves to the local architecture root
# partition the DDI spec expects.
definitions=$(mktemp -d "$out/.repart.XXXXXX")
trap 'find "$stage" -mindepth 1 -delete; rm -rf "$definitions"' EXIT
{
  printf '[Partition]\n'
  printf 'Type=root\n'
  printf 'Format=erofs\n'
  printf 'CopyFiles=/usr:/usr\n'
  if [[ -d $stage/opt ]]; then
    printf 'CopyFiles=/opt:/opt\n'
  fi
  printf 'Minimize=best\n'
} >"$definitions/10-root.conf"

raw=$out/$LAYER_ASSET
rm -f "$raw"
"$repart" --definitions="$definitions" --empty=create --size=auto --seed=random \
  --offline=yes --dry-run=no --copy-source="$stage" "$raw"
sha256sum "$raw"
