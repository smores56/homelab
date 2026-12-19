# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# pins: the external references this image consumes, and the shape each pin must keep.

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

# The CI-only binaries' pins are the repository's, one copy in units/platform/state/pins.env: a
# second COSIGN_ pin here could name a hash the server's and edge's publishes do
# not install, and nothing else compares the two. The publish workflow takes
# cosign from the shared action and nowhere else, so the script it runs is the
# whole chain from the pin to the installed binary.
installer=infra/scripts/install-ci-tools.sh
if ! grep -q '^COSIGN_' pins.env &&
  grep -q '^COSIGN_SHA256=' "$repo/units/platform/state/pins.env" &&
  grep -q '^COSIGN_ARM64_SHA256=' "$repo/units/platform/state/pins.env" &&
  grep -qF 'uses: ./.github/actions/install-ci-tools' "$bootc_workflow" &&
  grep -qF '. "$root/units/platform/state/pins.env"' "$repo/$installer" &&
  grep -qF 'sha256=$COSIGN_SHA256' "$repo/$installer" &&
  grep -qF 'sha256=$COSIGN_ARM64_SHA256' "$repo/$installer"; then
  ok "the CI-only pins come from units/platform/state/pins.env"
else
  bad "the CI-only pins come from units/platform/state/pins.env" \
    "pins.env repeats a COSIGN_ pin, or the publish path stopped taking cosign from $installer"
fi

# The laptop terminal's GNU release is the extension's pin, not the laptop pins
# file: that pin lives under the sysext tree so the publish's input digest covers
# it, while units/platform/state/pins.env holds the server image's musl binary pin. The
# build script must take units/platform/state/pins.env before the laptop file, or the
# server's IMAGE_REPO wins and the image is tagged into the server repo.
lib_source=$(grep -n '^  source "\$repo/units/platform/state/pins.env"$' "$repo/infra/scripts/build-image.sh" | cut -d: -f1)
own_source=$(grep -n '^source "\$pins_file"$' "$repo/infra/scripts/build-image.sh" | cut -d: -f1)
if ! grep -q '^ZELLIJ_' pins.env &&
  grep -q '^ZELLIJ_TAG=v' sysext/zellij.env &&
  [[ -n $lib_source && -n $own_source && $lib_source -lt $own_source ]]; then
  ok "the terminal release is the extension's pin and build-image.sh sources units/platform/state/pins.env first"
else
  bad "the terminal release is the extension's pin and build-image.sh sources units/platform/state/pins.env first" \
    "hosts/laptop/pins.env names a ZELLIJ_ variable, the extension pin is missing, or build-image.sh no longer sources units/platform/state/pins.env first"
fi

# units/platform/state/pins.env is sourced first for the shared pins, so the laptop's own base
# and the host facts' repository must be named here and in units/platform/state/hosts.d.
if grep -q '^BASE_IMAGE=' pins.env && grep -q '^IMAGE_REPO=' "$repo/units/platform/state/hosts.d/laptop.env"; then
  ok "the laptop names its base and repository"
else
  bad "the laptop names its base and repository" \
    "BASE_IMAGE must be in pins.env and IMAGE_REPO in units/platform/state/hosts.d/laptop.env"
fi
