#!/usr/bin/env bats
# zellij-terminal attaches when the session exists, so the desktop app reuses
# the window, and passes --create only when it does not.
load helpers

setup() {
    helper=$dotfiles_root/common/.local/bin/zellij-terminal
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake"
    export CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    # One line per call, so a split or reordered argument shows up.
    cat >"$fake/zellij" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$CALLS"
case " $* " in
    *" list-sessions "*) [ -n "${FAKE_SESSIONS:-}" ] && printf '%s\n' "$FAKE_SESSIONS" ;;
esac
exit 0
EOF
    chmod +x "$fake/zellij"
    export PATH=$fake:$PATH
    unset ZELLIJ_BIN
}

@test "an existing session is attached without --create" {
    export FAKE_SESSIONS='box [Created 1m ago]'
    run "$helper" box
    assert_success
    run cat "$CALLS"
    assert_line --index 1 'terminal box'
    refute_line 'terminal -c box'
}

@test "a missing session is created instead of attach failing" {
    export FAKE_SESSIONS=''
    run "$helper" box
    assert_success
    run cat "$CALLS"
    assert_line --index 1 'terminal -c box'
}

@test "a dead session is created instead of resurrected" {
    export FAKE_SESSIONS='box [Created 1m ago] (EXITED - attach to resurrect)'
    run "$helper" box
    assert_success
    run cat "$CALLS"
    assert_line --index 1 'terminal -c box'
}

@test "arguments after the session keep the terminal contract" {
    export FAKE_SESSIONS='box [Created 1m ago]'
    run "$helper" box -e echo hi
    assert_success
    run cat "$CALLS"
    assert_line --index 1 'terminal box -e echo hi'
}

@test "a session starts in the home directory whatever the caller's cwd" {
    # The CLI hands its own cwd to a new session, which bypasses default_cwd;
    # a GUI launcher such as AeroSpace runs the helper from /.
    export FAKE_SESSIONS=''
    export HOME=$BATS_TEST_TMPDIR/home
    mkdir -p "$HOME"
    cat >"$fake/zellij" <<'SH'
#!/bin/sh
case " $* " in *" terminal "*) pwd >>"$CALLS" ;; esac
exit 0
SH
    cd /
    run "$helper" box
    assert_success
    run cat "$CALLS"
    assert_output "$HOME"
}

@test "the session window is focused through umbriel before attach" {
    # Umbriel will not raise a window without a fresh activation token, so the
    # helper asks the compositor directly; another Zellij window shares the app
    # id and must not be picked.
    export FAKE_SESSIONS='box [Created 1m ago]'
    export XDG_CURRENT_DESKTOP=umbriel
    cat >"$fake/umbriel" <<'SH'
#!/bin/sh
printf 'umbriel %s\n' "$*" >>"$CALLS"
case " $* " in
    *" windows --json "*)
        printf '%s\n' '[{"app_id":"dev.zellij.Zellij","title":".zj-panel | Zellij","id":"panel"},{"app_id":"dev.zellij.Zellij","title":"box","id":"deadbeef"},{"app_id":"io.github.kolunmi.Bazaar","title":"Bazaar","id":"cafe"}]'
        ;;
esac
exit 0
SH
    chmod +x "$fake/umbriel"
    run "$helper" box
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel windows --json'
    assert_line 'umbriel msg window-focus deadbeef'
    refute_line --partial 'panel'
    assert_line 'terminal box'
}

@test "no compositor call outside an umbriel session" {
    export FAKE_SESSIONS='box [Created 1m ago]'
    unset XDG_CURRENT_DESKTOP
    cat >"$fake/umbriel" <<'SH'
#!/bin/sh
printf 'umbriel %s\n' "$*" >>"$CALLS"
exit 0
SH
    chmod +x "$fake/umbriel"
    run "$helper" box
    assert_success
    run cat "$CALLS"
    refute_line --partial 'umbriel'
    assert_line 'terminal box'
}
