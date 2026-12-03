#!/usr/bin/env bats
# bats file_tags=image
# The shared sysext recipe (T2): one /usr payload plus the host's release file
# becomes a signed DDI.
#
# The build half needs systemd-repart and mkfs.erofs, so it skips where
# erofs-utils is absent (the local workstation); CI installs it. The host merge
# itself was proven in T1 and is re-run for the first caller in T3.
#
#   bats tests/image/sysext-build.bats
load ../helpers

build=lib/sysext/build.sh

@test "the recipe refuses an unknown host" {
    run "$build" --host nope --source . --out "$BATS_TEST_TMPDIR" \
        --key /dev/null --cert /dev/null
    assert_failure 2
    assert_output --partial 'unknown host'
}

@test "the recipe refuses a source that is not a /usr tree" {
    run "$build" --host server --source "$BATS_TEST_TMPDIR" \
        --out "$BATS_TEST_TMPDIR" --key /dev/null --cert /dev/null
    assert_failure 2
    assert_output --partial 'not a /usr tree'
}

@test "the recipe builds a signed sysext for a host" {
    command -v mkfs.erofs >/dev/null ||
        skip "mkfs.erofs (erofs-utils) is absent; CI installs it"
    { command -v systemd-repart >/dev/null ||
        [[ -x /usr/lib/systemd/systemd-repart ]]; } ||
        skip "systemd-repart is absent; CI installs systemd"
    local src=$BATS_TEST_TMPDIR/src
    install -d "$src/usr/lib/systemd/system"
    cat >"$src/usr/lib/systemd/system/sysext-test.service" <<'EOF'
[Unit]
Description=sysext recipe test

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/true

[Install]
WantedBy=multi-user.target
EOF
    local key=$BATS_TEST_TMPDIR/key.pem cert=$BATS_TEST_TMPDIR/cert.pem
    openssl req -x509 -newkey rsa:2048 -keyout "$key" -out "$cert" \
        -days 1 -nodes -subj '/CN=sysext-test' >/dev/null 2>&1
    run "$build" --host server --source "$src" --out "$BATS_TEST_TMPDIR/out" \
        --key "$key" --cert "$cert"
    assert_success
    local raw=$BATS_TEST_TMPDIR/out/server.sysext.raw
    assert [ -s "$raw" ]
    run sfdisk -d "$raw"
    assert_success
    assert_output --partial 'verity-sig'
}
