#!/bin/sh
# Builds the pinned YubiKey touch detector into ~/.local/bin. Runs as the
# `yubikey-touch-detector-build` task, so mise has already put the build lane's
# Go on PATH.
#
# Upstream's release binary links libgpgme.so.11, and Fedora 45's gpgme 2.0
# provides only soname 45. The patch build-tags out the gpgme-backed GPG
# detector, which cannot run on these machines (there is no ~/.gnupg), so the
# binary is static; U2F, HMAC, and the notifier are upstream code untouched.
#
# The tree carries no vendored source: the tarball is fetched by tag, checked
# against the recorded sha256, patched, and built from its vendor directory.
set -eu

root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
destdir=${HOME}/.local/bin
version=1.15.0
url=https://github.com/max-baz/yubikey-touch-detector/releases/download/${version}/yubikey-touch-detector-${version}-vendored.tar.gz
source_sha256=ddd9f3352c546899d3223a18e3514dee7f6beafcd1c4e428a05ed0955061ba30
patch=$root/scripts/yubikey-touch-detector-nogpg.patch
patch_sha256=093155a78ab099e4dc2a2eac544a06719fe68b82834a3e253f082dd836cf2d64

log() { printf 'yubikey-touch-detector-build: %s\n' "$*" >&2; }
die() { log "$*"; exit 1; }

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

# The unit is Linux-only; the Mac has no service to feed.
if [ "$(uname -s)" != Linux ]; then
    log "not Linux; the detector service is Linux-only, skipping"
    exit 0
fi

command -v go >/dev/null 2>&1 || die "go is not on PATH; run this through mise"
command -v git >/dev/null 2>&1 || die "git is not on PATH"
command -v curl >/dev/null 2>&1 || die "curl is not on PATH"
[ -f "$patch" ] || die "the detector patch is missing: $patch"

go_version=$(go version 2>/dev/null) || die "cannot read the Go version"

# A rebuild is deterministic from the pinned source, patch, compiler and this
# script, so a matching stamp skips the fetch and compile. The installed
# binary's digest is part of the stamp, so the check vouches for the file it
# keeps.
stamp=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/yubikey-touch-detector-build.stamp
installed=
if [ -x "$destdir/yubikey-touch-detector" ]; then
    installed=$(digest "$destdir/yubikey-touch-detector")
fi
pedigree="$version $source_sha256 $patch_sha256 $go_version $(uname -s)-$(uname -m) $(digest "$0")"
if [ -n "$installed" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$pedigree $installed" ]; then
    exit 0
fi

mkdir -p "$destdir"
tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/yktd-build.XXXXXX")
tmp=$(mktemp "$destdir/.yubikey-touch-detector.XXXXXX")
trap 'rm -rf -- "$tmpdir"; rm -f -- "$tmp"' EXIT HUP INT TERM

curl -fsSL --max-time 120 -o "$tmpdir/src.tar.gz" "$url" ||
    die "could not fetch $url"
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
printf '%s\n' "$pedigree $(digest "$destdir/yubikey-touch-detector")" >"$stamp.new" 2>/dev/null &&
    mv -f "$stamp.new" "$stamp" 2>/dev/null || true
log "installed $destdir/yubikey-touch-detector ($version, no gpgme)"
