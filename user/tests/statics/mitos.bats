#!/usr/bin/env bats
# mitos: every language server it names is a pinned tool, and markdown prose is
# checked with the dictionary Mitos bundles instead of a language server.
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

@test "Mitos spell-checks markdown with its bundled dictionary, not harper" {
    mitos_languages=$dotfiles_root/common/.config/mitos/languages.toml
    run grep -qxF 'spelling.languages = ["en_US"]' "$mitos_languages"
    assert_success
    run grep -qF '"harper' "$mitos_languages"
    assert_failure
}
