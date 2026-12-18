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
#   bats infra/lib/sysext/tests/sysext-boundary.bats
load ../../../../tests/helpers

stage=infra/lib/sysext/stage.sh
boundary=infra/lib/sysext/check-boundary.sh
manifest=hosts/server/sysext/payload.tsv
image=hosts/server/Containerfile
required=hosts/server/rootfs/usr/share/homelab/deploy-units.txt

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

# The staged layer may carry /opt from an RPM; the authored rows overlay /usr
# only, so a row cannot move a file into the /opt hierarchy.
@test "the stager refuses a manifest row under /opt" {
    printf '%s\t/opt/example/config.toml\n' hosts/laptop/sysext/usr/share/umbriel/config.toml \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'the payload holds /usr only: /opt/example/config.toml'
}

@test "the boundary refuses a name the image also installs" {
    printf 'hosts/server/units/systemd/user-password.service\t/usr/lib/systemd/system/user-password.service\n' \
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

# SDLC #1335, T4: every unit under the host's units/systemd is the image's or the
# payload's, exactly once. The host directory is read from the manifest path, so a
# temp host is the whole fixture.
unit_host() { # <name>: a host whose list and manifest agree
    local host=$BATS_TEST_TMPDIR/$1
    install -d "$host/sysext" "$host/units/systemd"
    : >"$host/units/systemd/boot.service"
    : >"$host/units/systemd/moved.service"
    # A line is the unit, then `#` and the reason.
    printf 'boot.service\t# the image ships it\n' >"$host/boot-units.list"
    printf 'hosts/fixture/moved.service\t/usr/lib/systemd/system/moved.service\n' \
        >"$host/sysext/payload.tsv"
    printf 'FROM scratch\n' >"$BATS_TEST_TMPDIR/$1.image"
    printf '%s\n' "$host"
}

@test "the boundary accepts a host whose units are each classified once" {
    host=$(unit_host accepted)
    run "$boundary" --manifest "$host/sysext/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/accepted.image"
    assert_success
}

@test "the boundary refuses a unit in neither file" {
    host=$(unit_host neither)
    : >"$host/units/systemd/orphan.service"
    run "$boundary" --manifest "$host/sysext/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/neither.image"
    assert_failure
    assert_output --partial 'orphan.service is neither'
}

# A destination ending in `/` keeps the source's basename, as prune-image.sh
# resolves it: the owner is the file the row installs, not the directory.
@test "the boundary reads a trailing-slash destination as its basename" {
    host=$(unit_host slashed)
    printf 'hosts/fixture/moved.service\t/usr/lib/systemd/system/\n' \
        >"$host/sysext/payload.tsv"
    run "$boundary" --manifest "$host/sysext/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/slashed.image"
    assert_success
}

@test "the boundary refuses a unit in both files" {
    host=$(unit_host both)
    printf 'hosts/fixture/boot.service\t/usr/lib/systemd/system/boot.service\n' \
        >>"$host/sysext/payload.tsv"
    run "$boundary" --manifest "$host/sysext/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/both.image"
    assert_failure
    assert_output --partial 'boot.service is in'
}

# SDLC #1335, §4: a retired name is a link the host still carries for a unit no
# artifact ships; a name that comes back is a rename that did not finish.
@test "the boundary refuses a retired name the tree still ships" {
    host=$(unit_host retired)
    printf 'boot.service\t2026-12-04\n' >"$host/sysext/retire.list"
    run "$boundary" --manifest "$host/sysext/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/retired.image"
    assert_failure
    assert_output --partial 'boot.service is retired and still shipped'
}

@test "the boundary refuses an allowlist line no unit backs" {
    host=$(unit_host stale)
    printf 'gone.service\t# moved last release\n' >>"$host/boot-units.list"
    run "$boundary" --manifest "$host/sysext/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/stale.image"
    assert_failure
    assert_output --partial 'gone.service, which the host does not ship'
}

# A comment explains the config the payload owns without installing it: only an
# instruction is a duplicate.
@test "the boundary reads the image's instructions, not its comments" {
    printf '# the Caddyfile is the extension\047s now\nFROM scratch\n' \
        >"$BATS_TEST_TMPDIR/image"
    printf 'hosts/fixture/Caddyfile\t/usr/share/homelab/Caddyfile\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$BATS_TEST_TMPDIR/image"
    assert_success
}

@test "the boundary accepts a name in neither" {
    printf 'hosts/server/units/systemd/fresh.service\t/usr/lib/systemd/system/fresh.service\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --image "$image" \
        --boundary "$required"
    assert_success
}

@test "this host's manifest holds the boundary" {
    run "$boundary" --manifest "$manifest" --image "$image" --boundary "$required"
    assert_success
}

@test "the laptop manifest holds the boundary" {
    run "$boundary" --manifest hosts/laptop/sysext/payload.tsv \
        --image hosts/laptop/Containerfile
    assert_success
}

@test "this host's manifest stages into a /usr tree" {
    run "$stage" --host server --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -d "$BATS_TEST_TMPDIR/out/usr" ]
    # The collector timer now belongs to the agent Materia component, not the
    # extension payload: the staged list must not name it.
    refute grep -qxF 'agent-collect-sync.timer' \
        "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt"
    grep -qF 'Service = "agent-collect-sync.timer"' \
        apps/materia/components/agent/MANIFEST.toml
}

