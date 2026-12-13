#!/usr/bin/env bats
# opencode: the personal-machine default points at this machine's local agent
# server; the smortress remote is one environment variable away.
load helpers

setup() {
    script=$dotfiles_root/personal/.local/bin/opencode
    assistant_script=$dotfiles_root/personal/.local/bin/opencode-assistant
    local_script=$dotfiles_root/personal/.local/bin/opencode-local
    bin=$BATS_TEST_TMPDIR/bin
    home=$BATS_TEST_TMPDIR/home
    export CALLS=$BATS_TEST_TMPDIR/calls
    mkdir -p "$bin" "$home/.opencode/bin" "$home/.config/opencode"
    # One argument per line, plus the password the wrapper exported, so a
    # split argument or a credential leak shows up.
    cat >"$home/.opencode/bin/opencode" <<'EOF'
#!/bin/sh
# The local-service probe is silent; FAKE_SERVICE_UP says whether it answers.
if [ "$1" = "--server" ] && [ "$2" = "http://127.0.0.1:49374" ] && [ "$3" = "api" ] && [ "$4" = "server.info" ]; then
    if [ "${FAKE_SERVICE_UP:-0}" = 1 ]; then exit 0; fi
    exit 1
fi
{
    printf 'arg=%s\n' "$@"
    printf 'password=%s\n' "${OPENCODE_PASSWORD-}"
} >>"$CALLS"
EOF
    cat >"$bin/uname" <<'EOF'
#!/bin/sh
printf '%s\n' "${FAKE_HOSTNAME:-smorespro}"
EOF
    chmod +x "$home/.opencode/bin/opencode" "$bin/uname"
    export PATH=$bin:$PATH HOME=$home XDG_CONFIG_HOME=$home/.config
    unset OPENCODE_REMOTE_URL OPENCODE_ASSISTANT_REMOTE_URL OPENCODE_LOCAL OPENCODE_PASSWORD \
        FAKE_HOSTNAME FAKE_SERVICE_UP
}

password_file() { printf '%s/.config/opencode/remote-password' "$home"; }
assistant_password_file() { printf '%s/.config/opencode/assistant-password' "$home"; }
local_service() { printf 'local-pw\n' >"$(password_file)"; }

@test "the default runs the installed binary against the local agent server" {
    printf 'pw-test\n' >"$(password_file)"
    export FAKE_SERVICE_UP=1
    run sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=http://127.0.0.1:49374'
    assert_line 'arg=run'
    assert_line 'arg=hello'
    assert_line 'password=pw-test'
}

@test "OPENCODE_REMOTE=1 selects the smortress agent server" {
    printf 'pw-test\n' >"$(password_file)"
    run env OPENCODE_REMOTE=1 sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=https://agent.stonecat-jazz.ts.net'
    assert_line 'arg=run'
    assert_line 'password=pw-test'
}

@test "smortress uses its local agent service and the coding password" {
    local_service
    export FAKE_SERVICE_UP=1
    run env FAKE_HOSTNAME=smortress sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=http://127.0.0.1:49374'
    assert_line 'password=local-pw'
}

@test "smortress keeps the local endpoint even when OPENCODE_REMOTE=1" {
    local_service
    export FAKE_SERVICE_UP=1
    run env FAKE_HOSTNAME=smortress OPENCODE_REMOTE=1 sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=http://127.0.0.1:49374'
    refute_line 'arg=https://agent.stonecat-jazz.ts.net'
}

@test "OPENCODE_LOCAL=1 uses the agent's local service" {
    local_service
    export FAKE_SERVICE_UP=1
    run env OPENCODE_LOCAL=1 sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=http://127.0.0.1:49374'
    assert_line 'password=local-pw'
}

@test "opencode-local uses the agent's local service" {
    local_service
    export FAKE_SERVICE_UP=1
    run sh "$local_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=run'
    assert_line 'arg=hello'
    assert_line 'arg=--server'
}

@test "a running local service is reused with the coding password" {
    local_service
    export FAKE_SERVICE_UP=1
    run sh "$local_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=http://127.0.0.1:49374'
    assert_line 'arg=run'
    assert_line 'arg=hello'
    assert_line 'password=local-pw'
}

@test "OPENCODE_LOCAL=1 reuses the running local service too" {
    local_service
    export FAKE_SERVICE_UP=1
    run env OPENCODE_LOCAL=1 sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=http://127.0.0.1:49374'
    assert_line 'password=local-pw'
}

@test "a stopped local service fails instead of starting a smokes server" {
    local_service
    run sh "$local_script" run hello
    assert_failure
    assert_output --partial 'not answering'
    run cat "$CALLS"
    refute_line 'arg=run'
}

