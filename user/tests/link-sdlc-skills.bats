#!/usr/bin/env bats
# The linker that merges the ai-sdlc and dotfiles skills into ~/.agents/skills.
load helpers

setup() {
    checkout=$BATS_TEST_TMPDIR/sdlc
    home=$BATS_TEST_TMPDIR/home
    mkdir -p "$checkout/skills/sdlc" "$home"
    printf '%s\n' '---' 'name: sdlc' '---' >"$checkout/skills/sdlc/SKILL.md"
}

link() {
    env HOME="$home" SDLC_CHECKOUT="$checkout" MISE_ENV="${1:-}" \
        sh "$dotfiles_root/scripts/link-sdlc-skills.sh"
}

@test "every machine merges the checkout and dotfiles skills into ~/.agents/skills" {
    run link personal
    assert_success
    run test -d "$home/.agents/skills"
    assert_success
    run readlink "$home/.agents/skills/sdlc"
    assert_output "$checkout/skills/sdlc"
    run test -f "$home/.agents/skills/sdlc/SKILL.md"
    assert_success
    # The browser skill is personal-profile state, not an ai-sdlc skill.
    run readlink "$home/.agents/skills/browser"
    assert_output "$dotfiles_root/personal/.agents/skills/browser"
}

@test "only the work environment links ~/.claude/skills" {
    run link personal
    assert_success
    run test -e "$home/.claude/skills"
    assert_failure

    rm -rf "$home/.agents" "$home/.claude"
    run link desktop-macos,work
    assert_success
    run test -d "$home/.claude/skills"
    assert_success
    run readlink "$home/.claude/skills/sdlc"
    assert_output "$checkout/skills/sdlc"
    # Claude on the work Mac gets no personal browser skill.
    run test -e "$home/.claude/skills/browser"
    assert_failure
    run test -e "$home/.agents/skills/browser"
    assert_failure
}

@test "a missing checkout still links the dotfiles skills" {
    run env HOME="$home" SDLC_CHECKOUT="$BATS_TEST_TMPDIR/missing" MISE_ENV=personal \
        sh "$dotfiles_root/scripts/link-sdlc-skills.sh"
    assert_success
    assert_output --partial "is missing"
    run test -L "$home/.agents/skills/browser"
    assert_success
    run test -e "$home/.agents/skills/sdlc"
    assert_failure
}

@test "a stale managed link is pruned" {
    run link personal
    assert_success
    ln -s "$checkout/skills/gone" "$home/.agents/skills/gone"
    run link personal
    assert_success
    run test -e "$home/.agents/skills/gone"
    assert_failure
}

@test "an unmanaged skills symlink is refused" {
    mkdir -p "$home/.agents"
    ln -s "$BATS_TEST_TMPDIR/elsewhere" "$home/.agents/skills"
    run link personal
    assert_failure
    run readlink "$home/.agents/skills"
    assert_output "$BATS_TEST_TMPDIR/elsewhere"
}

@test "a real skill directory left by the user is kept" {
    run link personal
    assert_success
    mkdir "$home/.agents/skills/local"
    run link personal
    assert_success
    run test -d "$home/.agents/skills/local"
    assert_success
}
