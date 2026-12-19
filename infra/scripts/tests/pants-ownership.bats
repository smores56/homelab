#!/usr/bin/env bats
# bats file_tags=lint
# infra/scripts/check/pants-ownership.py holds every changed existing path to a
# Pants target owner, fails closed with `unowned path`, and reports deleted,
# renamed-away and Pants-invisible paths as a full-suite fallback.
load ../../../tests/helpers

script=$repo_root/infra/scripts/check/pants-ownership.py

setup() {
    [[ -f $script ]] || fail "$script is missing"
    fixture=$BATS_TEST_TMPDIR/repo
    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fixture/infra" "$fixture/hosts/laptop/rootfs/etc/umbriel" "$fixture/user" "$bin"
    export FAKE_PANTS_OWNERS=$BATS_TEST_TMPDIR/owners.tsv
    export FAKE_PANTS_UNMATCHED=$BATS_TEST_TMPDIR/unmatched.txt
    export FAKE_PANTS_LOG=$BATS_TEST_TMPDIR/pants.log
    : >"$FAKE_PANTS_OWNERS"
    : >"$FAKE_PANTS_UNMATCHED"
    : >"$FAKE_PANTS_LOG"

    cat >"$bin/pants" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_PANTS_LOG"
goal=''
args=()
for arg in "$@"; do
    case $arg in
        peek | list) goal=$arg ;;
        -*) ;;
        *) args+=("$arg") ;;
    esac
done
if [[ $goal != peek ]]; then
    exit 0
fi
if [[ -s $FAKE_PANTS_UNMATCHED ]]; then
    for path in "${args[@]}"; do
        if grep -qxF -- "$path" "$FAKE_PANTS_UNMATCHED"; then
            printf 'IntrinsicError: Unmatched glob from CLI arguments: "%s"\n' "$path" >&2
            exit 1
        fi
    done
fi
printf '['
first=1
for path in "${args[@]}"; do
    while IFS=$'\t' read -r owned address; do
        [[ -n $owned && $owned == "$path" ]] || continue
        [[ $first == 1 ]] || printf ','
        first=0
        printf '{"address":"%s","sources":["%s"]}' "$address" "$owned"
    done <"$FAKE_PANTS_OWNERS"
done
printf ']\n'
exit 0
EOF
    chmod 0755 "$bin/pants"
    export PATH="$bin:$PATH"

    printf 'base\n' >"$fixture/infra/existing.txt"
    printf 'owned\n' >"$fixture/infra/owned.txt"
    printf '# ignore\n' >"$fixture/.gitignore"
    printf '* @smores56\n' >"$fixture/CODEOWNERS"
    printf 'user\n' >"$fixture/user/owned.txt"
    git -C "$fixture" init -q
    git -C "$fixture" config user.email test@example.invalid
    git -C "$fixture" config user.name test
    git -C "$fixture" add -A
    git -C "$fixture" commit -qm base

    own infra/existing.txt infra:files
    own infra/owned.txt infra:files
    own .gitignore '//:meta-gitignore'
    own CODEOWNERS '//:meta-codeowners'
    own user/owned.txt user:files
}

own() { # own <path> <address>
    printf '%s\t%s\n' "$1" "$2" >>"$FAKE_PANTS_OWNERS"
}

run_ownership() {
    run python3 "$script" --root "$fixture" --base HEAD "$@"
}

@test "an owned modified path passes" {
    printf 'changed\n' >>"$fixture/infra/owned.txt"
    run_ownership
    assert_success
    assert_output ''
}

@test "an owned new tracked path passes" {
    printf 'new\n' >"$fixture/infra/new.txt"
    git -C "$fixture" add infra/new.txt
    own infra/new.txt infra:new-files
    run_ownership
    assert_success
    assert_output ''
}

@test "an owned untracked path passes" {
    printf 'untracked\n' >"$fixture/infra/untracked.txt"
    own infra/untracked.txt infra:new-files
    run_ownership
    assert_success
    assert_output ''
}

