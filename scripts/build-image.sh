#!/usr/bin/env bash
# Build a derived bootc image locally. Never pushes and never signs.
#
#   scripts/build-image.sh [server|edge|laptop|tang]     # server is the default
#
# One program builds every artifact and the host argument selects which: the
# build context is always the repository root, because the signature policy, its
# registry table, the public key and the sudoers gate live in lib/ and no host
# tree contains them (SDLC #1024).
#
# Each artifact's base tracks a stream tag -- a uCore stream in lib/pins.env, the
# Fedora release in hosts/laptop/pins.env -- and this script resolves that tag's
# digest and passes it as BASE_DIGEST, so a local build records the same
# org.opencontainers.image.base.digest label a CI build does. The build fails
# closed on a digest-pinned or `:latest` base, on a base the registry will not
# resolve, when the public cosign key has not been provisioned, or when a tool
# pin is missing.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)

host=server
case ${1:-} in
  server | edge | laptop | tang) host=$1 ;;
  -h | --help)
    sed -n '2,5p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  '') ;;
  *)
    printf 'build-image: unknown host %s (want server, edge, laptop or tang)\n' "$1" >&2
    exit 2
    ;;
esac

# Which pins file holds the base and the build arguments. The server and the
# edge share lib/pins.env; the laptop keeps its own, because its base is the
# Fedora release it runs and its NymVPN pin is nobody else's. The laptop also
# takes the shared pins from lib/pins.env; its own file is sourced second so it
# wins wherever both name a variable.
case $host in
  server | edge) pins_file=$repo/lib/pins.env ;;
  laptop | tang) pins_file=$repo/hosts/$host/pins.env ;;
esac
pins_name=${pins_file#"$repo"/}
if [[ $host == laptop ]]; then
  # The CI-only pins are lib/pins.env's one copy; the laptop file is sourced
  # second so it wins for its own variables.
  pins_name="lib/pins.env and $pins_name"
  # shellcheck source=/dev/null
  source "$repo/lib/pins.env"
fi
# shellcheck source=/dev/null
source "$pins_file"

# The repository this host publishes to is the host's own fact, not a pin: it is
# a push target, and every host names it IMAGE_REPO so the edge needs no second
# key. A host that keeps no facts file yet still names it in its pins file.
facts_file=$repo/lib/hosts.d/$host.env
if [[ -r $facts_file ]]; then
  # shellcheck source=/dev/null
  source "$facts_file"
fi
: "${IMAGE_REPO:?lib/pins.env or the host facts must name IMAGE_REPO}"

# Everything that differs between the artifacts is named here: the pin that
# holds the base, the repository the image is tagged for, the Containerfile, the
# tool pins it takes as build arguments, the extra local tags, and what the
# operator does next.
case $host in
  server)
    base_var=UCORE_IMAGE
    target_repo=$IMAGE_REPO
    containerfile=hosts/server/Containerfile
    pins=(SOPS_VERSION SOPS_SHA256 AGE_VERSION AGE_SHA256 RESTIC_VERSION RESTIC_SHA256
      ZELLIJ_BUILD_TAG
      PAM_RSSH_VERSION PAM_RSSH_COMMIT)
    next="the host tracks :latest; hosts/server/ignition/operator/derived-image names that tag"
    ;;
  edge)
    base_var=EDGE_IMAGE
    target_repo=$IMAGE_REPO
    containerfile=hosts/edge/Containerfile
    # Caddy and the Python/FUSE packages come from Fedora's repository; restic
    # is the server's hash-pinned release tarball and is the reader's one tool.
    pins=(RESTIC_VERSION RESTIC_SHA256)
    next="the host tracks :latest, so the edge install names that tag"
    ;;
  laptop)
    base_var=BASE_IMAGE
    target_repo=$IMAGE_REPO
    containerfile=hosts/laptop/Containerfile
    # NymVPN ships no Fedora RPM, so the release tarball is vendored and the
    # build verifies it against the two per-architecture hashes
    # scripts/refresh-pins.sh --write derives from the release's checksums.txt.
    pins=(NYM_VERSION NYM_SHA256_AMD64 NYM_SHA256_ARM64 TAILSCALE_VERSION TAILSCALE_SHA256_AMD64 ZELLIJ_BUILD_TAG)
    next="the laptop's bootc switch takes :latest, which the publish workflow moves"
    ;;
  tang)
    base_var=BASE_IMAGE
    target_repo=$IMAGE_REPO
    containerfile=hosts/tang/Containerfile
    # The one vendored tarball: Tailscale has no Fedora package and its vendor
    # repository keeps only the newest build. Nothing else is downloaded.
    pins=(TAILSCALE_VERSION TAILSCALE_SHA256_ARM64)
    # The Pi is arm64 and the base is arm64 by tag, so the build is pinned to the
    # platform instead of the runner's: on an x86 builder this is qemu, on the
    # arm64 runner the publish workflow uses it is native.
    platform=linux/arm64
    next="the runbook stages the update and a person reboots the Pi"
    ;;
esac
base_image=${!base_var}
# The build context is the repository root, never a host tree.
context=$repo
# The baseline extension CI builds lands here for the Containerfile to copy
# (publish-bootc.yml). A local build has no signing key, so the directory exists
# and is empty: the image ships no baseline and the first boot fetches one.
install -d "$context/build/baseline"
: >"$context/build/baseline/.keep"

engine=${ENGINE:-podman}
if ! command -v "$engine" >/dev/null 2>&1; then
  echo "build-image: $engine is not installed; install it or set ENGINE" >&2
  exit 1
fi

