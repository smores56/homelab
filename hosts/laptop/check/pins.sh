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

# The CI-only binaries' pins are the repository's, one copy in lib/pins.env: a
# second COSIGN_ pin here could name a hash the server's and edge's publishes do
# not install, and nothing else compares the two. The publish workflow takes
# cosign from the shared action and nowhere else, so the script it runs is the
# whole chain from the pin to the installed binary.
installer=scripts/install-ci-tools.sh
if ! grep -q '^COSIGN_' pins.env &&
  grep -q '^COSIGN_SHA256=' "$repo/lib/pins.env" &&
  grep -qF 'uses: ./.github/actions/install-ci-tools' "$bootc_workflow" &&
  grep -qF '. "$root/lib/pins.env"' "$repo/$installer" &&
  grep -qF 'cosign "$COSIGN_SHA256"' "$repo/$installer"; then
  ok "the CI-only pins come from lib/pins.env"
else
  bad "the CI-only pins come from lib/pins.env" \
    "pins.env repeats a COSIGN_ pin, or the publish path stopped taking cosign from $installer"
fi

# The laptop's terminal pin is the repository's too, for the same reason as
# cosign: a second ZELLIJ_ hash here could name an artifact the build does not
# install. The build script must take lib/pins.env before the laptop file, or
# the server's IMAGE_REPO wins and the image is tagged into the server repo.
lib_source=$(grep -n '^  source "\$repo/lib/pins.env"$' "$repo/scripts/build-image.sh" | cut -d: -f1)
own_source=$(grep -n '^source "\$pins_file"$' "$repo/scripts/build-image.sh" | cut -d: -f1)
if ! grep -q '^ZELLIJ_' pins.env &&
  grep -q '^ZELLIJ_DESKTOP_SHA256=' "$repo/lib/pins.env" &&
  grep -q '^ZELLIJ_VERSION=' "$repo/lib/pins.env" &&
  grep -q '^ZELLIJ_BUILD_TAG=' "$repo/lib/pins.env" &&
  [[ -n $lib_source && -n $own_source && $lib_source -lt $own_source ]]; then
  ok "the Zellij desktop pin comes from lib/pins.env"
else
  bad "the Zellij desktop pin comes from lib/pins.env" \
    "the laptop file repeats a ZELLIJ_ pin, or build-image.sh no longer sources lib/pins.env first"
fi

desktop_sha=$(bash -c 'set -euo pipefail; source "$1"; printf "%s" "$ZELLIJ_DESKTOP_SHA256"' _ "$repo/lib/pins.env" 2>/dev/null)
if [[ $desktop_sha =~ ^[0-9a-f]{64}$ ]]; then
  ok "ZELLIJ_DESKTOP_SHA256 is a tarball digest"
else
  bad "ZELLIJ_DESKTOP_SHA256 is a tarball digest" "ZELLIJ_DESKTOP_SHA256=${desktop_sha:-none}"
fi

build_tag=$(bash -c 'set -euo pipefail; source "$1"; printf "%s" "$ZELLIJ_BUILD_TAG"' _ "$repo/lib/pins.env" 2>/dev/null)
if [[ $build_tag =~ ^zellij-[0-9a-f]{7}-p[1-9][0-9]*$ ]]; then
  ok "ZELLIJ_BUILD_TAG names the zellij build commit"
else
  bad "ZELLIJ_BUILD_TAG names the zellij build commit" "ZELLIJ_BUILD_TAG=${build_tag:-none}"
fi

# lib/pins.env is sourced first for the shared pins, so the laptop's own base
# and the host facts' repository must be named here and in lib/hosts.d.
if grep -q '^BASE_IMAGE=' pins.env && grep -q '^IMAGE_REPO=' "$repo/lib/hosts.d/laptop.env"; then
  ok "the laptop names its base and repository"
else
  bad "the laptop names its base and repository" \
    "BASE_IMAGE must be in pins.env and IMAGE_REPO in lib/hosts.d/laptop.env"
fi
