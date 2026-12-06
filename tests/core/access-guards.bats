#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the access-window guards and the tofu credential gate.
#
# The bring-up window is the one time SSH is open on the wired LAN, and
# access-lockdown closes it. Both scripts act through nmcli and firewall-cmd, so
# these tests drive the real scripts against stubs and assert the two ends: the
# zone each wired connection gets, and the success line, which is printed only
# after the firewall reload. A failed modify has to turn the script red before
# anything claims the window is open or closed.
#
# The tofu script refuses before it can plan with the wrong credentials: a
# leftover state directory, an unreadable operator store, and a store without
# the state-scoped R2 pair are each proven to stop it before tofu runs. The
# scheduled tenant probe's workflow is checked here too, because "read-only,
# never on a pull request" is a property of the file rather than of a run.
#
#   bats tests/core/access-guards.bats
#
# The stubs and the scratch tree are per test, so nothing is shared.
load ../helpers

setup() {
    work=$BATS_TEST_TMPDIR
    mkdir -p "$work/bin"
    export STUB_LOG=$work/log
    : >"$STUB_LOG"

    # The two wired facts the scripts read: one ethernet connection beside a
    # wifi one, and one ethernet device beside a wifi one. A wrong zone must not
    # reach the wifi pair, and the reapply must not touch its device.
    cat >"$work/bin/nmcli" <<'SH'
#!/usr/bin/env bash
printf 'nmcli %s\n' "$*" >>"$STUB_LOG"
case ${1-} in
  -t)
    case " $* " in
      *' connection show '*) printf 'uuid-eth:802-3-ethernet\nuuid-wifi:802-11-wireless\n' ;;
      *' device status '*) printf 'eth0:ethernet:connected\nwlan0:wifi:connected\n' ;;
    esac ;;
  connection)
    [[ ${FAKE_NMCLI_FAIL:-} == modify ]] && exit 4
    ;;
  device)
    [[ ${FAKE_NMCLI_FAIL:-} == reapply ]] && exit 3
    ;;
esac
exit 0
SH

    cat >"$work/bin/firewall-cmd" <<'SH'
#!/usr/bin/env bash
printf 'firewall-cmd %s\n' "$*" >>"$STUB_LOG"
[[ ${FAKE_FIREWALL_FAIL:-} == 1 ]] && exit 1
exit 0
SH

    # Distinct values per key: a script that fetched the backup or read-only
    # pair would reach tofu with a different value than the one asserted.
    cat >"$work/bin/sops" <<'SH'
#!/usr/bin/env bash
printf 'sops %s\n' "$*" >>"$STUB_LOG"
[[ ${FAKE_SOPS_EMPTY:-} == 1 ]] && exit 0
case "$*" in
  *homelab-tofu-state-rw-access-key-id*) printf 'state-access-id' ;;
  *homelab-tofu-state-rw-secret-access-key*) printf 'state-secret' ;;
  *restic-backup* | *-ro-*) printf 'wrong-pair' ;;
esac
exit 0
SH

    cat >"$work/bin/tofu" <<'SH'
