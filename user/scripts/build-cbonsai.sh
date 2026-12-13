#!/bin/sh
# Builds cbonsai from its pinned upstream source into ~/.local/bin. Runs as the
# `build:cbonsai` task, so mise has already put its task-scoped tools (zig and
# ncurses headers) on PATH.
#
# The tree carries no vendored source: this fetches the tag, checks it against
# the recorded sha256, applies scripts/cbonsai-printstdscr.patch, and checks the
# result against its own sha256 before compiling. Upstream stays at 1.4.2, so
# the patch is a pin, not a rebase.
#
# macOS compiles with the Command Line Tools cc instead: zig 0.17.1's Mach-O
# linker corrupts the heap on macOS 27 and libmalloc traps most links.
set -eu

root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
destdir=${HOME}/.local/bin
version=1.4.2
url=https://gitlab.com/jallbrit/cbonsai/-/raw/v${version}/cbonsai.c
upstream_sha256=7a1900d505fb3947356b4e9f99fa8a8bf42d3e69fe7fdbc5eaa33ca3d2488fe4
patched_sha256=3d74a154447a14b93e3c7d868eea51c5ccb770d8454de8f3541d887e89eb2622
patch=$root/scripts/cbonsai-printstdscr.patch

log() { printf 'cbonsai-build: %s\n' "$*" >&2; }
die() { log "$*"; exit 1; }

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

# A rebuild is deterministic from the pinned source, patch, compiler, ncurses
# prefix and this script, so a matching stamp skips the fetch and compile.
# `mise bootstrap` runs this task on every `d`, and the compile was most of that
# run. The digest of the installed binary is part of the stamp too, so the
# check vouches for the file it is about to keep.
stamp=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/cbonsai-build.stamp
compiler_id() {
    case $(uname -s) in
    Darwin) command -v cc >/dev/null 2>&1 && cc --version 2>/dev/null | head -n 1 ;;
    *) command -v zig >/dev/null 2>&1 && zig version 2>/dev/null ;;
    esac
    # An assignment's status is its substitution's, and set -e would abort the
    # pedigree when the compiler is missing; the check below reports that.
    return 0
}
# The conda ncurses package installs its config script into $prefix/.mise-bins.
ncursesw6_config=$(command -v ncursesw6-config 2>/dev/null) || ncursesw6_config=
prefix=${ncursesw6_config:+$(dirname -- "$(dirname -- "$ncursesw6_config")")}
pedigree="$version $patched_sha256 $(uname -s)-$(uname -m) ${prefix:-no-ncurses} $(compiler_id) $(digest "$0")"
installed=
if [ -x "$destdir/cbonsai" ]; then
    installed=$(digest "$destdir/cbonsai")
fi
if [ -n "$installed" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$pedigree $installed" ]; then
    exit 0
fi

case $(uname -s) in
Darwin)
    compiler=cc
    command -v cc >/dev/null 2>&1 || die "cc is not on PATH; install the Command Line Tools"
    ;;
*)
    compiler="zig cc"
    command -v zig >/dev/null 2>&1 || die "zig is not on PATH; run this through mise"
    ;;
esac
command -v ncursesw6-config >/dev/null 2>&1 || die "ncurses headers are not on PATH; run this through mise"
command -v curl >/dev/null 2>&1 || die "curl is not on PATH"
command -v git >/dev/null 2>&1 || die "git is not on PATH"
[ -f "$patch" ] || die "the cbonsai patch is missing: $patch"

tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/cbonsai-build.XXXXXX")
# Physical: git apply refuses a path beyond a symlink, and macOS's TMPDIR is
# under /var, a link to /private/var.
tmpdir=$(cd "$tmpdir" && pwd -P)
mkdir -p "$destdir"
tmp=$(mktemp "$destdir/.cbonsai.XXXXXX")
trap 'rm -rf -- "$tmpdir"; rm -f -- "$tmp"' EXIT HUP INT TERM

curl -fsSL --max-time 120 -o "$tmpdir/cbonsai.c" "$url" || die "could not fetch $url"
[ "$(digest "$tmpdir/cbonsai.c")" = "$upstream_sha256" ] ||
    die "upstream cbonsai.c does not match the pinned sha256"
git apply --unsafe-paths -p1 --directory="$tmpdir" "$patch" ||
    die "the cbonsai patch did not apply"
[ "$(digest "$tmpdir/cbonsai.c")" = "$patched_sha256" ] ||
    die "the patched cbonsai.c does not match its recorded sha256"
source=$tmpdir/cbonsai.c

flags="-O2 -Wall -Wextra -Wshadow -Wpointer-arith -Wcast-qual -pedantic -D_GNU_SOURCE -DNCURSES_WIDECHAR"
build() {
    # shellcheck disable=SC2086 # compiler and flags are deliberate word lists
    $compiler $flags \
        -I"$prefix/include/ncursesw" -I"$prefix/include" \
        "$source" "$@" -o "$tmp"
}

case $(uname -s) in
Linux)
    # Link the distro's sonames, not conda's: conda's libncursesw needs
    # libtinfow, which Fedora lacks, and its .pc files add an rpath into the
    # mise store. The headers are the only build-time conda input.
    find_libdir() {
        if command -v ldconfig >/dev/null 2>&1; then
            path=$(ldconfig -p 2>/dev/null |
                awk '$1 == "libncursesw.so.6" && tolower($0) ~ /x86-64|aarch64/ { print $NF; exit }')
            [ -n "$path" ] && { dirname -- "$path"; return 0; }
        fi
        for dir in /usr/lib64 /usr/lib/x86_64-linux-gnu /usr/lib/aarch64-linux-gnu /lib64 /usr/lib; do
            [ -e "$dir/libncursesw.so.6" ] && { printf '%s\n' "$dir"; return 0; }
        done
        return 1
    }
    libdir=$(find_libdir) || die "libncursesw.so.6 is not installed"
    build -L"$libdir" -l:libncursesw.so.6 -l:libpanelw.so.6 -l:libtinfo.so.6
    mise_data=${MISE_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/mise}
    if ldd "$tmp" | grep -qF "$mise_data"; then
        die "the binary resolves a library from the mise store; the system sonames were not used"
    fi
    ;;
Darwin)
    # macOS has no libncursesw/libtinfo sonames to substitute, so the binary
    # links the pinned conda dylibs and carries an rpath to them. Bootstrap
    # reinstalls that tool and rebuilds, so only a prune without a rebuild breaks it.
    build -L"$prefix/lib" -lncursesw -lpanelw -ltinfow -Wl,-rpath,"$prefix/lib"
    ;;
*)
    die "unsupported platform: $(uname -s)"
    ;;
esac

# zig's linker writes into the existing file, keeping mktemp's 0600.
chmod 0755 "$tmp"
TERM=xterm-256color "$tmp" -p -L 4 >/dev/null 2>&1 || die "the built binary does not render"
mv -f "$tmp" "$destdir/cbonsai"
trap - EXIT HUP INT TERM
rm -rf -- "$tmpdir"
mkdir -p "$(dirname -- "$stamp")" 2>/dev/null || true
printf '%s\n' "$pedigree $(digest "$destdir/cbonsai")" >"$stamp.new" 2>/dev/null \
    && mv -f "$stamp.new" "$stamp" 2>/dev/null || true
log "installed $destdir/cbonsai ($version + color patch)"
