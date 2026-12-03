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

# A comment explains the config the payload owns without installing it: the edge
# names its Caddyfile in prose about the build and keeps the file out of the
# image (SDLC #1244). Only an instruction is a duplicate.
@test "the boundary reads the image's instructions, not its comments" {
    printf '# the Caddyfile is the extension\047s now\nFROM scratch\n' \
        >"$BATS_TEST_TMPDIR/image"
    printf 'hosts/edge/rootfs/usr/share/smoresnet/Caddyfile\t/usr/share/smoresnet/Caddyfile\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$BATS_TEST_TMPDIR/image"
    assert_success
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

# `daemon-reload` makes a new unit visible and starts nothing, so the updater
# starts what the extension ships and the image enabled. The staged tree names
# those units, and a payload row is the only place the list comes from. A row is
# the name, a tab and its kind: the kind is what keeps the updater from handing a
# generated name to `systemd-analyze verify` (SDLC #1246).
@test "the stager writes the payload's units to the merged manifest" {
    local unit=$BATS_TEST_TMPDIR/unit
    printf '[Unit]\nDescription=sysext unit manifest test\n' >"$unit"
    local program=$BATS_TEST_TMPDIR/program
    printf '#!/bin/sh\n' >"$program"
    {
        printf '%s\t/usr/lib/systemd/system/zzz.timer\n' "$unit"
        printf '%s\t/usr/lib/systemd/system/aaa.service\n' "$unit"
        # A drop-in and a program are not units: neither is started by name.
        printf '%s\t/usr/lib/systemd/system/aaa.service.d/10-test.conf\n' "$unit"
        printf '%s\t/usr/libexec/program\n' "$program"
    } >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-units.txt"
    assert_output $'aaa.service\nzzz.timer'
    # The generated subset is additive: an updater that predates it must still
    # read the bare list, so the two are separate files, not a kind column.
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-quadlets.txt"
    assert_output ''
}

# A Quadlet is not a unit and nothing starts it: the generator reads the file and
# writes the unit, so that name is the one the updater has to start after a merge
# (SDLC #1241). Podman's naming is the whole rule, and a file it generates nothing
# for is not listed. Its row's kind is `quadlet`, which is how the updater knows
# the name has no unit file behind it.
@test "the stager names the unit a quadlet generates" {
    local quadlet=$BATS_TEST_TMPDIR/quadlet
    printf '[Container]\nImage=scratch\n' >"$quadlet"
    {
        printf '%s\t/usr/share/containers/systemd/work.container\n' "$quadlet"
        printf '%s\t/usr/share/containers/systemd/work.network\n' "$quadlet"
        printf '%s\t/usr/share/containers/systemd/work.volume\n' "$quadlet"
        # Not a kind podman generates a unit for.
        printf '%s\t/usr/share/containers/systemd/work.conf\n' "$quadlet"
    } >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-units.txt"
    assert_output $'work-network.service\nwork-volume.service\nwork.service'
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-quadlets.txt"
    assert_output $'work-network.service\nwork-volume.service\nwork.service'
}

# A template has no [Install] and only an instance starts it: `systemctl start
# foo@.service` refuses its own name with "missing the instance name", which the
# updater counted as a failed start and paged the boot unit for (2026-12-03,
# extension af338d0a). The file ships; the name is not something to start.
@test "the stager ships a template without naming it as a unit to start" {
    local unit=$BATS_TEST_TMPDIR/unit
    printf '[Unit]\nDescription=sysext template test\n' >"$unit"
    {
        printf '%s\t/usr/lib/systemd/system/foo@.service\n' "$unit"
        printf '%s\t/usr/lib/systemd/system/foo.timer\n' "$unit"
    } >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -f "$BATS_TEST_TMPDIR/out/usr/lib/systemd/system/foo@.service" ]
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-units.txt"
    assert_output 'foo.timer'
}

@test "an extension that ships no unit writes an empty manifest" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -f "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-units.txt" ]
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-units.txt"
    assert_output ''
    run cat "$BATS_TEST_TMPDIR/out/usr/share/smortress/sysext-quadlets.txt"
    assert_output ''
}

# The edge's Caddy runtime (SDLC #1244): the boundary holds with the config and
# the two units as rows, the image names none of them, and the staged payload
# starts exactly the two units -- the apply program is a program, not a unit --
# and carries no recovery blob.
@test "the edge's manifest holds the boundary and stages its units" {
    run "$boundary" --manifest hosts/edge/sysext/payload.tsv \
        --image hosts/edge/Containerfile
    assert_success

    run "$stage" --host edge --out "$BATS_TEST_TMPDIR/edge"
    assert_success
    run cat "$BATS_TEST_TMPDIR/edge/usr/share/smortress/sysext-units.txt"
    assert_output $'smoresnet-copyparty.service\nsmoresnet-recovery.service'
    assert [ -f "$BATS_TEST_TMPDIR/edge/usr/share/smoresnet/Caddyfile" ]
    assert [ -x "$BATS_TEST_TMPDIR/edge/usr/libexec/smoresnet-caddy-apply" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/edge/usr/share/smoresnet/recovery.secret" ]
}
