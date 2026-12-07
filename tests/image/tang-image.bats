#!/usr/bin/env bats
# bats file_tags=image
# The tang image's checker, and the mutations it must refuse.
#
# hosts/tang/check.sh carries the host's static invariants: the arm64 Fedora IoT
# base, the vendored Tailscale pin, the two Tang listeners' allowlists, the LAN
# and tailnet firewalld zones, the stage-only update window, the greenboot
# assertion and the signature policy the host trusts its own updates with. The
# suite is selected through tests/tags.tsv, so the one `check` job of
# .github/workflows/ci.yml runs it on every pull request that touches the tree.
#
# A check that cannot fail for the reason it exists is worse than no check, so
# the invariants a wrong edit would break are each reverted here and the run must
# fail naming the invariant that owned it.
#
#   bats tests/image/tang-image.bats
load ../helpers

checker=hosts/tang/check.sh

# fixture <dir>: the tree the checker derives from its own location -- the host
# tree, the lib halves it renders the policy from, the tags selector and the two
# workflows -- and nothing else.
fixture() {
    local dir=$1
    mkdir -p "$dir/hosts"
    cp -a hosts/tang "$dir/hosts/tang"
    mkdir -p "$dir/lib" "$dir/scripts" "$dir/tests" "$dir/.github/workflows"
    cp -a lib/containers lib/hosts.d lib/greenboot lib/systemd "$dir/lib/"
    cp -a tests/tags.sh tests/tags.tsv "$dir/tests/"
    cp -a .github/workflows/publish-tang-image.yml .github/workflows/publish-bootc.yml "$dir/.github/workflows/"
    cp -a scripts/build-image.sh "$dir/scripts/"
}

@test "the tang checker passes on the tree" {
    run ./"$checker"
    assert_success
    assert_output --partial "0 failed"
}

# The specs: "<description>|<invariant>|<file>|<sed expression>". Each reverts one
# thing a bad edit would do, and the checker has to name the invariant.
mutations() {
    cat <<'EOF'
the base stops being Fedora IoT|the base is a Fedora IoT arm64 release tag|hosts/tang/pins.env|s#quay.io/fedora/fedora-iot:${FEDORA_VERSION}-aarch64#quay.io/fedora/fedora-bootc:${FEDORA_VERSION}#
the base stops naming its architecture|the base is a Fedora IoT arm64 release tag|hosts/tang/pins.env|s#-aarch64##g
the tarball stops being verified|the Containerfile installs tang and verifies the arm64 tarball's hash|hosts/tang/Containerfile|s#sha256sum -c -##
the socket adds a listener instead of replacing it|the socket resets ListenStream before moving Tang to 7654|hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf|/^ListenStream=$/d
the port goes back to 80|the socket resets ListenStream before moving Tang to 7654|hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf|s#ListenStream=7654#ListenStream=80#
the per-connection instance loses its acl|the socket and the per-connection instance allow loopback and both smortress addresses|hosts/tang/rootfs/etc/systemd/system/tangd@.service.d/20-allow.conf|/^IPAddressAllow=/d
the acl drops an address|the socket and the per-connection instance allow loopback and both smortress addresses|hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/20-allow.conf|s# 10.0.0.135/32##
the lan zone opens tang to everyone|the LAN zone opens 7654 to the two smortress addresses and ssh to the LAN|hosts/tang/rootfs/etc/firewalld/zones/lan.xml|s#<source address="10.0.0.125/32"/>#<source address="10.0.0.0/24"/>#
the tailnet zone publishes tang|the tailnet zone is ssh only and is the only interface anyone declares|hosts/tang/rootfs/etc/firewalld/zones/tailscale.xml|s#<service name="ssh"/>#<service name="ssh"/><port port="7654" protocol="tcp"/>#
the join advertises a tag|the join renders smorespi, the operator's key and the enrollment marker|lib/hosts.d/tang.env|s#^TS_TAGS=$#TS_TAGS=tag:vps#
the bind unit stops waiting for the join|the bind unit runs the helper for the tailscale zone after the join|lib/systemd/units/firewall-tailscale.service.in|s#tailscale-up.service$#tailscaled.service#
the update unit applies what it staged|the update unit only stages a deployment|lib/hosts.d/tang.env|s#^PLANE_UPGRADE_ARGS=""#PLANE_UPGRADE_ARGS=" --apply"#
the vendor updater stops being masked|the update unit only stages a deployment|hosts/tang/Containerfile|s#systemctl mask bootc-fetch-apply-updates.timer ##
a token lands in the tree|no private key or token in the tree|hosts/tang/rootfs/etc/ssh/sshd_config.d/10-hardening.conf|a # tskey-abc
the greenboot check stops reading the advert|greenboot passes an empty key directory and checks the advert once keys exist|lib/greenboot/assertions.d/tang/10-health.sh|s#tang-show-keys 7654#true#
the greenboot runner stops shipping|the Containerfile installs the greenboot runner at /etc/greenboot/check/required.d/10-health.sh|hosts/tang/Containerfile|s#/etc/greenboot/check/required.d/10-health.sh#/etc/greenboot/assertions.d/10-health.sh#
the policy table names another key|the host rejects by default and trusts only the platform repository under the tang key|lib/containers/policy.d/tang.json|s#/etc/pki/containers/homelab.pub#/etc/pki/containers/other.pub#
EOF
}

@test "the tang checker refuses every reverted invariant" {
    local dir=$BATS_TEST_TMPDIR/fixture description invariant file expr out
    while IFS='|' read -r description invariant file expr; do
        rm -rf "$dir"
        fixture "$dir"
        sed -i "$expr" "$dir/$file"
        if out=$(cd "$dir" && ./hosts/tang/check.sh 2>&1); then
            printf 'mutation not refused: %s\n%s\n' "$description" "$out" >&2
            return 1
        fi
        if ! grep -qF "FAIL $invariant" <<<"$out"; then
            printf 'mutation refused by the wrong invariant: %s\n%s\n' "$description" "$out" >&2
            return 1
        fi
    done < <(mutations)
}

@test "the checker is selected by the tags table for the tang tree" {
    run sh tests/tags.sh hosts/tang/Containerfile
    assert_success
    assert_output --partial "tests/image/tang-image.bats"
    run sh tests/tags.sh hosts/tang/pins.env
    assert_success
    assert_output --partial "tests/image/tang-image.bats"
}

@test "the build script knows the tang host and its arm64 base" {
    run grep -c 'tang) pins_file=$repo/hosts/$host/pins.env ;;' scripts/build-image.sh
    assert_output "1"
    run grep -q 'platform=linux/arm64' scripts/build-image.sh
    assert_success
    run grep -q -- '--platform "$platform"' scripts/build-image.sh
    assert_success
    run grep -q 'fedora-iot:\[0-9\]+-aarch64' scripts/build-image.sh
    assert_success
}
