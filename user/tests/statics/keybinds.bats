#!/usr/bin/env bats
# The shared keybind grammar: two named workspaces, Shift as the move layer,
# the Nav/Act modifier split, and the explicit macOS exceptions.
load ../helpers

setup() {
    umbriel=$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera
    aero=$dotfiles_root/desktop-macos/.config/aerospace/aerospace.toml.tera
}

@test "workspaces are the two named monitors, not numbers" {
    run grep -qxF 'persistent-workspaces = ["primary", "secondary"]' "$aero"
    assert_success
    run grep -qxF 'name = "primary"' "$umbriel"
    assert_success
    run grep -qxF 'name = "secondary"' "$umbriel"
    assert_success
    run grep -qxF 'home_output = "DP-1"' "$umbriel"
    assert_success
    run grep -qxF 'home_output = "eDP-1"' "$umbriel"
    assert_success
    # Each output has a static one-workspace inventory, so the stock
    # positional Mod+1..9 binds clamp to that workspace instead of adding one.
    run grep -qxF 'workspaces = ["primary"]' "$umbriel"
    assert_success
    run grep -qxF 'workspaces = ["secondary"]' "$umbriel"
    assert_success
    # The laptop's workspace materializes first, so a start without the
    # external monitor focuses it instead of the displaced "primary".
    run grep -qxF 'order = 1' "$umbriel"
    assert_success
    run grep -qxF 'order = 2' "$umbriel"
    assert_success
    # Umbriel 1.0 replaces the built-in keybind set, so the stock positions
    # are explicit. They stay positional rather than named-workspace binds.
    for n in 1 2 3 4 5 6 7 8 9; do
        run grep -qxF "\"Mod+$n\" = \"workspace-switch --index $n\"" "$umbriel" || break
        run grep -qxF "\"Mod+Shift+$n\" = \"window-move-to-workspace --index $n\"" "$umbriel" || break
    done
    assert_success
    run grep -qE '^[[:space:]]*ctrl-[1-9][[:space:]]*=' "$aero"
    assert_failure
}

# Every external monitor gets two half-width columns; the laptop panel is too
# narrow for two, so its columns open at full width. Both are column extents,
# not compositor fullscreen.
@test "new columns are half wide externally and full width on the panel" {
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$umbriel" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))

assert umbriel["layout"]["scrolling"]["default_extent_fraction"] == 0.5
# Leaving the presets unset keeps Mod+R on Umbriel's native exact thirds.
assert "extent_presets" not in umbriel["layout"]
assert umbriel["output"]["eDP-1"]["layout"]["scrolling"]["default_extent_fraction"] == 1.0
# The external monitor must inherit the global half, even on another port.
assert "layout" not in umbriel["output"]["DP-1"]
PY
    assert_success
}

# LG's 45GX950A EDID prefers a 3440x1440 fallback, so the 5K2K mode must be
# pinned; otherwise the panel upscales the lower signal across its 5120 pixels
# on top of the compositor scale. The 45" 125 PPI panel takes 1.5, while the
# 260 PPI laptop panel keeps its integer 2x.
@test "the external 5K2K panel pins native mode and scales 1.5 without doubling" {
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$umbriel" <<'PY'
import sys, tomllib

umbriel = tomllib.load(open(sys.argv[1], "rb"))["output"]

assert umbriel["DP-1"]["mode"] == "5120x2160@100"
assert umbriel["DP-1"]["scale"] == 1.5
assert umbriel["eDP-1"]["scale"] == 2.0
PY
    assert_success
}

# niri's natural-scroll and dwt are opt-in flags and its config left them off;
# libinput defaults both on for a touchpad, so the config pins them off.
@test "input and layout keep niri's opt-in defaults off" {
    run grep -qxF 'natural_scroll = false' "$umbriel"
    assert_success
    run grep -qxF 'disable_while_typing = false' "$umbriel"
    assert_success
    run grep -qxF 'center_underfull_strip = false' "$umbriel"
    assert_success
}

