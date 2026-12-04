#!/usr/bin/env bash
# Copy every application image into ghcr.io/smores56/homelab-platform and sign
# what lands there with the homelab cosign key.
#
# The runtime default-reject policy accepts no upstream registry, so this is the
# only way an application image reaches the host. The copy is by tag, not by
# digest: the table's upstream reference is the hold, and `:latest` in our
# namespace is what moves when upstream's tag moves, so the host's
# `AutoUpdate=registry` and `--pull=always` see an update without a commit here.
# `--all` keeps the multi-arch index intact. The signature is ours because it
# carries our repository identity.
#
# The proof is "the tag I pushed resolves to the digest I signed": the mirror
# reads `:latest` back, signs that digest and every platform manifest under it,
# then reads `:latest` again and refuses the push if the tag moved between the
# two reads. A moved tag between signing and reading is the one race that would
# leave the host fetching an unsigned index.
#
# Runs in CI (.github/workflows/publish-app-images.yml) where the private key is
# an environment secret. Never run with a key in argv.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo"
# shellcheck source=./quadlet-images.sh disable=SC1091
source scripts/quadlet-images.sh

: "${COSIGN_PRIVATE_KEY:?COSIGN_PRIVATE_KEY is not set}"
cosign_bin=${COSIGN_BIN:-cosign}
skopeo_bin=${SKOPEO_BIN:-skopeo}
authfile=${AUTHFILE:-${DOCKER_CONFIG:-$HOME/.docker}/config.json}

if [[ ! -s lib/containers/cosign.pub ]]; then
  echo "mirror-quadlet-images: lib/containers/cosign.pub is missing; nothing to verify against" >&2
  exit 1
fi

# containers/image verifies the manifest it copies, and reads the legacy
# lookaside tag rather than the OCI 1.1 referrer bundle cosign >=3 writes by
# default. For an index the manifest it copies is the platform manifest a plain
# podman or Quadlet pull selects, so the index signature alone leaves the host
# rejecting the image with "A signature was required, but no signature exists".
sign_and_prove() {
  local ref=$1 digest=${1##*@}
  # The same flag set the publish workflows use: the legacy `.sig` tag, never
  # the OCI 1.1 referrer bundle a newer cosign writes by default.
  "$cosign_bin" sign --key env://COSIGN_PRIVATE_KEY --yes \
    --new-bundle-format=false --use-signing-config=false "$ref"
  "$skopeo_bin" inspect --raw --authfile "$authfile" \
    "docker://${ref%@*}:${digest/:/-}.sig" >/dev/null
  "$cosign_bin" verify --key lib/containers/cosign.pub "$ref"
}

# app_repo and the lookup helpers come from the sourced table.
# shellcheck disable=SC2154
while IFS= read -r name; do
  # A built row is published, signed and proved by its own workflow; there is no
  # upstream image to copy and `:latest` is the build's own push.
  if upstream=$(app_image_built "$name"); then
    echo "mirror-quadlet-images: skipping $name, which publish-images.yml builds from $upstream"
    continue
  fi
  src=$(app_image_source "$name")
  dst=docker://$app_repo/$name:latest

  echo "mirror-quadlet-images: copying $src"
  "$skopeo_bin" copy --all --authfile "$authfile" "$src" "$dst"

  landed=$("$skopeo_bin" inspect --no-tags --authfile "$authfile" --format '{{.Digest}}' "$dst")

  sign_and_prove "$app_repo/$name@$landed"
  index=$(mktemp)
  trap 'rm -f "$index"' EXIT
  "$skopeo_bin" inspect --raw --authfile "$authfile" "docker://$app_repo/$name@$landed" >"$index"
  while IFS= read -r platform; do
    sign_and_prove "$app_repo/$name@$platform"
  done < <(app_image_platform_digests <"$index")
  rm -f "$index"
  trap - EXIT

  # The tag is the contract: a pull of `:latest` resolves to the index that was
  # just signed, or the host would fetch an index this run never signed.
  now=$("$skopeo_bin" inspect --no-tags --authfile "$authfile" --format '{{.Digest}}' "$dst")
  if [[ $now != "$landed" ]]; then
    echo "mirror-quadlet-images: $name:latest moved from $landed to $now while signing" >&2
    exit 1
  fi
  # The host has no registry credential: bootc pulls with an unverified
  # reference and the Quadlets pull with the default-reject policy, both
  # anonymously. A private package would 401 on the first boot after deploy, so
  # the push is not finished until an anonymous read works.
  anon=$("$skopeo_bin" inspect --no-tags --format '{{.Digest}}' "$dst" 2>/dev/null) || anon=''
  if [[ $anon != "$landed" ]]; then
    echo "mirror-quadlet-images: $name:latest does not resolve to the signed $landed for an anonymous reader (got ${anon:-nothing}); make the package public" >&2
    exit 1
  fi
  echo "mirror-quadlet-images: $name is signed and publicly readable at :latest ($landed)"
done < <(app_image_names)
