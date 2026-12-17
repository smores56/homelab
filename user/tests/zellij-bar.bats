#!/usr/bin/env bats
# The bar is a one-row status pane from zjstatus, not a stock Zellij bar or a
# bespoke controller. These hold the layout, the plugin release, the config that
# loads it, and the installer together so a URL or digest change cannot strand
# the running config.
load helpers

config=$dotfiles_root/common/.config/zellij/config.kdl.tera
layout=$dotfiles_root/common/.config/zellij/layouts/minimal.kdl
install=$dotfiles_root/scripts/install-zjstatus.sh
fish_title=$dotfiles_root/common/.config/fish/conf.d/90-config.fish

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

@test "the layout uses zjstatus, not a stock Zellij bar" {
    run grep -cF 'plugin location="file:zjstatus"' "$layout"
    assert_output 2
    for bar in compact-bar tab-bar status-bar file:bar-controller '"https://'; do
        run grep -qF "$bar" "$layout"
        assert_failure
    done
}

@test "the bar is one row tall at the bottom edge" {
    # default_tab_template carries the 1-row bar so every new tab gets it;
    # children expands to the tab's tiled panes above the bar.
    run grep -qF 'default_tab_template {' "$layout"
    assert_success
    run grep -qF 'children' "$layout"
    assert_success
    run grep -qF 'pane size=1' "$layout"
    assert_success
    run grep -qE 'pane size=[2-9][^0-9]' "$layout"
    assert_failure
    # The split sits on the fixed-height pane itself so both strips inherit a
    # fixed 1-row height; a percent-sized wrapper lets relayout shrink the bar
    # to zero rows ("Ran out of room for spans") when a pane closes.
    run grep -qF 'pane size=1 split_direction="vertical" {' "$layout"
    assert_success
    run grep -qF 'size="100%"' "$layout"
    assert_failure
}

@test "the left bookend is the title and the right bookend is tab icons then mode" {
    run grep -qF 'format_left "{tabs}"' "$layout"
    assert_success
    run grep -qF 'format_right "#[fg=#2a273f]#[bg=#2a273f] {tabs}{mode}"' "$layout"
    assert_success
    # The left title is the focused pane's title, the same text Zellij gives
    # the window, so it follows what the program sets; no tab name is drawn.
    run grep -cF '{focused_pane_title}' "$layout"
    assert_output 1
    run grep -cF '{name}' "$layout"
    assert_output 0
    run grep -qF 'tab_normal ""' "$layout"
    assert_success
    run grep -qF 'tab_active "#[fg=#2a273f]#[fg=#e0def4,bg=#2a273f] {focused_pane_title} #[fg=#2a273f]"' "$layout"
    assert_success
    run grep -qF 'tab_normal "#[fg=#9ca0b8,bg=#2a273f]  ○  "' "$layout"
    assert_success
    run grep -qF 'tab_active "#[fg=#c4a7e7,bg=#2a273f]#[fg=#232136,bg=#c4a7e7,bold] ● #[fg=#2a273f,bg=#c4a7e7]"' "$layout"
    assert_success
}

@test "the bookends paint backgrounds and the middle stays transparent" {
    run grep -qF 'format_space ""' "$layout"
    assert_success
    run grep -qE 'format_space[[:space:]]+"#\[bg=' "$layout"
    assert_failure
    # Both bookends carry the surface background; the active tab highlights
    # with the iris pill, and every mode has a shaped chip on the right.
    for line in \
        'tab_active "#[fg=#2a273f]#[fg=#e0def4,bg=#2a273f] {focused_pane_title} #[fg=#2a273f]"' \
        'tab_normal "#[fg=#9ca0b8,bg=#2a273f]  ○  "' \
        'tab_active "#[fg=#c4a7e7,bg=#2a273f]#[fg=#232136,bg=#c4a7e7,bold] ● #[fg=#2a273f,bg=#c4a7e7]"' \
        'mode_normal "#[fg=#393552,bg=#2a273f]#[fg=#e0def4,bg=#393552,bold] NORMAL #[fg=#393552]"'; do
        run grep -qF "$line" "$layout"
        assert_success
    done
}

@test "segments use shaped transitions and every mode and tab slot has a fixed width" {
    for glyph in '' '' ''; do
        run grep -qF "$glyph" "$layout"
        assert_success
    done
    run grep -qF '' "$layout"
    assert_failure
    command -v python3 >/dev/null || skip "python3 missing"
    run python3 - "$layout" <<'PY'
import re, sys

text = open(sys.argv[1], encoding="utf-8").read()


def visible(line):
    return "".join(part.split("]", 1)[1] if "]" in part else part
                   for part in line.split("#[")[1:]).split('"')[0]


modes = re.findall(r'^\s*mode_[a-z_]+ "#[^\n]+', text, re.M)
widths = {len(visible(line)) for line in modes}
assert widths == {10}, widths

normal = next(line for line in text.splitlines()
              if line.strip().startswith('tab_normal "#[fg=#9ca0b8'))
active = next(line for line in text.splitlines()
              if line.strip().startswith('tab_active "#[fg=#c4a7e7'))
assert len(visible(normal)) == len(visible(active)) == 5, (
    visible(normal), visible(active))
PY
    assert_success
}

