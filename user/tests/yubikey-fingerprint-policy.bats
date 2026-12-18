#!/usr/bin/env bats
# The YubiKey-aware lock screen: the user service polls the world-readable HID
# uevent files in sysfs and toggles Noctalia's lockscreen fingerprint setting
# through its IPC. A key present turns fingerprint off; absent turns it on.
load helpers

setup() {
    script=$dotfiles_root/desktop-linux/.local/bin/yubikey-fingerprint-policy
    work=$BATS_TEST_TMPDIR
    hid_root=$work/sys/bus/hid/devices
    fake=$work/bin
    calls=$work/noctalia.calls
    mkdir -p "$hid_root" "$fake" "$work/home"
    : >"$calls"
    cat >"$fake/noctalia" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$NOCTALIA_CALLS"
EOF
    chmod +x "$fake/noctalia"
    policy_pid=
}

teardown() {
    stop_policy
}

add_hid_device() {
    name=$1
    hid_id=$2
    mkdir -p "$hid_root/$name"
    printf 'HID_ID=%s\n' "$hid_id" >"$hid_root/$name/uevent"
}

start_policy() {
    env -i HOME="$work/home" PATH="$fake:/usr/bin:/bin" \
        NOCTALIA_CALLS="$calls" YUBIKEY_HID_ROOT="$hid_root" \
        YUBIKEY_FINGERPRINT_INTERVAL=0.05 \
        sh "$script" >"$work/policy.out" 2>"$work/policy.err" &
    policy_pid=$!
}

stop_policy() {
    [ -n "${policy_pid:-}" ] || return 0
    kill "$policy_pid" 2>/dev/null || true
    wait "$policy_pid" 2>/dev/null || true
    policy_pid=
}

wait_for_calls() {
    want=$1
    i=0
    while [ "$i" -lt 100 ]; do
        [ "$(wc -l <"$calls")" -ge "$want" ] && return 0
        sleep 0.05
        i=$((i + 1))
    done
    return 1
}

@test "the service polls the YubiKey HID uevent without root or hidraw" {
    run test -x "$script"
    assert_success
    run grep -qF 'HID_ID=0003:00001050:' "$script"
    assert_success
    run grep -qF '/sys/bus/hid/devices' "$script"
    assert_success
    run sh -c 'grep -v "^[[:space:]]*#" "$1" | grep -E "sudo|doas|pkexec|hidraw"' \
        sh "$script"
    assert_failure
    run sh -c 'grep -v "^[[:space:]]*#" "$1" | sed "s|/dev/null||g" | grep "/dev/"' \
        sh "$script"
    assert_failure
}

@test "the fingerprint service is declared as a dev.mise user service" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 - "$dotfiles_root/global/mise.desktop-linux.toml" \
        "$dotfiles_root/global/conf.d/dotfiles.toml" <<'PY'
import sys, tomllib

cfg = tomllib.load(open(sys.argv[1], "rb"))
unit = cfg["bootstrap"]["linux"]["systemd"]["units"]["yubikey-fingerprint"]
assert unit["exec_start"] == "%h/.local/bin/yubikey-fingerprint-policy", unit
assert unit["after"] == ["graphical-session.target"], unit
assert unit["restart"] == "on-failure", unit
assert unit.get("start", True) is True, unit
entries = tomllib.load(open(sys.argv[2], "rb"))["dotfile_groups"]["desktop-linux"]["entries"]
assert entries["~/.local/bin/yubikey-fingerprint-policy"] == {
    "variants": [{"os": "linux"}]
}, entries.get("~/.local/bin/yubikey-fingerprint-policy")
PY
    assert_success
}

@test "a present YubiKey turns the lockscreen fingerprint off" {
    add_hid_device dev0 '0003:00001050:00000000'
    start_policy
    wait_for_calls 2
    stop_policy
    run cat "$calls"
    assert_line --index 0 'msg config-set lockscreen.fingerprint false'
    assert_line --index 1 'msg config-reload'
}

@test "an absent YubiKey keeps the lockscreen fingerprint on" {
    add_hid_device other '0003:0000046d:00000000'
    start_policy
    wait_for_calls 2
    stop_policy
    run cat "$calls"
    assert_line --index 0 'msg config-set lockscreen.fingerprint true'
    assert_line --index 1 'msg config-reload'
}

@test "the service polls and toggles when the key is inserted and removed" {
    start_policy
    wait_for_calls 2
    add_hid_device dev0 '0003:00001050:00000000'
    wait_for_calls 4
    rm -rf "$hid_root/dev0"
    wait_for_calls 6
    stop_policy
    run cat "$calls"
    assert_line --index 0 'msg config-set lockscreen.fingerprint true'
    assert_line --index 1 'msg config-reload'
    assert_line --index 2 'msg config-set lockscreen.fingerprint false'
    assert_line --index 3 'msg config-reload'
    assert_line --index 4 'msg config-set lockscreen.fingerprint true'
    assert_line --index 5 'msg config-reload'
}