@test "Umbriel moves with Shift, not the old Mod+Ctrl layer" {
    # No Mod+Ctrl arrow/page/home/end/wheel chord may bring back the old move
    # layer.
    run sh -c "grep -E '^\"Mod\\+Ctrl\\+(Left|Right|Up|Down|Page_Up|Page_Down|Home|End|Wheel)' '$umbriel'"
    assert_failure
    for bind in Mod+Shift+Left Mod+Shift+Right Mod+Shift+Up Mod+Shift+Down \
        Mod+Shift+Page_Up Mod+Shift+Page_Down Mod+Shift+Home Mod+Shift+End; do
        run grep -qF "\"$bind\" = " "$umbriel" || break
    done
    assert_success
}

@test "Umbriel Shift binds are only movement or escalation" {
    run grep -qE '^"Mod\+Shift\+' "$umbriel"
    assert_success
    # Space is the one deliberate exception: 1Password Quick Access, not a move.
    run sh -c "grep -oE '^\"Mod\\+Shift\\+[A-Za-z0-9_]+\"' '$umbriel' \
        | sed 's/^\"//;s/\"$//' \
        | grep -vE '^Mod\\+Shift\\+(Left|Right|Up|Down|Page_Up|Page_Down|Home|End|Minus|Equal|F|Space|WheelDown|WheelUp|WheelLeft|WheelRight|H|J|K|L|[1-9])\$'"
    assert_failure
}

# 1.0 replaced the merge-over-built-ins behavior: a config table is the whole
# bind set. These are the built-ins this grammar keeps and had to spell out.
@test "Umbriel 1.0 keeps its built-in extras explicit" {
    for bind in 'Mod+H' 'Mod+J' 'Mod+K' 'Mod+Shift+H' 'Mod+Shift+J' \
        'Mod+Shift+K' 'Mod+Shift+L' 'Mod+F1' 'Mod+Period' 'Mod+Ctrl+Comma' \
        'Mod+Ctrl+Period' 'Mod+P'; do
        run grep -qF "\"$bind\" = " "$umbriel" || break
    done
    assert_success
    # The old Shift width-back is deliberately moved to Mod+Ctrl+R.
    run grep -qF '"Mod+Shift+R"' "$umbriel"
    assert_failure
    run grep -qxF '"Mod+Ctrl+R" = "window-cycle-primary-extent-back"' "$umbriel"
    assert_success
}

@test "macOS keeps ctrl for navigation and cmd-ctrl for actions" {
    run grep -qE '^[[:space:]]*ctrl-' "$aero"
    assert_success
    run sh -c "grep -oE '^[[:space:]]*ctrl-[A-Za-z0-9_-]+' '$aero' \
        | sed 's/^[[:space:]]*//' \
        | grep -vE '^ctrl-(left|right|up|down|shift-left|shift-right|shift-up|shift-down|pageUp|pageDown|shift-pageUp|shift-pageDown|f13)\$'"
    assert_failure
    for pair in 'ctrl-pageUp = "workspace primary"' \
        'ctrl-pageDown = "workspace secondary"' \
        'ctrl-shift-pageUp = "move-node-to-workspace --focus-follows-window primary"' \
        'ctrl-shift-pageDown = "move-node-to-workspace --focus-follows-window secondary"'; do
        run grep -qF "$pair" "$aero" || break
    done
    assert_success
}

