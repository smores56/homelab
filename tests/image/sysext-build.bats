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

# The pair's RPM is extracted before the manifest rows, and both name
# /usr/share/umbriel/config.toml: the repository's fallback is what a session must
# read, so a row has to win over the tree an earlier layer staged (SDLC #1265).
@test "a manifest row wins over the tree the RPM payload already staged" {
    local out=$BATS_TEST_TMPDIR/payload
    install -d "$out/usr/share/umbriel" "$BATS_TEST_TMPDIR/authored"
    printf 'upstream default\n' >"$out/usr/share/umbriel/config.toml"
    printf 'the repository fallback\n' >"$BATS_TEST_TMPDIR/authored/config.toml"
    local manifest=$BATS_TEST_TMPDIR/payload.tsv
    printf '%s\t/usr/share/umbriel/config.toml\n' \
        "$BATS_TEST_TMPDIR/authored/config.toml" >"$manifest"
    run lib/sysext/stage.sh --manifest "$manifest" --out "$out"
    assert_success
    assert_equal "$(cat "$out/usr/share/umbriel/config.toml")" 'the repository fallback'
}

# The publish compares this digest beside the pair, so it has to be stable (the
# same tree answers the same thing) and per host (one host's row is not another's
# input). SDLC #1265.
@test "the payload inputs digest is stable and per host" {
    local first
    first=$(lib/sysext/payload-inputs.sh --host laptop)
    [[ $first =~ ^[0-9a-f]{64}$ ]]
    assert_equal "$(lib/sysext/payload-inputs.sh --host laptop)" "$first"
    [ "$first" != "$(lib/sysext/payload-inputs.sh --host edge)" ] ||
        fail "two hosts answered one digest"
    run lib/sysext/payload-inputs.sh --host tang
    assert_failure 2
}