#!/usr/bin/env bash
# Provision the tang Pi's SD card from the pinned Fedora IoT raw image.
#
#   hosts/tang/scripts/provision-sd.sh --media /dev/sdX
#   hosts/tang/scripts/provision-sd.sh --image <downloaded raw.xz>
#
# The image URL and hash are pinned in hosts/tang/pins.env. Without --image the
# script downloads into the user cache, verifies with sha256sum -c, and refuses
# before opening the card on a mismatch. Once verified it renders the operator
# Ignition with render-ignition.sh and embeds it in the card with
# arm-image-installer --ignition, so no HTTP server is part of first boot.
#
# Without --media the script stops after the checksum: that is the offline
# pre-flight for a download, and the reason a mismatch never reaches a card.
set -euo pipefail

host=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=pins.env disable=SC1091
source "$host/pins.env"

media=''
image=''
target=rpi3

usage() {
  cat <<'EOF' >&2
usage: provision-sd.sh [--media DEVICE] [--image FILE] [--target BOARD]
  --media   block device to write, such as /dev/sdX; omitted means verify only
  --image   an already-downloaded image; it is still hash-checked
  --target  arm-image-installer target (default: rpi3)
EOF
  exit 2
}

while (($#)); do
  case "$1" in
    --media)
      media=${2:?--media needs a value}
      shift
      ;;
    --image)
      image=${2:?--image needs a value}
      shift
      ;;
    --target)
      target=${2:?--target needs a value}
      shift
      ;;
    -h | --help) usage ;;
    *) usage ;;
  esac
  shift
done

[[ $FEDORA_IOT_RAW_URL =~ ^https://[A-Za-z0-9./_-]+\.raw\.xz$ ]] ||
  {
    echo "provision-sd: pins.env FEDORA_IOT_RAW_URL is not an https raw image URL" >&2
    exit 1
  }
[[ $FEDORA_IOT_RAW_SHA256 =~ ^[0-9a-f]{64}$ ]] ||
  {
    echo "provision-sd: pins.env FEDORA_IOT_RAW_SHA256 is not a sha256" >&2
    exit 1
  }

tmp=''
part=''
cleanup() {
  [[ -n $part ]] && rm -f "$part"
  [[ -n $tmp ]] && rm -rf "$tmp"
}
trap cleanup EXIT

# verify <file>: the pinned hash line is the only expected value, and a mismatch
# exits before the caller can open the card.
verify() {
  local file=$1
  if ! printf '%s  %s\n' "$FEDORA_IOT_RAW_SHA256" "$file" | sha256sum -c -; then
    echo "provision-sd: refusing to write: $file does not match the pinned sha256 $FEDORA_IOT_RAW_SHA256" >&2
    exit 1
  fi
}

if [[ -n $image ]]; then
  [[ -f $image ]] || {
    echo "provision-sd: no image at $image" >&2
    exit 1
  }
  verify "$image"
else
  cache=${XDG_CACHE_HOME:-$HOME/.cache}/homelab-tang
  mkdir -p "$cache"
  image=$cache/$(basename -- "$FEDORA_IOT_RAW_URL")
  if [[ ! -f $image ]]; then
    part=$image.part
    echo "provision-sd: downloading $FEDORA_IOT_RAW_URL" >&2
    curl --fail --location --proto '=https' --retry 3 --output "$part" "$FEDORA_IOT_RAW_URL"
    verify "$part"
    mv "$part" "$image"
    part=''
  else
    verify "$image"
  fi
fi

if [[ -z $media ]]; then
  echo "provision-sd: verified $image" >&2
  echo "provision-sd: no --media, so verification only; pass --media /dev/sdX to write the card" >&2
  exit 0
fi

[[ -b $media ]] || {
  echo "provision-sd: --media is not a block device: $media" >&2
  exit 1
}
command -v arm-image-installer >/dev/null 2>&1 || {
  echo "provision-sd: arm-image-installer is not installed" >&2
  exit 1
}

tmp=$(mktemp -d)
"$host/scripts/render-ignition.sh" --output "$tmp/tang.ign"

arm-image-installer --image="$image" --target="$target" --media="$media" \
  --resizefs --ignition="$tmp/tang.ign"

echo "provision-sd: wrote $media; the installer embedded /ignition/config.ign" >&2
