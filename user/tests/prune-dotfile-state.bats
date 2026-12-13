#!/usr/bin/env bats
# scripts/prune-dotfile-state.sh drops the links a checkout at another path left
# in mise's dotfile state. That state names the same targets as the live
# entries, so --prune-dotfiles deletes the live links and the next bootstrap
# recreates them: every other run left half the dotfiles unapplied.
load helpers

setup() {
    home=$BATS_TEST_TMPDIR/home
    state_home=$BATS_TEST_TMPDIR/state
    state=$state_home/mise/dotfiles
    # The script treats the checkout it lives in as the live one.
    live=$dotfiles_root/common/.config/gh
    mkdir -p "$home" "$state"
}

# prune <xdg-state-home>: prune against that state dir.
prune() {
    env -i HOME="$home" XDG_STATE_HOME="$1" \
        sh "$dotfiles_root/scripts/prune-dotfile-state.sh"
}

# record <dir> <name> <source> <target> <link:target>...
record() {
    dir=$1 name=$2 source=$3 target=$4
    shift 4
    mkdir -p "$dir"
    {
        printf 'version = 1\nsource = "%s"\ntarget = "%s"\n' "$source" "$target"
        for link in "$@"; do
            printf '\n[[links]]\nsource = "%s"\ntarget = "%s"\n' "${link%%:*}" "${link#*:}"
        done
    } >"$dir/$name.toml"
}

# live_record: one record this checkout owns, so the prune has live targets and
# does not take its early exit.
live_record() {
    record "$state" live "$live" "$home/.config/gh" \
        "$live/config.yml:$home/.config/gh/config.yml"
}

# group_record <dir> <name> <group> <link:target>...: the groups/*.toml layout
# mise writes now, one [[paths]] block per deployed path.
group_record() {
    dir=$1 name=$2 group=$3
    shift 3
    mkdir -p "$dir"
    {
        printf 'version = 1\ngroup = "%s"\n' "$group"
        for path in "$@"; do
            printf '\n[[paths]]\ntarget = "%s"\nroot = "%s"\nlink = "%s"\n' \
                "${path#*:}" "$home" "${path%%:*}"
        done
    } >"$dir/$name.toml"
}

# State a checkout that moved twice leaves behind: a ghq clone and a ~/.dotfiles
# clone, one record whose links only partly collide with the live entries, and
# records the script must not touch.
seed_moved_checkout() {
    mkdir -p "$home/.config/gh"
    printf 'x\n' >"$home/.config/gh/retired.yml"
    record "$state" live "$live" "$home/.config/gh" \
        "$live/config.yml:$home/.config/gh/config.yml"
    record "$state" ghq "$home/ghq/github.com/smores56/dotfiles/common/.config/gh" "$home/.config/gh" \
        "$home/ghq/github.com/smores56/dotfiles/common/.config/gh/config.yml:$home/.config/gh/config.yml"
    record "$state" dotfiles "$home/.dotfiles/home/.config/gh" "$home/.config/gh" \
        "$home/.dotfiles/home/.config/gh/config.yml:$home/.config/gh/config.yml" \
        "$home/.dotfiles/home/.config/gh/retired.yml:$home/.config/gh/retired.yml"
    record "$state" orphaned "$home/dotfiles/common/.config/removed" "$home/.config/removed" \
        "$home/dotfiles/common/.config/removed/x:$home/.config/removed/x"
    printf 'version = 1\ntarget = "%s"\n' "$home/.config/git/machine.inc" >"$state/nosource.toml"
    mkdir -p "$state/targets"
    printf 'version = 1\ntarget = "%s"\n' "$home/.config/git/machine.inc" >"$state/targets/rendered.toml"
}

# Assert the command printed nothing at all: bats keeps stderr out of $output.
assert_silent() {
    assert_equal "$output$stderr" ""
}

@test "a missing state dir is not an error and says nothing" {
    run --separate-stderr prune "$BATS_TEST_TMPDIR/absent"
    assert_success
    assert_silent
}

@test "the prune exits 0 and reports what it updated" {
    seed_moved_checkout
    run --separate-stderr prune "$state_home"
    assert_success
    assert_equal "$stderr" "dotfiles-state: updated 3 state file(s) from another checkout path"
}

@test "state from this checkout stays" {
    seed_moved_checkout
    run prune "$state_home"
    assert [ -f "$state/live.toml" ]
}

