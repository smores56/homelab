#!/usr/bin/env bats
# scripts/bootstrap.sh against a fixture remote that git reaches through
# url.insteadOf and a preinstalled fake mise, so nothing reaches the network.
load helpers

setup() {
    [ "$(uname -s)" != Darwin ] || skip "macOS keeps a normal clone"
    script=$dotfiles_root/scripts/bootstrap.sh
    home=$BATS_TEST_TMPDIR/home
    repos=$BATS_TEST_TMPDIR/root
    src=$BATS_TEST_TMPDIR/src
    remote=$BATS_TEST_TMPDIR/remote.git
    marker=$BATS_TEST_TMPDIR/marker
    mise_log=$BATS_TEST_TMPDIR/mise.log

    mkdir -p "$src/user/scripts" "$repos"
    printf '#!/bin/sh\ntouch "$BOOTSTRAP_MARKER"\n' >"$src/user/scripts/install-mise.sh"
    chmod +x "$src/user/scripts/install-mise.sh"
    git -C "$src" init -q -b main
    git -C "$src" add -A
    git -C "$src" -c user.email=fixture@example.invalid -c user.name=fixture \
        commit -q -m fixture
    git clone -q --bare "$src" "$remote"

    # The clone needs no mise, so a fake one records any call as a failure.
    mkdir -p "$home/.local/bin"
    cat >"$home/.local/bin/mise" <<EOF
#!/bin/sh
printf '%s\\n' "\$*" >>"$mise_log"
exit 9
EOF
    chmod +x "$home/.local/bin/mise"

    repo=$repos/github.com/smores56/homelab
}

# run_bootstrap <home> <root>: the script as a fresh login shell sees it, with
# the https remote redirected to the fixture and nothing else inherited.
run_bootstrap() {
    env -i HOME="$1" PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
        BOOTSTRAP_ROOT="$2" \
        BOOTSTRAP_REMOTE="https://github.com/smores56/homelab.git" \
        BOOTSTRAP_MARKER="$marker" \
        GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.file://$remote.insteadOf" \
        GIT_CONFIG_VALUE_0=https://github.com/smores56/homelab.git \
        sh "$script"
}

# bootstrapped: the fresh-machine run, failing the calling test with the script's
# own output so a later assertion is never read against a half-built checkout.
bootstrapped() {
    run run_bootstrap "$home" "$repos"
    assert_success
}

# a force-push on origin that rewrites the history the worktree has
rewrite_origin() {
    printf 'rewritten\n' >"$src/rewritten"
    git -C "$src" add -A
    git -C "$src" -c user.email=fixture@example.invalid -c user.name=fixture \
        commit -q --amend --no-edit
    git -C "$src" push -q -f "$remote" HEAD:refs/heads/main
}

# --- a fresh machine

@test "bootstrap exits 0 on a fresh machine" {
    run run_bootstrap "$home" "$repos"
    assert_success
}

@test "the clone needs no mise" {
    bootstrapped
    run test -e "$mise_log"
    assert_failure
}

@test "the plain clone lands under the root" {
    bootstrapped
    run git -C "$repo" rev-parse --is-bare-repository
    assert_output false
    run git -C "$repo" rev-parse --show-toplevel
    assert_output "$repo"
}

@test "origin's branches are fetched as remote-tracking refs" {
    bootstrapped
    run git -C "$repo" rev-parse --verify -q refs/remotes/origin/main
    assert_success
}

@test "the default branch is checked out at the clone root" {
    bootstrapped
    run test -f "$repo/user/scripts/install-mise.sh"
    assert_success
    run git -C "$repo" rev-parse --abbrev-ref HEAD
    assert_output main
}

@test "the fetch refspec is configured" {
    bootstrapped
    run git -C "$repo" config --get remote.origin.fetch
    assert_output '+refs/heads/*:refs/remotes/origin/*'
}

@test "main tracks origin/main" {
    bootstrapped
    run git -C "$repo" rev-parse --abbrev-ref --symbolic-full-name '@{u}'
    assert_output origin/main
}

@test "no ~/.dotfiles alias is made" {
    bootstrapped
    run test -e "$home/.dotfiles"
    assert_failure
    run test -L "$home/.dotfiles"
    assert_failure
}

@test "the checkout's installer runs" {
    bootstrapped
    run test -e "$marker"
    assert_success
}

@test "a second bootstrap keeps the clone and succeeds" {
    bootstrapped
    run run_bootstrap "$home" "$repos"
    assert_success
}

@test "the second bootstrap runs the installer again" {
    bootstrapped
    rm -f "$marker"
    run run_bootstrap "$home" "$repos"
    assert_success
    run test -e "$marker"
    assert_success
}

