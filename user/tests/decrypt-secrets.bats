#!/usr/bin/env bats
# scripts/decrypt-secrets.sh against a fake sops: one decrypt into the OpenCode
# provider keys, the machine's GitHub token, and the ssh key.
load helpers

setup() {
    home=$BATS_TEST_TMPDIR/home
    bin=$BATS_TEST_TMPDIR/bin
    cipher=$BATS_TEST_TMPDIR/secrets.yaml
    log=$BATS_TEST_TMPDIR/log
    mkdir -p "$home/.config/sops" "$bin"
    : >"$log"
    : >"$home/.config/sops/keys.age"
    printf 'encrypted\n' >"$cipher"

    cat >"$bin/sops" <<'EOF'
#!/bin/sh
printf 'sops\n' >>"$SECRETS_LOG"
printf 'NEURALWATT_API_KEY=%s\n' "$FAKE_NEURALWATT"
printf 'TINYFISH_API_KEY=%s\n' "$FAKE_TINYFISH"
[ -n "$FAKE_PAT" ] && printf 'GITHUB_PERSONAL_PAT=%s\n' "$FAKE_PAT"
[ -n "$FAKE_WORK_PAT" ] && printf 'GITHUB_WORK_PAT=%s\n' "$FAKE_WORK_PAT"
[ -n "$FAKE_SMORTRESS_SSH_KEY" ] && printf 'SMORTRESS_SSH_KEY=%s\n' "$FAKE_SMORTRESS_SSH_KEY"
[ -n "$FAKE_ZELLIJ_TOKEN" ] && printf 'ZELLIJ_WEB_TOKEN=%s\n' "$FAKE_ZELLIJ_TOKEN"
[ -n "$FAKE_OPENCODE_PASSWORD" ] && printf 'OPENCODE_SERVICE_PASSWORD=%s\n' "$FAKE_OPENCODE_PASSWORD"
[ -n "$FAKE_OPENCODE_ASSISTANT_PASSWORD" ] && printf 'OPENCODE_ASSISTANT_PASSWORD=%s\n' "$FAKE_OPENCODE_ASSISTANT_PASSWORD"
[ -n "$FAKE_MATCHA_PASS" ] && printf 'MATCHA_PASS_THUNDERMAIL=%s\n' "$FAKE_MATCHA_PASS"
[ -n "$FAKE_FASTMAIL_CALDAV" ] && printf 'FASTMAIL_CALENDAR_APP_PASSWORD=%s\n' "$FAKE_FASTMAIL_CALDAV"
exit 0
EOF
    # The token is exported by the shell env, never handed to gh: any gh call is a
    # failure.
    cat >"$bin/gh" <<'EOF'
#!/bin/sh
printf 'gh %s\n' "$*" >>"$SECRETS_LOG"
EOF
    # Stands in for `mise exec`, which exports the saved set only when it is
    # non-empty.
    cat >"$bin/mise" <<'EOF'
#!/bin/sh
printf 'mise %s\n' "$*" >>"$SECRETS_LOG"
[ -z "${FAKE_MISE_FAIL-}" ] || exit 1
[ "$1 $2" = "exec --" ] || exit 2
shift 2
[ -z "${FAKE_MISE_ENV-}" ] || { MISE_ENV=$FAKE_MISE_ENV; export MISE_ENV; }
exec "$@"
EOF
    cat >"$bin/uname" <<'EOF'
#!/bin/sh
[ -n "${FAKE_UNAME-}" ] && printf '%s\n' "$FAKE_UNAME" || exec /usr/bin/uname "$@"
EOF
    chmod +x "$bin/sops" "$bin/gh" "$bin/mise" "$bin/uname"

    # What a test overrides before calling secrets(); an empty fake_* is a value
    # the cipher does not carry, not a smaller default.
    mise_env=
    by_hand=
    fake_mise_env=
    fake_mise_fail=
    fake_neuralwatt=nw-test
    fake_tinyfish=tf-test
    fake_pat=ghp_test
    fake_work_pat=ghp_work
    fake_key=ssh-key-test
    fake_zellij=
    fake_opencode_password=
    fake_opencode_assistant_password=
    fake_matcha=
    fake_fastmail_caldav=
    # A personal machine unless a test says otherwise: the script treats every
    # Darwin host as the work Mac, so the real uname would decide on macOS.
    fake_uname=Linux

    opencode_env=$home/.config/opencode/.env
    opencode_remote=$home/.config/opencode/remote-password
    opencode_assistant=$home/.config/opencode/assistant-password
    token=$home/.config/gh/token
    ssh_key=$home/.ssh/id_smortress
    zellij_token=$home/.config/zellij/web-token
    matcha_pass=$home/.config/matcha/passwords.env
    caldav_password=$home/.config/noctalia/fastmail-caldav-password
    state=$home/.local/state/dotfiles/secrets.sha256
}

