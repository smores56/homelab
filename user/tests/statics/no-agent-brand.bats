#!/usr/bin/env bats
# The agent runtime is generic; the retired framework's name must not return to
# the tree. The bracketed pattern keeps this test from matching its own source.
load ../helpers

@test "no retired agent framework brand remains" {
    cd "$dotfiles_root"
    # git grep searches the tracked tree only, so local caches never trip it;
    # the bracketed pattern keeps this test from matching itself.
    run git grep -i -n 'h[e]rmes'
    assert_output ""
}
