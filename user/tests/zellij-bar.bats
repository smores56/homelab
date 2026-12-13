#!/usr/bin/env bats
# The compact bar is a reference, not a fixture: the bar controller hides it in
# the base mode with one tab and shows it in any other mode or with a second
# tab. These hold the config, the layout, the plugin release and the installer
# together so a tag or digest change cannot strand the running config.
load helpers

config=$dotfiles_root/common/.config/zellij/config.kdl.tera
layout=$dotfiles_root/common/.config/zellij/layouts/minimal.kdl
plugin=$dotfiles_root/zellij-bar-controller
install=$dotfiles_root/scripts/install-zellij-bar-controller.sh

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

@test "the config keeps the bar's notices quiet" {
    run grep -qxF 'hidden_bars_notification false' "$config"
    assert_success
    run grep -qxF 'mode_hints_when_bars_hidden false' "$config"
    assert_success
    run grep -qxF 'session_indicator false' "$config"
    assert_success
    # A missing plugin or grant must leave a usable bar, not a hidden one.
    run grep -qE '^[[:space:]]*bars_hidden_on_start' "$config"
    assert_failure
}

@test "the layout keeps the stock compact bar without a controller pane" {
    run grep -qF 'plugin location="compact-bar"' "$layout"
    assert_success
    run grep -qF 'file:bar-controller' "$layout"
    assert_failure
}

@test "the config loads the controller from the local plugin dir" {
    run grep -qE '^[[:space:]]*load_plugins[[:space:]]*\{' "$config"
    assert_success
    run grep -qF '"file:bar-controller"' "$config"
    assert_success
    run grep -qF 'https://' "$config"
    assert_failure
    run grep -qF 'https://' "$layout"
    assert_failure
}

@test "the install pins the release version and digest" {
    version=$(cat "$plugin/VERSION")
    run grep -qxF "version=$version" "$install"
    assert_success
    run grep -qxE 'sha256=[0-9a-f]{64}' "$install"
    assert_success
    run grep -qxE 'sha256=0{64}' "$install"
    assert_failure
}

@test "the bootstrap task installs the controller" {
    run grep -qxF 'depends = ["build:cbonsai", "build:yubikey-touch-detector", "install:zellij-bar-controller"]' \
        "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
}

@test "the install verifies, installs, and grants the controller" {
    home=$BATS_TEST_TMPDIR/home
    release=$BATS_TEST_TMPDIR/release
    plugins=$BATS_TEST_TMPDIR/plugins
    cache=$BATS_TEST_TMPDIR/permissions.kdl
    mkdir -p "$home" "$release"
    printf 'wasm bytes\n' >"$release/bar-controller.wasm"
    cat >"$cache" <<'EOF'
other-plugin {
    ReadApplicationState
}
EOF
    sha=$(digest "$release/bar-controller.wasm")
    run env HOME="$home" XDG_DATA_HOME="$home/.local/share" \
        XDG_STATE_HOME="$home/.local/state" \
        ZELLIJ_BAR_CONTROLLER_PLUGIN_DIR="$plugins" \
        ZELLIJ_BAR_CONTROLLER_CACHE_FILE="$cache" \
        ZELLIJ_BAR_CONTROLLER_BASE_URL="file://$release" \
        ZELLIJ_BAR_CONTROLLER_SHA256="$sha" sh "$install"
    assert_success
    assert_equal "$(cat "$plugins/bar-controller.wasm")" 'wasm bytes'
    run grep -qxF 'bar-controller {' "$cache"
    assert_success
    run grep -qxF '    ChangeApplicationState' "$cache"
    assert_success
    run grep -qxF '    ReadApplicationState' "$cache"
    assert_success
    run grep -qxF 'other-plugin {' "$cache"
    assert_success
    # A matching install and stamp skip the network, but still restore the grant.
    rm -f "$cache"
    run env HOME="$home" XDG_DATA_HOME="$home/.local/share" \
        XDG_STATE_HOME="$home/.local/state" \
        ZELLIJ_BAR_CONTROLLER_PLUGIN_DIR="$plugins" \
        ZELLIJ_BAR_CONTROLLER_CACHE_FILE="$cache" \
        ZELLIJ_BAR_CONTROLLER_BASE_URL="file://$BATS_TEST_TMPDIR/missing" \
        ZELLIJ_BAR_CONTROLLER_SHA256="$sha" sh "$install"
    assert_success
    run grep -qxF 'bar-controller {' "$cache"
    assert_success
}

@test "the install refuses a mismatched digest without granting" {
    home=$BATS_TEST_TMPDIR/home
    release=$BATS_TEST_TMPDIR/release
    plugins=$BATS_TEST_TMPDIR/plugins
    cache=$BATS_TEST_TMPDIR/permissions.kdl
    mkdir -p "$home" "$release"
    printf 'wasm bytes\n' >"$release/bar-controller.wasm"
    run env HOME="$home" XDG_DATA_HOME="$home/.local/share" \
        XDG_STATE_HOME="$home/.local/state" \
        ZELLIJ_BAR_CONTROLLER_PLUGIN_DIR="$plugins" \
        ZELLIJ_BAR_CONTROLLER_CACHE_FILE="$cache" \
        ZELLIJ_BAR_CONTROLLER_BASE_URL="file://$release" \
        ZELLIJ_BAR_CONTROLLER_SHA256="$(printf '%064d' 0)" \
        sh "$install"
    assert_failure
    [ ! -e "$plugins/bar-controller.wasm" ]
    [ ! -e "$cache" ]
}

@test "the controller asks only for the state permissions" {
    src=$plugin/src/main.rs
    run grep -qF 'PermissionType::ReadApplicationState' "$src"
    assert_success
    run grep -qF 'PermissionType::ChangeApplicationState' "$src"
    assert_success
    run grep -qF 'PermissionType::RunCommands' "$src"
    assert_failure
    run grep -qF 'PermissionType::WriteToStdin' "$src"
    assert_failure
    run grep -qF 'register_shared_plugin!(BarController)' "$src"
    assert_success
    run grep -qF 'set_collapsed_slot' "$src"
    assert_failure
}

@test "the plugin targets the Zellij release the Mac tracks" {
    run grep -qF 'zellij-tile = "=0.46.1"' "$plugin/Cargo.toml"
    assert_success
    run grep -qF '"aqua:zellij-org/zellij" = { version = "0.46.1"' \
        "$dotfiles_root/global/mise.macos.toml"
    assert_success
}