@test "an unowned modified path fails naming the path" {
    printf 'changed\n' >>"$fixture/infra/existing.txt"
    sed -i.bak '/^infra\/existing\.txt\t/d' "$FAKE_PANTS_OWNERS"
    rm -f "$FAKE_PANTS_OWNERS.bak"
    run_ownership
    assert_failure 1
    assert_output --partial "unowned path: infra/existing.txt"
}

@test "an unowned new tracked path fails naming the path" {
    printf 'new\n' >"$fixture/infra/new-unowned.txt"
    git -C "$fixture" add infra/new-unowned.txt
    run_ownership
    assert_failure 1
    assert_output --partial "unowned path: infra/new-unowned.txt"
}

@test "an unowned untracked path fails naming the path" {
    printf 'untracked\n' >"$fixture/infra/untracked-unowned.txt"
    run_ownership
    assert_failure 1
    assert_output --partial "unowned path: infra/untracked-unowned.txt"
}

@test "a deleted path reports a recorded full-suite fallback" {
    rm "$fixture/infra/existing.txt"
    run_ownership
    assert_success
    assert_output --partial "fallback: deleted path: infra/existing.txt"
}

@test "a rename checks the destination and falls back for the renamed-away source" {
    git -C "$fixture" mv infra/existing.txt infra/renamed.txt
    own infra/renamed.txt infra:files
    run_ownership
    assert_success
    assert_output --partial "fallback: renamed-away path: infra/existing.txt"
}

@test "an unowned rename destination still fails closed" {
    git -C "$fixture" mv infra/existing.txt infra/renamed-unowned.txt
    sed -i.bak '/^infra\/existing\.txt\t/d' "$FAKE_PANTS_OWNERS"
    rm -f "$FAKE_PANTS_OWNERS.bak"
    run_ownership
    assert_failure 1
    assert_output --partial "unowned path: infra/renamed-unowned.txt"
}

@test "an invisible absolute symlink falls back even when its target is absent" {
    path=hosts/laptop/rootfs/etc/umbriel/config.toml
    ln -s /nonexistent/umbriel/config.toml "$fixture/$path"
    git -C "$fixture" add -A
    run_ownership
    assert_success
    assert_output --partial "fallback: pants-invisible path: $path"
}

@test "a path Pants cannot scan falls back as invisible" {
    printf 'hidden\n' >"$fixture/infra/hidden.txt"
    printf '%s\n' infra/hidden.txt >"$FAKE_PANTS_UNMATCHED"
    git -C "$fixture" add infra/hidden.txt
    run_ownership
    assert_success
    assert_output --partial "fallback: pants-invisible path: infra/hidden.txt"
}

@test "metadata-only changes are owned by their inert targets, not a whitelist" {
    printf '# changed\n' >>"$fixture/.gitignore"
    printf '* @smores56\n# changed\n' >>"$fixture/CODEOWNERS"
    run_ownership
    assert_success
    assert_output ''

    sed -i.bak '/^\.gitignore\t/d' "$FAKE_PANTS_OWNERS"
    rm -f "$FAKE_PANTS_OWNERS.bak"
    run_ownership
    assert_failure 1
    assert_output --partial "unowned path: .gitignore"
}

@test "machine scope ignores user-only changes" {
    printf 'changed\n' >>"$fixture/user/owned.txt"
    sed -i.bak '/^user\/owned\.txt\t/d' "$FAKE_PANTS_OWNERS"
    rm -f "$FAKE_PANTS_OWNERS.bak"
    run_ownership
    assert_success
    assert_output ''

    run_ownership --scope user
    assert_failure 1
    assert_output --partial "unowned path: user/owned.txt"

    own user/owned.txt user:files
    run_ownership --scope user
    assert_success
    assert_output ''
}

@test "explicit paths report a missing path as a fallback" {
    : >"$BATS_TEST_TMPDIR/paths"
    printf '%s\n' infra/missing.txt >"$BATS_TEST_TMPDIR/paths"
    run_ownership --paths-file "$BATS_TEST_TMPDIR/paths"
    assert_success
    assert_output --partial "fallback: deleted path: infra/missing.txt"
}
