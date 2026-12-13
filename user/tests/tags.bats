#!/usr/bin/env bats
# tests/tags.tsv decides which suites a change selects; these hold it to the
# tree, so a new suite without a row, a stale pattern, or a row naming nothing
# fails here instead of going unnoticed.
load helpers

tags_file=$dotfiles_root/tests/tags.tsv
tags_sh=$dotfiles_root/tests/tags.sh
tab=$(printf '\t')

# Static-only paths: config and build files with no suite of their own. Their
# only guard is the always-run statics, so tests/tags.tsv claims them `none`.
# Admitting a path here is the deliberate act that keeps `none` from hiding a
# suite a change needs.
static_only='
common/.config/git/config
common/.config/git/ignore
common/.config/git/template/hooks/post-checkout
common/.config/helix/config.toml
common/.config/lazygit/config.yml.tera
common/.config/mitos/config.toml
common/.config/mitos/languages.toml
common/.config/user-dirs.conf
common/.config/user-dirs.dirs
common/.config/yazi/theme.toml
common/.config/yazi/yazi.toml
scripts/build-cbonsai.sh
scripts/build-yubikey-touch-detector.sh
scripts/cbonsai-printstdscr.patch
scripts/yubikey-touch-detector-nogpg.patch
'

# Every suite: the top-level .bats files. tests/statics/ always runs and is not
# tag-selected.
suites() {
    find "$dotfiles_root/tests" -maxdepth 1 -type f -name '*.bats' |
        sed "s|$dotfiles_root/||" | sort
}

tag_of() {
    printf '%s\n' "${1#tests/}" | sed 's/\.bats$//'
}

@test "every suite has a row in tags.tsv" {
    missing=''
    while IFS= read -r suite; do
        name=$(tag_of "$suite")
        grep -qF "$name$tab" "$tags_file" || missing="$missing $name"
    done < <(suites)
    assert_equal "$missing" ""
}

@test "every suite selects itself" {
    bad=''
    while IFS= read -r suite; do
        selected=$(cd "$dotfiles_root" && sh "$tags_sh" "$suite")
        case " $selected " in
            # `all` selects the suite too; a row may claim it either way.
            *" $suite "*|*" all "*) ;;
            *) bad="$bad $suite" ;;
        esac
    done < <(suites)
    assert_equal "$bad" ""
}

@test "every tags.tsv row names a suite that exists" {
    bad=''
    while IFS=$tab read -r tag patterns || [ -n "$tag" ]; do
        case $tag in ''|'#'*|all|none) continue ;; esac
        [ -f "$dotfiles_root/tests/$tag.bats" ] || bad="$bad $tag"
    done <"$tags_file"
    assert_equal "$bad" ""
}

@test "every tags.tsv pattern names a path in the tree" {
    set -f  # the patterns are git pathspecs, not file names to expand
    stale=''
    while IFS=$tab read -r tag patterns || [ -n "$tag" ]; do
        case $tag in ''|'#'*) continue ;; esac
        for pattern in $patterns; do
            found=$(git -C "$dotfiles_root" ls-files --cached --others --exclude-standard -- "$pattern")
            [ -n "$found" ] || stale="$stale $pattern"
        done
    done <"$tags_file"
    assert_equal "$stale" ""
}

@test "only documentation and declared static-only paths are claimed by none" {
    set -f  # the patterns are git pathspecs, not file names to expand
    bad=''
    while IFS=$tab read -r tag patterns || [ -n "$tag" ]; do
        [ "$tag" = none ] || continue
        for pattern in $patterns; do
            for path in $(git -C "$dotfiles_root" ls-files --cached --others --exclude-standard -- "$pattern"); do
                case $path in
                    *.md | .github/* | .gitignore) ;;
                    *) printf '%s\n' "$static_only" | grep -qxF -- "$path" || bad="$bad $path" ;;
                esac
            done
        done
    done <"$tags_file"
    assert_equal "$bad" ""
}

@test "a change to the table's own test selects every suite" {
    run sh "$tags_sh" tests/tags.bats
    assert_output "all"
}

@test "a path a row claims selects that row's suite" {
    run sh "$tags_sh" scripts/detect-envs.sh
    assert_output "tests/detect-envs.bats"
}

@test "a path several rows claim selects all of them" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    touch "$repo/tests/aaa.bats" "$repo/tests/detect-envs.bats"
    printf 'aaa\tREADME.md\ndetect-envs\tREADME.md\n' >"$repo/tests/tags.tsv"
    run sh "$repo/tests/tags.sh" README.md
    assert_output "tests/aaa.bats
tests/detect-envs.bats"
}

@test "a path no row claims selects every suite" {
    run sh "$tags_sh" brand/new/thing
    assert_output "all"
}

@test "a harness change selects every suite" {
    run sh "$tags_sh" tests/helpers.bash
    assert_output "all"
}

@test "a documentation change selects nothing" {
    run sh "$tags_sh" README.md
    assert_output ""
}

# `tags.sh --run` always appends the statics glob, so an empty listing is the
# proof that a static-only edit pays the static floor and nothing else.
@test "a static-only path selects no suite, so only the statics run" {
    set -f
    bad=''
    for path in $static_only; do
        selected=$(cd "$dotfiles_root" && sh "$tags_sh" "$path")
        [ -z "$selected" ] || bad="$bad $path=$selected"
    done
    assert_equal "$bad" ""
}

@test "--changed reads the diff against the base" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/tests" "$repo/scripts"
    cp "$tags_sh" "$repo/tests/tags.sh"
    cp "$tags_file" "$repo/tests/tags.tsv"
    touch "$repo/tests/detect-envs.bats"
    git -C "$repo" init -q
    git -C "$repo" add tests
    git -C "$repo" -c user.name=t -c user.email=t@t commit -qm base
    cp "$dotfiles_root/scripts/detect-envs.sh" "$repo/scripts/"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD"
    assert_output "tests/detect-envs.bats"
}

# tests/statics/ always runs and is appended once; a statics suite also claims
# itself by path, and listing that claim would pass bats the same file twice.
@test "a statics suite change is not listed for the run" {
    run --separate-stderr sh "$tags_sh" tests/statics/desktop-shell.bats
    assert_success
    assert_output ""
}
