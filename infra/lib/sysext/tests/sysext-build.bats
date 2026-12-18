#!/usr/bin/env bats
# bats file_tags=image
# The shared sysext recipe (T2): one /usr payload plus the host's release file
# becomes a signed DDI.
#
# The build half needs systemd-repart and mkfs.erofs, so it skips where
# erofs-utils is absent (the local workstation); CI installs it. The host merge
# itself was proven in T1 and is re-run for the first caller in T3.
#
#   bats infra/lib/sysext/tests/sysext-build.bats
load ../../../../tests/helpers

build=infra/lib/sysext/build.sh

@test "the recipe refuses an unknown host" {
    run "$build" --host nope --source . --out "$BATS_TEST_TMPDIR" \
        --key /dev/null --cert /dev/null \
        --release-image quay.io/fedora/fedora-bootc:45
    assert_failure 2
    assert_output --partial 'unknown host'
}

@test "the recipe refuses a source that is not a /usr tree" {
    run "$build" --host server --source "$BATS_TEST_TMPDIR" \
        --out "$BATS_TEST_TMPDIR" --key /dev/null --cert /dev/null \
        --release-image quay.io/fedora/fedora-bootc:45
    assert_failure 2
    assert_output --partial 'not a /usr tree'
}

@test "the recipe refuses a release image with no numeric tag" {
    install -d "$BATS_TEST_TMPDIR/src/usr" "$BATS_TEST_TMPDIR/pair"
    printf 'x\n' >"$BATS_TEST_TMPDIR/pair/key.pem"
    printf 'x\n' >"$BATS_TEST_TMPDIR/pair/cert.pem"
    run "$build" --host server --source "$BATS_TEST_TMPDIR/src" \
        --out "$BATS_TEST_TMPDIR" --key "$BATS_TEST_TMPDIR/pair/key.pem" \
        --cert "$BATS_TEST_TMPDIR/pair/cert.pem" \
        --release-image quay.io/fedora/fedora-bootc:latest
    assert_failure 2
    assert_output --partial 'no numeric release tag'
}

@test "the recipe requires the release image" {
    run "$build" --host server --source "$BATS_TEST_TMPDIR" \
        --out "$BATS_TEST_TMPDIR" --key /dev/null --cert /dev/null
    assert_failure 2
    assert_output --partial 'usage:'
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
        --key "$key" --cert "$cert" \
        --release-image quay.io/fedora/fedora-bootc:45
    assert_success
    local raw=$BATS_TEST_TMPDIR/out/server.sysext.raw
    assert [ -s "$raw" ]
    run sfdisk -d "$raw"
    assert_success
    assert_output --partial 'verity-sig'
    # The release file is the release image's tag, not a host fact: the DDI is
    # a GPT disk and section 1 is the erofs payload the merge reads.
    local start
    start=$(sfdisk -d "$raw" |
        awk -F'start=[ ]*' '/start=/{split($2, a, ","); print a[1]; exit}')
    run dump.erofs --offset=$((start * 512)) \
        --path=/usr/lib/extension-release.d/extension-release.server "$raw"
    assert_success
    assert_output --partial 'ID=fedora'
    assert_output --partial 'VERSION_ID=45'
}

