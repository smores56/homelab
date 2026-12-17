#!/usr/bin/env bats
# umbriel-layout restores the laptop's coding layout: the default browser on the
# left half, and a tabbed right half with Zellij in front of OpenCode Dev.
load helpers

setup() {
    helper=$dotfiles_root/desktop-linux/.local/bin/umbriel-layout
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake" "$BATS_TEST_TMPDIR/home/.local/share/applications" \
        "$BATS_TEST_TMPDIR/home/.config"
    export CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    export HOME=$BATS_TEST_TMPDIR/home
    export XDG_CONFIG_HOME=$HOME/.config
    export XDG_DATA_HOME=$HOME/.local/share
    export XDG_DATA_DIRS=$BATS_TEST_TMPDIR/share
    export JQ_BIN=/usr/bin/jq
    export UMBRIEL_LAYOUT_WAIT=0
    export FAKE_WORKSPACES='[{"id":"w","name":"primary","output":"DP-1","active":true,"focused":true,"layout":"scrolling"}]'

    cat >"$XDG_DATA_HOME/applications/waterfox.desktop" <<'EOF'
[Desktop Entry]
Name=Waterfox
StartupWMClass=waterfox
EOF

    cat >"$XDG_CONFIG_HOME/mimeapps.list" <<'EOF'
[Default Applications]
x-scheme-handler/https=waterfox.desktop
EOF

    cat >"$fake/umbriel" <<'EOF'
#!/bin/sh
printf 'umbriel %s\n' "$*" >>"$CALLS"
case $1 in
    windows)
        if [ -n "${FAKE_REFRESH_WINDOWS:-}" ] &&
            grep -q 'workspace-set-layout' "$CALLS" 2>/dev/null; then
            printf '%s\n' "$FAKE_REFRESH_WINDOWS"
        # The launches run in the background, so their own log lines can land
        # after this snapshot; any snapshot after the first sees the apps.
        elif [ -n "${FAKE_AFTER_WINDOWS:-}" ] &&
            [ "$(grep -c '^umbriel windows' "$CALLS")" -gt 1 ]; then
            printf '%s\n' "$FAKE_AFTER_WINDOWS"
        else
            printf '%s\n' "${FAKE_WINDOWS:-[]}"
        fi
        ;;
    workspaces)
        if [ -n "${FAKE_REFRESH_WORKSPACES:-}" ] &&
            grep -q 'workspace-set-layout' "$CALLS" 2>/dev/null; then
            printf '%s\n' "$FAKE_REFRESH_WORKSPACES"
        else
            printf '%s\n' "${FAKE_WORKSPACES:-[]}"
        fi
        ;;
    outputs) printf '%s\n' "${FAKE_OUTPUTS:-[]}" ;;
esac
exit 0
EOF
    chmod +x "$fake/umbriel"

    cat >"$fake/xdg-open" <<'EOF'
#!/bin/sh
printf 'xdg-open %s\n' "$*" >>"$CALLS"
EOF
    chmod +x "$fake/xdg-open"

    cat >"$fake/zellij-terminal" <<'EOF'
#!/bin/sh
printf 'zellij-terminal %s\n' "$*" >>"$CALLS"
EOF
    chmod +x "$fake/zellij-terminal"

    cat >"$fake/opencode-dev" <<'EOF'
#!/bin/sh
printf 'opencode-dev\n' >>"$CALLS"
EOF
    chmod +x "$fake/opencode-dev"

    export PATH=$fake:/usr/bin:/bin
}

# A working layout: browser first and active, Zellij and OpenCode tabbed in the
# last column with Zellij in front.
layout_windows() {
    cat <<'EOF'
[
    {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false,"workspace":"w","active":true},
    {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true,"tab_index":0,"workspace":"w","active":false},
    {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":true,"tab_index":1,"workspace":"w","active":false}
]
EOF
}

@test "the layout uses the https handler and its StartupWMClass" {
    cat >"$XDG_DATA_HOME/applications/firefox.desktop" <<'EOF'
[Desktop Entry]
Name=Firefox
StartupWMClass=firefox
EOF
    cat >"$XDG_CONFIG_HOME/mimeapps.list" <<'EOF'
[Default Applications]
x-scheme-handler/https=firefox.desktop
EOF
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"firefox","title":"Firefox","floating":false,"column":0,"tabbed":false,"workspace":"w","active":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true,"workspace":"w","active":true},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":true,"workspace":"w","active":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    refute_line --partial 'xdg-open'
    assert_line 'umbriel msg window-focus browser'
    assert_line 'umbriel msg window-set-primary-extent 0.5'
}

