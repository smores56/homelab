#!/usr/bin/env bats
# bats file_tags=image
# A payload's files leave the image (SDLC #1239, T5).
#
# The extension merges above the image, so a name the image also installs means
# the extension silently wins while the image's /etc symlink outlives a rollback.
# The image stops shipping what the payload ships with one step that reads the
# manifest, so the Containerfile never names a pruned unit and the boundary check
# keeps its meaning: pruning is not a permission to cross the line.
#
#   bats infra/lib/sysext/tests/sysext-prune.bats
load ../../../../tests/helpers

prune=infra/lib/sysext/prune-image.sh
boundary=infra/lib/sysext/check-boundary.sh
manifest=hosts/server/sysext/payload.tsv
image=hosts/server/Containerfile
required=hosts/server/rootfs/usr/share/homelab/deploy-units.txt

@test "a manifest row removes the staged file" {
    install -d "$BATS_TEST_TMPDIR/root/usr/libexec" "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system"
    printf '#!/bin/sh\n' >"$BATS_TEST_TMPDIR/root/usr/libexec/work"
    printf '[Unit]\n' >"$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@.service"
    printf '%s\t/usr/libexec/work\n%s\t/usr/lib/systemd/system/work@.service\n' \
        hosts/server/scripts/work.sh hosts/server/units/systemd/work@.service \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_success
    assert [ ! -e "$BATS_TEST_TMPDIR/root/usr/libexec/work" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@.service" ]
}

@test "a row that names a directory keeps the source basename" {
    install -d "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system"
    printf '[Unit]\n' >"$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work.service"
    printf 'hosts/server/units/systemd/work.service\t/usr/lib/systemd/system/\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_success
    assert [ ! -e "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work.service" ]
}

# A drop-in row is one fragment in a directory the image ships whole (SDLC
# #1335). An empty `*.service.d/` left behind is a directory the next image's
# fragments would land in beside a payload-owned unit, so the row takes the
# directory with it -- but only when its file was the last content. A sibling the
# image still owns is the image's.
@test "a drop-in row removes the empty service.d directory" {
    install -d "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d"
    printf '[Service]\n' >"$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d/10-collect.conf"
    printf 'hosts/server/units/systemd/work@x.service.d/10-collect.conf\t/usr/lib/systemd/system/work@x.service.d/10-collect.conf\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_success
    assert [ ! -e "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d" ]
}

@test "a drop-in row leaves a service.d directory the image still fills" {
    install -d "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d"
    printf '[Service]\n' >"$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d/10-collect.conf"
    printf '[Service]\n' >"$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d/20-image.conf"
    printf 'hosts/server/units/systemd/work@x.service.d/10-collect.conf\t/usr/lib/systemd/system/work@x.service.d/10-collect.conf\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_success
    assert [ ! -e "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d/10-collect.conf" ]
    assert [ -e "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/work@x.service.d/20-image.conf" ]
}

@test "a row the image does not have is tolerated" {
    install -d "$BATS_TEST_TMPDIR/root/usr/libexec"
    printf 'hosts/server/scripts/absent.sh\t/usr/libexec/absent\n' >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_success
}

@test "a destination outside /usr is refused and nothing is removed" {
    install -d "$BATS_TEST_TMPDIR/root/etc"
    printf 'keep\n' >"$BATS_TEST_TMPDIR/root/etc/keep.conf"
    printf 'hosts/server/rootfs/etc/keep.conf\t/etc/keep.conf\n' >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_failure 2
    assert_output --partial 'the image holds /usr only: /etc/keep.conf'
    assert [ -e "$BATS_TEST_TMPDIR/root/etc/keep.conf" ]
}

@test "an unreadable manifest is a failure, not an empty prune" {
    run "$prune" --manifest "$BATS_TEST_TMPDIR/absent.tsv" --root "$BATS_TEST_TMPDIR"
    assert_failure 2
    assert_output --partial 'no payload manifest'
}

# Pruning is how the image stops shipping a name; it is not a decision about the
# boundary. A boot-contract unit removed here is still refused there.
@test "a pruned boot-contract unit is still refused by the boundary check" {
    install -d "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system"
    printf '[Unit]\n' >"$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/tailscaled.service"
    printf 'hosts/server/units/systemd/tailscaled.service\t/usr/lib/systemd/system/tailscaled.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$prune" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --root "$BATS_TEST_TMPDIR/root"
    assert_success
    assert [ ! -e "$BATS_TEST_TMPDIR/root/usr/lib/systemd/system/tailscaled.service" ]

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image /dev/null \
        --boundary "$required"
    assert_failure
    assert_output --partial 'the boot path cannot ride the extension'
}

@test "this host's manifest holds the boundary" {
    run "$boundary" --manifest "$manifest" --image "$image" --boundary "$required"
    assert_success
}
