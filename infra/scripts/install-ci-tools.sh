#!/usr/bin/env bash
# Installs the pinned CI binaries. Versions and SHA-256 digests are explicit so a
# retagged or replaced upstream asset fails the checksum instead of running.
set -euo pipefail

dest=${1:-$HOME/.local/bin}
# bats installs bin/, libexec/ and infra/lib/ under a prefix, so dest must be its bin:
# checking after the install would run install.sh somewhere else first.
dest=${dest%/}
case $(basename -- "$dest") in
  bin) ;;
  *)
    printf 'install-ci-tools: dest must be a directory named bin, got %s\n' "$dest" >&2
    exit 2
    ;;
esac
mkdir -p "$dest"
root=$(cd -- "$(dirname -- "$0")/../.." && pwd)
# shellcheck source=/dev/null
. "$root/infra/lib/pins.env"

TOFU_VERSION=1.13.9
TOFU_SHA256=bc44eb6b06446ba83bd4072114891987f590f66cca712737a7f1147c50c539ce

# The gate's test runner, and the job queue `bats --jobs` shells out to. GNU
# parallel publishes no prebuilt binary; its tarball ships the script.
BATS_VERSION=1.14.0
BATS_SHA256=bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177
PARALLEL_VERSION=20261122
PARALLEL_SHA256=95d3f68a482561c68fbc1a136b7e10098b7068493451b53380b322388403aa6f
# bats searches only $BATS_LIB_PATH, whose default is /usr/lib/bats;
# tests/helpers.bash points it here, so no root and one path on every host.
BATS_SUPPORT_VERSION=0.3.0
BATS_SUPPORT_SHA256=7815237aafeb42ddcc1b8c698fc5808026d33317d8701d5ec2396e9634e2918f
BATS_ASSERT_VERSION=2.2.4
BATS_ASSERT_SHA256=e305df20c4c36cba4570e10f1cd824efb1ae71d88b5ef474550781ebee04192f
BATS_LIB_DEST=${BATS_LIB_DEST:-${XDG_DATA_HOME:-$HOME/.local/share}/bats}

# The Python tool environment's runner: ruff, ty and pytest are pinned in
# uv.lock and installed from it, so this is the only Python binary fetched. The
# release tarball ships `uv` and `uvx`, both named for the target.
UV_VERSION=0.13.8
UV_SHA256=5acfd9177cfecf0bf87578f059728215ccc884388988f55f7a65041b57387d91

# The shell formatter the lint area runs. shfmt publishes the binary alone,
# like sops.
SHFMT_VERSION=3.14.1
SHFMT_SHA256=76e77641faa025814b77f153b29796b8e6fa2fca03e0c76a691608b86c7ea7bf

# actionlint is a mise tool on a laptop and absent from a fresh runner, where
# infra/tests/actionlint.bats would only skip. CI installs the same version so
# a workflow edit is validated instead of budgeted away.
ACTIONLINT_VERSION=1.7.12
ACTIONLINT_SHA256=8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8

# Pants is opt-in: the native binary is 134 MB and only the required `check`
# job runs it, so no other job pays the download. The asset embeds its own
# Python 3.14; the release publishes no checksum, so the pin is the digest of
# that immutable asset.
PANTS_VERSION=2.32.2
PANTS_SHA256=9d6a81a66861e0a9bf5695300d2c70e4d195400fae777e3699db4771c27983e5

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# ftp.gnu.org is the only source for parallel and it stalls rather than refuses:
# a job on 2026-11-26 spent 134 s of its 5-minute timeout failing to connect,
# which the retry cannot help if the first attempt has no cap of its own. Every
# fetch therefore bounds itself and retries, and the checksum still decides.
fetch() {
  local url="$1" file="$2" sha256="$3"
  curl -sSfL --connect-timeout 15 --max-time 300 \
    --retry 3 --retry-delay 2 --retry-all-errors -o "$tmp/$file" "$url"
  echo "$sha256  $tmp/$file" | sha256sum -c - >/dev/null
}