# A unit the image enables enters the multi-user transaction, which PID 1 builds
# before the extension merges. A Requires= on a unit only the extension ships
# therefore drops the job before it starts: the unit ends inactive and not
# failed, so nothing pages (2026-12-09, boots fe690ff0 and 835ccdd1). The rule
# that keeps it from coming back: an image unit requires image units, and a unit
# that needs a payload unit rides the extension too, where the post-merge start
# pass starts both in one transaction after the merge put the requirement on
# disk. The wants link is what makes `is-enabled` true for that pass, so the
# proxy's start path is asserted with the list it appears in.
boot_names() { # <list>: every unit name, without its `#` reason
    awk '{ sub(/#.*/, ""); gsub(/[[:space:]]+$/, ""); if ($0 != "") print }' "$1"
}

requires_of() { # <unit file>: every Requires= name, continuations joined
    awk '
        /^[[:space:]]*#/ { next }
        {
            line = $0
            sub(/[[:space:]]+$/, "", line)
            if (line ~ /\\$/) { sub(/\\$/, "", line); buf = buf line " "; next }
            buf = buf line
            if (buf ~ /^[[:space:]]*Requires[[:space:]]*=/) {
                sub(/^[^=]*=/, "", buf)
                n = split(buf, names, /[[:space:]]+/)
                for (i = 1; i <= n; i++) if (names[i] != "") print names[i]
            }
            buf = ""
        }' "$1"
}

@test "every unit the image enables can satisfy its Requires= after the merge" {
    run "$stage" --host server --out "$BATS_TEST_TMPDIR/out"
    assert_success
    local staged=$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt
    local list=hosts/server/boot-units.list offenders='' unit dep
    while IFS= read -r unit; do
        while IFS= read -r dep; do
            [[ -n $dep ]] || continue
            # A requirement the image ships is there before the transaction.
            if grep -qxF -- "$dep" <(boot_names "$list"); then
                continue
            fi
            # A requirement no artifact ships is systemd's business, not this one.
            if ! grep -qxF -- "$dep" "$staged"; then
                continue
            fi
            # The requirement is payload-only: the requiring unit must ride the
            # extension too, or its start job has nothing to resolve against.
            if ! grep -qxF -- "$unit" "$staged"; then
                offenders+="$unit Requires=$dep, which only the extension ships, and the post-merge start pass does not name $unit"$'\n'
            fi
        done < <(requires_of "hosts/server/units/systemd/$unit")
    done < <(boot_names "$list")
    if [[ -n $offenders ]]; then
        printf '%s' "$offenders" >&2
        fail "an image-enabled unit cannot start before the merge"
    fi
    if [[ -n $offenders ]]; then
        printf '%s' "$offenders" >&2
        fail "an image-enabled unit cannot start before the merge"
    fi
    # The Syncthing proxy and host check are Materia-owned components now: the
    # manifest starts and enables them, and the image neither ships nor enables
    # either unit.
    if grep -qxF 'syncthing-gui-proxy.service' "$staged"; then
        fail "the proxy is still staged as a payload unit"
    fi
    if grep -qxF 'syncthing-hostcheck.service' "$staged"; then
        fail "the host check is still staged as a payload unit"
    fi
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
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt"
    assert_output $'aaa.service\nzzz.timer'
    # The generated subset is additive: an updater that predates it must still
    # read the bare list, so the two are separate files, not a kind column.
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlets.txt"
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
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt"
    assert_output $'work-network.service\nwork-volume.service\nwork.service'
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlets.txt"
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
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt"
    assert_output 'foo.timer'
}