@test "state from a ghq checkout goes" {
    seed_moved_checkout
    run prune "$state_home"
    refute [ -e "$state/ghq.toml" ]
}

@test "a record that loses its only twin keeps the links nothing claims" {
    seed_moved_checkout
    run prune "$state_home"
    assert [ -f "$state/dotfiles.toml" ]
    assert_equal "$(grep -c '^\[\[links\]\]$' "$state/dotfiles.toml")" 1
    run grep -q 'retired.yml' "$state/dotfiles.toml"
    assert_success
    run grep -q 'config/gh/config.yml' "$state/dotfiles.toml"
    assert_failure
}

# An absent target cannot be a handle: prune removes paths, and there is none.
# Leaving the record keeps a foreign checkout's name in mise's state forever.
@test "a record whose targets are all absent is removed" {
    seed_moved_checkout
    run prune "$state_home"
    refute [ -e "$state/orphaned.toml" ]
}

# mise now writes one file per group under groups/, keyed by the group name
# rather than the checkout path, so a renamed group keeps a record whose links
# name the old checkout. The same twin rule applies inside [[paths]] blocks.
@test "a group record from another checkout is removed when its paths are claimed" {
    live_record
    group_record "$state/groups" home home \
        "$home/old/home/.config/gh/config.yml:$home/.config/gh/config.yml"
    run prune "$state_home"
    refute [ -e "$state/groups/home.toml" ]
}

@test "a group record keeps the paths nothing live claims" {
    live_record
    mkdir -p "$home/.config/gh"
    printf 'x\n' >"$home/.config/gh/retired.yml"
    group_record "$state/groups" home home \
        "$home/old/home/.config/gh/config.yml:$home/.config/gh/config.yml" \
        "$home/old/home/.config/gh/retired.yml:$home/.config/gh/retired.yml"
    run prune "$state_home"
    assert [ -f "$state/groups/home.toml" ]
    assert_equal "$(grep -c '^\[\[paths\]\]$' "$state/groups/home.toml")" 1
    run grep -q 'retired.yml' "$state/groups/home.toml"
    assert_success
    run grep -q 'config/gh/config.yml' "$state/groups/home.toml"
    assert_failure
}

@test "a group record whose paths are all absent is removed" {
    live_record
    group_record "$state/groups" gone gone \
        "$home/old/home/.config/gh/retired.yml:$home/.config/gh/retired.yml"
    run prune "$state_home"
    refute [ -e "$state/groups/gone.toml" ]
}

@test "a group record drops an absent path and keeps a real file" {
    live_record
    mkdir -p "$home/.config/gh"
    printf 'x\n' >"$home/.config/gh/retired.yml"
    group_record "$state/groups" moved moved \
        "$home/old/home/.config/gh/removed.yml:$home/.config/gh/removed.yml" \
        "$home/old/home/.config/gh/retired.yml:$home/.config/gh/retired.yml"
    run prune "$state_home"
    assert_equal "$(grep -c '^\[\[paths\]\]$' "$state/groups/moved.toml")" 1
    run grep -q 'retired.yml' "$state/groups/moved.toml"
    assert_success
    run grep -q 'removed.yml' "$state/groups/moved.toml"
    assert_failure
}

@test "a live group record stays" {
    live_record
    group_record "$state/groups" common common \
        "$live/config.yml:$home/.config/gh/config.yml"
    group_record "$state/groups" home home \
        "$home/old/home/.config/gh/config.yml:$home/.config/gh/config.yml"
    run prune "$state_home"
    assert [ -f "$state/groups/common.toml" ]
    refute [ -e "$state/groups/home.toml" ]
}

@test "the early exit sees a foreign group record" {
    live_record
    group_record "$state/groups" home home \
        "$home/old/home/.config/gh/config.yml:$home/.config/gh/config.yml"
    run --separate-stderr prune "$state_home"
    assert_success
    assert_equal "$stderr" "dotfiles-state: updated 1 state file(s) from another checkout path"
    refute [ -e "$state/groups/home.toml" ]
}

@test "a dangling symlink in a foreign group record is removed" {
    live_record
    mkdir -p "$home/.config/systemd/user"
    ln -s "$home/old/home/.config/systemd/user/zellij-web.service" \
        "$home/.config/systemd/user/zellij-web.service"
    group_record "$state/groups" moved moved \
        "$home/old/home/.config/systemd/user/zellij-web.service:$home/.config/systemd/user/zellij-web.service"
    run prune "$state_home"
    refute [ -L "$home/.config/systemd/user/zellij-web.service" ]
    refute [ -e "$state/groups/moved.toml" ]
}

