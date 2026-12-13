#!/usr/bin/env bash
# Build the baseline DDI a host image ships.
#
# The image carries no runtime plane by construction (T3b removed it), and the
# first boot is the one moment the network may not be there to fetch one: the
# timer is a day away. CI therefore builds this host's payload into a signed DDI
# and the image ships it, so `sysext-update --boot` can install and merge the
# plane before anything that reads it starts.
#
# The labels need a privileged writer and the key is a secret, so CI runs this
# through sudo exactly as the release recipe (publish-sysext.yml) does. The
# staging tree is placed beside the output rather than in /tmp: the labeler
# writes security.selinux, which a tmpfs answers EOPNOTSUPP for.
#
#   infra/lib/sysext/baseline.sh --host laptop --out build/baseline/laptop.sysext.raw \
#     --key key.pem --cert cert.pem --release-image <ref> --file-contexts <policy file>
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)

usage() {
  printf 'usage: %s --host <server|edge|laptop> --out <file> --key <pem> --cert <pem> --release-image <ref> [--file-contexts <path>]\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-baseline: %s\n' "$*" >&2
  exit 2
}

host='' out='' key='' cert='' file_contexts='' release_image=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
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
[[ -n $host && -n $out && -n $key && -n $cert && -n $release_image ]] || {
  usage
  exit 2
}

# The release path refuses a payload row the image also installs or greenboot
# requires before it signs; the baseline is the same payload built by a second
# caller, so it holds the same line here rather than only in that workflow.
args=(--manifest "$repo/hosts/$host/sysext/payload.tsv"
  --image "$repo/hosts/$host/Containerfile")
boundary=$repo/hosts/$host/rootfs/usr/share/homelab/deploy-units.txt
[[ -r $boundary ]] && args+=(--boundary "$boundary")
"$repo/infra/lib/sysext/check-boundary.sh" "${args[@]}"

install -d "$(dirname -- "$out")"
work=$(mktemp -d "$(dirname -- "$out")/.baseline.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

"$repo/infra/lib/sysext/stage.sh" --host "$host" --out "$work/payload"
build_args=(--host "$host" --source "$work/payload" --out "$work/out" --key "$key" --cert "$cert"
  --release-image "$release_image")
[[ -n $file_contexts ]] && build_args+=(--file-contexts "$file_contexts")
"$repo/infra/lib/sysext/build.sh" "${build_args[@]}"
# Renamed over the destination: a build interrupted mid-copy must not leave a
# truncated DDI where the image's COPY would ship it.
install -m 0644 -- "$work/out/$host.sysext.raw" "$out.new"
mv -f -- "$out.new" "$out"

sha256sum "$out"