@test "missing apps launch through the current handlers" {
    export FAKE_WINDOWS='[]'
    run "$helper"
    assert_success
    # The helper backgrounds the launches and does not wait for them.
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        [ "$(grep -cE '^(xdg-open|zellij-terminal|opencode-dev)' "$CALLS")" -eq 3 ] && break
        sleep 0.2
    done
    run cat "$CALLS"
    assert_line 'xdg-open about:blank'
    assert_line 'zellij-terminal main'
    assert_line 'opencode-dev'
}

@test "a layout without widths replays the arrangement" {
    export FAKE_WINDOWS="$(layout_windows)"
    run "$helper"
    assert_success
    run grep -c '^umbriel windows --json$' "$CALLS"
    assert_output 1
    run grep -c '^umbriel msg window-set-primary-extent 0.5$' "$CALLS"
    assert_output 2
    run cat "$CALLS"
    refute_line 'umbriel msg workspace-switch primary'
    refute_line 'umbriel msg workspace-set-layout scrolling'
    refute_line 'umbriel msg window-consume-from-right'
    assert_line 'umbriel msg column-move-to-first'
    assert_line 'umbriel msg column-move-to-last'
    assert_line 'umbriel msg column-set-display tabbed'
    assert_line 'umbriel msg window-focus term'
}

@test "OpenCode is found by title when its app id is unknown" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false,"workspace":"w","active":true},
        {"id":"dev","app_id":"OpenCode","title":"OpenCode Dev","floating":false,"column":1,"tabbed":false,"workspace":"w","active":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-focus dev'
    refute_line --partial 'opencode-dev'
}

@test "a stacked work column is tabbed without regrouping" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false,"workspace":"w","active":true},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":false,"workspace":"w","active":true},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":false,"workspace":"w","active":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    refute_line 'umbriel msg window-consume-from-right'
    assert_line 'umbriel msg column-set-display tabbed'
}

@test "a work column that is not last is moved once" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false,"workspace":"w","active":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true,"workspace":"w","active":false},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":true,"workspace":"w","active":false},
        {"id":"other","app_id":"other","title":"Other","floating":false,"column":2,"tabbed":false,"workspace":"w","active":true}
    ]'
    run "$helper"
    assert_success
    run grep -c '^umbriel msg column-move-to-last$' "$CALLS"
    assert_output 1
}

@test "only a window on another workspace is moved" {
    export FAKE_WORKSPACES='[
        {"id":"w","name":"primary","output":"DP-1","active":true,"focused":true,"layout":"scrolling"},
        {"id":"o","name":"other","output":"HDMI-1","active":true,"focused":false,"layout":"scrolling"}
    ]'
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false,"workspace":"o","active":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":0,"tabbed":true,"workspace":"w","active":true},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":0,"tabbed":true,"workspace":"w","active":false}
    ]'
    run "$helper"
    assert_success
    run grep -c '^umbriel msg window-move-to-workspace-silent primary$' "$CALLS"
    assert_output 1
    run grep -c '^umbriel msg workspace-switch primary$' "$CALLS"
    assert_output 1
    run cat "$CALLS"
    assert_line 'umbriel msg window-focus browser'
}

@test "a workspace in another layout is set to scrolling once" {
    export FAKE_WORKSPACES='[{"id":"w","name":"primary","output":"DP-1","active":true,"focused":true,"layout":"dwindle"}]'
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":-1,"tabbed":false,"workspace":"w","active":true},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":-1,"tabbed":false,"workspace":"w","active":false},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":-1,"tabbed":false,"workspace":"w","active":false}
    ]'
    run "$helper"
    assert_success
    run grep -c '^umbriel msg workspace-set-layout scrolling$' "$CALLS"
    assert_output 1
    run cat "$CALLS"
    refute_line 'umbriel msg workspace-switch primary'
    assert_line 'umbriel msg column-move-to-first'
    assert_line 'umbriel msg column-move-to-last'
    assert_line 'umbriel msg window-consume-from-right'
    assert_line 'umbriel msg column-set-display tabbed'
}

