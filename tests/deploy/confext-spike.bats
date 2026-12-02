#!/usr/bin/env bats
# bats file_tags=deploy
# T1 spike: a signed confext DDI merges into /etc without breaking the boot writers.
#
# The offline half proves the recipe and the runbook. The privileged host proof —
# `systemd-confext refresh`, sysusers and chpasswd while /etc is merged — is in
# hosts/server/runbook.md §5.15, and its journal evidence belongs in the T1 issue.

load ../helpers

script=scripts/confext-spike.sh
runbook=hosts/server/runbook.md

@test "the spike names erofs-utils when mkfs.erofs is absent" {
    local tmp=$BATS_TEST_TMPDIR/bin tool
    mkdir -p "$tmp"
    for tool in bash systemd-repart openssl; do
        ln -s "$(command -v "$tool")" "$tmp/$tool"
    done
    run env PATH="$tmp" "$script" check
    assert_failure 2
    assert_output --partial 'erofs-utils'
}

@test "the spike builds a signed confext DDI with the fixture unit" {
    command -v mkfs.erofs >/dev/null ||
        skip "mkfs.erofs (erofs-utils) is absent; the host and CI proof cover the build"
    run "$script" build --out "$BATS_TEST_TMPDIR/out"
    assert_success
    local raw=$BATS_TEST_TMPDIR/out/spike.confext.raw
    assert [ -s "$raw" ]
    run "$script" inspect "$raw"
    assert_success
    assert_output --partial 'verity-sig'
}

@test "the runbook carries the host proof and the rollback" {
    assert grep -qF 'scripts/confext-spike.sh build' "$runbook"
    assert grep -qF 'systemd-confext refresh' "$runbook"
    assert grep -qF 'daemon-reload' "$runbook"
    assert grep -qF 'smortress-password' "$runbook"
    assert grep -qF 'spike.confext.raw' "$runbook"
    assert grep -qF -- '--mutable=auto' "$runbook"
    assert grep -qF '/var/lib/extensions.mutable' "$runbook"
}