# systemd checks a sysext signature in userspace: the kernel keyring holds no
# certificate for a runtime extension, and the validator enumerates only `*.crt`
# and verifies the root hash as the HEX string the record carries, not the raw
# digest, with the certificate as the only signer (SDLC #1344). A DDI whose
# signature does not answer that exact call is a plane the merge refuses, so the
# recipe's output is held to it here rather than at a merge on a host.
@test "the built extension's signature answers systemd's userspace check" {
    command -v mkfs.erofs >/dev/null ||
        skip "mkfs.erofs (erofs-utils) is absent; CI installs it"
    { command -v systemd-repart >/dev/null ||
        [[ -x /usr/lib/systemd/systemd-repart ]]; } ||
        skip "systemd-repart is absent; CI installs systemd"
    command -v openssl >/dev/null || skip "openssl is absent"

    local src=$BATS_TEST_TMPDIR/src key=$BATS_TEST_TMPDIR/key.pem \
        cert=$BATS_TEST_TMPDIR/cert.pem other=$BATS_TEST_TMPDIR/other.pem
    install -d "$src/usr/lib/systemd/system"
    printf '%s\n' '[Unit]' 'Description=sysext signature test' '' \
        '[Service]' 'Type=oneshot' 'ExecStart=/bin/true' '' \
        '[Install]' 'WantedBy=multi-user.target' \
        >"$src/usr/lib/systemd/system/sysext-test.service"
    openssl req -x509 -newkey rsa:2048 -keyout "$key" -out "$cert" \
        -days 1 -nodes -subj '/CN=sysext-signature-test' >/dev/null 2>&1
    openssl req -x509 -newkey rsa:2048 -keyout "$BATS_TEST_TMPDIR/other.key" \
        -out "$other" -days 1 -nodes -subj '/CN=another-key' >/dev/null 2>&1
    run "$build" --host server --source "$src" --out "$BATS_TEST_TMPDIR/out" \
        --key "$key" --cert "$cert" \
        --release-image quay.io/fedora/fedora-bootc:45
    assert_success
    local raw=$BATS_TEST_TMPDIR/out/server.sysext.raw

    # The record the merge reads, out of the signature partition.
    local start size
    read -r start size < <(sfdisk -d "$raw" |
        awk -F'[=, ]+' '$0 ~ /verity-sig/ { for (i = 1; i <= NF; i++) {
            if ($i == "start") s = $(i + 1)
            if ($i == "size") n = $(i + 1) } } END { print s, n }')
    assert [ -n "$start" ]
    assert [ -n "$size" ]
    dd if="$raw" of="$BATS_TEST_TMPDIR/sig.json" bs=512 skip="$start" \
        count="$size" status=none
    python3 - "$BATS_TEST_TMPDIR/sig.json" "$BATS_TEST_TMPDIR/sig.der" \
        "$BATS_TEST_TMPDIR/root.hex" "$BATS_TEST_TMPDIR/fingerprint" <<'PY'
import base64, json, sys
record, der, root, fingerprint = sys.argv[1:5]
doc = json.loads(open(record, 'rb').read().rstrip(b'\0').decode())
open(der, 'wb').write(base64.b64decode(doc['signature']))
open(root, 'w').write(doc['rootHash'])
open(fingerprint, 'w').write(doc['certificateFingerprint'])
PY

    # The record names the certificate the images install as the anchor.
    assert_equal "$(openssl x509 -in "$cert" -outform der |
        openssl dgst -sha256 -r | cut -d' ' -f1)" \
        "$(cat "$BATS_TEST_TMPDIR/fingerprint")"
    # The exact call: hex root hash as content, the anchor as the only signer.
    run openssl cms -verify -inform DER -in "$BATS_TEST_TMPDIR/sig.der" \
        -content "$BATS_TEST_TMPDIR/root.hex" -binary -nointern \
        -certfile "$cert" -noverify -out /dev/null
    assert_success
    # A different key is refused, which is what the merge policy turns fatal.
    run openssl cms -verify -inform DER -in "$BATS_TEST_TMPDIR/sig.der" \
        -content "$BATS_TEST_TMPDIR/root.hex" -binary -nointern \
        -certfile "$other" -noverify -out /dev/null
    assert_failure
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
    run infra/lib/sysext/stage.sh --manifest "$manifest" --out "$out"
    assert_success
    assert_equal "$(cat "$out/usr/share/umbriel/config.toml")" 'the repository fallback'
}

