#!/bin/sh
# Installs the pinned YubiKey touch detector into ~/.local/bin. Runs as the
# `yubikey-touch-detector-build` task, so mise has already put the build lane's
# Go on PATH when the source fallback is needed.
#
# Upstream publishes prebuilt Linux binaries first. They dynamically link
# libgpgme.so.11, which Fedora 45 no longer provides (gpgme 2.0 ships soname
# 45), so on those hosts the binary fails its smoke test. The fallback fetches
# the vendored source tarball, applies the recorded patch that build-tags out
# the unused gpgme-backed detector, and builds a static binary; U2F, HMAC, and
# the notifier remain upstream code untouched.
set -eu

destdir=${HOME}/.local/bin
version=1.15.0
base_url=https://github.com/max-baz/yubikey-touch-detector/releases/download/${version}
source_name=yubikey-touch-detector-${version}-vendored.tar.gz
source_sha256=ddd9f3352c546899d3223a18e3514dee7f6beafcd1c4e428a05ed0955061ba30
patch_sha256=093155a78ab099e4dc2a2eac544a06719fe68b82834a3e253f082dd836cf2d64

root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
patch=$root/scripts/yubikey-touch-detector-nogpg.patch

log() { printf 'yubikey-touch-detector-build: %s\n' "$*" >&2; }
die() {
  log "$*"
  exit 1
}

digest() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

# The unit is Linux-only; the Mac has no service to feed.
[ "$(uname -s)" = Linux ] || {
  log "not Linux; the detector service is Linux-only, skipping"
  exit 0
}

case $(uname -m) in
  x86_64 | amd64)
    prebuilt=yubikey-touch-detector-x86_64-linux-gnu
    prebuilt_sha256=4b35548dafc0c214544d83117800521db7348b3e9ba2e17cf40461779bbd4390
    ;;
  aarch64 | arm64)
    prebuilt=yubikey-touch-detector-aarch64-linux-gnu
    prebuilt_sha256=9054ed98744616d39ee51d739551483a0421f3299e7fa0d4c73f1297896fcbbc
    ;;
  *)
    prebuilt=
    prebuilt_sha256=
    ;;
esac

stamp=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/yubikey-touch-detector-build.stamp
installed=
if [ -x "$destdir/yubikey-touch-detector" ]; then
  installed=$(digest "$destdir/yubikey-touch-detector")
fi
prebuilt_pedigree="$version prebuilt ${prebuilt:-none} ${prebuilt_sha256:-none} $(uname -m) $(digest "$0")"
if [ -n "$installed" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$prebuilt_pedigree $installed" ]; then
  exit 0
fi
go_version=
if command -v go >/dev/null 2>&1; then
  go_version=$(go version 2>/dev/null) || go_version=
fi
source_pedigree="$version source $source_sha256 $patch_sha256 ${go_version:-no-go} $(uname -m) $(digest "$0")"
if [ -n "$installed" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$source_pedigree $installed" ]; then
  exit 0
fi

command -v curl >/dev/null 2>&1 || die "curl is not on PATH"
mkdir -p "$destdir"
tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/yktd-build.XXXXXX")
tmp=$(mktemp "$destdir/.yubikey-touch-detector.XXXXXX")
trap 'rm -rf -- "$tmpdir"; rm -f -- "$tmp"' EXIT HUP INT TERM

# Prebuilt release binary first, pinned by checksum and smoke-tested. A host
# without the old gpgme soname fails the smoke test and falls through to the
# patched source build below.
prebuilt_ok=0
if [ -n "$prebuilt" ] && curl -fsSL --max-time 120 -o "$tmp" "$base_url/$prebuilt"; then
  if [ "$(digest "$tmp")" = "$prebuilt_sha256" ]; then
    if "$tmp" --help >/dev/null 2>&1; then
      prebuilt_ok=1
    else
      log "prebuilt detector does not run on this host; using the patched source build"
    fi
  else
    log "prebuilt detector checksum mismatch; using the patched source build"
  fi
else
  log "could not fetch the prebuilt detector; using the patched source build"
fi
if [ "$prebuilt_ok" -eq 1 ]; then
  chmod 0755 "$tmp"
  mv -f "$tmp" "$destdir/yubikey-touch-detector"
  trap - EXIT HUP INT TERM
  rm -rf -- "$tmpdir"
  mkdir -p "$(dirname -- "$stamp")" 2>/dev/null || true
  printf '%s\n' "$prebuilt_pedigree $(digest "$destdir/yubikey-touch-detector")" >"$stamp.new" 2>/dev/null &&
    mv -f "$stamp.new" "$stamp" 2>/dev/null || true
  log "installed $destdir/yubikey-touch-detector ($version, upstream prebuilt)"
  exit 0
fi

rm -f "$tmp"
command -v go >/dev/null 2>&1 || die "go is not on PATH; run this through mise"
command -v git >/dev/null 2>&1 || die "git is not on PATH"
[ -f "$patch" ] || die "the detector patch is missing: $patch"

curl -fsSL --max-time 120 -o "$tmpdir/src.tar.gz" "$base_url/$source_name" ||
  die "could not fetch $base_url/$source_name"
[ "$(digest "$tmpdir/src.tar.gz")" = "$source_sha256" ] ||
  die "the detector source does not match the pinned sha256"
[ "$(digest "$patch")" = "$patch_sha256" ] ||
  die "the detector patch does not match its recorded sha256"

tar -xzf "$tmpdir/src.tar.gz" -C "$tmpdir" ||
  die "could not unpack the detector source"
src=$tmpdir/yubikey-touch-detector-$version
[ -d "$src" ] || die "the detector source did not unpack where expected"
(
  cd "$src" &&
    git apply -p1 "$patch" &&
    CGO_ENABLED=0 go build -mod=vendor -buildvcs=false -trimpath \
      -ldflags='-s -w' -o "$tmp" .
) || die "the detector build failed"
"$tmp" --help >/dev/null 2>&1 || die "the built detector does not run"
ldd "$tmp" 2>&1 | grep -q 'not a dynamic executable' ||
  die "the detector is dynamically linked; CGO must stay off"
chmod 0755 "$tmp"
mv -f "$tmp" "$destdir/yubikey-touch-detector"
trap - EXIT HUP INT TERM
rm -rf -- "$tmpdir"

# A stamp that cannot be written only costs the next run a rebuild.
mkdir -p "$(dirname -- "$stamp")" 2>/dev/null || true
printf '%s\n' "$source_pedigree $(digest "$destdir/yubikey-touch-detector")" >"$stamp.new" 2>/dev/null &&
  mv -f "$stamp.new" "$stamp" 2>/dev/null || true
log "installed $destdir/yubikey-touch-detector ($version, patched source)"
