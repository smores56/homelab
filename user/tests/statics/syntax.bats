#!/usr/bin/env bats
# Every shell script in the tree parses, along with the zsh, fish, and python
# entry points and every toml config.
load ../helpers
load ../shell-scripts-lib

# A mise shim whose version is unset is on PATH but fails at exec. Treating it
# as installed turns one environment gap into a pile of misleading failures.
usable_shell() {  # usable_shell <shell>: print its path when it runs
    local bin
    bin=$(command -v "$1" 2>/dev/null) || return 1
    "$bin" -c ':' >/dev/null 2>&1 || return 1
    printf '%s\n' "$bin"
}

@test "every shell script parses" {
    while read -r dialect script; do
        run "$dialect" -n "$script"
        assert_success
    done < <(shell_scripts)
}

@test "syntax common/.zshenv (zsh)" {
    zsh_bin=$(usable_shell zsh) || skip "zsh not installed"
    run "$zsh_bin" -n "$dotfiles_root/common/.zshenv"
    assert_success
}

@test "every fish file parses (fish)" {
    fish_bin=$(usable_shell fish) || skip "fish not installed"
    for fish_file in "$dotfiles_root"/common/.config/fish/*.fish \
            "$dotfiles_root"/common/.config/fish/functions/*.fish \
            "$dotfiles_root"/*/.config/fish/conf.d/*.fish "$dotfiles_root"/*/.config/fish/conf.d/*.fish.tera; do
        [ -f "$fish_file" ] || continue
        run "$fish_bin" --no-config -n "$fish_file"
        assert_success
    done
}

@test "python scripts/sops-policy.py parses" {
    run python3 -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' \
        "$dotfiles_root/scripts/sops-policy.py"
    assert_success
}

@test "python scripts/opencode-projects.py parses" {
    run python3 -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' \
        "$dotfiles_root/scripts/opencode-projects.py"
    assert_success
}

# Noctalia's offline validator cannot load plugin manifests, so the plugin
# widget type is the one warning this config may produce. Any other warning or
# error is a real schema problem.
noctalia_config_ok() {
    output=$(noctalia config validate "$1" 2>&1) || { printf '%s\n' "$output"; return 1; }
    ! printf '%s\n' "$output" \
        | grep -vF 'widget.tailnet: unrecognized widget type "rylos/tailnet:bar"' \
        | grep -qE '^(ERROR|WARN)'
}

@test "every toml config parses" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    for cfg in "$dotfiles_root"/mise.toml "$dotfiles_root"/mise.*.toml "$dotfiles_root"/mise.*.lock \
            "$dotfiles_root"/global/*.toml "$dotfiles_root"/global/*.lock \
            "$dotfiles_root"/desktop-macos/.config/aerospace/aerospace.toml.tera \
            "$dotfiles_root"/desktop-linux/.config/noctalia/config.toml \
            "$dotfiles_root"/desktop-linux/.config/umbriel/config.toml.tera \
            "$dotfiles_root"/common/.config/helix/*.toml \
            "$dotfiles_root"/common/.config/mitos/*.toml \
            "$dotfiles_root"/common/.config/yazi/*.toml; do
        [ -f "$cfg" ] || continue
        run python3 -c 'import sys, tomllib; tomllib.load(open(sys.argv[1], "rb"))' "$cfg"
        assert_success
    done
}

@test "the Umbriel config validates" {
    command -v umbriel >/dev/null 2>&1 || skip "umbriel not installed"
    run umbriel config validate -c "$dotfiles_root/desktop-linux/.config/umbriel/config.toml.tera"
    assert_success
}

@test "the Noctalia config validates" {
    command -v noctalia >/dev/null 2>&1 \
        && noctalia config validate --help >/dev/null 2>&1 \
        || skip "noctalia with config validate not installed"
    run noctalia_config_ok "$dotfiles_root/desktop-linux/.config/noctalia/config.toml"
    assert_success
}

# lazygit has no include, so its config is a template: Noctalia's community
# lazygit template owns themes/noctalia.yml and rewrites the theme block in
# place, which dirtied the linked file. The template copies that block itself,
# dropping the file's two header lines, into gui.theme.
lazygit_config=$dotfiles_root/common/.config/lazygit/config.yml.tera

@test "the tracked lazygit config is the template" {
    run test -e "$dotfiles_root/common/.config/lazygit/config.yml"
    assert_failure
    # Noctalia's palette file is the only theme source the template may read,
    # and lazygit's placeholders must stay plain text for it to copy.
    run grep -qF 'env.HOME ~ "/.config/lazygit/themes/noctalia.yml"' "$lazygit_config"
    assert_success
    run grep -qxF '  edit: hx -- {{filename}}' "$lazygit_config"
    assert_success
}

@test "the lazygit template renders Noctalia's theme block" {
    home=$BATS_TEST_TMPDIR/home
    work=$BATS_TEST_TMPDIR/work
    mkdir -p "$work"
    palette=$home/.config/lazygit/themes/noctalia.yml
    mkdir -p "$(dirname "$palette")"
    printf 'gui:\n  theme:\n    selectedLineBgColor:\n      - "#423d5e"\n' >"$palette"
    # The template reads $HOME and sources resolve from the declaring file, so a
    # scratch entry renders it: apply would not overwrite a template target it
    # did not write, and the real one is Noctalia's.
    printf '[dotfiles]\n"%s/lazygit.yml" = { source = "%s", mode = "template" }\n' \
        "$work" "$lazygit_config" >"$work/mise.toml"
    run env HOME="$home" XDG_CONFIG_HOME="$home/.config" mise -C "$work" trust -q
    assert_success
    render() {
        env HOME="$home" XDG_CONFIG_HOME="$home/.config" mise -C "$work" dot apply -q "$work/lazygit.yml"
    }
    render
    run cat "$work/lazygit.yml"
    assert_output --partial '    selectedLineBgColor:
      - "#423d5e"'
    # Without the palette the block still renders, on lazygit's defaults.
    rm "$palette"
    render
    run cat "$work/lazygit.yml"
    assert_output --partial '    defaultFgColor:
      - default'
    assert_output --partial '  nerdFontsVersion: "3"'
}

# Noctalia's own rotation replaces the custom picker. The mirrored tree keeps
# its aspect folders, so each panel rotates images shaped for it.
@test "Noctalia rotates the mirrored wallpapers per monitor" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
cfg = tomllib.load(open(sys.argv[1], "rb"))
w = cfg["wallpaper"]
assert w["directory"] == "~/Pictures/Wallpapers", w["directory"]
assert w["per_monitor_directories"] is True
assert w["automation"]["enabled"] is True
assert w["automation"]["interval_seconds"] == 1800
assert w["automation"]["order"] == "random"
assert w["automation"]["recursive"] is True
assert w["monitor"]["DP-1"]["directory"] == "~/Pictures/Wallpapers/Ultrawide"
assert w["monitor"]["eDP-1"]["directory"] == "~/Pictures/Wallpapers/Standard"
script = open(sys.argv[2], "rb").read().decode()
assert "dest=${WALLPAPERS_DEST:-$HOME/Pictures/Wallpapers}" in script, script
' "$dotfiles_root/desktop-linux/.config/noctalia/config.toml" \
        "$dotfiles_root/desktop-linux/.local/bin/wallpapers"
    assert_success
}

@test "the Noctalia bar carries the Tailnet widget" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
cfg = tomllib.load(open(sys.argv[1], "rb"))
assert "rylos/tailnet" in cfg["plugins"]["enabled"]
assert cfg["widget"]["tailnet"]["type"] == "rylos/tailnet:bar"
assert "tailnet" in cfg["bar"]["main"]["end"]
' "$dotfiles_root/desktop-linux/.config/noctalia/config.toml"
    assert_success
}

@test "the only enabled Noctalia plugin is the Tailnet one" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
cfg = tomllib.load(open(sys.argv[1], "rb"))
assert cfg["plugins"]["enabled"] == ["rylos/tailnet"], cfg["plugins"]["enabled"]
' "$dotfiles_root/desktop-linux/.config/noctalia/config.toml"
    assert_success
}

@test "the desktop-linux profile provisions its Flatpaks through mise" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
cfg = tomllib.load(open(sys.argv[1], "rb"))
bootstrap = cfg["bootstrap"]
packages = bootstrap["packages"]
assert packages["flatpak-user:io.github.kolunmi.Bazaar"]["version"] == "latest", packages
hooks = bootstrap["hooks"]
assert "flathub" in hooks["pre-packages"]["run"]
assert "flatpak override" not in hooks["post-packages"]["run"]
assert "install-desktop-theme.sh" in hooks["post-packages"]["run"]
' "$dotfiles_root/global/mise.desktop-linux.toml"
    assert_success
}

@test "the platform env files hold tools and nothing else" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    # auto_env loads these on every host of their OS, so a hook or a var here
    # would run or render on a machine that selects only a role environment.
    run python3 -c '
import sys, tomllib
for path in sys.argv[1:]:
    cfg = tomllib.load(open(path, "rb"))
    extra = sorted(set(cfg) - {"tools"})
    assert not extra, f"{path} holds {extra}, not only [tools]"
' "$dotfiles_root/global/mise.linux.toml" "$dotfiles_root/global/mise.macos.toml"
    assert_success
}