# secrets [args]: the script under test, with the fakes on PATH. by_hand=1 leaves
# MISE_ENV unset, as a shell outside mise does.
secrets() {
    local -a mise=()
    [ -n "$by_hand" ] || mise=("MISE_ENV=$mise_env")
    env -i HOME="$home" PATH="$bin:/usr/bin:/bin" SECRETS_LOG="$log" \
        ${mise[@]+"${mise[@]}"} \
        FAKE_MISE_ENV="$fake_mise_env" FAKE_MISE_FAIL="$fake_mise_fail" \
        FAKE_NEURALWATT="$fake_neuralwatt" FAKE_TINYFISH="$fake_tinyfish" \
        FAKE_PAT="$fake_pat" FAKE_WORK_PAT="$fake_work_pat" \
        FAKE_SMORTRESS_SSH_KEY="$fake_key" FAKE_ZELLIJ_TOKEN="$fake_zellij" \
        FAKE_OPENCODE_PASSWORD="$fake_opencode_password" \
        FAKE_OPENCODE_ASSISTANT_PASSWORD="$fake_opencode_assistant_password" \
        FAKE_MATCHA_PASS="$fake_matcha" FAKE_FASTMAIL_CALDAV="$fake_fastmail_caldav" \
        FAKE_UNAME="$fake_uname" \
        DOTFILES_SECRETS="$cipher" \
        sh "$dotfiles_root/scripts/decrypt-secrets.sh" "$@"
}

# secrets_default: the same run with DOTFILES_SECRETS unset, so the script's own
# default cipher is what it reads.
secrets_default() {
    env -i HOME="$home" PATH="$bin:/usr/bin:/bin" SECRETS_LOG="$log" \
        FAKE_NEURALWATT="$fake_neuralwatt" FAKE_TINYFISH="$fake_tinyfish" \
        FAKE_PAT="$fake_pat" FAKE_WORK_PAT="$fake_work_pat" \
        FAKE_SMORTRESS_SSH_KEY="$fake_key" FAKE_ZELLIJ_TOKEN="$fake_zellij" \
        FAKE_OPENCODE_PASSWORD="$fake_opencode_password" \
        FAKE_OPENCODE_ASSISTANT_PASSWORD="$fake_opencode_assistant_password" \
        FAKE_MATCHA_PASS="$fake_matcha" FAKE_FASTMAIL_CALDAV="$fake_fastmail_caldav" \
        FAKE_UNAME="$fake_uname" \
        sh "$dotfiles_root/scripts/decrypt-secrets.sh" "$@"
}

# decrypts: how many times the fake sops has run in this test.
decrypts() { grep -c '^sops$' "$log" || true; }

mode_of() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }

# --- the first decrypt on a personal machine

@test "decrypt writes the OpenCode provider keys and the token, all mode 600" {
    run secrets
    assert_success
    # Both OpenCode provider keys, in one mode-600 env file.
    run grep -qx 'NEURALWATT_API_KEY=nw-test' "$opencode_env"
    assert_success
    run grep -qx 'TINYFISH_API_KEY=tf-test' "$opencode_env"
    assert_success
    assert_equal "$(mode_of "$opencode_env" 2>/dev/null)" 600
    assert_equal "$(cat "$token" 2>/dev/null)" ghp_test
    assert_equal "$(mode_of "$token" 2>/dev/null)" 600
}