@test "both platforms bind the same action letters" {
    for pair in T:t A:a B:b C:c O:o E:e D:d G:g V:v F:f Comma:comma; do
        nkey=${pair%%:*}
        akey=${pair##*:}
        # V stays the floating letter on both platforms; Linux's prime Mod+V
        # now opens the clipboard, so floating sits on Mod+Alt+V there.
        if [ "$nkey" = V ]; then
            run -0 grep -qF '"Mod+Alt+V"' "$umbriel" || break
        else
            run -0 grep -qF "\"Mod+$nkey\"" "$umbriel" || break
        fi
        run -0 grep -qE "^[[:space:]]*cmd-ctrl-$akey[[:space:]]*=" "$aero" || break
    done
    assert_success
}

# V keeps the floating cluster on both platforms; the Linux-only clipboard
# history takes the prime chord and pushes floating one modifier over.
@test "clipboard takes Mod+V and floating moves to Mod+Alt+V" {
    run grep -qxF '"Mod+V" = "spawn noctalia msg panel-toggle clipboard"' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Alt+V" = "window-toggle-floating"' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Ctrl+V" = "window-focus-switch-floating"' "$umbriel"
    assert_success
    run grep -qxF 'cmd-ctrl-v = "layout floating tiling"' "$aero"
    assert_success
}

# macOS locks on its native Cmd+Ctrl+Q, which AeroSpace must leave alone, so
# Cmd+Alt+L restores the standing layout while Cmd+Ctrl+L stays free.
@test "lock is Mod+L on Linux and native on macOS, where Cmd+Alt+L restores the layout" {
    run grep -qF '"Mod+L" = "spawn noctalia msg session lock"' "$umbriel"
    assert_success
    run grep -qxF "cmd-alt-l = 'exec-and-forget \"\$HOME/.local/bin/aerospace-layout\"'" "$aero"
    assert_success
    run grep -qE '^[[:space:]]*cmd-ctrl-l[[:space:]]*=' "$aero"
    assert_failure
    run grep -qE '^[[:space:]]*cmd-ctrl-q[[:space:]]*=' "$aero"
    assert_failure
}

@test "the Linux utility layer is complete" {
    for bind in 'Mod+Alt+C' 'Mod+Alt+S' 'Mod+Alt+O' \
        'Mod+Alt+P' 'Mod+Alt+L' 'Mod+Alt+Slash' 'Mod+Alt+Escape'; do
        run grep -qF "\"$bind\"" "$umbriel" || break
    done
    assert_success
    # V left the utility layer for the floating cluster on Mod+Alt+V.
    run grep -qxF '"Mod+Alt+V" = "window-toggle-floating"' "$umbriel"
    assert_success
    # switch-layout prev has no Umbriel action; the bind is deliberately gone.
    run grep -qF '"Mod+Alt+Space"' "$umbriel"
    assert_failure
}

@test "Mod+Alt+L restores the laptop layout through umbriel-layout" {
    run grep -qxF '"Mod+Alt+L" = { action = "spawn umbriel-layout", repeat = false }' "$umbriel"
    assert_success
    run grep -qxF '"~/.local/bin/umbriel-layout" = { mode = "copy", permissions = "0755", variants = [{ os = "linux" }] }' \
        "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
    run test -x "$dotfiles_root/desktop-linux/.local/bin/umbriel-layout"
    assert_success
}

# W is Cmd+W close on macOS; G keeps the same chord on both machines.
@test "Mod+G toggles tabs, and no Mod+W binding reinforces close" {
    run grep -qxF '"Mod+G" = "column-toggle-tabbed"' "$umbriel"
    assert_success
    run grep -qF '"Mod+W" =' "$umbriel"
    assert_failure
    run grep -qxF 'cmd-ctrl-g = "layout accordion horizontal vertical"' "$aero"
    assert_success
    run grep -qF 'cmd-ctrl-w' "$aero"
    assert_failure
}

@test "consume/expel uses the main-layer comma/period pair, not brackets" {
    run grep -qxF '"Mod+Alt+Comma" = { action = "window-consume-or-expel-left", repeat = false }' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Alt+Period" = { action = "window-consume-or-expel-right", repeat = false }' "$umbriel"
    assert_success
    run grep -qE '^"Mod\+Bracket(Left|Right)"' "$umbriel"
    assert_failure
}

# Vertical focus stays stack movement; left/right is the only tab step.
@test "Mod+Up/Down stay stack movement and Mod+Left/Right walk tabs first" {
    run grep -qxF '"Mod+Up" = "window-focus-or-output-up"' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Down" = "window-focus-or-output-down"' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Left" = "spawn umbriel-focus-or-tab left"' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Right" = "spawn umbriel-focus-or-tab right"' "$umbriel"
    assert_success
    for stale in 'Mod+Ctrl+Tab' 'Mod+Ctrl+Shift+Tab' 'Mod+Alt+Page_Up' 'Mod+Alt+Page_Down'; do
        run grep -qF "\"$stale\" = " "$umbriel"
        assert_failure
    done
    # The helper is built into ~/.local/bin, so the checkout links no binary.
    run grep -qF 'umbriel-focus-or-tab' "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_failure
    run grep -qF '"build:umbriel-focus-or-tab"' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
    run test -f "$dotfiles_root/scripts/build-umbriel-focus-or-tab.sh"
    assert_success
}

@test "Mod+Shift+Up/Down reorder tabs through umbriel-move" {
    run grep -qxF '"Mod+Shift+Up" = { action = "spawn umbriel-move up", repeat = false }' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Shift+Down" = { action = "spawn umbriel-move down", repeat = false }' "$umbriel"
    assert_success
    # J/K stay the direct row move for callers who want to skip reordering.
    run grep -qxF '"Mod+Shift+J" = "window-move-down"' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Shift+K" = "window-move-up"' "$umbriel"
    assert_success
    run grep -qxF '"~/.local/bin/umbriel-move" = { mode = "copy", permissions = "0755", variants = [{ os = "linux" }] }' \
        "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
    run test -x "$dotfiles_root/desktop-linux/.local/bin/umbriel-move"
    assert_success
}

@test "the macOS close exception and the Umbriel switcher/overview stay explicit" {
    run grep -qE '^[[:space:]]*cmd-q = "close --quit-if-last-window"' "$aero"
    assert_success
    run grep -qF '"Mod+Tab" = { action = "spawn noctalia msg window-switcher", repeat = false }' "$umbriel"
    assert_success
    run grep -qF '"Mod+Alt+O" = { action = "overview-toggle", repeat = false }' "$umbriel"
    assert_success
    run grep -qF '"Mod+Q" = { action = "window-close", repeat = false }' "$umbriel"
    assert_success
    # Space is deliberately Quick Access now; desktop-shell pins that exact bind.
    run grep -qE '^"Mod\+Shift\+(V|P|Slash|Escape|R)"' "$umbriel"
    assert_failure
    run grep -qF '"Mod+Shift+Page_Down" = { action = "column-move-to-workspace secondary", repeat = false }' "$umbriel"
    assert_success
    # niri-only surface: layout presets, centre-visible-columns.
    run sh -c "grep -v '^#' '$umbriel' | grep -qE 'switch-layout|center-visible-columns'"
    assert_failure
}

@test "screenshots return through Noctalia from the niri chords" {
    for pair in Print:screenshot-region Ctrl+Print:screenshot-fullscreen \
        Alt+Print:screenshot-window; do
        key=${pair%%:*}
        cmd=${pair##*:}
        run grep -qF "\"$key\" = { action = \"spawn noctalia msg $cmd\", repeat = false }" "$umbriel" || break
    done
    assert_success
    # niri's screenshot-path moved to Noctalia's output policy.
    noctalia=$dotfiles_root/desktop-linux/.config/noctalia/config.toml
    for line in '[shell.screenshot]' 'directory = "~/Pictures/Screenshots"' \
        'filename_pattern = "Screenshot from %Y-%m-%d %H-%M-%S"' \
        'save_to_file = true' 'copy_to_clipboard = true'; do
        run grep -qxF "$line" "$noctalia" || break
    done
    assert_success
    run grep -qF '`Print` opens Noctalia' "$dotfiles_root/desktop-linux/KEYBINDS.md"
    assert_success
}

# A PC keyboard's Print key is F13 on macOS. AeroSpace takes the same three
# chords, so macOS's own screenshot shortcuts go back to Shift+Cmd+3/4/5.
@test "macOS takes the Print chords through the screenshot helper" {
    for pair in f13:region ctrl-f13:monitor alt-f13:window; do
        key=${pair%%:*}
        mode=${pair##*:}
        run grep -qxF "$key = 'exec-and-forget \"\$HOME/.local/bin/screenshot\" $mode'" "$aero" || break
    done
    assert_success
    run test -x "$dotfiles_root/desktop-macos/.local/bin/screenshot"
    assert_success
    mise_work=$dotfiles_root/global/mise.desktop-macos.toml
    run grep -qF '65535, 105,' "$mise_work"
    assert_failure
    for entry in '"28"], value = { enabled = true, value = { parameters = [51, 20, 1179648]' \
        '"30"], value = { enabled = true, value = { parameters = [52, 21, 1179648]' \
        '"184"], value = { enabled = true, value = { parameters = [53, 23, 1179648]'; do
        run grep -qF "$entry" "$mise_work" || break
    done
    assert_success
    # macOS's own captures land in the same folder; its stock one is ~/Desktop.
    run grep -A1 -xF '[bootstrap.settings.macos.defaults."com.apple.screencapture"]' "$mise_work"
    assert_output --partial 'location = "~/Pictures/Screenshots"'
    run grep -qxF '[bootstrap.directories."~/Pictures/Screenshots"]' "$mise_work"
    assert_success
    run grep -qF '| screenshot region / monitor / window | `Print` / `Ctrl+Print` / `Alt+Print` | `f13` / `ctrl-f13` / `alt-f13` |' "$dotfiles_root/desktop-linux/KEYBINDS.md"
    assert_success
}

# Slack and the Jira search open through app-action, which waits for the app
# before sending keys. macOS-only: Slack and Jira run only on the work Mac.
@test "cmd-ctrl-s and -j run app-action for Slack's switcher and @jira" {
    for bind in "cmd-ctrl-s = 'exec-and-forget \"\$HOME/.local/bin/app-action\" slack'" \
        "cmd-ctrl-j = 'exec-and-forget \"\$HOME/.local/bin/app-action\" search jira'"; do
        run grep -qxF "$bind" "$aero"
        assert_success
    done
    run grep -qF '`cmd-ctrl-s` opens or focuses Slack and its quick switcher' "$dotfiles_root/desktop-linux/KEYBINDS.md"
    assert_success
    run grep -qF '`cmd-ctrl-j` opens a default-browser tab in its `@jira` search' "$dotfiles_root/desktop-linux/KEYBINDS.md"
    assert_success
}

# B, E and C open the default web, mail and calendar handlers, the same
# lookup aerospace-layout places, so a chord and the layout name one app.
@test "cmd-ctrl-b, -e and -c open the default https, mailto and webcal handlers" {
    for pair in b:https e:mailto c:webcal; do
        bind="cmd-ctrl-${pair%%:*} = 'exec-and-forget /usr/bin/open -b \"\$(\"\$HOME/.local/bin/default-app\" ${pair#*:})\"'"
        run grep -qxF "$bind" "$aero"
        assert_success
    done
    run test -x "$dotfiles_root/desktop-macos/.local/bin/default-app"
    assert_success
}

@test "Calendar is Mod+C on Umbriel; column-center moved to the Mod+Ctrl layer" {
    run grep -qxF '"Mod+C" = { action = "spawn umbriel-run-or-raise com.fastmail.Fastmail.desktop", repeat = false }' "$umbriel"
    assert_success
    run grep -qxF '"Mod+Ctrl+C" = "column-center"' "$umbriel"
    assert_success
}

# The A chord carries the platform's own AI client: OpenCode Dev on Linux,
# Claude's desktop app on the work Mac. E and C open Fastmail, O the file
# browser. The app chords raise an open window before launching a duplicate.
@test "Mod+A opens OpenCode Dev, cmd-ctrl-a opens Claude, and Mod+O stays files" {
    for bind in \
        '"Mod+A" = { action = "spawn umbriel-run-or-raise --mime x-scheme-handler/opencode", repeat = false }' \
        '"Mod+B" = { action = "spawn umbriel-run-or-raise", repeat = false }' \
        '"Mod+E" = { action = "spawn umbriel-run-or-raise com.fastmail.Fastmail.desktop", repeat = false }' \
        '"Mod+O" = { action = "spawn umbriel-run-or-raise --mime inode/directory", repeat = false }'; do
        run grep -qxF "$bind" "$umbriel"
        assert_success
    done
    run grep -qxF 'cmd-ctrl-a = "exec-and-forget /usr/bin/open -b com.anthropic.claudefordesktop"' "$aero"
    assert_success
    run grep -qxF 'cmd-ctrl-o = "exec-and-forget /usr/bin/open -b com.apple.finder"' "$aero"
    assert_success
    page=$dotfiles_root/desktop-linux/KEYBINDS.md
    run grep -qxF '| opencode / Claude | `Mod+A` | `cmd-ctrl-a` |' "$page"
    assert_success
    run grep -qxF '| files | `Mod+O` | `cmd-ctrl-o` |' "$page"
    assert_success
    run grep -qF '`Mod+A` opens OpenCode Dev from its AppImage in `~/Applications`' "$page"
    assert_success
    run grep -qF '`cmd-ctrl-a` opens the Claude desktop app' "$page"
    assert_success
    run grep -qF '`Mod+O` opens Luciole, the extension'"'"'s file manager' "$page"
    assert_success
    run grep -qF '`Mod+E` and `Mod+C` raise or launch Fastmail' "$page"
    assert_success
}
