#!/usr/bin/env bats
# bats file_tags=image
# The RPM payload kind (SDLC #1265, T1): a signed RPM becomes a /usr and /opt
# tree a sysext can carry.
#
# The recipe is deliberately small: verify the sha256, require a valid RPM
# signature, extract with rpm2cpio/cpio (modes and symlinks survive), and keep
# /usr and /opt only -- the two hierarchies systemd-sysext merges. A package
# that grew an /etc, /var or /run file must not smuggle it into the merge.
#
#   bats infra/lib/sysext/tests/sysext-rpm-payload.bats
load ../../../../tests/helpers

payload=infra/lib/sysext/rpm-payload.sh

setup() {
    stub=$BATS_TEST_TMPDIR/bin
    install -d "$stub"
    root=$BATS_TEST_TMPDIR/root
    install -d "$root/usr/bin" "$root/usr/share/umbriel" "$root/etc" \
        "$root/opt/example/bin" "$root/opt/example/share" \
        "$root/var/lib/umbriel" "$root/run/umbriel"
    printf '#!/bin/sh\n' >"$root/usr/bin/umbriel"
    chmod 0755 "$root/usr/bin/umbriel"
    ln -s umbriel "$root/usr/bin/umbriel-link"
    printf 'upstream\n' >"$root/usr/share/umbriel/config.toml"
    printf 'shadow\n' >"$root/etc/umbriel.conf"
    printf '#!/bin/sh\n' >"$root/opt/example/bin/example"
    chmod 4755 "$root/opt/example/bin/example"
    ln -s example "$root/opt/example/bin/example-link"
    printf 'data\n' >"$root/opt/example/share/data"
    chmod 0640 "$root/opt/example/share/data"
    printf 'ignored\n' >"$root/opt/example/share/ignored"
    printf 'state\n' >"$root/var/lib/umbriel/state"
    printf 'runtime\n' >"$root/run/umbriel/sock"
    (cd "$root" && find . -print0 | cpio --null -o -H newc --quiet) \
        >"$BATS_TEST_TMPDIR/pkg.cpio"

    cat >"$stub/rpm2cpio" <<EOF
#!/bin/sh
cat "$BATS_TEST_TMPDIR/pkg.cpio"
EOF
    cat >"$stub/rpmkeys" <<'EOF'
#!/bin/sh
printf '%s\n' "${STUB_SIG:-digests signatures OK}"
EOF
    chmod +x "$stub"/*
    export PATH=$stub:$PATH
    export STUB_SIG='digests signatures OK'
    rpm=$BATS_TEST_TMPDIR/pkg.rpm
    printf 'fixture rpm bytes\n' >"$rpm"
    sha=$(sha256sum "$rpm" | cut -d' ' -f1)
}

@test "extracts /usr and /opt, keeps modes and symlinks, drops other trees, applies exclusions" {
    run "$payload" --rpm "$rpm" --sha256 "$sha" \
        --out "$BATS_TEST_TMPDIR/out" \
        --exclude /usr/share/umbriel/config.toml \
        --exclude /opt/example/share/ignored
    assert_success
    assert [ -x "$BATS_TEST_TMPDIR/out/usr/bin/umbriel" ]
    assert [ -L "$BATS_TEST_TMPDIR/out/usr/bin/umbriel-link" ]
    assert [ "$(readlink "$BATS_TEST_TMPDIR/out/usr/bin/umbriel-link")" = umbriel ]
    assert [ -x "$BATS_TEST_TMPDIR/out/opt/example/bin/example" ]
    assert [ "$(stat -c %a "$BATS_TEST_TMPDIR/out/opt/example/bin/example")" = 4755 ]
    assert [ "$(stat -c %a "$BATS_TEST_TMPDIR/out/opt/example/share/data")" = 640 ]
    assert [ -L "$BATS_TEST_TMPDIR/out/opt/example/bin/example-link" ]
    assert [ "$(readlink "$BATS_TEST_TMPDIR/out/opt/example/bin/example-link")" = example ]
    assert [ ! -e "$BATS_TEST_TMPDIR/out/opt/example/share/ignored" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/out/etc/umbriel.conf" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/out/var/lib/umbriel/state" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/out/run/umbriel/sock" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/out/usr/share/umbriel/config.toml" ]
}

@test "extracts an RPM with only an /opt tree" {
    (cd "$BATS_TEST_TMPDIR" && install -d optonly/opt/example &&
        printf 'x\n' >optonly/opt/example/file && cd optonly &&
        find . -print0 | cpio --null -o -H newc --quiet) \
        >"$BATS_TEST_TMPDIR/opt.cpio"
    cat >"$stub/rpm2cpio" <<EOF
#!/bin/sh
cat "$BATS_TEST_TMPDIR/opt.cpio"
EOF
    run "$payload" --rpm "$rpm" --sha256 "$sha" --out "$BATS_TEST_TMPDIR/out"
    assert_success
    assert [ -f "$BATS_TEST_TMPDIR/out/opt/example/file" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/out/usr" ]
}

@test "refuses an output that already carries an /opt tree" {
    install -d "$BATS_TEST_TMPDIR/out/opt"
    run "$payload" --rpm "$rpm" --sha256 "$sha" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial '/opt tree'
}

@test "refuses a sha256 that does not match the RPM" {
    run "$payload" --rpm "$rpm" --sha256 "$(printf '0%.0s' {1..64})" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'sha256'
}

@test "refuses an RPM without a signature" {
    STUB_SIG='digests OK'
    run "$payload" --rpm "$rpm" --sha256 "$sha" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'not signed'
}

@test "refuses an exclude outside /usr and /opt" {
    run "$payload" --rpm "$rpm" --sha256 "$sha" --out "$BATS_TEST_TMPDIR/out" \
        --exclude /etc/umbriel.conf
    assert_failure 2
    assert_output --partial 'exclude'
}

@test "imports a supplied key into a private rpmdb before the signature check" {
    local key=$BATS_TEST_TMPDIR/key.asc log=$BATS_TEST_TMPDIR/rpmkeys.log
    printf 'dummy key\n' >"$key"
    cat >"$stub/rpmkeys" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >>"$log"
printf 'digests signatures OK\n'
EOF
    chmod +x "$stub/rpmkeys"
    run "$payload" --rpm "$rpm" --key "$key" --sha256 "$sha" \
        --out "$BATS_TEST_TMPDIR/out"
    assert_success
    grep -qF -- '--dbpath' "$log"
    grep -qF -- "rpmdb --import $key" "$log"
    grep -qF -- "rpmdb --checksig $rpm" "$log"
}

@test "refuses a supplied key that cannot be read" {
    run "$payload" --rpm "$rpm" --key "$BATS_TEST_TMPDIR/absent" \
        --sha256 "$sha" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'cannot read key'
}

@test "refuses a package with no /usr or /opt tree" {
    (cd "$BATS_TEST_TMPDIR" && install -d empty && cd empty &&
        find . | cpio -o -H newc --quiet) >"$BATS_TEST_TMPDIR/empty.cpio"
    cat >"$stub/rpm2cpio" <<EOF
#!/bin/sh
cat "$BATS_TEST_TMPDIR/empty.cpio"
EOF
    run "$payload" --rpm "$rpm" --sha256 "$sha" --out "$BATS_TEST_TMPDIR/out"
    assert_failure 2
    assert_output --partial 'no /usr'
}