@test "the PATs stay out of the output and gh" {
    run secrets
    assert_success
    refute_output --partial 'ghp_'
    run grep -q '^gh ' "$log"
    assert_failure
}

@test "the smortress key is written where ssh reads it, mode 600 in a private dir" {
    run secrets
    assert_success
    run grep -qx 'ssh-key-test' "$ssh_key"
    assert_success
    assert_equal "$(mode_of "$ssh_key")" 600
    assert_equal "$(mode_of "$home/.ssh")" 700
}

# The web terminal's login token: one decrypt at bootstrap, because the token
# never expires and a per-attach decrypt would cost a YubiKey touch every time.
@test "the web terminal token is written for its client, mode 600" {
    fake_zellij=web-token-test
    run secrets
    assert_success
    assert_equal "$(cat "$zellij_token" 2>/dev/null)" web-token-test
    assert_equal "$(mode_of "$zellij_token" 2>/dev/null)" 600
}

@test "a cipher without the terminal token leaves the machine without one, and is not an error" {
    run secrets
    assert_success
    run test -e "$zellij_token"
    assert_failure
}

# matcha's pass_cmd reads this file, so a launch never decrypts inside the TUI.
@test "the mail password is written for matcha-pass, mode 600" {
    fake_matcha=tb-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    run grep -qx 'MATCHA_PASS_THUNDERMAIL=tb-secret' "$matcha_pass"
    assert_success
    assert_equal "$(mode_of "$matcha_pass")" 600
}

@test "the mail password stays out of the output" {
    fake_matcha=tb-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    refute_output --partial 'tb-secret'
}

@test "a headless machine writes no mail password" {
    fake_matcha=tb-secret
    mise_env=personal
    run secrets
    assert_success
    run test -e "$matcha_pass"
    assert_failure
}

@test "a cipher without a mail password leaves no file, and is not an error" {
    run secrets
    assert_success
    run test -e "$matcha_pass"
    assert_failure
}

@test "a deleted mail password is restored without a changed file" {
    fake_matcha=tb-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    rm "$matcha_pass"
    run secrets
    assert_success
    assert_equal "$(cat "$matcha_pass" 2>/dev/null)" MATCHA_PASS_THUNDERMAIL=tb-secret
    assert_equal "$(decrypts)" 2
}

@test "--prune removes the mail password file" {
    fake_matcha=tb-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    fake_matcha=
    run secrets --prune
    assert_success
    refute [ -e "$matcha_pass" ]
}

# Noctalia's CalDAV account names this file; the password never enters TOML.
@test "the Fastmail CalDAV password is written for Noctalia, mode 600" {
    fake_fastmail_caldav=caldav-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    assert_equal "$(cat "$caldav_password" 2>/dev/null)" caldav-secret
    assert_equal "$(mode_of "$caldav_password")" 600
}

@test "the Fastmail CalDAV password stays out of the output" {
    fake_fastmail_caldav=caldav-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    refute_output --partial 'caldav-secret'
}

@test "a headless machine writes no Fastmail CalDAV password" {
    fake_fastmail_caldav=caldav-secret
    mise_env=personal
    run secrets
    assert_success
    refute [ -e "$caldav_password" ]
}

@test "a deleted Fastmail CalDAV password is restored without a changed file" {
    fake_fastmail_caldav=caldav-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    rm "$caldav_password"
    run secrets
    assert_success
    assert_equal "$(cat "$caldav_password" 2>/dev/null)" caldav-secret
    assert_equal "$(decrypts)" 2
}

@test "--prune removes the Fastmail CalDAV password file" {
    fake_fastmail_caldav=caldav-secret
    mise_env=desktop-linux,personal
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    fake_fastmail_caldav=
    run secrets --prune
    assert_success
    refute [ -e "$caldav_password" ]
}

