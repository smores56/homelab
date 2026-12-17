#!/bin/sh
# Installs the pinned Zellij bar controller plugin into the Zellij plugin dir
# and grants the two permissions it needs.
#
# The wasm is a release asset, not a dotfile: mise installs the checkout and the
# plugin sits beside Zellij's builtin wasm files. The digest below is the pin;
# the URL is only its address, so a moved tag or replaced asset fails here
# instead of running. The stamp makes the bootstrap a no-op once the installed
# file matches. Zellij 0.46.1 cannot ask a pane-less plugin for permissions
# (upstream #4982), so the cache entry is written here; a missing grant leaves
# the bar visible rather than hiding it.
set -eu

version=2
sha256=05abcebd45c61c34e2c0606b49686d78533b84122f4f60e06a87c6494a761c0a

# Test seams: a local file:// release, its digest, the install target, and the
# permission cache. The committed pin and platform paths stay the defaults, so
# a run without them verifies the real asset.
base=${ZELLIJ_BAR_CONTROLLER_BASE_URL:-https://github.com/smores56/dotfiles/releases/download/bar-controller-v$version}
expected=${ZELLIJ_BAR_CONTROLLER_SHA256:-$sha256}
# Zellij's ProjectDirs: Linux follows XDG, macOS uses Application Support.
# On macOS Zellij 0.46+ uses org.Zellij-Contributors.Zellij (the app bundle
# identifier); older builds used Zellij. Install and grant permissions in both
# locations so either build finds the plugin.
case $(uname -s) in
    Darwin)
        plugin_dir="$HOME/Library/Application Support/org.Zellij-Contributors.Zellij/plugins"
        plugin_dir_legacy="$HOME/Library/Application Support/Zellij/plugins"
        cache_file="$HOME/Library/Caches/org.Zellij-Contributors.Zellij/permissions.kdl"
        cache_file_legacy="$HOME/Library/Caches/Zellij/permissions.kdl"
        ;;
    *)
        plugin_dir=${XDG_DATA_HOME:-$HOME/.local/share}/zellij/plugins
        cache_file=${XDG_CACHE_HOME:-$HOME/.cache}/zellij/permissions.kdl
        ;;
esac
plugin_dir=${ZELLIJ_BAR_CONTROLLER_PLUGIN_DIR:-$plugin_dir}
cache_file=${ZELLIJ_BAR_CONTROLLER_CACHE_FILE:-$cache_file}
dest=$plugin_dir/bar-controller.wasm
stamp=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/zellij-bar-controller.stamp

log() { printf 'zellij-bar-controller: %s\n' "$*" >&2; }

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

grant_permissions() {
    for target in "$cache_file" ${cache_file_legacy:+$cache_file_legacy}; do
        [ -n "$target" ] || continue
        if [ -n "${ZELLIJ_BAR_CONTROLLER_CACHE_FILE-}" ] && [ "$target" = "$cache_file_legacy" ]; then
            continue
        fi
        mkdir -p "$(dirname -- "$target")"
        cache_tmp=$(mktemp "${TMPDIR:-/tmp}/zellij-bar-controller-cache.XXXXXX")
        if [ -f "$target" ]; then
            # Drop any previous bar-controller node, keep every other plugin.
            awk '
                /^[[:space:]]*bar-controller[[:space:]]*\{/ { skip = 1; next }
                skip && /^[[:space:]]*\}/ { skip = 0; next }
                !skip { print }
            ' "$target" >"$cache_tmp"
        fi
        if [ -s "$cache_tmp" ]; then
            printf '\n' >>"$cache_tmp"
        fi
        cat >>"$cache_tmp" <<'EOF'
bar-controller {
    ChangeApplicationState
    ReadApplicationState
}
EOF
        install -m 0600 "$cache_tmp" "$target"
        rm -f "$cache_tmp"
    done
}

installed=
if [ -f "$dest" ]; then
    installed=$(digest "$dest")
fi
matched=false
if [ "$installed" = "$expected" ] &&
    [ "$(cat "$stamp" 2>/dev/null)" = "$version $expected $installed" ]; then
    matched=true
fi

if [ "$matched" = false ]; then
    tmp=$(mktemp "${TMPDIR:-/tmp}/zellij-bar-controller.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    if ! curl -fsSL --retry 3 --connect-timeout 10 -o "$tmp" "$base/bar-controller.wasm"; then
        log "could not download $base/bar-controller.wasm"
        exit 1
    fi
    got=$(digest "$tmp")
    if [ "$got" != "$expected" ]; then
        log "checksum mismatch for $base/bar-controller.wasm: expected $expected, got $got"
        exit 1
    fi
    mkdir -p "$(dirname -- "$dest")" "$(dirname -- "$stamp")"
    install -m 0644 "$tmp" "$dest"
    printf '%s\n' "$version $expected $got" >"$stamp"
    log "installed $dest"
    if [ -n "${plugin_dir_legacy-}" ] && [ -z "${ZELLIJ_BAR_CONTROLLER_PLUGIN_DIR-}" ]; then
        mkdir -p "$(dirname -- "$plugin_dir_legacy")"
        install -m 0644 "$tmp" "$plugin_dir_legacy/bar-controller.wasm"
    fi
fi

grant_permissions
