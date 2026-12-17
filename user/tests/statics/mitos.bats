#!/usr/bin/env bats
# mitos: every language server it names is a pinned tool; spell checking is off
# by default and enabled per project with .editorconfig.
load ../helpers

@test "every Mitos language server is a pinned tool" {
    mitos_languages=$dotfiles_root/common/.config/mitos/languages.toml
    mitos_missing=""
    for server in $(grep -E '^language-servers' "$mitos_languages" \
            | sed -E 's/.*\[//; s/\].*//; s/[" ]//g' | tr ',' '\n'); do
        case $server in
            ruff) pkg='aqua:astral-sh/ruff' ;;
            taplo) pkg='aqua:tamasfe/taplo' ;;
            markdown-oxide) pkg='github:Feel-ix-343/markdown-oxide' ;;
            basedpyright) pkg='pipx:basedpyright' ;;
            *) mitos_missing="$mitos_missing $server(no pin)"; continue ;;
        esac
        grep -qF "\"$pkg\" = " "$dotfiles_root/global/config.toml" \
            || mitos_missing="$mitos_missing $server($pkg)"
    done
    assert_equal "$mitos_missing" ""
}

@test "Mitos spell checking is off by default" {
    mitos_languages=$dotfiles_root/common/.config/mitos/languages.toml
    # no active (uncommented) spelling.languages entry — spellcheck is off by default
    run bash -c 'grep -v "^[[:space:]]*#" "$1" | grep -qF "spelling.languages"' -- "$mitos_languages"
    assert_failure
    run grep -qF '"harper' "$mitos_languages"
    assert_failure
}
