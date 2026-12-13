#!/usr/bin/env bats
# screenshot gives the Mac Umbriel's Print captures: region, focused monitor,
# focused window, each saved under ~/Pictures/Screenshots and put on the clipboard.
load helpers

setup() {
    helper=$dotfiles_root/desktop-macos/.local/bin/screenshot
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake"
    export HOME=$BATS_TEST_TMPDIR/home
    mkdir -p "$HOME/Pictures/Screenshots"
    export CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    cat >"$fake/aerospace" <<'SH'
#!/bin/sh
printf 'aerospace %s\n' "$*" >>"$CALLS"
case $1 in
list-monitors) echo 2 ;;
list-windows) echo 4242 ;;
esac
SH
    # The last argument is the file; FAKE_CANCEL writes none, as Esc does.
    cat >"$fake/screencapture" <<'SH'
#!/bin/sh
printf 'screencapture %s\n' "$*" >>"$CALLS"
for last; do :; done
[ -n "${FAKE_CANCEL:-}" ] || : >"$last"
SH
    cat >"$fake/osascript" <<'SH'
#!/bin/sh
for last; do :; done
printf 'clipboard %s\n' "$last" >>"$CALLS"
SH
    chmod +x "$fake"/*
    export PATH="$fake:$PATH"
}

saved() {
    ls "$HOME/Pictures/Screenshots"
}

@test "region is an interactive capture saved and copied" {
    run "$helper" region
    assert_success
    run saved
    assert_output --regexp '^Screenshot from [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}-[0-9]{2}-[0-9]{2}-region\.png$'
    file="$HOME/Pictures/Screenshots/$output"
    run cat "$CALLS"
    assert_output "screencapture -x -i $file
clipboard $file"
}

@test "monitor captures the display AeroSpace has focused" {
    run "$helper" monitor
    assert_success
    run grep -c '^screencapture -x -D 2 .*-desktop\.png$' "$CALLS"
    assert_output 1
    run grep -qF "aerospace list-monitors --focused --format %{monitor-appkit-nsscreen-screens-id}" "$CALLS"
    assert_success
    run grep -q '^clipboard ' "$CALLS"
    assert_success
}

@test "window captures the focused window without its shadow" {
    run "$helper" window
    assert_success
    run grep -c '^screencapture -x -o -l 4242 .*-window\.png$' "$CALLS"
    assert_output 1
    run grep -qF "aerospace list-windows --focused --format %{window-id}" "$CALLS"
    assert_success
}

@test "a cancelled region leaves the clipboard alone" {
    FAKE_CANCEL=1 run "$helper" region
    assert_success
    run grep -q '^clipboard ' "$CALLS"
    assert_failure
}

@test "an unknown mode fails loudly" {
    run "$helper" screen
    assert_failure 2
    assert_output --partial 'usage: screenshot region|monitor|window'
}