# Each mode family has its own hue, so LOCKED, SESSION and SCROLL never share a
# colour; the bell icons are real bells (Material bell / bell-ring).
@test "mode families have distinct hues and the inbox uses bell glyphs" {
    hue() { grep -E "^ *mode_$1 " "$layout" | sed -E 's/.*bg=(#[0-9a-f]{6}),bold.*/\1/'; }
    [ "$(hue locked)" = "#eb6f92" ]
    [ "$(hue session)" = "#ea9a97" ]
    [ "$(hue scroll)" = "#3e8fb0" ]
    [ "$(hue resize)" = "$(hue move)" ]
    [ "$(hue tab)" = "$(hue rename_tab)" ]
    [ "$(hue pane)" = "$(hue rename_pane)" ]
    run grep -qF 'tab_normal_bell "#[fg=#f6c177,bg=#2a273f,bold]  󰂚  "' "$layout"
    assert_success
    run grep -qF 'tab_normal_flashing_bell "#[fg=#eb6f92,bg=#2a273f,bold]  󰂞  "' "$layout"
    assert_success
    run grep -qF '󰀪' "$layout"
    assert_failure
}

@test "the layout does not add border chrome" {
    run grep -cF 'border_enabled "false"' "$layout"
    assert_output 2
    run grep -cF 'hide_frame_for_single_pane "false"' "$layout"
    assert_output 2
}

@test "the config no longer loads the bar controller" {
    run grep -qF 'file:bar-controller' "$config"
    assert_failure
    run grep -qF 'load_plugins' "$config"
    assert_failure
    run grep -qF 'hidden_bars_notification' "$config"
    assert_failure
    run grep -qF 'mode_hints_when_bars_hidden' "$config"
    assert_failure
    run grep -qF 'session_indicator false' "$config"
    assert_failure
}

@test "the install pins the zjstatus release version and digest" {
    run grep -qxF 'version=0.25.0' "$install"
    assert_success
    run grep -qxE 'sha256=[0-9a-f]{64}' "$install"
    assert_success
    run grep -qxE 'sha256=0{64}' "$install"
    assert_failure
    run grep -qF 'zjstatus.wasm' "$install"
    assert_success
}

@test "the bootstrap task installs zjstatus" {
    run grep -qF '"install:zjstatus"' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
    run grep -qF 'zellij-bar-controller' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_failure
}

@test "the install verifies, installs, and grants zjstatus" {
    home=$BATS_TEST_TMPDIR/home
    release=$BATS_TEST_TMPDIR/release
    plugins=$BATS_TEST_TMPDIR/plugins
    cache=$BATS_TEST_TMPDIR/permissions.kdl
    mkdir -p "$home" "$release"
    printf 'wasm bytes\n' >"$release/zjstatus.wasm"
    cat >"$cache" <<'CACHE'
other-plugin {
    ReadApplicationState
}
CACHE
    sha=$(digest "$release/zjstatus.wasm")
    run env HOME="$home" XDG_DATA_HOME="$home/.local/share" \
        XDG_STATE_HOME="$home/.local/state" \
        ZJSTATUS_PLUGIN_DIR="$plugins" \
        ZJSTATUS_CACHE_FILE="$cache" \
        ZJSTATUS_BASE_URL="file://$release" \
        ZJSTATUS_SHA256="$sha" sh "$install"
    assert_success
    assert_equal "$(cat "$plugins/zjstatus.wasm")" 'wasm bytes'
    run grep -qxF 'zjstatus {' "$cache"
    assert_success
    run grep -qxF '    ChangeApplicationState' "$cache"
    assert_success
    run grep -qxF '    ReadApplicationState' "$cache"
    assert_success
    run grep -qxF '    RunCommands' "$cache"
    assert_success
    run grep -qxF 'other-plugin {' "$cache"
    assert_success
    # A matching install and stamp skip the network, but still restore the grant.
    rm -f "$cache"
    run env HOME="$home" XDG_DATA_HOME="$home/.local/share" \
        XDG_STATE_HOME="$home/.local/state" \
        ZJSTATUS_PLUGIN_DIR="$plugins" \
        ZJSTATUS_CACHE_FILE="$cache" \
        ZJSTATUS_BASE_URL="file://$BATS_TEST_TMPDIR/missing" \
        ZJSTATUS_SHA256="$sha" sh "$install"
    assert_success
    run grep -qxF 'zjstatus {' "$cache"
    assert_success
    run grep -qxF '    RunCommands' "$cache"
    assert_success
}

@test "the install refuses a mismatched digest without granting" {
    home=$BATS_TEST_TMPDIR/home
    release=$BATS_TEST_TMPDIR/release
    plugins=$BATS_TEST_TMPDIR/plugins
    cache=$BATS_TEST_TMPDIR/permissions.kdl
    mkdir -p "$home" "$release"
    printf 'wasm bytes\n' >"$release/zjstatus.wasm"
    run env HOME="$home" XDG_DATA_HOME="$home/.local/share" \
        XDG_STATE_HOME="$home/.local/state" \
        ZJSTATUS_PLUGIN_DIR="$plugins" \
        ZJSTATUS_CACHE_FILE="$cache" \
        ZJSTATUS_BASE_URL="file://$release" \
        ZJSTATUS_SHA256="$(printf '%064d' 0)" \
        sh "$install"
    assert_failure
    [ ! -e "$plugins/zjstatus.wasm" ]
    [ ! -e "$cache" ]
}

@test "fish titles the pane and leaves tab names alone" {
    # The bar reads the pane title, so fish no longer renames tabs.
    run grep -qF 'zellij-tab-name' "$fish_title"
    assert_failure
    run grep -qF 'rename-tab' "$fish_title"
    assert_failure
    [ ! -e "$dotfiles_root/common/.local/bin/zellij-tab-name" ]
}