case $base_image in
  *:latest)
    echo "build-image: $base_var must be a stream tag, not :latest: $base_image" >&2
    exit 1
    ;;
  *@sha256:*)
    echo "build-image: $base_var must be a stream tag, not a digest: $base_image" >&2
    exit 1
    ;;
  *:*) ;;
  *)
    echo "build-image: $base_var is not a tagged reference: $base_image" >&2
    exit 1
    ;;
esac
# The laptop's base is the Fedora release FEDORA_VERSION selects; any other
# tagged reference would build the session on a base nobody chose.
if [[ $host == laptop && ! $base_image =~ ^quay\.io/fedora/fedora-bootc:[0-9]+$ ]]; then
  echo "build-image: BASE_IMAGE is not a fedora-bootc release tag: $base_image" >&2
  exit 1
fi
# The Pi's base is Fedora IoT, and the arch is part of the tag: a tag without it
# resolves to the x86 image and builds something this board cannot boot.
if [[ $host == tang && ! $base_image =~ ^quay\.io/fedora/fedora-iot:[0-9]+-aarch64$ ]]; then
  echo "build-image: BASE_IMAGE is not a fedora-iot aarch64 release tag: $base_image" >&2
  exit 1
fi
# A caller that already resolved the digest (the publish workflows do, so the run
# summary names it before the build starts) passes it in BASE_DIGEST.
if [[ -z ${BASE_DIGEST:-} ]]; then
  command -v skopeo >/dev/null 2>&1 ||
    {
      echo "build-image: skopeo is not installed; it resolves the base digest" >&2
      exit 1
    }
  BASE_DIGEST=$(skopeo inspect --format '{{.Digest}}' "docker://$base_image")
fi
if [[ ! $BASE_DIGEST =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "build-image: cannot resolve the base digest of $base_image: ${BASE_DIGEST:-none}" >&2
  exit 1
fi
# The label the push step compares against the tag already published. It is the
# boot set's bytes plus the base digest and every resolved build argument, so a
# rebuild at the same inputs leaves `:latest` alone.
# The terminal is smores56/zellij-build's newest release, resolved here like the
# base digest so a new release changes the build argument and no cached layer
# keeps the old binary. Whoever can publish a release there chooses the binary.
if [[ $host == server || $host == laptop ]]; then
  if [[ -z ${ZELLIJ_BUILD_TAG:-} ]]; then
    ZELLIJ_BUILD_TAG=$(curl -fsSL --retry 3 -o /dev/null -w '%{url_effective}' \
      https://github.com/smores56/zellij-build/releases/latest) || ZELLIJ_BUILD_TAG=
    ZELLIJ_BUILD_TAG=${ZELLIJ_BUILD_TAG##*/}
  fi
  if [[ ! $ZELLIJ_BUILD_TAG =~ ^zellij-[0-9a-f]{7}-p[1-9][0-9]*$ ]]; then
    echo "build-image: cannot resolve the zellij-build release: ${ZELLIJ_BUILD_TAG:-none}" >&2
    exit 1
  fi
fi
# The hash is taken after every resolution, because a resolved argument is part
# of what the image is: a new terminal release changes the bytes without changing
# a tracked file, and a label that ignored it would have the push step skip the
# only build that could ship it.
boot_args=()
if [[ -n ${ZELLIJ_BUILD_TAG:-} ]]; then
  boot_args=(--arg "ZELLIJ_BUILD_TAG=$ZELLIJ_BUILD_TAG")
fi
boot_inputs=$("$repo/scripts/boot-inputs.sh" --host "$host" --base "$BASE_DIGEST" "${boot_args[@]}")
# The signing key is the repository's single one, shared by every artifact, and
# the publish workflow proves the Environment's private half matches it.
if [[ ! -s $repo/lib/containers/cosign.pub ]]; then
  echo "build-image: lib/containers/cosign.pub is missing. Run hosts/server/runbook.md, "Sign and publish the image"." >&2
  exit 1
fi
if ! grep -q 'BEGIN PUBLIC KEY' "$repo/lib/containers/cosign.pub"; then
  echo "build-image: lib/containers/cosign.pub is not a PEM public key" >&2
  exit 1
fi
for var in "${pins[@]}"; do
  [[ -n ${!var:-} ]] || {
    echo "build-image: $var is unset in $pins_name" >&2
    exit 1
  }
done

# One tag, the one a host follows: publishing moves `latest` and nothing else,
# so the local build is tagged with it and what the publish job pushes is what
# this command just built.
tag=latest
image="${target_repo}:${tag}"

build_args=()
for var in "${pins[@]}"; do
  build_args+=(--build-arg "$var=${!var}")
done
platform_args=()
if [[ -n ${platform:-} ]]; then
  platform_args=(--platform "$platform")
fi
tag_args=(-t "$image")

"$engine" build \
  "${platform_args[@]}" \
  --build-arg "BASE_IMAGE=$base_image" \
  --build-arg "BASE_DIGEST=$BASE_DIGEST" \
  "${build_args[@]}" \
  --label "org.opencontainers.image.revision=$(git -C "$repo" rev-parse HEAD)" \
  --label "org.smores.boot-inputs=$boot_inputs" \
  -f "$context/$containerfile" \
  "${tag_args[@]}" \
  "$context"

echo "built $image on $base_image@$BASE_DIGEST"
if [[ -n ${GITHUB_OUTPUT:-} ]]; then
  printf 'boot-inputs=%s\n' "$boot_inputs" >>"$GITHUB_OUTPUT"
  # The publish job's lint step runs against exactly what was built.
  printf 'image=%s\n' "$image" >>"$GITHUB_OUTPUT"
fi
echo "next: $engine push $image; sign the pushed digest; $next"