# The tang image publishes from an arm64 runner, where cosign is the one tool in
# this set the job needs. Everything else is an x86_64 release asset, so the
# subset path is also the only one that picks its asset by the host's arch.
install_cosign() {
  local arch url sha256
  arch=$(uname -m)
  case $arch in
    x86_64)
      url="https://github.com/sigstore/cosign/releases/download/v${COSIGN_VERSION}/cosign-linux-amd64"
      sha256=$COSIGN_SHA256
      ;;
    aarch64 | arm64)
      url="https://github.com/sigstore/cosign/releases/download/v${COSIGN_VERSION}/cosign-linux-arm64"
      sha256=$COSIGN_ARM64_SHA256
      ;;
    *)
      printf 'install-ci-tools: no cosign asset for %s\n' "$arch" >&2
      exit 2
      ;;
  esac
  fetch "$url" cosign "$sha256"
  install -m 0755 "$tmp/cosign" "$dest/cosign"
}

case ${INSTALL_TOOLS:-all} in
  all) ;;
  cosign)
    install_cosign
    "$dest/cosign" version
    exit 0
    ;;
  *)
    printf 'install-ci-tools: unknown tool set %s\n' "$INSTALL_TOOLS" >&2
    exit 2
    ;;
esac

fetch "https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}/tofu_${TOFU_VERSION}_linux_amd64.zip" \
  tofu.zip "$TOFU_SHA256"
unzip -q -o "$tmp/tofu.zip" -d "$tmp/tofu"
install -m 0755 "$tmp/tofu/tofu" "$dest/tofu"

fetch "https://github.com/getsops/sops/releases/download/v${SOPS_VERSION}/sops-v${SOPS_VERSION}.linux.amd64" \
  sops "$SOPS_SHA256"
install -m 0755 "$tmp/sops" "$dest/sops"

fetch "https://github.com/FiloSottile/age/releases/download/v${AGE_VERSION}/age-v${AGE_VERSION}-linux-amd64.tar.gz" \
  age.tar.gz "$AGE_SHA256"
tar -xzf "$tmp/age.tar.gz" -C "$tmp"
install -m 0755 "$tmp/age/age" "$tmp/age/age-keygen" "$dest/"

install_cosign

# restic is the version the image bakes, from the same infra/lib/pins.env row the
# Containerfile verifies: the backup plane's suite runs the real binary instead
# of a stub, so the runner and the host must not drift apart. The release ships
# the binary alone inside a bzip2 stream, so the pin is that stream's digest.
fetch "https://github.com/restic/restic/releases/download/v${RESTIC_VERSION}/restic_${RESTIC_VERSION}_linux_amd64.bz2" \
  restic.bz2 "$RESTIC_SHA256"
bzip2 -dc "$tmp/restic.bz2" >"$tmp/restic"
install -m 0755 "$tmp/restic" "$dest/restic"

fetch "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" \
  uv.tar.gz "$UV_SHA256"
tar -xzf "$tmp/uv.tar.gz" -C "$tmp"
install -m 0755 "$tmp/uv-x86_64-unknown-linux-gnu/uv" \
  "$tmp/uv-x86_64-unknown-linux-gnu/uvx" "$dest/"

fetch "https://github.com/mvdan/sh/releases/download/v${SHFMT_VERSION}/shfmt_v${SHFMT_VERSION}_linux_amd64" \
  shfmt "$SHFMT_SHA256"
install -m 0755 "$tmp/shfmt" "$dest/shfmt"

fetch "https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/actionlint_${ACTIONLINT_VERSION}_linux_amd64.tar.gz" \
  actionlint.tar.gz "$ACTIONLINT_SHA256"
tar -xzf "$tmp/actionlint.tar.gz" -C "$tmp" actionlint
install -m 0755 "$tmp/actionlint" "$dest/actionlint"

# Pkl is the renderer for the Materia state committed at apps/materia. It is a
# single native binary, so CI and a laptop run identical bytes; the suite that
# proves the tree is current skips nowhere when this is installed.
fetch "https://github.com/apple/pkl/releases/download/${PKL_VERSION}/pkl-linux-amd64" \
  pkl "$PKL_SHA256"
install -m 0755 "$tmp/pkl" "$dest/pkl"

# resticprofile is the backup plane's config runner. The host pulls the OCI
# image; this copy exists so the generated profiles are parsed and shown by the
# real binary in CI instead of being skipped.
fetch "https://github.com/creativeprojects/resticprofile/releases/download/v${RESTICPROFILE_VERSION}/resticprofile_${RESTICPROFILE_VERSION}_linux_amd64.tar.gz" \
  resticprofile.tar.gz "$RESTICPROFILE_SHA256"
tar -xzf "$tmp/resticprofile.tar.gz" -C "$tmp" resticprofile
install -m 0755 "$tmp/resticprofile" "$dest/resticprofile"

