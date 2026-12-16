#!/bin/sh
# The non-dotfile half of the Rosé Pine Moon desktop: the Flatpak overrides
# that expose the rendered GTK config and icon pack to sandboxes, the pinned
# icon pack, and the gsettings Noctalia's GTK 3 template selects. Runs after
# packages from mise.desktop-linux.toml and is idempotent.
set -eu

[ "$(uname -s)" = Linux ] || exit 0

# Thunderbird is Gecko: the GTK files below never reach its chrome, and its
# Dark theme is Mozilla grey. The palette is the dotfiles' userChrome.css; each
# profile gets a symlink so an edit is one `d` away, and user.js points the start
# page at the desktop's Glance dashboard on loopback. Thunderbird only creates
# its profile on first launch, so the post-dotfiles hook reruns this mode: a
# bootstrap before that launch stops at the missing profiles.ini.
wire_thunderbird() {
    tb_dir=$HOME/.thunderbird
    [ -f "$tb_dir/profiles.ini" ] || return 0
    sed -n 's/^Path=//p' "$tb_dir/profiles.ini" | while IFS= read -r profile; do
        [ -n "$profile" ] || continue
        mkdir -p "$tb_dir/$profile/chrome"
        link=$tb_dir/$profile/chrome/userChrome.css
        if [ -L "$link" ] || [ ! -e "$link" ]; then
            ln -sfn "$HOME/.config/thunderbird/userChrome.css" "$link"
        else
            printf 'thunderbird: leaving %s alone; it is not a dotfiles symlink\n' \
                "$link" >&2
        fi
        # Append once instead of rewriting: user.js is where hand-written prefs
        # live, and Thunderbird reads it on every start. The URL is rewritten in
        # place so an existing block moves off the old file start page.
        user_js=$tb_dir/$profile/user.js
        if grep -qF '// dotfiles: Thunderbird theme' "$user_js" 2>/dev/null; then
            sed -i 's#^user_pref("mailnews.start_page.url", .*$#user_pref("mailnews.start_page.url", "http://127.0.0.1:8099/");#' \
                "$user_js"
        else
            {
                printf '\n// dotfiles: Thunderbird theme; leave this block in place.\n'
                printf '%s\n' 'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);'
                printf '%s\n' 'user_pref("mailnews.start_page.enabled", true);'
                printf '%s\n' 'user_pref("mailnews.start_page.url", "http://127.0.0.1:8099/");'
            } >>"$user_js"
        fi
    done
}

case ${1:-} in
    --thunderbird) wire_thunderbird; exit 0 ;;
    '') ;;
    *) printf 'usage: %s [--thunderbird]\n' "$0" >&2; exit 2 ;;
esac

# The icon pack is a 33 MB release tarball (189 MB extracted) and its sha256 is
# pinned; a stamp in the state dir keeps a bootstrap from refetching it. The
# macOS packaging leaves AppleDouble files, which are junk to an icon theme.
icon_url=https://github.com/rose-pine/gtk/releases/download/v2.2.0/rose-pine-moon-icons.tar.gz
icon_sha=2953cecf761814cb429921f09832f32f38d80f5ee40acfd7bca5422979b44d40
icon_dir=$HOME/.local/share/icons
icon_stamp=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/icons.sha256
if [ "$(cat "$icon_stamp" 2>/dev/null)" != "$icon_sha" ] \
        || [ ! -f "$icon_dir/rose-pine-moon-icons/index.theme" ]; then
    tmp=$(mktemp -d)
    if command -v curl >/dev/null 2>&1 \
            && curl -fsSL "$icon_url" -o "$tmp/icons.tar.gz" 2>/dev/null \
            && printf '%s  %s\n' "$icon_sha" "$tmp/icons.tar.gz" | sha256sum -c - >/dev/null 2>&1; then
        mkdir -p "$icon_dir"
        rm -rf "$icon_dir/rose-pine-moon-icons"
        tar --warning=no-unknown-keyword -xzf "$tmp/icons.tar.gz" \
            -C "$icon_dir" --strip-components=1 --exclude='*/._*' --exclude='._*'
        mkdir -p "${icon_stamp%/*}"
        printf '%s\n' "$icon_sha" >"$icon_stamp"
    else
        printf '%s\n' "the Rosé Pine icon pack is unavailable; GTK icons stay Adwaita" >&2
    fi
    rm -rf "$tmp"
fi

# Every Flatpak reads the GTK CSS and icon pack at its own XDG paths, so mount
# the host directories there instead of copying them in. A host without
# Flatpak still gets the native theme below.
if command -v flatpak >/dev/null 2>&1; then
    for fs in xdg-config/gtk-3.0:ro xdg-config/gtk-4.0:ro xdg-data/icons:ro; do
        flatpak override --user --filesystem="$fs" \
            || printf 'flatpak: could not set %s override\n' "$fs" >&2
    done
fi

# GTK3 ignores color-scheme. adw-gtk3-dark is its dark base; the extension
# carries the theme package so native GTK3 apps find it too.
wire_thunderbird
if command -v gsettings >/dev/null 2>&1; then
    gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark || true
    if [ -f "$icon_dir/rose-pine-moon-icons/index.theme" ]; then
        gsettings set org.gnome.desktop.interface icon-theme rose-pine-moon-icons || true
    fi
fi
