# shellcheck shell=bash
# --- pins -------------------------------------------------------------------

if pins=$(bash -c 'set -euo pipefail; source "$1"; printf "%s\n" "$BASE_IMAGE"' _ pins.env 2>/dev/null); then
  ok "pins.env sources"
else
  bad "pins.env sources"
  pins=""
fi

# The base is the moving release tag, not a digest: quay collects the manifests
# behind that tag within hours, so a written-down digest rots into
# `manifest unknown`. The build resolves the tag and records the digest in the
# image's org.opencontainers.image.base.digest label instead.
if [[ $pins =~ ^quay\.io/fedora/fedora-bootc:[0-9]+$ ]]; then
  ok "BASE_IMAGE is the fedora-bootc release tag"
else
  bad "BASE_IMAGE is the fedora-bootc release tag" "$pins"
fi

if [[ ! $pins =~ @sha256: && ! $pins =~ :latest$ ]]; then
  ok "BASE_IMAGE is neither digest-pinned nor a latest tag"
else
  bad "BASE_IMAGE is neither digest-pinned nor a latest tag" "$pins"
fi

# FEDORA_VERSION is the knob; a tag that drifts from it would track a release
# nobody chose.
fedora_version=$(bash -c 'set -euo pipefail; source "$1"; printf "%s\n" "$FEDORA_VERSION"' _ pins.env 2>/dev/null)
if [[ -n $fedora_version && $pins == "quay.io/fedora/fedora-bootc:${fedora_version}" ]]; then
  ok "BASE_IMAGE tracks the FEDORA_VERSION release"
else
  bad "BASE_IMAGE tracks the FEDORA_VERSION release" "FEDORA_VERSION=${fedora_version:-none} BASE_IMAGE=$pins"
fi
