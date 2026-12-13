#!/usr/bin/env bats
# desktop-linux/.local/bin/matcha-pass: matcha's pass_cmd reader. It prints one
# MATCHA_PASS_* value from the mode-600 file scripts/decrypt-secrets.sh writes,
# so a matcha launch never decrypts and never prompts inside the TUI.
load helpers

setup() {
    home=$BATS_TEST_TMPDIR/home
    config=$home/.config
    mkdir -p "$config/matcha"
    file=$config/matcha/passwords.env
    printf 'MATCHA_PASS_THUNDERMAIL=tb-secret\nMATCHA_PASS_WORK=work-secret\n' >"$file"
    chmod 600 "$file"
    reader=$dotfiles_root/desktop-linux/.local/bin/matcha-pass
    xdg=
}

# matcha_pass [args]: the reader in a clean environment, as matcha's `sh -c`
# gives it. xdg, when set, replaces the default config dir.
matcha_pass() {
    local -a extra=()
    [ -z "$xdg" ] || extra=("XDG_CONFIG_HOME=$xdg")
    env -i HOME="$home" PATH="$PATH" ${extra[@]+"${extra[@]}"} \
        sh "$reader" "$@"
}

@test "the account name maps to its MATCHA_PASS_ key" {
    run --separate-stderr matcha_pass thundermail
    assert_success
    assert_output tb-secret
}

@test "a second account reads its own key" {
    run matcha_pass work
    assert_success
    assert_output work-secret
}

@test "the value is printed byte for byte, equals signs included" {
    printf 'MATCHA_PASS_ODD=a=b=c\n' >>"$file"
    run matcha_pass odd
    assert_success
    assert_output a=b=c
}

@test "XDG_CONFIG_HOME moves the file" {
    xdg=$BATS_TEST_TMPDIR/xdg
    mkdir -p "$xdg/matcha"
    printf 'MATCHA_PASS_THUNDERMAIL=xdg-secret\n' >"$xdg/matcha/passwords.env"
    run matcha_pass thundermail
    assert_success
    assert_output xdg-secret
}

# A machine whose bootstrap has not decrypted yet is a message, not a crash.
@test "a missing passwords file fails with the script that writes it" {
    rm "$file"
    run --separate-stderr matcha_pass thundermail
    assert_failure
    [[ $stderr == *decrypt-secrets.sh* ]]
}

@test "an account the cipher does not carry fails with its key name" {
    run --separate-stderr matcha_pass personal
    assert_failure
    [[ $stderr == *MATCHA_PASS_PERSONAL* ]]
}

@test "no account name is a usage error" {
    run --separate-stderr matcha_pass
    assert_failure 2
    [[ $stderr == *usage* ]]
}

# One name maps to one key; a prefix-only match must not hand back a neighbour.
@test "the key match is anchored" {
    xdg=$BATS_TEST_TMPDIR/xdg
    mkdir -p "$xdg/matcha"
    printf 'XMATCHA_PASS_THUNDERMAIL=wrong\n' >"$xdg/matcha/passwords.env"
    run --separate-stderr matcha_pass thundermail
    assert_failure
}