@test "an explicit server is the caller's, not stacked" {
    run sh "$script" --server https://example.test api server.info
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=https://example.test'
    run grep -c '^arg=--server$' "$CALLS"
    assert_output 1
    refute_line 'arg=https://agent.stonecat-jazz.ts.net'
}

@test "--standalone is the caller's private server" {
    run sh "$script" --standalone run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--standalone'
    refute_line 'arg=--server'
}

@test "a local-management command stays on this machine" {
    run sh "$script" service status
    assert_success
    run cat "$CALLS"
    assert_line 'arg=service'
    assert_line 'arg=status'
    refute_line 'arg=--server'
    refute_line 'password=pw-test'
}

@test "--help needs no server password" {
    run sh "$script" --help
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--help'
}

@test "the remote URL can be overridden without editing the script" {
    printf 'pw-test\n' >"$(password_file)"
    run env OPENCODE_REMOTE=1 OPENCODE_REMOTE_URL=https://example.test sh "$script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=https://example.test'
}

@test "a missing password names the file and runs nothing" {
    run sh "$script" run hello
    assert_failure
    assert_output --partial "no coding-server password at $home/.config/opencode/remote-password"
    assert_output --partial "OPENCODE_SERVICE_PASSWORD"
    run test -e "$CALLS"
    assert_failure
}

@test "a missing binary is named and runs nothing" {
    rm "$home/.opencode/bin/opencode"
    printf 'pw-test\n' >"$(password_file)"
    run sh "$script" run hello
    assert_failure
    assert_output --partial "no binary at $home/.opencode/bin/opencode"
    run test -e "$CALLS"
    assert_failure
}

# --- the assistant client -----------------------------------------------------

@test "the assistant runs against assistant.stonecat-jazz.ts.net with its own password" {
    printf 'assistant-pw\n' >"$(assistant_password_file)"
    run sh "$assistant_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=https://assistant.stonecat-jazz.ts.net'
    assert_line 'arg=run'
    assert_line 'arg=hello'
    assert_line 'password=assistant-pw'
}

# The coding password is never a fallback: the assistant names its own missing
# file and runs nothing, even when the coding file exists.
@test "the assistant never reads the coding server's password" {
    printf 'coding-pw\n' >"$(password_file)"
    run sh "$assistant_script" run hello
    assert_failure
    assert_output --partial "no server password at $home/.config/opencode/assistant-password"
    assert_output --partial "OPENCODE_ASSISTANT_PASSWORD"
    run test -e "$CALLS"
    assert_failure
}

@test "the assistant keeps its own password when both files are present" {
    printf 'coding-pw\n' >"$(password_file)"
    printf 'assistant-pw\n' >"$(assistant_password_file)"
    run sh "$assistant_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'password=assistant-pw'
    refute_line 'password=coding-pw'
}

# The assistant's host publishes the container on loopback; the Service name
# does not resolve there.
@test "the assistant uses the loopback endpoint on the server host" {
    printf 'assistant-pw\n' >"$(assistant_password_file)"
    run env FAKE_HOSTNAME=smortress sh "$assistant_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--server'
    assert_line 'arg=http://127.0.0.1:49376'
    assert_line 'password=assistant-pw'
}

@test "the assistant host ignores the remote URL override" {
    printf 'assistant-pw\n' >"$(assistant_password_file)"
    run env FAKE_HOSTNAME=smortress OPENCODE_ASSISTANT_REMOTE_URL=https://example.test \
        sh "$assistant_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=http://127.0.0.1:49376'
    refute_line 'arg=https://example.test'
}

@test "the assistant's explicit server is the caller's, not stacked" {
    run sh "$assistant_script" --server https://example.test api server.info
    assert_success
    run cat "$CALLS"
    assert_line 'arg=https://example.test'
    refute_line 'arg=https://assistant.stonecat-jazz.ts.net'
    run grep -c '^arg=--server$' "$CALLS"
    assert_output 1

    : >"$CALLS"
    run sh "$assistant_script" --standalone run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=--standalone'
    refute_line 'arg=--server'
}

@test "a local-management command stays on the assistant machine too" {
    run sh "$assistant_script" service status
    assert_success
    run cat "$CALLS"
    assert_line 'arg=service'
    assert_line 'arg=status'
    refute_line 'arg=--server'
    assert_line 'password='
}

@test "the client launchers create owner-only state" {
    for launcher in opencode opencode-local opencode-assistant; do
        run grep -qxF 'umask 077' "$dotfiles_root/personal/.local/bin/$launcher"
        assert_success
    done
}

@test "the assistant URL can be overridden without editing the script" {
    printf 'assistant-pw\n' >"$(assistant_password_file)"
    run env OPENCODE_ASSISTANT_REMOTE_URL=https://example.test sh "$assistant_script" run hello
    assert_success
    run cat "$CALLS"
    assert_line 'arg=https://example.test'
}
