#!/usr/bin/env bats
# Renders the desktop theme artifacts into a throwaway HOME and checks the GTK4
# palette and the Noctalia-owned GTK3 wiring. Templates only: no packages, no
# network.
load helpers

mise_bin=${MISE_BIN:-$(command -v mise || true)}

setup_file() {
    [ -n "$mise_bin" ] || skip "mise not installed"
    [ "$(uname -s)" = Linux ] || skip "the desktop theme entries are Linux-only"
    checkout=$BATS_FILE_TMPDIR/checkout
    checkout_copy "$checkout" desktop-linux
    home=$BATS_FILE_TMPDIR/home
    link_checkout "$home" "$checkout"
    env -i HOME="$home" PATH=/usr/bin:/bin:/usr/sbin:/sbin TERM=dumb \
        MISE_ENV=desktop-linux MISE_YES=1 "$mise_bin" -C "$home" dot apply
    export checkout home
}

@test "GTK CSS only imports the Noctalia stylesheets" {
    for v in 3 4; do
        [ -f "$home/.config/gtk-$v.0/gtk.css" ]
        run grep -qx '@import url("noctalia.css");' "$home/.config/gtk-$v.0/gtk.css"
        assert_success
        run grep -c '^@define-color ' "$home/.config/gtk-$v.0/gtk.css"
        assert_output 0
    done
}

@test "Noctalia owns GTK and enables the Thunar extension" {
    run grep -qx 'builtin_ids = \["btop", "ghostty", "umbriel", "gtk3", "gtk4"\]' \
        "$dotfiles_root/desktop-linux/.config/noctalia/config.toml"
    assert_success
    run grep -q '"thunar"' "$dotfiles_root/desktop-linux/.config/noctalia/config.toml"
    assert_success
}

@test "the MIME default opens Thunar" {
    run grep -qx 'inode/directory=thunar.desktop' \
        "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
}

# Thunar installs a Preferences app, a Bulk Rename app and a Home folder entry;
# the launcher is not where anyone starts those, so hide them from its results.
@test "only the file manager entry reaches the launcher" {
    apps=$dotfiles_root/desktop-linux/.local/share/applications
    run grep -qx 'NoDisplay=true' "$apps/thunar-settings.desktop"
    assert_success
    run grep -qx 'Exec=thunar --preferences' "$apps/thunar-settings.desktop"
    assert_success
    run grep -qx 'NoDisplay=true' "$apps/thunar-bulk-rename.desktop"
    assert_success
}


# The override above only wins while ~/.local/share precedes the system data
# directories, and Flatpak's exported desktop entries are in the search path.
@test "the desktop-linux lane puts ~/.local/share and Flatpak exports in XDG_DATA_DIRS" {
    run grep -qxF 'XDG_DATA_DIRS = "{{ env.HOME }}/.local/share:{{ env.HOME }}/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share"' \
        "$dotfiles_root/global/mise.desktop-linux.toml"
    assert_success
}

@test "Thunderbird chrome is rendered from the palette" {
    css=$home/.config/thunderbird/userChrome.css
    [ -f "$css" ]
    run grep -qx -- '  --rp-base: rgb(35,33,54);' "$css"
    assert_success
    run grep -qx -- '  --layout-background-0: var(--rp-base);' "$css"
    assert_success
    # An unrendered template would still be a readable stylesheet.
    run grep -q '{{' "$css"
    assert_failure
}

# --- the post-packages script ------------------------------------------------

fakes() {
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake"
    # Log Flatpak overrides so the theme script's sandbox mounts are asserted.
    printf '#!/bin/sh\nprintf "flatpak %%s\\n" "$*" >>"$FAKE_LOG"\nexit 0\n' >"$fake/flatpak"
    printf '#!/bin/sh\nprintf "gsettings %%s\\n" "$*" >>"$FAKE_LOG"\n' >"$fake/gsettings"
    printf '#!/bin/sh\nprintf "Linux\\n"\n' >"$fake/uname"
    printf '#!/bin/sh\nprintf "sha256sum\\n" >>"$FAKE_LOG"\ncat >/dev/null\n[ "${FAKE_DIGEST_BAD:-}" = 1 ] && exit 1\nexit 0\n' >"$fake/sha256sum"
    chmod +x "$fake/flatpak" "$fake/gsettings" "$fake/uname" "$fake/sha256sum"
    FAKE_LOG=$BATS_TEST_TMPDIR/argv
    : >"$FAKE_LOG"
    export FAKE_LOG
}