# The RPM layer's /opt tree is the stager's to keep: rows only overlay /usr, so
# the app hierarchy arrives with the modes and symlinks the package carried. The
# fixture binary is setuid to match the mode 1Password's sandbox needs.
@test "the stager keeps a staged /opt tree and its modes and symlinks" {
    local out=$BATS_TEST_TMPDIR/payload
    local authored=$BATS_TEST_TMPDIR/config.toml
    install -d "$out/opt/example/bin" "$out/usr/share/umbriel"
    printf '#!/bin/sh\n' >"$out/opt/example/bin/example"
    chmod 4755 "$out/opt/example/bin/example"
    ln -s example "$out/opt/example/bin/example-link"
    printf 'upstream default\n' >"$out/usr/share/umbriel/config.toml"
    printf 'the repository fallback\n' >"$authored"
    printf '%s\t/usr/share/umbriel/config.toml\n' "$authored" \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$out"
    assert_success
    assert_equal "$(cat "$out/usr/share/umbriel/config.toml")" 'the repository fallback'
    assert [ -x "$out/opt/example/bin/example" ]
    assert_equal "$(stat -c %a "$out/opt/example/bin/example")" 4755
    assert [ -L "$out/opt/example/bin/example-link" ]
    assert_equal "$(readlink "$out/opt/example/bin/example-link")" example
}