@test "the old dotfiles path redirects to the user domain" {
    bootstrapped
    run test -L "$repos/github.com/smores56/dotfiles"
    assert_success
    run readlink -f "$repos/github.com/smores56/dotfiles"
    assert_output "$(readlink -f "$repo/user")"
}

@test "an old dotfiles checkout is left alone" {
    mkdir -p "$repos/github.com/smores56/dotfiles"
    printf 'operator work\n' >"$repos/github.com/smores56/dotfiles/untracked"
    run run_bootstrap "$home" "$repos"
    assert_success
    assert_output --partial 'an old dotfiles checkout still exists'
    run test -L "$repos/github.com/smores56/dotfiles"
    assert_failure
    run cat "$repos/github.com/smores56/dotfiles/untracked"
    assert_output 'operator work'
}

# --- a force-push on origin rewrote the history the worktree has

@test "a bootstrap after an upstream history rewrite exits 0" {
    bootstrapped
    rewrite_origin
    run run_bootstrap "$home" "$repos"
    assert_success
}

@test "the worktree follows the rewritten origin/main" {
    bootstrapped
    rewrite_origin
    run run_bootstrap "$home" "$repos"
    assert_success
    head=$(git -C "$repo" rev-parse HEAD)
    run git -C "$repo" rev-parse refs/remotes/origin/main
    assert_output "$head"
}

@test "the installer runs after converging" {
    bootstrapped
    rewrite_origin
    rm -f "$marker"
    run run_bootstrap "$home" "$repos"
    assert_success
    run test -e "$marker"
    assert_success
}

# Uncommitted edits are the one thing a reset would silently lose.

@test "a bootstrap refuses a checkout with uncommitted changes" {
    bootstrapped
    printf '\n# local edit\n' >>"$repo/user/scripts/install-mise.sh"
    run run_bootstrap "$home" "$repos"
    assert_failure
}

@test "the hand edit survives the refusal" {
    bootstrapped
    printf '\n# local edit\n' >>"$repo/user/scripts/install-mise.sh"
    run run_bootstrap "$home" "$repos"
    assert_failure
    run grep -qF '# local edit' "$repo/user/scripts/install-mise.sh"
    assert_success
}

@test "the refused bootstrap never runs the installer" {
    bootstrapped
    printf '\n# local edit\n' >>"$repo/user/scripts/install-mise.sh"
    rm -f "$marker"
    run run_bootstrap "$home" "$repos"
    assert_failure
    run test -e "$marker"
    assert_failure
}

@test "the root defaults to ~/Repos and is created without sudo" {
    run env -i HOME="$home" PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
        BOOTSTRAP_REMOTE="https://github.com/smores56/homelab.git" \
        BOOTSTRAP_MARKER="$marker" \
        GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.file://$remote.insteadOf" \
        GIT_CONFIG_VALUE_0=https://github.com/smores56/homelab.git \
        sh "$script"
    assert_success
    run test -d "$home/Repos/github.com/smores56/homelab/.git"
    assert_success
}

@test "a machine with a /srv/git tree still clones into a real ~/Repos" {
    srv=$BATS_TEST_TMPDIR/srv
    mkdir -p "$srv/git"
    printf 'machine workspace\n' >"$srv/git/marker"
    run env -i HOME="$home" PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
        BOOTSTRAP_REMOTE="https://github.com/smores56/homelab.git" \
        BOOTSTRAP_MARKER="$marker" \
        GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.file://$remote.insteadOf" \
        GIT_CONFIG_VALUE_0=https://github.com/smores56/homelab.git \
        sh "$script"
    assert_success
    run test -d "$home/Repos" -a ! -L "$home/Repos"
    assert_success
    run test -d "$home/Repos/github.com/smores56/homelab/.git"
    assert_success
    run test "$(cat "$srv/git/marker")" = "machine workspace"
    assert_success
}

@test "a symlinked root is refused" {
    rmdir "$repos"
    ln -s "$BATS_TEST_TMPDIR/pool/git" "$repos"
    run run_bootstrap "$home" "$repos"
    assert_failure
    assert_output --partial "$repos is a symlink"
}

@test "a symlinked root with a trailing slash is refused" {
    rmdir "$repos"
    ln -s "$BATS_TEST_TMPDIR/pool/git" "$repos"
    run run_bootstrap "$home" "$repos/"
    assert_failure
    assert_output --partial "$repos is a symlink"
}

# --- a root the operator cannot write

@test "an unwritable root is refused instead of adopted" {
    chmod 0555 "$repos"
    run run_bootstrap "$home" "$repos"
    chmod 0755 "$repos"
    assert_failure
    assert_output --partial "$repos exists but is not writable"
}

@test "the refused bootstrap clones nothing into the unwritable root" {
    chmod 0555 "$repos"
    run run_bootstrap "$home" "$repos"
    chmod 0755 "$repos"
    run test -e "$repos/github.com"
    assert_failure
}
