#!/usr/bin/env bats
# Desktop apps are Flatpaks from the desktop-linux mise profile except the
# native image, extension and AppImage payloads this suite pins. zellij starts
# fish, the layouts hold, and no config calls exec().
load ../helpers

@test "the multiplexer starts fish and sv is a function" {
    run grep -qx 'default_shell "fish"' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
    run test -f "$dotfiles_root/common/.config/fish/functions/sv.fish"
    assert_success
    # The screen-sized tree is computed by the function; no script or
    # abbreviation may reappear beside it.
    run grep -qx 'abbr -a sv screensavers' \
        "$dotfiles_root/common/.config/fish/conf.d/20-abbreviations.fish"
    assert_failure
}

# nym is gone: neither its Flathub GUI nor the sudo-wrapped CLI it replaced may
# come back, so no abbreviation that drove that CLI comes back either.
@test "nym is not provisioned and no CLI wrapper comes back" {
    run grep -q '^"flatpak-user:net.nymtech.NymVPN" =' "$dotfiles_root/global/mise.desktop-linux.toml"
    assert_failure
    run grep -rn 'nym-vpnc' "$dotfiles_root"/common "$dotfiles_root"/desktop-linux
    assert_failure
}

# Obsidian and GIMP are Flatpaks now: their old AppImage integration is gone,
# their dotfile entries clean up a deployed HOME, and the MIME defaults name
# the Flatpak desktop IDs while Evince remains the PDF handler.
@test "the retired Obsidian and GIMP AppImage integration is gone" {
    root=$dotfiles_root/desktop-linux
    for path in \
        "$root/.local/bin/obsidian" "$root/.local/bin/gimp" \
        "$root/.local/share/applications/obsidian.desktop" \
        "$root/.local/share/applications/gimp.desktop"; do
        run test ! -e "$path" || break
    done
    assert_success
    run find "$root/.local/share/icons" -type f \
        \( -name obsidian.png -o -name gimp.png \)
    assert_output ''
    mime=$root/.config/mimeapps.list
    for line in \
        'x-scheme-handler/obsidian=md.obsidian.Obsidian.desktop' \
        'image/x-xcf=org.gimp.GIMP.desktop' \
        'application/pdf=org.gnome.Evince.desktop'; do
        run grep -qxF "$line" "$mime" || break
    done
    assert_success
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
entries = tomllib.load(open(sys.argv[1], "rb"))["dotfile_groups"]["desktop-linux"]["entries"]
retired = [path for path in entries if "/obsidian" in path or "/gimp" in path]
assert retired, entries
assert all(entries[path]["mode"] == "absent" for path in retired), {
    path: entries[path] for path in retired
}
assert not any(
    ("obsidian" in path or "gimp" in path) and path.endswith(".AppImage")
    for path in entries
), retired
' "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
}

# Thunar and tumbler are retired with Luciole as the extension's file manager;
# the image checker and this static guard keep the old packages and dotfiles out.
@test "the retired Thunar file manager and dotfiles are gone" {
    root=$dotfiles_root/desktop-linux
    for path in \
        "$root/.local/share/applications/thunar-settings.desktop" \
        "$root/.local/share/applications/thunar-bulk-rename.desktop"; do
        [ ! -e "$path" ]
    done
    run grep -rniE 'thunar|tumbler' \
        "$dotfiles_root/global/conf.d/dotfiles.toml" \
        "$root/.config/noctalia/config.toml" \
        "$root/.config/mimeapps.list" \
        "$dotfiles_root/README.md"
    assert_failure
    run grep -qx 'inode/directory=dev.noctalia.luciole.desktop' "$root/.config/mimeapps.list"
    assert_success
}