@test "a missing app is picked up by the next snapshot" {
    export FAKE_WINDOWS='[]'
    export FAKE_AFTER_WINDOWS="$(layout_windows)"
    export UMBRIEL_LAYOUT_WAIT=1
    run "$helper"
    assert_success
    run grep -c '^umbriel windows --json$' "$CALLS"
    assert_output 2
    run cat "$CALLS"
    assert_line 'umbriel msg window-set-primary-extent 0.5'
    assert_line 'umbriel msg window-focus term'
}

@test "the pointer workspace is selected before arranging" {
    export FAKE_WORKSPACES='[
        {"id":"w","name":"primary","output":"DP-1","active":true,"focused":true,"layout":"scrolling"},
        {"id":"o","name":"secondary","output":"HDMI-1","active":true,"focused":false,"layout":"scrolling"}
    ]'
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false,"workspace":"o","output":"HDMI-1","active":true},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true,"workspace":"o","output":"HDMI-1","active":false},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":true,"workspace":"o","output":"HDMI-1","active":false}
    ]'
    run "$helper"
    assert_success
    run grep -c '^umbriel msg workspace-switch secondary$' "$CALLS"
    assert_output 1
    run cat "$CALLS"
    assert_line 'umbriel msg window-set-primary-extent 0.5'
}

@test "a layout change does not float an already-tiled window" {
    export FAKE_WORKSPACES='[{"id":"w","name":"primary","output":"DP-1","active":true,"focused":true,"layout":"dwindle"}]'
    export FAKE_REFRESH_WORKSPACES='[{"id":"w","name":"primary","output":"DP-1","active":true,"focused":true,"layout":"scrolling"}]'
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":true,"column":-1,"tabbed":false,"workspace":"w","active":true},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":true,"column":-1,"tabbed":false,"workspace":"w","active":false},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":true,"column":-1,"tabbed":false,"workspace":"w","active":false}
    ]'
    export FAKE_REFRESH_WINDOWS="$(layout_windows)"
    run "$helper"
    assert_success
    run grep -c '^umbriel msg workspace-set-layout scrolling$' "$CALLS"
    assert_output 1
    run cat "$CALLS"
    refute_line 'umbriel msg window-toggle-floating'
    assert_line 'umbriel msg window-focus term'
}

@test "an already-half layout sends no actions" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":true,"workspace":"w","w":1690,"active":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true,"workspace":"w","w":1689,"active":true},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":true,"workspace":"w","w":1689,"active":false}
    ]'
    export FAKE_OUTPUTS='[{"name":"DP-1","usable_area":{"width":3413,"height":1920}}]'
    run "$helper"
    assert_success
    run grep -c '^umbriel msg ' "$CALLS"
    assert_output 0
    run grep -c '^umbriel outputs --json$' "$CALLS"
    assert_output 1
}

@test "equal columns that do not fill the output still set the extents" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":true,"workspace":"w","w":1120,"active":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true,"workspace":"w","w":1120,"active":true},
        {"id":"rune","app_id":"ai.opencode.desktop.dev","title":"OpenCode Dev","floating":false,"column":1,"tabbed":true,"workspace":"w","w":1120,"active":false}
    ]'
    export FAKE_OUTPUTS='[{"name":"DP-1","usable_area":{"width":3413,"height":1920}}]'
    run "$helper"
    assert_success
    run grep -c '^umbriel msg window-set-primary-extent 0.5$' "$CALLS"
    assert_output 2
}

@test "a mimeapps file without the handler falls back to gio" {
    cat >"$XDG_CONFIG_HOME/mimeapps.list" <<'EOF'
[Default Applications]
text/html=waterfox.desktop
EOF
    cat >"$fake/gio" <<'EOF'
#!/bin/sh
printf 'gio %s\n' "$*" >>"$CALLS"
printf 'Default application for "x-scheme-handler/https": waterfox.desktop\n'
EOF
    chmod +x "$fake/gio"
    export FAKE_WINDOWS="$(layout_windows)"
    run "$helper"
    assert_success
    run cat "$CALLS"
    assert_line 'gio mime x-scheme-handler/https'
    assert_line 'umbriel msg window-focus term'
}