# The fixture proves /opt rides the whole toolchain: rpm-payload.sh extracts a
# package's /opt/example tree (modes and symlinks intact, /etc, /var and /run
# dropped), stage.sh layers a /usr row over it, and build.sh packs both trees
# into the signed DDI with the labels and modes the merge will see.
@test "a fixture RPM's /opt tree survives extraction, staging and the signed DDI" {
    command -v mkfs.erofs >/dev/null ||
        skip "mkfs.erofs (erofs-utils) is absent; CI installs it"
    { command -v systemd-repart >/dev/null ||
        [[ -x /usr/lib/systemd/systemd-repart ]]; } ||
        skip "systemd-repart is absent; CI installs systemd"
    command -v fsck.erofs >/dev/null || skip "fsck.erofs (erofs-utils) is absent"
    command -v sfdisk >/dev/null || skip "sfdisk (util-linux) is absent"

    local root=$BATS_TEST_TMPDIR/rpm-root
    install -d "$root/usr/share/example" "$root/opt/example/bin" \
        "$root/opt/example/share" "$root/etc/example" \
        "$root/var/lib/example" "$root/run/example"
    printf '#!/bin/sh\n' >"$root/opt/example/bin/example"
    chmod 4755 "$root/opt/example/bin/example"
    ln -s example "$root/opt/example/bin/example-link"
    printf 'data\n' >"$root/opt/example/share/data"
    chmod 0640 "$root/opt/example/share/data"
    printf 'upstream\n' >"$root/usr/share/example/config.toml"
    printf 'shadow\n' >"$root/etc/example/app.conf"
    printf 'state\n' >"$root/var/lib/example/state"
    printf 'socket\n' >"$root/run/example/sock"
    (cd "$root" && find . -print0 | cpio --null -o -H newc --quiet) \
        >"$BATS_TEST_TMPDIR/pkg.cpio"

    local stub=$BATS_TEST_TMPDIR/bin
    install -d "$stub"
    cat >"$stub/rpm2cpio" <<EOF
#!/bin/sh
cat "$BATS_TEST_TMPDIR/pkg.cpio"
EOF
    cat >"$stub/rpmkeys" <<'EOF'
#!/bin/sh
printf 'digests signatures OK\n'
EOF
    chmod +x "$stub"/*
    PATH=$stub:$PATH
    local rpm=$BATS_TEST_TMPDIR/pkg.rpm
    printf 'fixture rpm bytes\n' >"$rpm"
    local sha
    sha=$(sha256sum "$rpm" | cut -d' ' -f1)
    local payload=$BATS_TEST_TMPDIR/payload

    run infra/lib/sysext/rpm-payload.sh --rpm "$rpm" --sha256 "$sha" --out "$payload"
    assert_success
    assert_equal "$(stat -c %a "$payload/opt/example/bin/example")" 4755
    assert [ -L "$payload/opt/example/bin/example-link" ]
    assert [ ! -e "$payload/etc/example/app.conf" ]
    assert [ ! -e "$payload/var/lib/example/state" ]
    assert [ ! -e "$payload/run/example/sock" ]

    local authored=$BATS_TEST_TMPDIR/config.toml
    printf 'the repository fallback\n' >"$authored"
    printf '%s\t/usr/share/example/config.toml\n' "$authored" \
        >"$BATS_TEST_TMPDIR/payload.tsv"
    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$payload"
    assert_success
    assert_equal "$(cat "$payload/usr/share/example/config.toml")" 'the repository fallback'
    assert_equal "$(stat -c %a "$payload/opt/example/bin/example")" 4755
    assert [ -L "$payload/opt/example/bin/example-link" ]

    cat >"$BATS_TEST_TMPDIR/fc" <<'EOF'
/usr(/.*)?	system_u:object_r:usr_t:s0
/opt(/.*)?	system_u:object_r:usr_t:s0
EOF
    local key=$BATS_TEST_TMPDIR/key.pem cert=$BATS_TEST_TMPDIR/cert.pem
    openssl req -x509 -newkey rsa:2048 -keyout "$key" -out "$cert" \
        -days 1 -nodes -subj '/CN=sysext-opt-fixture' >/dev/null 2>&1
    run "$build" --host server --source "$payload" --out "$BATS_TEST_TMPDIR/out" \
        --key "$key" --cert "$cert" --file-contexts "$BATS_TEST_TMPDIR/fc" \
        --release-image quay.io/fedora/fedora-bootc:45
    assert_success

    local raw=$BATS_TEST_TMPDIR/out/server.sysext.raw start
    start=$(sfdisk -d "$raw" |
        awk -F'start=[ ]*' '/start=/{split($2, a, ","); print a[1]; exit}')
    run dump.erofs --offset=$((start * 512)) \
        --path=/opt/example/bin/example "$raw"
    assert_success
    assert_output --partial 'regular file'
    assert_output --partial 'Access: 0755'
    run dump.erofs --offset=$((start * 512)) \
        --path=/opt/example/bin/example-link "$raw"
    assert_success
    assert_output --partial 'symlink file'

    local extract=$BATS_TEST_TMPDIR/extract
    install -d "$extract"
    run fsck.erofs --offset=$((start * 512)) --extract="$extract" \
        --preserve-perms --no-xattrs "$raw"
    assert_success
    assert [ -f "$extract/opt/example/bin/example" ]
    assert_equal "$(stat -c %a "$extract/opt/example/bin/example")" 4755
    assert [ -L "$extract/opt/example/bin/example-link" ]
    assert_equal "$(readlink "$extract/opt/example/bin/example-link")" example
    assert_equal "$(stat -c %a "$extract/opt/example/share/data")" 640
    assert_equal "$(cat "$extract/usr/share/example/config.toml")" 'the repository fallback'
    assert [ ! -e "$extract/etc/example/app.conf" ]
}

# The publish compares this digest beside the pair, so it has to be stable (the
# same tree answers the same thing) and per host (one host's row is not another's
# input). SDLC #1265.
@test "the payload inputs digest is stable and per host" {
    local first
    first=$(infra/lib/sysext/payload-inputs.sh --host laptop)
    [[ $first =~ ^[0-9a-f]{64}$ ]]
    assert_equal "$(infra/lib/sysext/payload-inputs.sh --host laptop)" "$first"
    [ "$first" != "$(infra/lib/sysext/payload-inputs.sh --host server)" ] ||
        fail "two hosts answered one digest"
    run infra/lib/sysext/payload-inputs.sh --host tang
    assert_failure 2
}
# A changed Quadlet must restart exactly the units whose files changed, so the
# staged tree carries a digest per Quadlet row (path and sha256) beside the two
# unit lists. It is the release's baseline: the updater compares the installed
# copy against it after a merge (SDLC #1286, T1).
@test "the stager writes a digest for every quadlet row" {
    local container=$BATS_TEST_TMPDIR/work.container
    local network=$BATS_TEST_TMPDIR/work.network
    printf '[Container]\nImage=scratch\n' >"$container"
    printf '[Network]\nNetworkName=work\n' >"$network"
    {
        printf '%s\t/usr/share/containers/systemd/work.network\n' "$network"
        printf '%s\t/usr/share/containers/systemd/work.container\n' "$container"
    } >"$BATS_TEST_TMPDIR/payload.tsv"
    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_success
    local csum nsum
    csum=$(sha256sum "$container" | cut -d' ' -f1)
    nsum=$(sha256sum "$network" | cut -d' ' -f1)
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlet-digests.txt"
    assert_output "$(printf '/usr/share/containers/systemd/work.container\t%s\n/usr/share/containers/systemd/work.network\t%s' "$csum" "$nsum")"
}

# Two rows for one path would file two hashes for one file; the diff would depend
# on the sort order, so the stager refuses the manifest instead.
@test "the stager refuses two rows for one quadlet path" {
    local first=$BATS_TEST_TMPDIR/first.container
    local second=$BATS_TEST_TMPDIR/second.container
    printf '[Container]\nImage=scratch\n' >"$first"
    printf '[Container]\nImage=other\n' >"$second"
    {
        printf '%s\t/usr/share/containers/systemd/work.container\n' "$first"
        printf '%s\t/usr/share/containers/systemd/work.container\n' "$second"
    } >"$BATS_TEST_TMPDIR/payload.tsv"

    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'duplicate payload row'
}

# A tab in the destination would split one path into two fields for a reader of
# the digest, which would then hash a different file. The reader's exact arity
# refuses the row -- the tab is a third field -- so the stager never sees it.
@test "the stager refuses a destination with a tab" {
    printf 'hosts/server/units/quadlet/a.container\t/usr/share/containers/systemd/a.container\tb.container\n' \
        >"$BATS_TEST_TMPDIR/payload.tsv"

    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'malformed manifest'
    assert_output --partial '3 fields, expected 2'
}

# A row the generator turns into no unit has nothing to restart, so it is not in
# the digest even though it sits in the Quadlet directory.
@test "the quadlet digest carries only rows the generator turns into units" {
    local file=$BATS_TEST_TMPDIR/work.conf
    printf '[Container]\nImage=scratch\n' >"$file"
    printf '%s\t/usr/share/containers/systemd/work.conf\n' "$file" \
        >"$BATS_TEST_TMPDIR/payload.tsv"
    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_success
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlet-digests.txt"
    assert_output ''
}

# The digest is replaced atomically: a reader after an interrupted merge sees the
# previous manifest, never a truncated one.
@test "the quadlet digest is replaced, not truncated in place" {
    local quadlet=$BATS_TEST_TMPDIR/work.container
    printf '[Container]\nImage=scratch\n' >"$quadlet"
    printf '%s\t/usr/share/containers/systemd/work.container\n' "$quadlet" \
        >"$BATS_TEST_TMPDIR/payload.tsv"
    local digests=$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlet-digests.txt
    install -d "$(dirname "$digests")"
    printf 'stale\n' >"$digests"
    local before
    before=$(stat -c %i "$digests")

    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_success
    [[ $(stat -c %i "$digests") != "$before" ]] || fail "the digest was rewritten in place"
    run head -n1 "$digests"
    assert_output --regexp '^/usr/share/containers/systemd/work\.container	[0-9a-f]{64}$'
}

# A host with no Quadlet rows still ships the file, so the updater reads an empty
# baseline rather than a missing one.
@test "an extension with no quadlet row writes an empty quadlet digest" {
    : >"$BATS_TEST_TMPDIR/payload.tsv"
    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_success
    local digests=$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-quadlet-digests.txt
    assert [ -f "$digests" ]
    assert_equal "$(wc -c <"$digests")" 0
}

# The terminal is another repository's release, staged before the rows. The host
# config is the pin and the asset; --check is what a pull request can run, and
# the fetch verifies the release's own checksum before installing.
zellij_payload=infra/lib/sysext/zellij-payload.sh

@test "each host's zellij release config is valid" {
    local host
    for host in server laptop; do
        run "$zellij_payload" --config "hosts/$host/sysext/zellij.env" \
            --payload "$BATS_TEST_TMPDIR" --check
        assert_success
    done
}

@test "the zellij stager refuses a tag no release minted" {
    sed 's/^ZELLIJ_TAG=.*/ZELLIJ_TAG=not-a-release/' \
        hosts/server/sysext/zellij.env >"$BATS_TEST_TMPDIR/zellij.env"
    run "$zellij_payload" --config "$BATS_TEST_TMPDIR/zellij.env" \
        --payload "$BATS_TEST_TMPDIR" --check
    assert_failure 2
    assert_output --partial 'not a Zellij release tag'
}

