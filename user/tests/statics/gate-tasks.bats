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
