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

@test "the Zellij and OpenCode user units are mise declarations with drop-in hardening" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
root_floor = tomllib.load(open(sys.argv[1], "rb"))["min_version"]
personal = tomllib.load(open(sys.argv[2], "rb"))
agent = tomllib.load(open(sys.argv[3], "rb"))
assert agent["min_version"] == root_floor, (agent.get("min_version"), root_floor)

punits = personal["bootstrap"]["linux"]["systemd"]["units"]
pdirs = personal["bootstrap"]["directories"]
pfiles = personal["bootstrap"]["files"]
main = punits["zellij-main"]
assert main["type"] == "oneshot"
assert main["working_directory"] == "%h"
assert main["exec_start"] == "-/usr/bin/zellij attach smortress --create-background"
assert main["standard_error"] == "null"
assert main["start"] is False and main["wanted_by"] == [], main
web = punits["zellij-web"]
assert web["exec_start"] == "/usr/bin/zellij web --ip 127.0.0.1 --port 8082"
assert web["restart"] == "always" and web["restart_sec"] == "5s", web
assert web["type"] == "simple" and web["working_directory"] == "%h"
for key in ("PATH", "TERM", "XDG_CACHE_HOME", "XDG_DATA_HOME", "SSH_AUTH_SOCK"):
    assert main["environment"][key] == web["environment"][key], key
assert main["environment"]["PATH"] == "%h/.local/bin:%h/.local/share/mise/shims:/usr/local/bin:/usr/bin"
assert main["environment"]["SSH_AUTH_SOCK"] == "%t/agent-forwarded"
ztimer = punits["zellij-main-timer"]
assert ztimer["on_boot_sec"] == "10s" and ztimer["on_unit_inactive_sec"] == "30s", ztimer
assert ztimer["accuracy_sec"] == "1s" and ztimer["unit"] == "zellij-main", ztimer
for name, lines in (
    ("dev.mise.zellij-main.service.d/policy.conf", ("ConditionUser=smores", "KillMode=process")),
    ("dev.mise.zellij-web.service.d/policy.conf", (
        "ConditionUser=smores", "StartLimitIntervalSec=300", "StartLimitBurst=10", "KillMode=process")),
):
    path = "~/.config/systemd/user/" + name
    assert path.rsplit("/", 1)[0] in pdirs, path
    content = pfiles[path]["content"]
    for line in lines:
        assert line in content, (path, line)

aunits = agent["bootstrap"]["linux"]["systemd"]["units"]
adirs = agent["bootstrap"]["directories"]
afiles = agent["bootstrap"]["files"]
upd = aunits["opencode-update"]
assert upd["type"] == "oneshot"
assert upd["exec_start"] == "-/var/lib/materia/scripts/agent-opencode-update.sh %h/.opencode/bin/opencode %h/.config/containers/systemd/agent-coding.container"
assert upd["timeout_start_sec"] == "600"
assert upd["environment"] == {"PATH": "%h/.local/bin:%h/.opencode/bin:/usr/local/bin:/usr/bin"}, upd
assert upd["start"] is False and upd["wanted_by"] == [], upd
utimer = aunits["opencode-update-timer"]
assert utimer["on_calendar"] == "Sun *-*-* 04:00:00", utimer
assert utimer["randomized_delay_sec"] == "1h" and utimer["accuracy_sec"] == "1m", utimer
assert utimer["persistent"] is False and utimer["unit"] == "opencode-update", utimer
for name, lines in (
    ("dev.mise.opencode-update.service.d/policy.conf", (
        "ConditionUser=agent", "ConditionPathExists=%h/.opencode/bin/opencode",
        "StartLimitIntervalSec=300", "StartLimitBurst=3")),
    ("dev.mise.opencode-update-timer.timer.d/policy.conf", ("ConditionUser=agent",)),
):
    path = "~/.config/systemd/user/" + name
    assert path.rsplit("/", 1)[0] in adirs, path
    content = afiles[path]["content"]
    for line in lines:
        assert line in content, (path, line)
# opencode.service is retired: neither config may revive it.
assert "opencode" not in punits and "opencode" not in aunits
assert "opencode-update" not in punits
' "$dotfiles_root/mise.toml" "$dotfiles_root/global/mise.personal.toml" \
        "$dotfiles_root/global/mise.agent.toml"
    assert_success
}