@test "the smortress key stays out of the output" {
    run secrets
    assert_success
    refute_output --partial 'ssh-key-test'
}

# --- one decrypt per change, whatever happens to the files it wrote

@test "an unchanged file skips the second decrypt" {
    run secrets
    assert_success
    run secrets
    assert_success
    assert_equal "$(decrypts)" 1
}

@test "a loosened token file is tightened without decrypting" {
    run secrets
    assert_success
    chmod 644 "$token"
    run secrets
    assert_success
    assert_equal "$(mode_of "$token")" 600
    assert_equal "$(decrypts)" 1
}

@test "a deleted token file is restored without a changed file" {
    run secrets
    assert_success
    rm "$token"
    run secrets
    assert_success
    assert_equal "$(cat "$token" 2>/dev/null)" ghp_test
    assert_equal "$(decrypts)" 2
}

@test "a deleted OpenCode env is restored without a changed file" {
    run secrets
    assert_success
    rm "$opencode_env"
    before=$(decrypts)
    run secrets
    assert_success
    run grep -qx 'NEURALWATT_API_KEY=nw-test' "$opencode_env"
    assert_success
    assert_equal "$(decrypts)" "$((before + 1))"
}

@test "the OpenCode service password is written for the remote shim, mode 600" {
    fake_opencode_password=sk-test
    run secrets
    assert_success
    assert_equal "$(cat "$opencode_remote" 2>/dev/null)" sk-test
    assert_equal "$(mode_of "$opencode_remote" 2>/dev/null)" 600
}

@test "a cipher without the OpenCode service password leaves no file, and is not an error" {
    run secrets
    assert_success
    run test -e "$opencode_remote"
    assert_failure
}

@test "a deleted OpenCode service password is restored without a changed file" {
    fake_opencode_password=sk-test
    run secrets
    assert_success
    rm "$opencode_remote"
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(cat "$opencode_remote" 2>/dev/null)" sk-test
    assert_equal "$(decrypts)" "$((before + 1))"
}

@test "the OpenCode assistant password is written for its shim, mode 600" {
    fake_opencode_assistant_password=assistant-sk
    run secrets
    assert_success
    assert_equal "$(cat "$opencode_assistant" 2>/dev/null)" assistant-sk
    assert_equal "$(mode_of "$opencode_assistant" 2>/dev/null)" 600
}

@test "a cipher without the assistant password leaves no file, and is not an error" {
    fake_opencode_password=sk-test
    run secrets
    assert_success
    run test -e "$opencode_assistant"
    assert_failure
}

@test "a deleted assistant password is restored without a changed file" {
    fake_opencode_assistant_password=assistant-sk
    run secrets
    assert_success
    rm "$opencode_assistant"
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(cat "$opencode_assistant" 2>/dev/null)" assistant-sk
    assert_equal "$(decrypts)" "$((before + 1))"
}

@test "--prune removes the assistant password file" {
    fake_opencode_assistant_password=assistant-sk
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    fake_opencode_assistant_password=
    run secrets --prune
    assert_success
    refute [ -e "$opencode_assistant" ]
}

# The work token is set by hand (gh auth login or the token file), never from the
# cipher, even one that still carries GITHUB_WORK_PAT.
@test "a work machine writes no token" {
    mise_env=desktop-macos,work
    run secrets
    assert_success
    refute [ -e "$token" ]
}

@test "a work machine removes every cipher-owned file" {
    fake_opencode_password=sk-test
    fake_opencode_assistant_password=assistant-sk
    run secrets
    assert_success
    assert [ -e "$opencode_env" ]
    assert [ -e "$opencode_remote" ]
    assert [ -e "$opencode_assistant" ]
    assert [ -e "$ssh_key" ]
    assert [ -e "$token" ]
    mkdir -p "$(dirname "$zellij_token")" "$(dirname "$matcha_pass")" "$(dirname "$caldav_password")"
    printf 'web
' >"$zellij_token"
    printf 'MATCHA_PASS_THUNDERMAIL=old\n' >"$matcha_pass"
    printf 'old\n' >"$caldav_password"
    mkdir -p "$(dirname "$token")"
    printf 'ghp_hand\n' >"$token"
    mise_env=desktop-macos,work
    run secrets
    assert_success
    for f in "$opencode_env" "$opencode_remote" "$opencode_assistant" "$ssh_key" "$zellij_token" "$matcha_pass" "$caldav_password" "$state"; do
        refute [ -e "$f" ]
    done
    assert_equal "$(cat "$token")" ghp_hand
}

