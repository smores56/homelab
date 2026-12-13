#!/usr/bin/env bats
# mise config and tasks are checked here: task validation catches dependency
# cycles, missing task refs and duplicate aliases, and the floor test keeps the
# release that ships `tasks validate` required everywhere the config loads.
load ../helpers

@test "the repo's mise tasks validate" {
    command -v mise >/dev/null 2>&1 || skip "mise not on PATH"
    run env MISE_TRUSTED_CONFIG_PATHS="$dotfiles_root" mise -C "$dotfiles_root" tasks validate
    assert_success
}

@test "an invalid task graph fails validation" {
    command -v mise >/dev/null 2>&1 || skip "mise not on PATH"
    tmp=$BATS_TEST_TMPDIR/invalid
    mkdir -p "$tmp"
    printf '[tasks.build]\nrun = "true"\ndepends = ["missing"]\n' >"$tmp/mise.toml"
    run env MISE_TRUSTED_CONFIG_PATHS="$tmp" mise -C "$tmp" tasks validate
    assert_failure
    refute_output --partial "not trusted"
    rm -rf "$tmp"
}

@test "the mise floor and task log setting are in place" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
root = tomllib.load(open(sys.argv[1], "rb"))["min_version"]
global_ = tomllib.load(open(sys.argv[2], "rb"))
assert global_["min_version"] == root, (root, global_["min_version"])
floor = tuple(int(part) for part in root.split("."))
assert floor >= (2026, 12, 6), root
assert global_["settings"]["task"]["logs"] is True
' "$dotfiles_root/mise.toml" "$dotfiles_root/global/config.toml"
    assert_success
}

@test "bootstrap owns shell activation and the repo has no config.fish" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
s = tomllib.load(open(sys.argv[1], "rb"))["bootstrap"]["mise_shell_activate"]
assert s["bash"] is True and s["zsh"] is True, s
assert s["fish"] == "auto", s
' "$dotfiles_root/global/config.toml"
    assert_success
    # mise skips a shell file a dotfile entry deploys, so the old source must be
    # gone for the fish block to exist at all.
    run test -e "$dotfiles_root/common/.config/fish/config.fish"
    assert_failure
    run test -f "$dotfiles_root/common/.config/fish/conf.d/90-config.fish"
    assert_success
}

@test "the dotfile history watcher is declared where files are tracked" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
work = tomllib.load(open(sys.argv[1], "rb"))["bootstrap"]["services"]["mise-history"]
assert work["builtin"] == "history-watch", work
tracked = tomllib.load(open(sys.argv[3], "rb"))["dotfiles"]
assert tracked["~/.claude/settings.json"]["mode"] == "track-local", tracked
shared = tomllib.load(open(sys.argv[2], "rb"))
assert "mise-history" not in shared.get("bootstrap", {}).get("services", {}), shared
' "$dotfiles_root/global/mise.work.toml" "$dotfiles_root/global/config.toml" "$dotfiles_root/global/mise.work.toml"
    assert_success
}
