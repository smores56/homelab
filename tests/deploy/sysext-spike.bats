#!/usr/bin/env bats
# bats file_tags=deploy
# T1 spike: a signed sysext merges into /usr and its unit becomes visible.
#
# The offline half proves the recipe and the runbook. The privileged host proof —
# `systemd-sysext refresh`, `daemon-reload`, the unit, and the untouched /etc —
# is in hosts/server/runbook.md §5.15, and its journal evidence belongs in #1235.

load ../helpers

script=scripts/sysext-spike.sh
runbook=hosts/server/runbook.md

@test "the spike names erofs-utils when mkfs.erofs is absent" {
    local tmp=$BATS_TEST_TMPDIR/bin tool path
    mkdir -p "$tmp"
    for tool in bash systemd-repart openssl; do
        path=$(command -v "$tool" 2>/dev/null || true)
        if [[ -z $path && $tool == systemd-repart ]]; then
            path=/usr/lib/systemd/systemd-repart
        fi
        [[ -n $path && -x $path ]] || skip "$tool is absent; the recipe's check cannot run"
        ln -s "$path" "$tmp/$tool"
    done
    run env PATH="$tmp" "$script" check
    assert_failure 2
    assert_output --partial 'erofs-utils'
}

@test "the spike builds a signed sysext DDI with the fixture unit" {
    command -v systemd-repart >/dev/null || test -x /usr/lib/systemd/systemd-repart ||
        skip "systemd-repart is absent; the host and CI proof cover the build"
    command -v mkfs.erofs >/dev/null ||
        skip "mkfs.erofs (erofs-utils) is absent; the host and CI proof cover the build"
    run "$script" build --out "$BATS_TEST_TMPDIR/out"
    assert_success
    local raw=$BATS_TEST_TMPDIR/out/spike.sysext.raw
    assert [ -s "$raw" ]
    run "$script" inspect "$raw"
    assert_success
    assert_output --partial 'verity-sig'
}

@test "the runbook carries the host proof and the rollback" {
    assert grep -qF 'scripts/sysext-spike.sh build' "$runbook"
    assert grep -qF 'systemd-sysext refresh' "$runbook"
    assert grep -qF 'daemon-reload' "$runbook"
    assert grep -qF 'sysext-spike.service' "$runbook"
    assert grep -qF -- '--image-policy=root=verity' "$runbook"
    assert grep -qF '/var/lib/extensions' "$runbook"
    assert grep -qF 'systemd-sysusers' "$runbook"
}