# `mise dot status` renders templates and hooks, so an exec() there would run.
# `--config-dir global` links ~/.config/mise to global/; a copy under common/
# would drift. And zsh gets no interactive config at all.
@test "no template or hook calls exec(), and the shared configs stay in one place" {
    run grep -rnE 'exec\(' "$dotfiles_root"/personal "$dotfiles_root"/desktop-linux "$dotfiles_root"/common \
        "$dotfiles_root"/mise.toml "$dotfiles_root"/mise.*.toml \
        "$dotfiles_root"/global/*.toml "$dotfiles_root"/global/conf.d
    assert_failure
    run test -e "$dotfiles_root/common/.config/mise"
    assert_failure
    run sh -c "[ -e '$dotfiles_root/common/.config/zsh' ] || grep -rnE 'zim|zsh-plugins|conda:zsh|ZDOTDIR' \
        '$dotfiles_root/mise.toml' '$dotfiles_root'/mise.*.toml \
        '$dotfiles_root'/global/*.toml '$dotfiles_root/global/conf.d' '$dotfiles_root/scripts'"
    assert_failure
}

@test "every terminal launcher opens the machine's session natively" {
    entry=$dotfiles_root/desktop-linux/.local/share/applications/dev.zellij.Zellij.desktop.tera
    # NoDisplay keeps it out of the app menu and the launcher providers; Mod+T
    # and zellij-terminal are the only ways in.
    for line in 'Exec=zellij-terminal main' 'TryExec=zellij' \
        'StartupWMClass=dev.zellij.Zellij' 'NoDisplay=true' \
        'MimeType=application/x-terminal-emulator;x-scheme-handler/terminal;'; do
        run grep -qxF "$line" "$entry" || break
    done
    assert_success
    run grep -qF '"Mod+T" = { action = "spawn zellij-terminal main", repeat = false }' \
        "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera"
    assert_success
    launcher="cmd-ctrl-t = 'exec-and-forget \"\$HOME/.local/bin/zellij-terminal\" main'"
    run grep -qF "$launcher" "$dotfiles_root/desktop-macos/.config/aerospace/aerospace.toml.tera"
    assert_success
    # The desktop app owns one window per session and the panels; the launcher
    # only branches attach vs create because --create always opens a window.
    run grep -qF 'terminal_requests "existing_session"' \
        "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
    run test -x "$dotfiles_root/common/.local/bin/zellij-terminal"
    assert_success
}

# Ghostty is the fallback terminal: a program that asks xdg for a terminal gets
# a standalone window with the same palette, font and opacity as Zellij's
# terminal block, while Mod+T keeps the machine's session.
@test "the fallback terminal is Ghostty with Zellij's palette" {
    cfg=$dotfiles_root/common/.config/ghostty/config.tera
    for line in 'font-family = GoogleSansCode Nerd Font Mono' \
        'background-opacity = 0.8' 'background = #232136' \
        'palette = 0=#393552' 'palette = 15=#e0def4'; do
        run grep -qxF "$line" "$cfg" || break
    done
    assert_success
    run grep -qx 'application/x-terminal-emulator=com.mitchellh.ghostty.desktop' \
        "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
    run grep -qx 'x-scheme-handler/terminal=com.mitchellh.ghostty.desktop' \
        "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
    run grep -qF '"~/.config/ghostty/config" = { mode = "template" }' \
        "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
}

# The standalone terminal's own alpha shows the desktop, and Umbriel's rule
# blurs what is behind it so the Rose Pine text stays readable.
@test "Zellij is translucent and the desktop behind it is blurred" {
    run grep -qx '    opacity 0.8' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))
rule = next(r for r in umbriel["window_rule"]
            if r["match"].get("app_id") == r"^dev[.]zellij[.]Zellij$")
assert rule["blur"] is True, rule
PY
    assert_success
}

# The terminal and OpenCode share one tabbed work column, terminal first.
@test "Zellij and OpenCode open in one tabbed work column" {
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))
rules = umbriel["window_rule"]

def matches(rule, app_id):
    selector = rule["match"].get("app_id")
    return app_id in (selector if isinstance(selector, list) else [selector])

zellij = next(r for r in rules if matches(r, "^dev[.]zellij[.]Zellij$"))
rune = next(r for r in rules if matches(r, "^opencode-rune$"))
for rule, order in ((zellij, 10), (rune, 20)):
    assert rule["default_scrolling_column"] == "work", rule
    assert rule["default_scrolling_column_order"] == order, rule
    assert rule["default_column_display"] == "tabbed", rule
PY
    assert_success
}

# Without decorations the macOS window is borderless: it cannot be dragged or
# resized, and AeroSpace's dialog heuristic floats it.
@test "the zellij window keeps its title bar" {
    run grep -qE '^\s*window_decorations\s+false' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_failure
}

@test "Zellij.app is refreshed from the mise binary, not a version guess" {
    hook=$dotfiles_root/global/mise.desktop-macos.toml
    run grep -qF 'bin=$(mise which zellij' "$hook"
    assert_success
    run grep -qF '"$bin" setup --install-desktop-entry' "$hook"
    assert_success
    # zellij compares the installed build itself; a version guard here would
    # leave the app on the old build when a rebuild keeps the version.
    run grep -qF 'CFBundleShortVersionString' "$hook"
    assert_failure
}

# A mail link from a browser opens the TUI in a terminal; the entry names the
# tool, not its versioned install path, so a matcha bump keeps working.
@test "mailto opens matcha" {
    run grep -qx 'x-scheme-handler/mailto=matcha.desktop' \
        "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
    entry=$dotfiles_root/desktop-linux/.local/share/applications/matcha.desktop
    for line in 'Exec=matcha %u' 'TryExec=matcha' 'Terminal=true' \
        'MimeType=x-scheme-handler/mailto;'; do
        run grep -qxF "$line" "$entry" || break
    done
    assert_success
}

@test "1Password Quick Access floats centered and opens on Mod+Shift+Space" {
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))
rule = next(r for r in umbriel["window_rule"]
            if r["match"].get("app_id") == r"^com\.onepassword\.OnePassword$")
assert rule["default_floating"] is True, rule
assert rule["default_floating_size_px"] == {"width": 875, "height": 600}, rule
assert rule["default_position"] == {"x": 0, "y": 0, "anchor": "center"}, rule

bind = umbriel["keybinds"]["Mod+Shift+Space"]
assert bind == {
    "action": "spawn 1password --quick-access",
    "repeat": False,
}, bind
PY
    assert_success
}

@test "Waterfox opens in its own tabbed column and is the default browser" {
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))

def matches(rule, app_id):
    selector = rule["match"].get("app_id")
    return app_id in (selector if isinstance(selector, list) else [selector])

rules = umbriel["window_rule"]
daily = next(r for r in rules if matches(r, "^waterfox$"))
assert daily["default_scrolling_column"] == "browsers", daily
assert daily["default_scrolling_column_order"] == 10, daily
assert daily["default_column_display"] == "tabbed", daily
assert daily["focus_on_activate"] is True, daily
assert not any(matches(r, "^opencode-browse$") for r in rules), rules
assert "Mod+Alt+B" not in umbriel["keybinds"], umbriel["keybinds"]
assert umbriel["keybinds"]["Mod+B"] == {
    "action": "spawn umbriel-run-or-raise",
    "repeat": False,
}, umbriel["keybinds"]["Mod+B"]
assert umbriel["keybinds"]["Mod+Alt+Page_Down"] == "column-focus-tab-next"
assert umbriel["keybinds"]["Mod+Alt+Page_Up"] == "column-focus-tab-previous"
assert umbriel["appearance"]["tab_bar"]["hide_when_single"] is True
assert "title_format" not in umbriel["appearance"]["tab_bar"]
tab = umbriel["colors"]["tab_bar"]
assert tab["background"] == "#232136FF", tab
assert tab["active"] == "#c4a7e7FF", tab
assert tab["active_text"] == "#232136FF", tab
assert tab["active_unfocused"] == "#393552FF", tab
assert tab["urgent"] == "#eb6f92FF", tab
PY
    assert_success
    run grep -qx 'text/html=waterfox.desktop' "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
    run grep -qx 'x-scheme-handler/https=waterfox.desktop' "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
    # The browser identifies itself by the executable it runs as, so this entry
    # names /opt/waterfox/waterfox-bin rather than the /usr/bin/waterfox wrapper
    # the image's own entry launches; with no entry of its own it re-registers a
    # hidden userapp-*.desktop over the list above at every "set default".
    entry=$dotfiles_root/desktop-linux/.local/share/applications/waterfox.desktop
    for line in 'Exec=/opt/waterfox/waterfox-bin %u' 'StartupWMClass=waterfox' \
        'MimeType=text/html;text/xml;application/xhtml+xml;application/vnd.mozilla.xul+xml;text/mml;x-scheme-handler/http;x-scheme-handler/https;'; do
        run grep -qxF "$line" "$entry" || break
    done
    assert_success
    run grep -qxF '"~/.local/share/applications/waterfox.desktop" = { variants = [{ os = "linux" }] }' \
        "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
}

# Noctalia's builtin umbriel template writes the palette file, and Umbriel's
# optional include merges it in; optional keeps a first boot (Noctalia not yet
# started, no file) from discarding the whole config.
@test "Umbriel includes Noctalia's generated palette" {
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera" \
        "$dotfiles_root/desktop-linux/.config/noctalia/config.toml" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))
assert umbriel["include"]["optional"]["files"] == ["noctalia.toml"]

noctalia = tomllib.load(open(sys.argv[2], "rb"))
assert "umbriel" in noctalia["theme"]["templates"]["builtin_ids"], noctalia["theme"]
PY
    assert_success
}
