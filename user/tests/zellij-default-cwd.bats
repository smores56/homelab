#!/usr/bin/env bats
# default_cwd sends panes the zellij server creates with no cwd -- a session's
# first pane, a keybinding tab/pane, the desktop app -- to the operator's home.
# `zellij action new-tab|new-pane` is not one of those paths: the CLI fills its
# own process cwd before sending, so it bypasses default_cwd by design.
load helpers

config=$dotfiles_root/common/.config/zellij/config.kdl.tera

@test "the config renders default_cwd from the environment" {
    # zellij does not expand ~ here, so the absolute path comes from Tera's env
    # context rather than a literal or a shell expansion.
    run grep -qxF 'default_cwd "{{ env.HOME }}"' "$config"
    assert_success
    run grep -qE '^default_cwd "~' "$config"
    assert_failure
    # The entry is deployed as a template, so mise renders that env reference.
    run grep -qF '"~/.config/zellij/config.kdl" = { mode = "template" }' \
        "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
}
