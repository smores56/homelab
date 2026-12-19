#!/usr/bin/env bats
# The obvious gate is the narrow one: `check` runs the changed selection and
# `check:all` runs the full suite. A rename that swapped them would make an
# inner loop pay for everything, so pin the mapping here.
load ../helpers

@test "check selects changed paths and check:all runs the full suite" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
tasks = tomllib.load(open(sys.argv[1], "rb"))["tasks"]
check = tasks["check"]["run"]
full = tasks["check:all"]["run"]
assert "gate_pants_changed origin/main" in check, check
assert "gate_pants_full" in full, full
assert "tests/tags" not in check, check
assert "tests/tags" not in full, full
assert "bats --jobs" not in check, check
assert "bats --jobs" not in full, full
assert "gate_stamp_write" in check, check
assert "gate_stamp_write" in full, full
assert "gate_lock" in full, full
assert "gate_lock" in check, check
assert tasks["check"].get("alias") == "check:changed", tasks["check"]
' "$dotfiles_root/mise.toml"
    assert_success
}

@test "the root workflow and user mise gate are the only user gate" {
    root=$(dirname "$dotfiles_root")
    run test ! -e "$dotfiles_root/.github"
    assert_success
    run test ! -e "$dotfiles_root/.githooks"
    assert_success
    run grep -qF 'gate_pants_changed' "$root/.github/workflows/user.yml"
    assert_success
    run grep -qF 'gate_pants_full' "$root/.github/workflows/user.yml"
    assert_success
    run grep -qF "run = '''. ./scripts/check-gate.sh" "$dotfiles_root/mise.toml"
    assert_success
}

@test "the bar controller workflow lives at the root beside its installer" {
    root=$(dirname "$dotfiles_root")
    run test -f "$root/.github/workflows/bar-controller.yml"
    assert_success
    run grep -qF 'working-directory: user/zellij-bar-controller' "$root/.github/workflows/bar-controller.yml"
    assert_success
    run grep -qF 'https://github.com/smores56/homelab/releases/download/bar-controller-v$version' \
        "$dotfiles_root/scripts/install-zellij-bar-controller.sh"
    assert_success
}
