#!/usr/bin/env bats
# umbriel-layout restores the laptop's coding layout: the default browser on the
# left half, and a tabbed right half with Zellij in front of OpenCode Rune.
load helpers

setup() {
    helper=$dotfiles_root/desktop-linux/.local/bin/umbriel-layout
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake" "$BATS_TEST_TMPDIR/home/.local/share/applications"
    export CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    export HOME=$BATS_TEST_TMPDIR/home
    export XDG_DATA_HOME=$HOME/.local/share
    export XDG_DATA_DIRS=$BATS_TEST_TMPDIR/share
    export JQ_BIN=/usr/bin/jq
    export UMBRIEL_LAYOUT_WAIT=0
    export FAKE_WORKSPACES='[{"id":"w","name":"primary","output":"DP-1","active":true,"focused":true}]'
    export FAKE_FOCUSED='{"id":"browser","output":"DP-1","workspace":"w"}'

    cat >"$XDG_DATA_HOME/applications/waterfox.desktop" <<'EOF'
[Desktop Entry]
Name=Waterfox
StartupWMClass=waterfox
EOF

    cat >"$fake/umbriel" <<'EOF'
#!/bin/sh
printf 'umbriel %s\n' "$*" >>"$CALLS"
case $1 in
    windows) printf '%s\n' "${FAKE_WINDOWS:-[]}" ;;
    workspaces) printf '%s\n' "${FAKE_WORKSPACES:-[]}" ;;
    focused-window) [ -n "${FAKE_FOCUSED:-}" ] && printf '%s\n' "$FAKE_FOCUSED" ;;
esac
exit 0
EOF
    chmod +x "$fake/umbriel"

    cat >"$fake/xdg-settings" <<'EOF'
#!/bin/sh
printf '%s\n' "${FAKE_BROWSER_DESKTOP:-waterfox.desktop}"
EOF
    chmod +x "$fake/xdg-settings"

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

    cat >"$fake/opencode-rune" <<'EOF'
#!/bin/sh
printf 'opencode-rune\n' >>"$CALLS"
EOF
    chmod +x "$fake/opencode-rune"

    export PATH=$fake:/usr/bin:/bin
}

@test "the layout uses the https handler and its StartupWMClass" {
    export FAKE_BROWSER_DESKTOP=firefox.desktop
    cat >"$XDG_DATA_HOME/applications/firefox.desktop" <<'EOF'
[Desktop Entry]
Name=Firefox
StartupWMClass=firefox
EOF
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"firefox","title":"Firefox","floating":false,"column":0,"tabbed":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":false},
        {"id":"rune","app_id":"opencode-rune","title":"OpenCode Rune","floating":false,"column":2,"tabbed":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-focus browser'
    refute_line --partial 'xdg-open'
}

@test "missing apps launch through the current handlers" {
    export FAKE_WINDOWS='[]'
    export FAKE_FOCUSED=''
    run "$helper"
    assert_success
    run cat "$CALLS"
    assert_line 'xdg-open about:blank'
    assert_line 'zellij-terminal main'
    assert_line 'opencode-rune'
}

@test "the browser is first and Zellij is the front tab of the work column" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":false},
        {"id":"rune","app_id":"opencode-rune","title":"OpenCode Rune","floating":false,"column":2,"tabbed":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg workspace-switch primary'
    assert_line 'umbriel msg workspace-set-layout scrolling'
    assert_line 'umbriel msg window-focus browser'
    assert_line 'umbriel msg column-move-to-first'
    assert_line 'umbriel msg window-set-primary-extent 0.5'
    assert_line 'umbriel msg window-consume-from-right'
    assert_line 'umbriel msg column-set-display tabbed'
    run tail -n 1 "$CALLS"
    assert_output 'umbriel msg window-focus term'
}

@test "OpenCode is found by title when its app id is unknown" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":false},
        {"id":"rune","app_id":"OpenCode","title":"OpenCode Rune","floating":false,"column":2,"tabbed":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-focus rune'
    refute_line --partial 'opencode-rune'
}

@test "an already-tabbed work column is not regrouped" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":true},
        {"id":"rune","app_id":"opencode-rune","title":"OpenCode Rune","floating":false,"column":1,"tabbed":true}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    refute_line 'umbriel msg window-consume-from-right'
    assert_line 'umbriel msg column-set-display tabbed'
    run tail -n 1 "$CALLS"
    assert_output 'umbriel msg window-focus term'
}

@test "a stacked work column is tabbed without regrouping" {
    export FAKE_WINDOWS='[
        {"id":"browser","app_id":"waterfox","title":"Waterfox","floating":false,"column":0,"tabbed":false},
        {"id":"term","app_id":"dev.zellij.Zellij","title":"main","floating":false,"column":1,"tabbed":false},
        {"id":"rune","app_id":"opencode-rune","title":"OpenCode Rune","floating":false,"column":1,"tabbed":false}
    ]'
    run "$helper"
    assert_success
    run cat "$CALLS"
    refute_line 'umbriel msg window-consume-from-right'
    assert_line 'umbriel msg column-set-display tabbed'
    run tail -n 1 "$CALLS"
    assert_output 'umbriel msg window-focus term'
}