run_theme() {
    home=$BATS_TEST_TMPDIR/home
    mkdir -p "$home"
    run env HOME="$home" PATH="$fake:$PATH" /bin/sh "$dotfiles_root/scripts/install-desktop-theme.sh"
}

@test "the script mounts the GTK CSS and icons into every flatpak" {
    fakes
    run_theme
    assert_success
    run grep -qx 'flatpak override --user --filesystem=xdg-config/gtk-3.0:ro' "$FAKE_LOG"
    assert_success
    run grep -qx 'flatpak override --user --filesystem=xdg-config/gtk-4.0:ro' "$FAKE_LOG"
    assert_success
    run grep -qx 'flatpak override --user --filesystem=xdg-data/icons:ro' "$FAKE_LOG"
    assert_success
}

@test "a failed flatpak override still themes the host" {
    fakes
    printf '#!/bin/sh\nprintf "flatpak %%s\\n" "$*" >>"$FAKE_LOG"\nexit 1\n' >"$fake/flatpak"
    run_theme
    assert_success
    run grep -qx 'gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark' "$FAKE_LOG"
    assert_success
}

@test "the script still themes a host without flatpak" {
    fakes
    rm "$fake/flatpak"
    for tool in cat mktemp rm; do
        ln -s "$(command -v "$tool")" "$fake/$tool"
    done
    home=$BATS_TEST_TMPDIR/home
    mkdir -p "$home"
    run env HOME="$home" PATH="$fake" \
        /bin/sh "$dotfiles_root/scripts/install-desktop-theme.sh"
    assert_success
    run grep -qx 'gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark' "$FAKE_LOG"
    assert_success
}

@test "the script links the theme into every Thunderbird profile" {
    fakes
    tb=$BATS_TEST_TMPDIR/home/.thunderbird
    mkdir -p "$tb"
    printf '[Profile0]\nPath=abc.default-esr\n\n[Profile1]\nPath=def.default\n' >"$tb/profiles.ini"
    run_theme
    assert_success
    for profile in abc.default-esr def.default; do
        [ -L "$tb/$profile/chrome/userChrome.css" ]
        assert_equal "$(readlink "$tb/$profile/chrome/userChrome.css")" \
            "$home/.config/thunderbird/userChrome.css"
        run grep -qx 'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);' "$tb/$profile/user.js"
        assert_success
        run grep -qx 'user_pref("mailnews.start_page.enabled", true);' "$tb/$profile/user.js"
        assert_success
        run grep -qx "user_pref(\"mailnews.start_page.url\", \"http://127.0.0.1:8099/\");" "$tb/$profile/user.js"
        assert_success
    done
}

@test "the wiring waits for Thunderbird's first launch" {
    fakes
    run_theme
    assert_success
    [ ! -e "$home/.thunderbird" ]
}

@test "the Thunderbird wiring leaves a hand-written user.js and chrome alone" {
    fakes
    tb=$BATS_TEST_TMPDIR/home/.thunderbird
    mkdir -p "$tb/abc.default-esr/chrome"
    printf '[Profile0]\nPath=abc.default-esr\n' >"$tb/profiles.ini"
    printf 'user_pref("mail.server.server1.hostname", "mail.example");\n' \
        >"$tb/abc.default-esr/user.js"
    printf '/* mine */\n' >"$tb/abc.default-esr/chrome/userChrome.css"
    run_theme
    assert_success
    run grep -qx 'user_pref("mail.server.server1.hostname", "mail.example");' "$tb/abc.default-esr/user.js"
    assert_success
    run grep -qx 'user_pref("mailnews.start_page.enabled", true);' "$tb/abc.default-esr/user.js"
    assert_success
    run grep -qx '/\* mine \*/' "$tb/abc.default-esr/chrome/userChrome.css"
    assert_success
    [ ! -L "$tb/abc.default-esr/chrome/userChrome.css" ]
}

