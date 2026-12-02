#!/usr/bin/env bats
# bats file_tags=image
# The image/sysext boundary (SDLC #1234, T3b).
#
# The extension merges above the image and the updater replaces it at runtime,
# so a file in both is not a duplicate: it is the extension silently winning
# while the image keeps the /etc symlink that points at it. And a unit greenboot
# requires before it marks a boot good cannot live in the plane a deploy swaps.
# The manifest is what the payload ships; these tests are the line.
#
#   bats tests/image/sysext-boundary.bats
load ../helpers

stage=lib/sysext/stage.sh
boundary=lib/sysext/check-boundary.sh
manifest=hosts/server/sysext/payload.tsv
image=hosts/server/Containerfile
required=hosts/server/rootfs/usr/share/smortress/deploy-units.txt

@test "the stager refuses a manifest row without a source" {
    printf 'hosts/server/units/systemd/absent.service\t/usr/lib/systemd/system/absent.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'missing source'
}

@test "the stager installs a row at the path and mode it names" {
    local src=$BATS_TEST_TMPDIR/src
    printf '#!/bin/sh\n' >"$src"
    chmod 0755 "$src"
    printf '%s\t/usr/libexec/\n' "${src#"$PWD"/}" >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -x "$BATS_TEST_TMPDIR/out/usr/libexec/src" ]
}

@test "the boundary refuses a name the image also installs" {
    printf 'hosts/server/units/systemd/smortress-password.service\t/usr/lib/systemd/system/smortress-password.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$image"
    assert_failure
    assert_output --partial 'is in the payload and in'
}

@test "the boundary refuses a unit greenboot requires" {
    printf 'hosts/server/units/systemd/tailscaled.service\t/usr/lib/systemd/system/tailscaled.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image /dev/null \
        --boundary "$required"
    assert_failure
    assert_output --partial 'the boot path cannot ride the extension'
}

@test "the boundary accepts a name in neither" {
    printf 'hosts/server/units/systemd/smortress-fresh.service\t/usr/lib/systemd/system/smortress-fresh.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$image" \
        --boundary "$required"
    assert_success
}

@test "this host's manifest holds the boundary" {
    run "$boundary" --manifest "$manifest" --image "$image" --boundary "$required"
    assert_success
}

@test "this host's manifest stages into a /usr tree" {
    run "$stage" --host server --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -d "$BATS_TEST_TMPDIR/out/usr" ]
}
