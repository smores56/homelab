#!/usr/bin/env bats
# bats file_tags=image
# The pinned 1Password RPM payload: a sysext build never runs the RPM's %post, so
# the recipe reproduces the parts that matter -- the app under /opt/1Password,
# the /usr/bin symlinks and MCP alias, chrome-sandbox 4755, the two setgid
# helper groups, the desktop file and icons -- while keeping /etc, /var, the
# vendor auto-update repo and the post-install script out of the payload.
#
#   bats infra/lib/sysext/tests/sysext-onepassword.bats
load ../../../../tests/helpers

payload=infra/lib/sysext/onepassword-payload.sh
config=units/laptop/state/sysext/1password.env

setup() {
    stub=$BATS_TEST_TMPDIR/bin
    install -d "$stub"
    root=$BATS_TEST_TMPDIR/root
    install -d "$root/opt/1Password" \
        "$root/usr/share/applications" \
        "$root/usr/share/icons/hicolor/512x512/apps" \
        "$root/etc/yum.repos.d" \
        "$root/var/lib/1Password"
    printf '#!/bin/sh\n' >"$root/opt/1Password/1password"
    printf '#!/bin/sh\n' >"$root/opt/1Password/1Password-BrowserSupport"
    printf '#!/bin/sh\n' >"$root/opt/1Password/1password-mcp"
    printf '#!/bin/sh\n' >"$root/opt/1Password/chrome-sandbox"
    chmod 0755 "$root/opt/1Password/1password" \
        "$root/opt/1Password/1Password-BrowserSupport" \
        "$root/opt/1Password/1password-mcp" \
        "$root/opt/1Password/chrome-sandbox"
    cat >"$root/opt/1Password/after-install.sh" <<EOF
#!/bin/sh
touch "$BATS_TEST_TMPDIR/post-install-ran"
EOF
    chmod 0755 "$root/opt/1Password/after-install.sh"
    printf '[Desktop Entry]\nName=1Password\n' \
        >"$root/usr/share/applications/com.onepassword.OnePassword.desktop"
    printf 'icon\n' >"$root/usr/share/icons/hicolor/512x512/apps/1password.png"
    printf '[1password]\n' >"$root/etc/yum.repos.d/1password.repo"
    printf 'state\n' >"$root/var/lib/1Password/state"
    (cd "$root" && find . -print0 | cpio --null -o -H newc --quiet) \
        >"$BATS_TEST_TMPDIR/pkg.cpio"

    cat >"$stub/rpm2cpio" <<EOF
#!/bin/sh
cat "$BATS_TEST_TMPDIR/pkg.cpio"
EOF
    cat >"$stub/rpmkeys" <<'EOF'
#!/bin/sh
printf 'digests signatures OK\n'
EOF
    cat >"$stub/chgrp" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >>"$BATS_TEST_TMPDIR/chgrp.log"
EOF
    chmod +x "$stub"/*
    export PATH=$stub:$PATH

    rpm=$BATS_TEST_TMPDIR/pkg.rpm
    printf 'fixture rpm bytes\n' >"$rpm"
    sha=$(sha256sum "$rpm" | cut -d' ' -f1)
    key=$BATS_TEST_TMPDIR/key.asc
    printf 'dummy key\n' >"$key"
    cat >"$BATS_TEST_TMPDIR/1password.env" <<EOF
ONEPASSWORD_VERSION=8.12.48
ONEPASSWORD_RPM_URL=https://downloads.1password.com/linux/rpm/stable/x86_64/1password-8.12.48.x86_64.rpm
ONEPASSWORD_SHA256_AMD64=$sha
ONEPASSWORD_KEY_URL=https://downloads.1password.com/linux/keys/1password.asc
EOF

    out=$BATS_TEST_TMPDIR/payload
    install -d "$out/usr/share/umbriel" "$out/opt/other/bin"
    printf 'existing\n' >"$out/usr/share/umbriel/config.toml"
    printf '#!/bin/sh\n' >"$out/opt/other/bin/tool"
    chmod 0755 "$out/opt/other/bin/tool"
}

@test "extracts the app, reproduces the %post modes and symlinks, and keeps /etc out" {
    run "$payload" --config "$BATS_TEST_TMPDIR/1password.env" \
        --payload "$out" --rpm "$rpm" --key "$key"
    assert_success

    assert [ -x "$out/opt/1Password/1password" ]
    assert_equal "$(stat -c %a "$out/opt/1Password/chrome-sandbox")" 4755
    assert_equal "$(stat -c %a "$out/opt/1Password/1Password-BrowserSupport")" 2755
    assert_equal "$(stat -c %a "$out/opt/1Password/1password-mcp")" 2755
    assert_equal "$(readlink "$out/usr/bin/1password")" /opt/1Password/1password
    assert_equal "$(readlink "$out/usr/bin/1password-mcp")" /opt/1Password/1password-mcp
    assert_equal "$(readlink "$out/opt/1Password/onepassword-mcp")" /opt/1Password/1password-mcp

    grep -qE '^onepassword .*/opt/1Password/1Password-BrowserSupport$' \
        "$BATS_TEST_TMPDIR/chgrp.log"
    grep -qE '^onepassword-mcp .*/opt/1Password/1password-mcp$' \
        "$BATS_TEST_TMPDIR/chgrp.log"

    assert [ -s "$out/usr/share/applications/com.onepassword.OnePassword.desktop" ]
    assert [ -s "$out/usr/share/icons/hicolor/512x512/apps/1password.png" ]
    assert_equal "$(cat "$out/usr/share/umbriel/config.toml")" 'existing'
    assert [ -x "$out/opt/other/bin/tool" ]

    assert [ ! -e "$out/etc" ]
    assert [ ! -e "$out/etc/yum.repos.d/1password.repo" ]
    assert [ ! -e "$out/var" ]
    assert [ ! -e "$BATS_TEST_TMPDIR/post-install-ran" ]
}

@test "the laptop's 1Password pin passes the config check" {
    run "$payload" --config "$config" --check
    assert_success
}

@test "the payload recipe refuses a pin whose URL and version disagree" {
    sed 's/^ONEPASSWORD_RPM_URL=.*/ONEPASSWORD_RPM_URL=https:\/\/downloads.1password.com\/linux\/rpm\/stable\/x86_64\/1password-8.12.47.x86_64.rpm/' \
        "$config" >"$BATS_TEST_TMPDIR/bad.env"
    run "$payload" --config "$BATS_TEST_TMPDIR/bad.env" --check
    assert_failure 2
    assert_output --partial 'not the stable x86_64 RPM'
}

@test "the payload recipe refuses a malformed sha256" {
    sed 's/^ONEPASSWORD_SHA256_AMD64=.*/ONEPASSWORD_SHA256_AMD64=not-a-hash/' \
        "$config" >"$BATS_TEST_TMPDIR/bad.env"
    run "$payload" --config "$BATS_TEST_TMPDIR/bad.env" --check
    assert_failure 2
    assert_output --partial 'not a sha256'
}