# A link whose source a moved checkout no longer has, and whose target is a
# dangling symlink, can never be applied again: left in a higher-priority
# directory it shadows whatever sits below it (a user unit over an image one,
# before the checkout move made this stop resolving).
@test "a dangling symlink no live record claims is removed with its record" {
    live_record
    mkdir -p "$home/.config/systemd/user"
    ln -s "$home/old/home/.config/systemd/user/zellij-web.service" \
        "$home/.config/systemd/user/zellij-web.service"
    record "$state" moved "$home/old/home/.config/systemd/user" "$home/.config/systemd/user" \
        "$home/old/home/.config/systemd/user/zellij-web.service:$home/.config/systemd/user/zellij-web.service"
    run prune "$state_home"
    refute [ -L "$home/.config/systemd/user/zellij-web.service" ]
    refute [ -e "$state/moved.toml" ]
}

@test "a dangling symlink a live record claims is left for this checkout" {
    live_record
    mkdir -p "$home/.config/gh"
    ln -s "$live/nonexistent.yml" "$home/.config/gh/nonexistent.yml"
    record "$state" live2 "$live" "$home/.config/gh" \
        "$live/nonexistent.yml:$home/.config/gh/nonexistent.yml"
    record "$state" moved "$home/old/home/.config/systemd/user" "$home/.config/systemd/user" \
        "$home/old/home/.config/systemd/user/zellij-web.service:$home/.config/systemd/user/zellij-web.service"
    run prune "$state_home"
    assert [ -L "$home/.config/gh/nonexistent.yml" ]
}

# A real file is what prune is for: the record is its handle, so a gone source
# must not take it away.
@test "a real file a gone entry left behind keeps its record" {
    live_record
    mkdir -p "$home/.config/removed"
    printf 'x\n' >"$home/.config/removed/x"
    record "$state" orphaned "$home/dotfiles/common/.config/removed" "$home/.config/removed" \
        "$home/dotfiles/common/.config/removed/x:$home/.config/removed/x"
    run prune "$state_home"
    assert [ -f "$state/orphaned.toml" ]
    assert [ -f "$home/.config/removed/x" ]
}

@test "state without a source is left alone" {
    seed_moved_checkout
    run prune "$state_home"
    assert [ -f "$state/nosource.toml" ]
}

@test "the targets index is left alone" {
    seed_moved_checkout
    run prune "$state_home"
    assert [ -f "$state/targets/rendered.toml" ]
}

@test "a second prune removes nothing and says nothing" {
    seed_moved_checkout
    run prune "$state_home"
    run --separate-stderr prune "$state_home"
    assert_success
    assert_silent
    assert [ -f "$state/live.toml" ]
}

# Nothing from this checkout is recorded yet, as on a machine whose checkout
# just moved: forgetting every record would lose prune's handle on retired
# groups, so the script leaves them for prune.
# The early exit reads only the group source, exactly as the loop does, so a
# live record whose link sources point elsewhere is not something to prune.
@test "a live record with a retired link source costs no rewrite" {
    record "$state" live "$live" "$home/.config/gh" \
        "$live/retired.yml:$home/.config/gh/retired.yml"
    run --separate-stderr prune "$state_home"
    assert_success
    assert_silent
    assert [ -f "$state/live.toml" ]
}

# The early exit must not read an unreadable record as "nothing to prune".
@test "an unreadable record is an error, not a clean state dir" {
    [ "$(id -u)" -eq 0 ] && skip "root reads a mode-000 file"
    record "$state" live "$live" "$home/.config/gh"
    chmod 000 "$state/live.toml"
    run prune "$state_home"
    assert_failure
    chmod 644 "$state/live.toml"
}

@test "a state dir with no live record keeps its records" {
    record "$BATS_TEST_TMPDIR/state2/mise/dotfiles" stale "$home/old/home/.config/gh" "$home/.config/gh" \
        "$home/old/home/.config/gh/config.yml:$home/.config/gh/config.yml"
    run --separate-stderr prune "$BATS_TEST_TMPDIR/state2"
    assert_success
    assert_silent
    assert [ -f "$BATS_TEST_TMPDIR/state2/mise/dotfiles/stale.toml" ]
}
