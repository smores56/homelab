#!/usr/bin/env bash
# Build a signed system-extension DDI from a host's /usr and optional /opt payload.
#
#   units/hosts/laptop/state/sysext/build.sh --host laptop --source <dir> \
#     --out <dir> --key <pem> --cert <pem> --release-image <ref>
#
# Only the laptop still carries a runtime extension; the server and edge have
# none.
#
# <source> is a /usr tree (it must contain usr/) and may also carry opt/, which
# the recipe copies and labels with the rest of the stage. It adds
# usr/lib/extension-release.d/extension-release.<host> from the host id in
# units/platform/state/hosts.d and the release image's tag, and runs systemd-repart
# --make-ddi=sysext. The DDI carries its verity signature; the caller publishes
# it and the host's merge verifies it.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../../.." && pwd)

usage() {
  printf 'usage: %s --host laptop --source <dir> --out <dir> --key <pem> --cert <pem> --release-image <ref> [--file-contexts <path>]\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-build: %s\n' "$*" >&2
  exit 2
}

host='' source='' out='' key='' cert='' file_contexts='' release_image=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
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
    --key)
      key=${2:-}
      shift 2
      ;;
    --cert)
      cert=${2:-}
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
[[ -n $host && -n $source && -n $out && -n $key && -n $cert && -n $release_image ]] || {
  usage
  exit 2
}

case $host in
  laptop) ;;
  *) die "unknown host: $host" ;;
esac
[[ -d $source/usr ]] || die "source is not a /usr tree: $source"
[[ -s $key ]] || die "missing key: $key"
[[ -s $cert ]] || die "missing certificate: $cert"
# The release file must match the target's os-release, and systemd ignores a
# mismatch at log_debug rather than refusing it. The release is the tag of the
# image the payload and the target policy are resolved from (the caller's
# `SYSEXT_RELEASE_IMAGE`), so a hand-written fact cannot disagree with it: the
# version is that tag, and a reference without a numeric tag is refused here.
release_name=${release_image##*/}
release_version=${release_name##*:}
[[ $release_name != "$release_version" && $release_version =~ ^[0-9]+$ ]] ||
  die "release image has no numeric release tag: $release_image"
# Debian ships systemd's tools under /usr/lib/systemd as well as PATH, and an
# image that keeps only the former still has the recipe's one dependency.
if command -v systemd-repart >/dev/null; then
  repart=$(command -v systemd-repart)
elif [[ -x /usr/lib/systemd/systemd-repart ]]; then
  repart=/usr/lib/systemd/systemd-repart
else
  die 'systemd-repart is missing'
fi
command -v mkfs.erofs >/dev/null || die 'mkfs.erofs is missing; install erofs-utils'

facts=$repo/units/platform/state/hosts.d/$host.env
[[ -r $facts ]] || die "no host facts: $facts"
# shellcheck source=/dev/null
source "$facts"
: "${SYSEXT_ID:?the host facts must name SYSEXT_ID}"

# The staging tree lives on the caller's filesystem, not on the build machine's
# /tmp: the labeler writes security.selinux, and a container's own overlay in CI
# answers EOPNOTSUPP for that namespace while the mounted workspace does not.
install -d "$out"
stage=$(mktemp -d "$out/.stage.XXXXXX")
trap 'find "$stage" -mindepth 1 -delete' EXIT
install -d "$stage/usr"
cp -a "$source/usr/." "$stage/usr/"
if [[ -d $source/opt ]]; then
  install -d "$stage/opt"
  cp -a "$source/opt/." "$stage/opt/"
fi
# The payload is the package set Terra built for the architecture it was downloaded on,
# so a DDI built here is for this machine's architecture and says so: the merge
# matches ARCHITECTURE by exact string, and a sysext with no ARCHITECTURE merges
# onto any machine, including one whose binaries cannot run.
case $(uname -m) in
  x86_64) architecture=x86-64 ;;
  aarch64) architecture=arm64 ;;
  *) die "no systemd architecture name for $(uname -m)" ;;
esac

install -d "$stage/usr/lib/extension-release.d"
printf 'ID=%s\nVERSION_ID=%s\nARCHITECTURE=%s\n' \
  "$SYSEXT_ID" "$release_version" "$architecture" \
  >"$stage/usr/lib/extension-release.d/extension-release.$host"
# Merged files keep the xattr they were shipped with, so the whole payload --
# /usr and /opt alike -- is labeled before it is packed (T3b): a DDI built
# off-distro is otherwise unlabeled, and a merged directory takes the
# extension's label over the host's.
label_args=(--root "$stage")
if [[ -n $file_contexts ]]; then
  label_args+=(--file-contexts "$file_contexts")
fi
"$repo/units/hosts/laptop/state/sysext/label.sh" "${label_args[@]}"

raw=$out/$host.sysext.raw
"$repart" --make-ddi=sysext --copy-source="$stage" \
  --private-key="$key" --certificate="$cert" "$raw"
sha256sum "$raw"