@test "a second run does not duplicate the Thunderbird user.js block" {
    fakes
    tb=$BATS_TEST_TMPDIR/home/.thunderbird
    mkdir -p "$tb"
    printf '[Profile0]\nPath=abc.default-esr\n' >"$tb/profiles.ini"
    run_theme
    assert_success
    run_theme
    assert_success
    run grep -cx 'user_pref("mailnews.start_page.enabled", true);' "$tb/abc.default-esr/user.js"
    assert_output 1
    [ -L "$tb/abc.default-esr/chrome/userChrome.css" ]
}

@test "the post-dotfiles hook reruns the Thunderbird wiring and Glance" {
    run grep -q 'sh "$checkout/scripts/install-desktop-theme.sh" --thunderbird' \
        "$dotfiles_root/global/mise.desktop-linux.toml"
    assert_success
    run grep -q 'systemctl --user try-restart glance.service' \
        "$dotfiles_root/global/mise.desktop-linux.toml"
    assert_success
}

@test "an existing Thunderbird block gets the Glance start page URL" {
    fakes
    tb=$BATS_TEST_TMPDIR/home/.thunderbird
    mkdir -p "$tb/abc.default-esr/chrome"
    printf '[Profile0]\nPath=abc.default-esr\n' >"$tb/profiles.ini"
    cat >"$tb/abc.default-esr/user.js" <<'EOF'
// dotfiles: Thunderbird theme; leave this block in place.
user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);
user_pref("mailnews.start_page.enabled", true);
user_pref("mailnews.start_page.url", "file:///home/example/.config/thunderbird/home.html");
user_pref("mail.server.server1.hostname", "mail.example");
EOF
    run_theme
    assert_success
    run grep -qx 'user_pref("mailnews.start_page.url", "http://127.0.0.1:8099/");' "$tb/abc.default-esr/user.js"
    assert_success
    run grep -q 'file:///home/example' "$tb/abc.default-esr/user.js"
    assert_failure
    run grep -qx 'user_pref("mail.server.server1.hostname", "mail.example");' "$tb/abc.default-esr/user.js"
    assert_success
    run grep -cx '// dotfiles: Thunderbird theme; leave this block in place.' "$tb/abc.default-esr/user.js"
    assert_output 1
}

@test "the Glance quadlet is user-level, loopback-only and pinned" {
    unit=$dotfiles_root/desktop-linux/.config/containers/systemd/glance.container
    cfg=$dotfiles_root/desktop-linux/.config/glance/glance.yml
    [ -f "$unit" ]
    run grep -qx 'Image=docker.io/glanceapp/glance:v0.8.8' "$unit"
    assert_success
    run grep -qx 'PublishPort=127.0.0.1:8099:8080' "$unit"
    assert_success
    # A second bare PublishPort would expose the page on every interface.
    run grep -c '^PublishPort=' "$unit"
    assert_output 1
    run grep -qx 'Volume=%h/.config/glance:/app/config:ro,Z' "$unit"
    assert_success
    run grep -qx 'WantedBy=default.target' "$unit"
    assert_success
    # The published container port must be the one Glance listens on.
    [ "$(sed -n 's/^PublishPort=.*:\([0-9]*\)$/\1/p' "$unit")" = \
        "$(sed -n 's/^  port: \([0-9]*\)$/\1/p' "$cfg")" ]
}