@test "the zellij stager verifies the checksum and installs the binary" {
    local base=$BATS_TEST_TMPDIR/release asset=zellij-x86_64-unknown-linux-musl
    install -d "$base" "$BATS_TEST_TMPDIR/payload"
    printf '#!/bin/sh\n' >"$BATS_TEST_TMPDIR/zellij"
    tar -czf "$base/$asset.tar.gz" -C "$BATS_TEST_TMPDIR" zellij
    (cd "$base" && sha256sum "$asset.tar.gz" >"$asset.sha256sum")

    run "$zellij_payload" --config hosts/server/sysext/zellij.env \
        --payload "$BATS_TEST_TMPDIR/payload" --base "file://$base"
    assert_success
    assert [ -x "$BATS_TEST_TMPDIR/payload/usr/bin/zellij" ]
}

@test "the zellij stager refuses a tarball its checksum does not match" {
    local base=$BATS_TEST_TMPDIR/release asset=zellij-x86_64-unknown-linux-musl
    install -d "$base" "$BATS_TEST_TMPDIR/payload"
    printf '#!/bin/sh\n' >"$BATS_TEST_TMPDIR/zellij"
    tar -czf "$base/$asset.tar.gz" -C "$BATS_TEST_TMPDIR" zellij
    (cd "$base" && sha256sum "$asset.tar.gz" >"$asset.sha256sum")
    printf 'tampered\n' >>"$base/$asset.tar.gz"

    run "$zellij_payload" --config hosts/server/sysext/zellij.env \
        --payload "$BATS_TEST_TMPDIR/payload" --base "file://$base"
    assert_failure
}

