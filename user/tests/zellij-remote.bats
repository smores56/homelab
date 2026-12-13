#!/usr/bin/env bats
# zellij-remote: every attach hands over the login token from the decrypted
# file, so the four-week session token is never what a machine depends on.
load helpers

setup() {
    script=$dotfiles_root/personal/.local/bin/zellij-remote
    bin=$BATS_TEST_TMPDIR/bin
    home=$BATS_TEST_TMPDIR/home
    CALLS=$BATS_TEST_TMPDIR/calls
    export CALLS
    mkdir -p "$bin" "$home/.config/zellij"
    # One argument per line, so an argument that was split or unquoted shows up.
    cat >"$bin/zellij" <<'EOF'
#!/bin/sh
printf '%s\n' "$@" >>"$CALLS"
EOF
    chmod +x "$bin/zellij"
    export PATH=$bin:$PATH
    export HOME=$home XDG_CONFIG_HOME=$home/.config
    # The suite itself may run inside a session; the mode under test is the one
    # the script derives, so no variable leaks in.
    unset ZELLIJ ZELLIJ_REMOTE_URL
}

token_file() { printf '%s/.config/zellij/web-token' "$home"; }

@test "an attach hands the decrypted token to the client" {
    printf 'tok-abc\n' >"$(token_file)"
    chmod 600 "$(token_file)"
    run sh "$script"
    assert_success
    run tail -n 5 "$CALLS"
    assert_line --index 0 "attach"
    assert_line --index 1 "https://terminal.sammohr.dev/smortress"
    assert_line --index 2 "--token"
    assert_line --index 3 "tok-abc"
    assert_line --index 4 "--remember"
}

@test "inside a session it opens a sibling window instead of nesting a second ui" {
    printf 'tok-abc\n' >"$(token_file)"
    run env ZELLIJ=0 sh "$script"
    assert_success
    run grep -x 'terminal' "$CALLS"
    assert_success
    run grep -c '^attach$' "$CALLS"
    assert_failure
}

@test "--here attaches in place even inside a session" {
    printf 'tok-abc\n' >"$(token_file)"
    run env ZELLIJ=0 sh "$script" --here
    assert_success
    run grep -x 'attach' "$CALLS"
    assert_success
}

@test "--window opens a window even outside a session" {
    printf 'tok-abc\n' >"$(token_file)"
    run sh "$script" --window
    assert_success
    run grep -x 'terminal' "$CALLS"
    assert_success
}

@test "an unknown flag is a usage error and writes nothing" {
    run sh "$script" --sideways
    assert_failure
    assert_output --partial "usage: zellij-remote"
    run test -e "$CALLS"
    assert_failure
}

@test "the url can be overridden without editing the script" {
    printf 'tok-abc\n' >"$(token_file)"
    run env ZELLIJ_REMOTE_URL=https://example.test/other sh "$script"
    assert_success
    run grep -x 'https://example.test/other' "$CALLS"
    assert_success
}

@test "a machine with no token says which file is missing and writes nothing" {
    run sh "$script"
    assert_failure
    assert_output --partial "no token at $home/.config/zellij/web-token"
    assert_output --partial "ZELLIJ_WEB_TOKEN"
    run test -e "$CALLS"
    assert_failure
}