@test "a Darwin machine installs nothing even with no environment set" {
    run secrets
    assert_success
    assert [ -e "$opencode_env" ]
    fake_uname=Darwin
    mise_env=
    run secrets
    assert_success
    refute [ -e "$opencode_env" ]
    refute [ -e "$ssh_key" ]
    refute [ -e "$opencode_remote" ]
}

@test "a work machine keeps a token set by hand" {
    mkdir -p "$(dirname "$token")"
    printf 'ghp_hand\n' >"$token"
    mise_env=desktop-macos,work
    run secrets
    assert_success
    assert_equal "$(cat "$token")" ghp_hand
}

@test "--prune on a work machine keeps a token set by hand" {
    mkdir -p "$(dirname "$token")"
    printf 'ghp_hand\n' >"$token"
    mise_env=work
    run secrets --prune
    assert_success
    assert_equal "$(cat "$token")" ghp_hand
}

@test "switching to work leaves the token alone" {
    run secrets
    assert_success
    printf 'ghp_hand\n' >"$token"
    mise_env=desktop-macos,work
    run secrets
    assert_success
    assert_equal "$(cat "$token")" ghp_hand
}

@test "a work machine never decrypts" {
    mise_env=desktop-macos,work
    run secrets
    assert_success
    run secrets
    assert_success
    assert_equal "$(decrypts)" 0
}

@test "a changed file decrypts again" {
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    run secrets
    assert_success
    assert_equal "$(decrypts)" 2
}

@test "missing provider keys fail" {
    fake_neuralwatt=
    run secrets
    assert_failure
}

@test "missing provider keys keep the existing file" {
    mkdir -p "$home/.config/opencode"
    printf 'old\n' >"$opencode_env"
    printf 'changed\n' >"$cipher"
    fake_neuralwatt=
    run secrets
    assert_failure
    run grep -qx old "$opencode_env"
    assert_success
}

@test "an empty PAT leaves the token file alone" {
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    fake_pat=
    run secrets
    assert_success
    assert [ -e "$token" ]
}

@test "an empty PAT warns that git and gh have no token" {
    fake_pat=
    run secrets
    assert_success
    assert_output --partial 'no GITHUB_PERSONAL_PAT'
}

@test "an empty PAT is not decrypted again on every run" {
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    fake_pat=
    run secrets
    assert_success
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(decrypts)" "$before"
}

@test "switching back from work writes the personal PAT" {
    mise_env=work
    run secrets
    assert_success
    # The work branch removes the SOPS identity; a personal run needs it back.
    : >"$home/.config/sops/keys.age"
    mise_env=
    run secrets
    assert_success
    assert_equal "$(cat "$token" 2>/dev/null)" ghp_test
}

# --- the smortress ssh key
# A personal environment keeps these cases on the key marker alone.

@test "an untouched machine does not decrypt for the key again" {
    mise_env=
    run secrets
    assert_success
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(decrypts)" "$before"
}

@test "a loosened key file is tightened without decrypting" {
    mise_env=
    run secrets
    assert_success
    chmod 644 "$ssh_key"
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(mode_of "$ssh_key")" 600
    assert_equal "$(decrypts)" "$before"
}

@test "a deleted key file is restored without a changed file" {
    mise_env=
    run secrets
    assert_success
    rm "$ssh_key"
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(mode_of "$ssh_key")" 600
    assert_equal "$(decrypts)" "$((before + 1))"
}