# Native Waterfox is a second pinned release outside an RPM. The tarball lands
# under /opt/waterfox with its launcher, desktop icons and force-install policy,
# and the manifest rows still overlay the /usr tree afterwards. The fixture
# keeps an executable mode and a symlink to prove cp -a survives the extract.
waterfox_payload=infra/lib/sysext/waterfox-payload.sh
waterfox_version=6.7.10
waterfox_asset=waterfox-${waterfox_version}.tar.bz2

make_waterfox_tarball() { # <out-file>
    local out=$1 tree=$BATS_TEST_TMPDIR/waterfox-tree-${1##*/}
    install -d "$tree/waterfox/browser/chrome/icons/default"
    printf '#!/bin/sh\n' >"$tree/waterfox/waterfox"
    printf '#!/bin/sh\n' >"$tree/waterfox/waterfox-bin"
    chmod 0755 "$tree/waterfox/waterfox" "$tree/waterfox/waterfox-bin"
    ln -s waterfox-bin "$tree/waterfox/waterfox-link"
    printf 'data\n' >"$tree/waterfox/browser/data"
    chmod 0640 "$tree/waterfox/browser/data"
    local size
    for size in 16 22 24 32 48 64 128 256; do
        printf 'icon %s\n' "$size" \
            >"$tree/waterfox/browser/chrome/icons/default/default${size}.png"
    done
    tar -cjf "$out" -C "$tree" waterfox
}

write_waterfox_config() { # <dir> <url> <sha>
    local dir=$1
    install -d "$dir/waterfox/distribution"
    cp hosts/laptop/sysext/waterfox/distribution/policies.json \
        "$dir/waterfox/distribution/policies.json"
    cat >"$dir/waterfox.env" <<EOF
WATERFOX_VERSION=$waterfox_version
WATERFOX_URL=$2
WATERFOX_SHA256_AMD64=$3
EOF
}

@test "the laptop waterfox release config is valid" {
    run "$waterfox_payload" --config hosts/laptop/sysext/waterfox.env \
        --payload "$BATS_TEST_TMPDIR" --check
    assert_success
}

@test "the waterfox stager verifies the checksum and stages /opt and /usr" {
    local base=$BATS_TEST_TMPDIR/release dir=$BATS_TEST_TMPDIR/config
    install -d "$base" "$BATS_TEST_TMPDIR/payload"
    make_waterfox_tarball "$base/$waterfox_asset"
    local sha
    sha=$(sha256sum "$base/$waterfox_asset" | cut -d' ' -f1)
    write_waterfox_config "$dir" \
        "https://cdn.waterfox.com/waterfox/releases/${waterfox_version}/Linux_x86_64/$waterfox_asset" \
        "$sha"

    run "$waterfox_payload" --config "$dir/waterfox.env" \
        --payload "$BATS_TEST_TMPDIR/payload" --base "file://$base"
    assert_success

    local staged=$BATS_TEST_TMPDIR/payload
    assert [ -x "$staged/opt/waterfox/waterfox-bin" ]
    assert_equal "$(stat -c %a "$staged/opt/waterfox/waterfox")" 755
    assert_equal "$(stat -c %a "$staged/opt/waterfox/browser/data")" 640
    assert [ -L "$staged/opt/waterfox/waterfox-link" ]
    assert_equal "$(readlink "$staged/opt/waterfox/waterfox-link")" waterfox-bin
    assert [ -L "$staged/usr/bin/waterfox" ]
    assert_equal "$(readlink "$staged/usr/bin/waterfox")" /opt/waterfox/waterfox
    local size
    for size in 16 22 24 32 48 64 128 256; do
        assert [ -f "$staged/usr/share/icons/hicolor/${size}x${size}/apps/waterfox.png" ]
    done
    grep -q '"installation_mode": "force_installed"' \
        "$staged/opt/waterfox/distribution/policies.json"
    grep -qF '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' \
        "$staged/opt/waterfox/distribution/policies.json"

    run infra/lib/sysext/stage.sh --host laptop --out "$staged"
    assert_success
    assert [ -x "$staged/opt/waterfox/waterfox-bin" ]
    assert [ -L "$staged/usr/bin/waterfox" ]
    assert [ -f "$staged/usr/share/applications/waterfox.desktop" ]
    assert [ -f "$staged/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json" ]
}

@test "the waterfox stager refuses a tarball its checksum does not match" {
    local base=$BATS_TEST_TMPDIR/release dir=$BATS_TEST_TMPDIR/config
    install -d "$base" "$BATS_TEST_TMPDIR/payload"
    make_waterfox_tarball "$base/$waterfox_asset"
    write_waterfox_config "$dir" \
        "https://cdn.waterfox.com/waterfox/releases/${waterfox_version}/Linux_x86_64/$waterfox_asset" \
        "$(printf '0%.0s' {1..64})"

    run "$waterfox_payload" --config "$dir/waterfox.env" \
        --payload "$BATS_TEST_TMPDIR/payload" --base "file://$base"
    assert_failure 2
    assert_output --partial 'sha256 mismatch'
}

@test "the waterfox stager refuses a config without the pinned URL shape" {
    local dir=$BATS_TEST_TMPDIR/config
    write_waterfox_config "$dir" "http://example.com/$waterfox_asset" \
        "$(printf 'a%.0s' {1..64})"

    run "$waterfox_payload" --config "$dir/waterfox.env" \
        --payload "$BATS_TEST_TMPDIR" --check
    assert_failure 2
    assert_output --partial 'not an https tarball URL'
}

# A user unit is the owner's manager's, not PID 1's: it gets its own list so the
# updater can reload and start it as that user.
@test "the stager lists user units apart from the system units" {
    local user=$BATS_TEST_TMPDIR/user.service
    local template=$BATS_TEST_TMPDIR/tmpl@.service
    printf '[Unit]\nDescription=user\n' >"$user"
    printf '[Unit]\nDescription=template\n' >"$template"
    {
        printf '%s\t/usr/lib/systemd/user/user.service\n' "$user"
        printf '%s\t/usr/lib/systemd/user/tmpl@.service\n' "$template"
    } >"$BATS_TEST_TMPDIR/payload.tsv"
    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_success
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-user-units.txt"
    assert_output 'user.service'
    run cat "$BATS_TEST_TMPDIR/out/usr/share/homelab/sysext-units.txt"
    assert_output ''
}
