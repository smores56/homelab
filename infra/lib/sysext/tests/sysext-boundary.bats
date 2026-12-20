#!/usr/bin/env bats
# bats file_tags=image
# The image/sysext boundary (SDLC #1234, T3b), laptop-only.
#
# Only the laptop still carries a runtime extension. The extension merges above
# the image and the updater replaces it at runtime, so a file in both is not a
# duplicate: it is the extension silently winning while the image keeps the
# /etc symlink that points at it. And a unit greenboot requires before it marks
# a boot good cannot live in the plane a deploy swaps. The manifest is what the
# payload ships; these tests are the line.
#
#   bats infra/lib/sysext/tests/sysext-boundary.bats
load ../../../../tests/helpers

stage=infra/lib/sysext/stage.sh
boundary=infra/lib/sysext/check-boundary.sh
manifest=units/laptop/state/sysext/payload.tsv
image=units/laptop/image/Containerfile

@test "the stager refuses a manifest row without a source" {
    printf 'units/laptop/state/sysext/absent.service\t/usr/lib/systemd/user/absent.service\n' \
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

# The staged layer may carry /opt from an RPM; the authored rows overlay /usr
# only, so a row cannot move a file into the /opt hierarchy.
@test "the stager refuses a manifest row under /opt" {
    printf '%s\t/opt/example/config.toml\n' units/laptop/state/sysext/usr/share/umbriel/config.toml \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'the payload holds /usr only: /opt/example/config.toml'
}

@test "the boundary refuses a name the image also installs" {
    printf 'FROM scratch\nCOPY units/server/state/systemd/user-password.service /usr/lib/systemd/system/user-password.service\n' \
        >"$BATS_TEST_TMPDIR/image"
    printf 'units/laptop/state/sysext/usr/share/umbriel/config.toml\t/usr/lib/systemd/system/user-password.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'is in the payload and in'
}

@test "the boundary refuses a unit the boot contract requires" {
    printf 'tailscaled.service\n' >"$BATS_TEST_TMPDIR/boundary"
    printf 'units/laptop/state/sysext/usr/share/umbriel/config.toml\t/usr/lib/systemd/system/tailscaled.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image /dev/null \
        --boundary "$BATS_TEST_TMPDIR/boundary"
    assert_failure
    assert_output --partial 'the boot path cannot ride the extension'
}

# A destination ending in `/` keeps the source's basename: the owner is the file
# the row installs, not the directory.
@test "the boundary reads a trailing-slash destination as its basename" {
    local src=$BATS_TEST_TMPDIR/moved.service
    printf '[Unit]\nDescription=fixture\n' >"$src"
    printf 'FROM scratch\nCOPY %s /usr/lib/systemd/system/moved.service\n' "$src" \
        >"$BATS_TEST_TMPDIR/image"
    printf '%s\t/usr/lib/systemd/system/\n' "${src#"$PWD"/}" \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'moved.service is in the payload and in'
}

# A comment explains the config the payload owns without installing it: only an
# instruction is a duplicate.
@test "the boundary reads the image's instructions, not its comments" {
    printf '# the Caddyfile is the extension\047s now\nFROM scratch\n' \
        >"$BATS_TEST_TMPDIR/image"
    printf 'units/laptop/state/sysext/usr/share/umbriel/config.toml\t/usr/share/homelab/Caddyfile\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$BATS_TEST_TMPDIR/image"
    assert_success
}

@test "the boundary accepts a name in neither" {
    printf 'units/laptop/state/sysext/usr/share/umbriel/config.toml\t/usr/lib/systemd/user/fresh.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$image"
    assert_success
}

@test "the laptop manifest holds the boundary" {
    run "$boundary" --manifest "$manifest" --image "$image"
    assert_success
}

@test "the laptop manifest stages into a /usr tree without unit lists" {
    run "$stage" --host laptop --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -d "$BATS_TEST_TMPDIR/out/usr" ]
    assert [ -f "$BATS_TEST_TMPDIR/out/usr/share/umbriel/config.toml" ]
    for list in sysext-units.txt sysext-quadlets.txt sysext-user-units.txt \
        sysext-quadlet-digests.txt; do
        refute [ -e "$BATS_TEST_TMPDIR/out/usr/share/homelab/$list" ]
    done
}

# The server and the edge have no routine runtime extension: the server image
# ships its boot contract and host files, and the edge's runtime is native
# Materia component state.
@test "the server and the edge have no runtime sysext to stage or publish" {
    for host in server edge; do
        refute [ -e "units/$host/state/sysext/payload.tsv" ]
        refute [ -e "units/$host/state/sysext/packages.txt" ]
        refute [ -e "units/$host/state/sysext/retire.list" ]
        refute [ -e "units/$host/state/sysext/zellij.env" ]
        refute [ -e ".github/workflows/publish-$host-sysext.yml" ]
        run "$stage" --host "$host" --out "$BATS_TEST_TMPDIR/$host"
        assert_failure 2
        assert_output --partial 'no payload manifest'
    done
    run test -s units/materia/state/components/gateway/MANIFEST.toml
    assert_success
    grep -qF 'Components = ["gateway"]' units/materia/state/MANIFEST.toml
}

# A Quadlet is a generated unit by another name, and the generator's output
# outranks /usr/lib. The boot contract is the only reason a Quadlet may be in the
# image, so the check asks the boundary by the generated name, not the file's
# (SDLC #1286, T4).
@test "the boundary refuses an image Quadlet that is not the boot contract" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY units/materia/state/components/agent/agent-local.container /usr/share/containers/systemd/foo.container
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'foo.service'
}

@test "the boundary allows an image Quadlet the boot contract names" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    printf 'foo.service\n' >"$BATS_TEST_TMPDIR/boundary"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY units/materia/state/components/agent/agent-local.container /usr/share/containers/systemd/foo.container
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image" --boundary "$BATS_TEST_TMPDIR/boundary"
    assert_success
}

# The shape the image already uses for units, and the one a careless revert
# would use for the Quadlets: a whole directory.
@test "the boundary refuses a directory COPY of Quadlets into the scanned path" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY units/materia/state/components/agent/ /usr/share/containers/systemd/
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'move it to a payload row'
}

# A Quadlet dropped into rootfs rides `COPY rootfs/ /` with no COPY line of its
# own, and /etc is read before /usr, so neither may carry one.
@test "the boundary refuses a Quadlet the image installs from rootfs" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    install -d "$BATS_TEST_TMPDIR/rootfs/usr/share/containers/systemd" \
        "$BATS_TEST_TMPDIR/rootfs/etc/containers/systemd"
    : >"$BATS_TEST_TMPDIR/rootfs/usr/share/containers/systemd/foo.container"
    : >"$BATS_TEST_TMPDIR/rootfs/etc/containers/systemd/bar.network"
    cat >"$BATS_TEST_TMPDIR/image" <<IMG
FROM scratch
COPY $BATS_TEST_TMPDIR/rootfs/ /
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'foo.container'
    assert_output --partial 'bar.network'
}

@test "the boundary reads a quoted destination" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY units/materia/state/components/agent/agent-local.container "/usr/share/containers/systemd/foo.container"
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'foo.service'
}

# The file name is not the unit: a payload foo.container generates foo.service,
# and a service the image installs (through a directory COPY here) is shadowed
# by /run/systemd/generator. The file-name comparison cannot see that.
@test "the boundary refuses a payload Quadlet whose generated unit the image installs" {
    printf 'units/materia/state/components/agent/agent-local.container\t/usr/share/containers/systemd/user-password.container\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY units/server/state/systemd/ /usr/lib/systemd/system/
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'user-password.service'
}
