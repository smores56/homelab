#!/usr/bin/env bash
# Strict file-boundary validation between the bootc image and sysext layers.
#
#   units/platform/state/sysext/check-boundary.sh --host laptop --image <Containerfile>
#   units/platform/state/sysext/check-boundary.sh --manifest <payload.tsv> --image <Containerfile>
#   units/platform/state/sysext/check-boundary.sh --host laptop --image <Containerfile> \
#     --payload laptop-session-apps=<staged-dir>
#
# The checker refuses an /etc payload path, a file shipped by more than one layer
# or by both the image and a layer (directories may overlap), a boot-contract
# unit riding a layer, and an image Quadlet outside the boot path. Generated file
# lists from staged payload directories (--payload) or explicit lists (--files)
# are compared by exact path, never by shadowing order.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../../.." && pwd)
exec python3 "$self_dir/layer.py" check --repo "$repo" "$@"
