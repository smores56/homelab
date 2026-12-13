#!/usr/bin/env bats
# The dotfiles side of sdlc: the CLI and its own tests live in smores56/ai-sdlc,
# so this suite proves the launcher resolves the checkout.
load helpers

@test "the launcher refuses a missing checkout" {
    run env -u SDLC_CHECKOUT SDLC_CHECKOUT="$BATS_TEST_TMPDIR/missing" \
        "$dotfiles_root/common/.local/bin/sdlc" list
    assert_failure
    assert_output --partial "is missing"
}

@test "the launcher runs the checkout's CLI" {
    checkout=$BATS_TEST_TMPDIR/ai-sdlc
    mkdir -p "$checkout"
    printf '%s\n' 'import sys' 'print("ok", *sys.argv[1:])' >"$checkout/sdlc_commands.py"
    run env SDLC_CHECKOUT="$checkout" "$dotfiles_root/common/.local/bin/sdlc" list
    assert_success
    assert_output "ok list"
}