@test "the Glance page is the clock and is deployed" {
    cfg=$dotfiles_root/desktop-linux/.config/glance/glance.yml
    [ -f "$cfg" ]
    run grep -qx '          - type: clock' "$cfg"
    assert_success
    run grep -qx '            hour-format: 24h' "$cfg"
    assert_success
    [ -f "$home/.config/glance/glance.yml" ]
    # The container mounts this directory; a symlink into the checkout would
    # dangle inside it.
    [ ! -L "$home/.config/glance/glance.yml" ]
    [ -L "$home/.config/containers/systemd/glance.container" ]
}

@test "the custom start page is gone" {
    [ ! -e "$dotfiles_root/desktop-linux/.config/thunderbird/home.html.tera" ]
    run grep -q 'home.html' "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_failure
}

@test "the script selects the GTK3 dark base" {
    fakes
    run_theme
    assert_success
    run grep -qx 'gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark' "$FAKE_LOG"
    assert_success
}

@test "a second run repeats the same calls without duplicating them" {
    fakes
    run_theme
    assert_success
    run_theme
    assert_success
    run grep -cx 'gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark' "$FAKE_LOG"
    assert_output 2
}

@test "the post-packages hook runs the script" {
    run grep -q 'sh "$checkout/scripts/install-desktop-theme.sh"' "$dotfiles_root/global/mise.desktop-linux.toml"
    assert_success
}

icon_fixture() {
    src=$BATS_TEST_TMPDIR/icons-src
    mkdir -p "$src/icons/rose-pine-moon-icons"
    printf '[Icon Theme]\nName=rose-pine-moon-icons\n' >"$src/icons/rose-pine-moon-icons/index.theme"
    printf 'junk\n' >"$src/icons/rose-pine-moon-icons/._junk"
    printf 'junk\n' >"$src/icons/._topjunk"
    tar -czf "$BATS_TEST_TMPDIR/icons.tar.gz" -C "$src" icons
    FAKE_ICONS=$BATS_TEST_TMPDIR/icons.tar.gz
    export FAKE_ICONS
    printf '#!/bin/sh\nprintf "curl\\n" >>"$FAKE_LOG"\nout=\nwhile [ $# -gt 0 ]; do case $1 in -o) out=$2; shift 2 ;; *) shift ;; esac; done\ncp "$FAKE_ICONS" "$out"\n' >"$fake/curl"
    chmod +x "$fake/curl"
}

@test "the script installs the pinned icon pack once" {
    fakes
    icon_fixture
    run_theme
    assert_success
    [ -f "$home/.local/share/icons/rose-pine-moon-icons/index.theme" ]
    [ ! -e "$home/.local/share/icons/rose-pine-moon-icons/._junk" ]
    [ ! -e "$home/.local/share/icons/._topjunk" ]
    run grep -qx 'gsettings set org.gnome.desktop.interface icon-theme rose-pine-moon-icons' "$FAKE_LOG"
    assert_success
    run grep -c '^curl$' "$FAKE_LOG"
    assert_output 1

    run_theme
    assert_success
    run grep -c '^curl$' "$FAKE_LOG"
    assert_output 1
}

@test "a failed download warns and leaves no icon directory" {
    fakes
    icon_fixture
    printf '#!/bin/sh\nexit 22\n' >"$fake/curl"
    chmod +x "$fake/curl"
    run_theme
    assert_success
    [ ! -e "$home/.local/share/icons/rose-pine-moon-icons" ]
    run grep -qx 'gsettings set org.gnome.desktop.interface icon-theme rose-pine-moon-icons' "$FAKE_LOG"
    assert_failure
}

@test "a digest mismatch installs no icons" {
    fakes
    icon_fixture
    export FAKE_DIGEST_BAD=1
    run_theme
    assert_success
    [ ! -e "$home/.local/share/icons/rose-pine-moon-icons" ]
    run grep -qx 'gsettings set org.gnome.desktop.interface icon-theme rose-pine-moon-icons' "$FAKE_LOG"
    assert_failure
}

@test "the Umbriel bind opens the default file manager" {
    run grep -qxF '"Mod+O" = { action = "spawn umbriel-run-or-raise --mime inode/directory", repeat = false }' \
        "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera"
    assert_success
}
