#!/usr/bin/env bats
# bats file_tags=image
# The sysext payload carries its own SELinux labels (T3b).
#
# systemd-sysext merges files verbatim, so an image built without the host's
# policy arrives unlabeled and confined domains cannot read or execute it. The
# labeler derives the type from the payload's path, and the recipe must store
# those xattrs in the DDI rather than drop them at pack time.
#
#   bats tests/image/sysext-labels.bats
load ../helpers

label=lib/sysext/label.sh
build=lib/sysext/build.sh

# The labeler needs a filesystem that keeps security.selinux; a kernel or mount
# without SELinux support refuses the xattr, and there is nothing to assert then.
setlabel() {
    setfattr -n security.selinux -v 'system_u:object_r:usr_t:s0' -- "$1" 2>/dev/null
}

@test "the labeler refuses a root that is not a /usr tree" {
    run "$label" --root "$BATS_TEST_TMPDIR"
    assert_failure 2
    assert_output --partial 'must be a /usr tree'
}

@test "the labeler tags units, executables and data" {
    local root=$BATS_TEST_TMPDIR/payload
    install -d "$root/usr/lib/systemd/system" "$root/usr/lib/systemd/user" \
        "$root/usr/libexec" "$root/usr/share/smortress"
    echo x >"$root/usr/lib/systemd/system/work.service"
    echo x >"$root/usr/lib/systemd/user/work.service"
    echo x >"$root/usr/libexec/work"
    echo x >"$root/usr/share/smortress/work.json"
    setlabel "$root/usr/share/smortress/work.json" ||
        skip "the filesystem refuses security.selinux"

    run "$label" --root "$root"
    assert_success

    local rel
    for rel in usr/lib/systemd/system/work.service usr/lib/systemd/user/work.service; do
        assert_equal "$(getfattr --only-values -n security.selinux "$root/$rel")" \
            'system_u:object_r:systemd_unit_file_t:s0'
    done
    assert_equal "$(getfattr --only-values -n security.selinux "$root/usr/libexec/work")" \
        'system_u:object_r:bin_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$root/usr/share/smortress/work.json")" \
        'system_u:object_r:usr_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$root/usr/lib/systemd/system")" \
        'system_u:object_r:usr_t:s0'
}

@test "the recipe stores the payload's labels in the DDI" {
    command -v mkfs.erofs >/dev/null ||
        skip "mkfs.erofs (erofs-utils) is absent; CI installs it"
    local probe=$BATS_TEST_TMPDIR/probe
    : >"$probe"
    setlabel "$probe" || skip "the filesystem refuses security.selinux"
    local src=$BATS_TEST_TMPDIR/src
    install -d "$src/usr/lib/systemd/system"
    echo x >"$src/usr/lib/systemd/system/sysext-test.service"
    local key=$BATS_TEST_TMPDIR/key.pem cert=$BATS_TEST_TMPDIR/cert.pem
    openssl req -x509 -newkey rsa:2048 -keyout "$key" -out "$cert" \
        -days 1 -nodes -subj '/CN=sysext-label' >/dev/null 2>&1

    run "$build" --host server --source "$src" --out "$BATS_TEST_TMPDIR/out" \
        --key "$key" --cert "$cert"
    assert_success

    # The DDI is a GPT disk; section 1 is the erofs payload.
    local start
    start=$(sfdisk -d "$BATS_TEST_TMPDIR/out/server.sysext.raw" |
        awk -F'start=[ ]*' '/start=/{split($2, a, ","); print a[1]; exit}')
    run dump.erofs --offset=$((start * 512)) \
        --path=/usr/lib/systemd/system/sysext-test.service \
        "$BATS_TEST_TMPDIR/out/server.sysext.raw"
    assert_success
    refute_output --partial 'Xattr size: 0'
}