# A state file from before the key existed carries two fields.
@test "a state file without the key marker decrypts once more" {
    mise_env=
    run secrets
    assert_success
    sha=$(cut -d' ' -f1 "$state")
    printf '%s %s\n' "$sha" "$(cut -d' ' -f2 "$state")" >"$state"
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(decrypts)" "$((before + 1))"
}

# sops writes a multi-line dotenv value escaped on one line; ssh needs newlines.
@test "a multi-line key value is written as real lines" {
    fake_key='key-line-1\nkey-line-2'
    run secrets
    assert_success
    assert_equal "$(tr '\n' ' ' <"$ssh_key")" 'key-line-1 key-line-2 '
    assert_equal "$(mode_of "$ssh_key")" 600
}

# The key is required, so no cipher may remove it, --prune included.
@test "a cipher without the key fails and leaves the key file alone" {
    run secrets
    assert_success
    printf 'key2\n' >"$cipher"
    fake_key=
    run secrets
    assert_failure
    assert [ -e "$ssh_key" ]
}

@test "a cipher without the key fails under --prune too" {
    run secrets
    assert_success
    printf 'key2\n' >"$cipher"
    fake_key=
    run secrets --prune
    assert_failure
    assert [ -e "$ssh_key" ]
}

@test "the key comes back with the cipher's value" {
    run secrets
    assert_success
    printf 'key2\n' >"$cipher"
    fake_key=
    run secrets
    assert_failure
    fake_key=ssh-key-test
    fake_zellij=
    run secrets
    assert_success
    run grep -qx 'ssh-key-test' "$ssh_key"
    assert_success
}

@test "a machine without the age identity is left alone" {
    run secrets
    assert_success
    rm "$home/.config/sops/keys.age"
    printf 'changed\n' >"$cipher"
    before=$(decrypts)
    run secrets
    assert_success
    assert_equal "$(decrypts)" "$before"
}

# --- an absent key
# An absent key must not delete a credential, because a stale checkout carries an
# older cipher than the one that delivered it. Removal is opt-in.

@test "an absent PAT leaves the token in place and says how to remove it" {
    run secrets
    assert_success
    assert [ -e "$token" ]
    printf 'changed\n' >"$cipher"
    fake_pat=
    run secrets
    assert_success
    assert [ -e "$token" ]
    assert_output --partial '--prune removes it'
}

@test "--prune removes the token" {
    run secrets
    assert_success
    printf 'changed\n' >"$cipher"
    fake_pat=
    run secrets --prune
    assert_success
    refute [ -e "$token" ]
}

# --- a hand run
# A hand run outside mise has no MISE_ENV; the set must come from mise, or a work
# machine silently gets the personal PAT.

@test "a hand run on a work machine writes no token" {
    by_hand=1
    fake_mise_env=desktop-macos,work
    run secrets
    assert_success
    refute [ -e "$token" ]
}

@test "a hand run asks mise for the environment set" {
    by_hand=1
    fake_mise_env=desktop-macos,work
    run secrets
    assert_success
    run grep -q '^mise exec' "$log"
    assert_success
}

@test "a hand run where mise has no set gets the personal PAT" {
    by_hand=1
    run secrets
    assert_success
    assert_equal "$(cat "$token" 2>/dev/null)" ghp_test
}

@test "a hand run fails when mise cannot report the set" {
    by_hand=1
    fake_mise_fail=1
    run secrets
    assert_failure
}

@test "a failed mise lookup leaves the token alone and says how to run it" {
    run secrets
    assert_success
    by_hand=1
    fake_mise_fail=1
    printf 'changed\n' >"$cipher"
    run secrets
    assert_failure
    assert_equal "$(cat "$token" 2>/dev/null)" ghp_test
    assert_output --partial 'mise exec -- sh scripts/decrypt-secrets.sh'
}

@test "the default cipher is the repository's secrets/dotfiles.json" {
    run secrets_default
    assert_success
    run decrypts
    assert_output 1
    run grep -qx 'TINYFISH_API_KEY=tf-test' "$opencode_env"
    assert_success
    run grep -qx 'NEURALWATT_API_KEY=nw-test' "$opencode_env"
    assert_success
}