# NativeLink's release binary validates the generated CAS, scheduler and worker
# configs in CI, so `nativelink --check` runs against every config instead of
# skipping.
fetch "https://github.com/TraceMachina/nativelink/releases/download/v${NATIVELINK_VERSION}/nativelink-${NATIVELINK_VERSION}-x86_64-unknown-linux-musl.tar.gz" \
  nativelink.tar.gz "$NATIVELINK_SHA256"
tar -xzf "$tmp/nativelink.tar.gz" -C "$tmp" nativelink
install -m 0755 "$tmp/nativelink" "$dest/nativelink"

# The step CLI mints the builder's one-hour mTLS client certificate from the
# GitHub OIDC token in the remote-execution helper. The tarball's binary lives
# under step_<version>/bin/step.
fetch "https://github.com/smallstep/cli/releases/download/v${STEP_VERSION}/step_linux_${STEP_VERSION}_amd64.tar.gz" \
  step.tar.gz "$STEP_SHA256"
tar -xzf "$tmp/step.tar.gz" -C "$tmp" "step_${STEP_VERSION}/bin/step"
install -m 0755 "$tmp/step_${STEP_VERSION}/bin/step" "$dest/step"

if [[ ${INSTALL_PANTS:-0} == 1 ]]; then
  fetch "https://github.com/pantsbuild/pants/releases/download/release_${PANTS_VERSION}/pants.${PANTS_VERSION}-cp314-linux_x86_64" \
    pants "$PANTS_SHA256"
  install -m 0755 "$tmp/pants" "$dest/pants"
  # `pants --version` refuses to run without a BUILD file in the build root, and
  # BUILD is generated per invocation; the digest in fetch() is the pin.
fi

# bats installs bin/ libexec/ and infra/lib/ under a prefix, so dest must be its bin.
fetch "https://github.com/bats-core/bats-core/archive/refs/tags/v${BATS_VERSION}.tar.gz" \
  bats.tar.gz "$BATS_SHA256"
tar -xzf "$tmp/bats.tar.gz" -C "$tmp"
"$tmp/bats-core-$BATS_VERSION/install.sh" "$(dirname -- "$dest")" >/dev/null

fetch "https://ftp.gnu.org/gnu/parallel/parallel-${PARALLEL_VERSION}.tar.bz2" \
  parallel.tar.bz2 "$PARALLEL_SHA256"
tar -xjf "$tmp/parallel.tar.bz2" -C "$tmp"
install -m 0755 "$tmp/parallel-$PARALLEL_VERSION/src/parallel" "$dest/parallel"

# Extract a verified tree beside the installed one and swap it in, so an
# interrupted install never leaves half a library.
install_lib() {
  local name="$1" version="$2" sha256="$3"
  local tarball="$tmp/$name.tar.gz"
  if [[ -f $BATS_LIB_DEST/$name/load.bash ]] &&
    [[ $(cat "$BATS_LIB_DEST/$name/.version" 2>/dev/null) == "$version" ]]; then
    return 0
  fi
  fetch "https://github.com/bats-core/$name/archive/refs/tags/v${version}.tar.gz" \
    "$name.tar.gz" "$sha256"
  mkdir -p "$tmp/$name" "$BATS_LIB_DEST"
  tar -xzf "$tarball" -C "$tmp/$name"
  rm -rf "${BATS_LIB_DEST:?}/$name.new"
  mv "$tmp/$name/$name-$version" "$BATS_LIB_DEST/$name.new"
  printf '%s\n' "$version" >"$BATS_LIB_DEST/$name.new/.version"
  rm -rf "${BATS_LIB_DEST:?}/$name"
  mv "$BATS_LIB_DEST/$name.new" "$BATS_LIB_DEST/$name"
}

install_lib bats-support "$BATS_SUPPORT_VERSION" "$BATS_SUPPORT_SHA256"
install_lib bats-assert "$BATS_ASSERT_VERSION" "$BATS_ASSERT_SHA256"

"$dest/tofu" version
"$dest/sops" --version
"$dest/age" --version
"$dest/cosign" version
"$dest/restic" version
"$dest/bats" --version
"$dest/parallel" --version | head -n 1
"$dest/uv" --version
"$dest/shfmt" --version
"$dest/actionlint" --version
"$dest/pkl" --version
"$dest/resticprofile" version
"$dest/nativelink" --version
"$dest/step" version
