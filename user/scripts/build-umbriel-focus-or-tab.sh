#!/bin/sh
# Builds the tab-aware focus helper into ~/.local/bin. Runs as the
# `umbriel-focus-or-tab-build` task, so mise has already put the build lane's
# zig on PATH; a system C++ compiler is preferred when it exists because it
# compiles this file faster. The helper is Linux-only: Umbriel has no macOS
# build.
#
# The source is a single file, but it needs nlohmann/json's header. An explicit
# NLOHMANN_JSON_INCLUDE or a distro package is used first; otherwise the pinned
# release header is downloaded into the cache and checked against its sha256.
set -eu

root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
destdir=${HOME}/.local/bin
source=$root/scripts/umbriel-focus-or-tab.cpp
json_version=3.12.0
json_url=https://github.com/nlohmann/json/releases/download/v${json_version}/json.hpp
json_sha256=aaf127c04cb31c406e5b04a63f1ae89369fccde6d8fa7cdda1ed4f32dfc5de63
stamp=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/umbriel-focus-or-tab-build.stamp

log() { printf 'umbriel-focus-or-tab-build: %s\n' "$*" >&2; }
die() { log "$*"; exit 1; }

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

case $(uname -s) in
Linux) ;;
*)
    log "not Linux; Umbriel is Linux-only, skipping"
    exit 0
    ;;
esac

[ -f "$source" ] || die "the helper source is missing: $source"

# Resolve the include root that holds nlohmann/json.hpp.
json_include=${NLOHMANN_JSON_INCLUDE:-}
if [ -n "$json_include" ]; then
    [ -f "$json_include/nlohmann/json.hpp" ] ||
        die "NLOHMANN_JSON_INCLUDE does not hold nlohmann/json.hpp: $json_include"
elif [ -f /usr/include/nlohmann/json.hpp ]; then
    json_include=/usr/include
elif [ -f /usr/local/include/nlohmann/json.hpp ]; then
    json_include=/usr/local/include
else
    cache=${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles/nlohmann-json-$json_version
    header=$cache/nlohmann/json.hpp
    if [ ! -f "$header" ] || [ "$(digest "$header")" != "$json_sha256" ]; then
        command -v curl >/dev/null 2>&1 || die "curl is not on PATH"
        mkdir -p "$cache/nlohmann"
        tmp_header=$(mktemp "$cache/.json.XXXXXX")
        trap 'rm -f -- "$tmp_header"' EXIT HUP INT TERM
        curl -fsSL --max-time 120 -o "$tmp_header" "$json_url" ||
            die "could not fetch $json_url"
        [ "$(digest "$tmp_header")" = "$json_sha256" ] ||
            die "the downloaded json.hpp does not match its pinned sha256"
        mv -f "$tmp_header" "$header"
        trap - EXIT HUP INT TERM
    fi
    json_include=$cache
fi

if command -v c++ >/dev/null 2>&1; then
    compiler=system
    compiler_id=$(c++ --version 2>/dev/null | head -n 1)
elif command -v zig >/dev/null 2>&1; then
    compiler=zig
    compiler_id="zig $(zig version)"
else
    die "no C++ compiler on PATH; run this through mise"
fi
header_digest=$(digest "$json_include/nlohmann/json.hpp")

# A rebuild is deterministic from the source, header, compiler and this script,
# so a matching stamp skips the compile. The installed binary's digest is part
# of the stamp, so the check vouches for the file it keeps.
installed=
if [ -x "$destdir/umbriel-focus-or-tab" ]; then
    installed=$(digest "$destdir/umbriel-focus-or-tab")
fi
pedigree="$json_version $header_digest $(uname -m) $compiler_id $(digest "$source") $(digest "$0")"
if [ -n "$installed" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$pedigree $installed" ]; then
    exit 0
fi

mkdir -p "$destdir"
tmp=$(mktemp "$destdir/.umbriel-focus-or-tab.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT HUP INT TERM

compile() {
    if [ "$compiler" = zig ]; then
        zig c++ "$@"
    else
        c++ "$@"
    fi
}
compile -O2 -std=c++23 -Wall -Wextra -Wshadow -Wpedantic -Wl,-s \
    -I"$json_include" "$source" -o "$tmp" ||
    die "the helper did not compile"

# mktemp creates 0600; install the executable mode before the smoke test.
chmod 0755 "$tmp"
status=0
"$tmp" >/dev/null 2>&1 || status=$?
[ "$status" -eq 2 ] || die "the built helper did not reject a missing direction"

mv -f "$tmp" "$destdir/umbriel-focus-or-tab"
trap - EXIT HUP INT TERM
mkdir -p "$(dirname -- "$stamp")" 2>/dev/null || true
printf '%s\n' "$pedigree $(digest "$destdir/umbriel-focus-or-tab")" >"$stamp.new" 2>/dev/null &&
    mv -f "$stamp.new" "$stamp" 2>/dev/null || true
log "installed $destdir/umbriel-focus-or-tab"