@test "an extension that ships no unit writes an empty manifest" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"

    run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -f "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt" ]
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt"
    assert_output ''
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlets.txt"
    assert_output ''
}

# The edge's runtime is generated Materia component state now (apps/gateway,
# apps/materia), not a sysext: no payload manifest, no publish caller and no
# staging entry point. A regression that reintroduces one fails here.
@test "the edge has no runtime sysext to stage or publish" {
    run test -e hosts/edge/sysext/payload.tsv
    assert_failure
    run test -e .github/workflows/publish-edge-sysext.yml
    assert_failure
    run "$stage" --host edge --out "$BATS_TEST_TMPDIR/edge"
    assert_failure 2
    assert_output --partial 'no payload manifest'
    run test -s apps/materia/components/gateway/MANIFEST.toml
    assert_success
    grep -qF 'Components = ["gateway"]' apps/materia/MANIFEST.toml
}

# A Quadlet is a generated unit by another name, and the generator's output
# outranks /usr/lib. The boot contract is the only reason a Quadlet may be in the
# image, so the check asks the boundary by the generated name, not the file's
# (SDLC #1286, T4).
@test "the boundary refuses an image Quadlet that is not the boot contract" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY hosts/server/units/quadlet/pattern.container /usr/share/containers/systemd/foo.container
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image" --boundary "$required"
    assert_failure
    assert_output --partial 'foo.service'
}

@test "the boundary allows an image Quadlet the boot contract names" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    printf 'foo.service\n' >"$BATS_TEST_TMPDIR/boundary"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY hosts/server/units/quadlet/pattern.container /usr/share/containers/systemd/foo.container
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
COPY hosts/server/units/quadlet/ /usr/share/containers/systemd/
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image" --boundary "$required"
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
        --image "$BATS_TEST_TMPDIR/image" --boundary "$required"
    assert_failure
    assert_output --partial 'foo.container'
    assert_output --partial 'bar.network'
}

@test "the boundary reads a quoted destination" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY hosts/server/units/quadlet/pattern.container "/usr/share/containers/systemd/foo.container"
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image" --boundary "$required"
    assert_failure
    assert_output --partial 'foo.service'
}

# The file name is not the unit: a payload foo.container generates foo.service,
# and a service the image installs (through a directory COPY here) is shadowed
# by /run/systemd/generator. The file-name comparison cannot see that.
@test "the boundary refuses a payload Quadlet whose generated unit the image installs" {
    printf 'hosts/server/units/quadlet/pattern.container\t/usr/share/containers/systemd/user-password.container\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"
    cat >"$BATS_TEST_TMPDIR/image" <<'IMG'
FROM scratch
COPY hosts/server/units/systemd/ /usr/lib/systemd/system/
IMG
    run "$boundary" --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --image "$BATS_TEST_TMPDIR/image"
    assert_failure
    assert_output --partial 'user-password.service'
}

# The podman naming rule has three copies (the stager, the updater, this check).
# This pins the two that read a manifest against each other over every kind.
@test "the boundary and the stager agree on the unit a Quadlet generates" {
    local ext staged
    install -d "$BATS_TEST_TMPDIR/authored"
    : >"$BATS_TEST_TMPDIR/empty.tsv"
    for ext in container network volume build image kube pod; do
        printf '[x]\n' >"$BATS_TEST_TMPDIR/authored/work.$ext"
        printf '%s\t/usr/share/containers/systemd/work.%s\n' \
            "$BATS_TEST_TMPDIR/authored/work.$ext" "$ext" >"$BATS_TEST_TMPDIR/payload.tsv"
        run "$stage" --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$BATS_TEST_TMPDIR/staged-$ext"
        assert_success
        staged=$(cat "$BATS_TEST_TMPDIR/staged-$ext/usr/share/homelab/sysext-quadlets.txt")

        printf 'FROM scratch\nCOPY %s /usr/share/containers/systemd/work.%s\n' \
            "$BATS_TEST_TMPDIR/authored/work.$ext" "$ext" >"$BATS_TEST_TMPDIR/image-$ext"
        run "$boundary" --manifest "$BATS_TEST_TMPDIR/empty.tsv" --image "$BATS_TEST_TMPDIR/image-$ext"
        assert_failure
        assert_output --partial "($staged)"
    done
}
