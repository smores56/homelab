#!/usr/bin/env bats
# scripts/check-gate.sh owns the user gate's Pants selection and pass stamp: a
# stamp names one HEAD tree and one merge-base with the base, so only a clean
# run on that exact pair can be recorded. The gate itself is `mise run check` /
# `mise run check:all`; there is no nested user pre-push hook.
load helpers

helper=$dotfiles_root/scripts/check-gate.sh

setup() {
    repo=$BATS_TEST_TMPDIR/repo
    stub=$BATS_TEST_TMPDIR/bin
    mkdir -p "$repo/scripts" "$stub"
    cp "$helper" "$repo/scripts/check-gate.sh"
    # The gate's Pants run is observed, not executed: this suite owns the
    # selection and stamp, not Pants.
    cat >"$stub/pants" <<'PANTS'
#!/bin/sh
case " $* " in
    *" list "*)
        case " $* " in
            *--changed-since=*) printf 'user/tests:bats-affected-demo\n' ;;
            *) printf 'user/tests:bats-statics-demo\n' ;;
        esac
        ;;
    *" test "*) printf '%s\n' "$*" >"$PWD/../ran" ;;
esac
exit 0
PANTS
    chmod +x "$stub/pants"
    printf 'one\n' >"$repo/file"
    git -C "$repo" init -q
    git -C "$repo" config user.name t
    git -C "$repo" config user.email t@t
    git -C "$repo" add -A
    git -C "$repo" commit -qm base
    git -C "$repo" update-ref refs/remotes/origin/main HEAD
}

gate() {
    (cd "$repo" && . "$helper" && "$@")
}

@test "a clean passing tree writes a stamp named by the tree and base" {
    run gate gate_stamp_write
    assert_success
    tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
    base=$(git -C "$repo" merge-base origin/main HEAD)
    gate_dir=$(cd "$repo" && git rev-parse --git-path gate)
    assert [ -f "$repo/$gate_dir/$tree-$base.ok" ]
    run gate gate_stamp_match
    assert_success
}

@test "a dirty tree writes no stamp" {
    printf 'dirty\n' >>"$repo/file"
    run gate gate_stamp_write
    assert_failure
    run gate gate_stamp_match
    assert_failure
}

@test "a new commit misses the old stamp" {
    run gate gate_stamp_write
    assert_success
    printf 'two\n' >>"$repo/file"
    git -C "$repo" commit -qam two
    run gate gate_stamp_match
    assert_failure
}

@test "a moved base misses a stamp for the unchanged tree" {
    printf 'two\n' >>"$repo/file"
    git -C "$repo" commit -qam two
    run gate gate_stamp_write
    assert_success
    # origin/main fast-forwards onto HEAD: the tree is unchanged, the base moves.
    git -C "$repo" update-ref refs/remotes/origin/main HEAD
    run gate gate_stamp_match
    assert_failure
}

@test "the changed gate runs affected Pants targets plus the always-run statics" {
    PATH="$stub:$PATH"
    export PATH
    run gate gate_pants_changed origin/main
    assert_success
    run cat "$BATS_TEST_TMPDIR/ran"
    assert_output "test user/tests:bats-affected-demo user/tests:bats-statics-demo"
}

@test "the full gate runs the whole user:: graph" {
    PATH="$stub:$PATH"
    export PATH
    run gate gate_pants_full
    assert_success
    run cat "$BATS_TEST_TMPDIR/ran"
    assert_output "test user::"
}

@test "gate_lock takes a free lock and releases it when the shell exits" {
    lock=$BATS_TEST_TMPDIR/gate.lock
    run sh -c '. "$1" && gate_lock "$2" && test -d "$2.d" && cat "$2.d/pid"' sh "$helper" "$lock"
    assert_success
    assert [ ! -e "$lock.d" ]
}

@test "gate_lock waits for a live holder and fails once the wait runs out" {
    lock=$BATS_TEST_TMPDIR/gate.lock
    mkdir "$lock.d"
    sleep 30 &
    printf '%s\n' "$!" >"$lock.d/pid"
    GATE_LOCK_WAIT=1 run --separate-stderr sh -c '. "$1" && gate_lock "$2"' sh "$helper" "$lock"
    kill "$!"
    assert_failure
    assert_stderr --partial "was held for 1 seconds"
    assert [ -d "$lock.d" ]
}

@test "gate_lock takes over a lock whose holder has died" {
    lock=$BATS_TEST_TMPDIR/gate.lock
    mkdir "$lock.d"
    sh -c 'exit 0' &
    dead=$!
    wait "$dead"
    printf '%s\n' "$dead" >"$lock.d/pid"
    GATE_LOCK_WAIT=0 run sh -c '. "$1" && gate_lock "$2" && cat "$2.d/pid"' sh "$helper" "$lock"
    assert_success
    refute_output "$dead"
}