#!/usr/bin/env bash
printf 'tofu %s AWS=%s/%s\n' "$*" "${AWS_ACCESS_KEY_ID:-}" "${AWS_SECRET_ACCESS_KEY:-}" >>"$STUB_LOG"
exit 0
SH

    chmod 0755 "$work/bin"/*
}

# guard_run script [args...]: one run of the real script against the stubs, the
# log cleared first; stub switches come from the caller's environment prefix.
guard_run() {
    : >"$STUB_LOG"
    run env PATH="$work/bin:$PATH" "$@"
}

@test "the bootstrap script puts the wired zone on the connection and says so" {
    guard_run bash scripts/access-bootstrap.sh
    assert_success
    assert_output 'access-bootstrap: wired interfaces in the bootstrap zone until enrollment'
    run cat "$STUB_LOG"
    assert_line 'nmcli connection modify uuid-eth connection.zone bootstrap'
    refute_line 'nmcli connection modify uuid-wifi connection.zone bootstrap'
    assert_line 'nmcli device reapply eth0'
    refute_line 'nmcli device reapply wlan0'
    assert_line 'firewall-cmd --reload'
}

@test "a refused zone change keeps the bootstrap window unclaimed" {
    : >"$STUB_LOG"
    run env PATH="$work/bin:$PATH" FAKE_NMCLI_FAIL=modify bash scripts/access-bootstrap.sh
    assert_failure 4
    refute_output --partial 'access-bootstrap:'
    run cat "$STUB_LOG"
    refute_line 'firewall-cmd --reload'
}

@test "a refused reload keeps the bootstrap window unclaimed" {
    : >"$STUB_LOG"
    run env PATH="$work/bin:$PATH" FAKE_FIREWALL_FAIL=1 bash scripts/access-bootstrap.sh
    assert_failure 1
    refute_output --partial 'access-bootstrap:'
}

@test "the lockdown script closes the wired zone and says so" {
    guard_run bash hosts/server/scripts/access-lockdown.sh
    assert_success
    assert_output 'access-lockdown: wired interfaces are back in the drop zone'
    run cat "$STUB_LOG"
    assert_line 'nmcli connection modify uuid-eth connection.zone drop'
    refute_line 'nmcli connection modify uuid-wifi connection.zone drop'
    assert_line 'nmcli device reapply eth0'
    refute_line 'nmcli device reapply wlan0'
    assert_line 'firewall-cmd --reload'
}

@test "a refused zone change keeps the lockdown from claiming the window is closed" {
    : >"$STUB_LOG"
    run env PATH="$work/bin:$PATH" FAKE_NMCLI_FAIL=modify bash hosts/server/scripts/access-lockdown.sh
    assert_failure 4
    refute_output --partial 'access-lockdown:'
    run cat "$STUB_LOG"
    refute_line 'firewall-cmd --reload'
}

@test "a leftover state directory is refused before tofu runs" {
    mkdir "$work/legacy"
    : >"$STUB_LOG"
    run env PATH="$work/bin:$PATH" CLOUDFLARE_API_TOKEN=token \
        CLOUDFLARE_LEGACY_TOFU_DIR="$work/legacy" \
        CLOUDFLARE_SECRETS_FILE="$work/none.json" \
        bash scripts/tofu-cloudflare.sh plan
    assert_failure 1
    assert_output --partial 'this repository state is authoritative'
    run cat "$STUB_LOG"
    assert_output ''
}

@test "an unreadable operator store is refused" {
    : >"$STUB_LOG"
    run env -u CLOUDFLARE_API_TOKEN PATH="$work/bin:$PATH" \
        CLOUDFLARE_LEGACY_TOFU_DIR="$work/no-legacy" \
        CLOUDFLARE_SECRETS_FILE="$work/missing.json" \
        bash scripts/tofu-cloudflare.sh plan
    assert_failure 1
    assert_output --partial 'cannot read'
    run cat "$STUB_LOG"
    assert_output ''
}

@test "a store without the state pair is refused, not borrowed from the backup pair" {
    printf '{}' >"$work/cloudflare.json"
    : >"$STUB_LOG"
    run env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY PATH="$work/bin:$PATH" \
        FAKE_SOPS_EMPTY=1 CLOUDFLARE_API_TOKEN=token \
        CLOUDFLARE_LEGACY_TOFU_DIR="$work/no-legacy" \
        CLOUDFLARE_SECRETS_FILE="$work/cloudflare.json" \
        R2_ACCESS_KEY_ID=backup-id R2_SECRET_ACCESS_KEY=backup-secret \
        bash scripts/tofu-cloudflare.sh plan
    assert_failure 1
    assert_output --partial 'homelab-tofu-state-rw-access-key-id'
    assert_output --partial 'homelab-tofu-state-rw-secret-access-key'
    run cat "$STUB_LOG"
    refute_line --partial 'tofu '
}

@test "the provided pair reaches tofu unchanged" {
    printf '{}' >"$work/cloudflare.json"
    : >"$STUB_LOG"
    run env -u AWS_DEFAULT_REGION PATH="$work/bin:$PATH" \
        CLOUDFLARE_API_TOKEN=token AWS_ACCESS_KEY_ID=id AWS_SECRET_ACCESS_KEY=secret \
        CLOUDFLARE_LEGACY_TOFU_DIR="$work/no-legacy" \
        CLOUDFLARE_SECRETS_FILE="$work/cloudflare.json" \
        bash scripts/tofu-cloudflare.sh plan -no-color
    assert_success
    run cat "$STUB_LOG"
    refute_line --partial 'sops'
    assert_line --partial 'tofu -chdir='
    assert_line --partial ' plan -no-color'
}

@test "the state pair comes from the two state keys, not another pair" {
    printf '{}' >"$work/cloudflare.json"
    : >"$STUB_LOG"
    run env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY PATH="$work/bin:$PATH" \
        CLOUDFLARE_API_TOKEN=token \
        CLOUDFLARE_LEGACY_TOFU_DIR="$work/no-legacy" \
        CLOUDFLARE_SECRETS_FILE="$work/cloudflare.json" \
        bash scripts/tofu-cloudflare.sh plan
    assert_success
    run cat "$STUB_LOG"
    assert_line --partial 'AWS=state-access-id/state-secret'
}

@test "a failed reapply does not stop the bootstrap window opening" {
    : >"$STUB_LOG"
    run env PATH="$work/bin:$PATH" FAKE_NMCLI_FAIL=reapply bash scripts/access-bootstrap.sh
    assert_success
    assert_output 'access-bootstrap: wired interfaces in the bootstrap zone until enrollment'
    run cat "$STUB_LOG"
    assert_line 'firewall-cmd --reload'
}

@test "the probe refuses an unknown argument with usage" {
    run bash scripts/agent-tenant-pr-probe.sh --bogus
    assert_failure 2
    assert_output --partial 'usage: scripts/agent-tenant-pr-probe.sh'
}

@test "the probe refuses a token file that is not 0600" {
    printf 'token' >"$work/token"
    chmod 0644 "$work/token"
    run env SMORES56_AGENT_TOKEN_FILE="$work/token" bash scripts/agent-tenant-pr-probe.sh
    assert_failure 1
    assert_output --partial 'token mode is not 0600'
}

@test "the scheduled tenant probe is read-only and never on a pull request" {
    workflow=.github/workflows/agent-tenant-probe.yml
    assert test -f "$workflow"
    assert grep -qF 'schedule:' "$workflow"
    assert grep -qF 'workflow_dispatch:' "$workflow"
    refute grep -qF 'pull_request' "$workflow"
    assert grep -qF 'environment: agent-probe' "$workflow"
    assert grep -qF 'AGENT_MACHINE_GITHUB_TOKEN' "$workflow"
    assert grep -qF 'scripts/agent-tenant-pr-probe.sh' "$workflow"
    refute grep -qE 'agent-tenant-pr-probe\.sh[[:space:]]+--merge' "$workflow"
    # The secret is referenced once, where the job binds it to the environment;
    # the run block only reads that variable and never echoes it.
    assert_equal "$(grep -cF 'secrets.AGENT_MACHINE_GITHUB_TOKEN' "$workflow")" 1
    assert grep -qF 'SMORES56_AGENT_TOKEN_FILE=$token_file' "$workflow"
}
