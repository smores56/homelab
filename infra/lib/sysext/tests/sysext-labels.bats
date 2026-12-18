#!/usr/bin/env bats
# bats file_tags=image
# The sysext payload carries its own SELinux labels (T3b).
#
# systemd-sysext merges files verbatim, so an image built without the host's
# policy arrives unlabeled — and a merged directory takes the extension's label
# over the host's. The labeler therefore derives every label from the target's
# file_contexts with setfiles, and the recipe must store those xattrs in the DDI
# rather than drop them at pack time.
#
#   bats infra/lib/sysext/tests/sysext-labels.bats
load ../../../../tests/helpers

label=infra/lib/sysext/label.sh
build=infra/lib/sysext/build.sh

# A stand-in for the target's file_contexts: the same shape as Fedora's, enough
# to show the mapping comes from the specification and not from a table here.
write_fixture() {
    cat >"$BATS_TEST_TMPDIR/fc" <<'EOF'
/usr(/.*)?	system_u:object_r:usr_t:s0
/usr/lib	system_u:object_r:lib_t:s0
/usr/lib/systemd	system_u:object_r:lib_t:s0
/usr/lib/systemd/system(/.*)?	system_u:object_r:systemd_unit_file_t:s0
/usr/lib/systemd/user(/.*)?	system_u:object_r:systemd_unit_file_t:s0
/usr/libexec(/.*)?	system_u:object_r:bin_t:s0
/opt(/.*)?	system_u:object_r:usr_t:s0
EOF
}

payload() {
    install -d "$1/usr/lib/systemd/system" "$1/usr/lib/systemd/user" \
        "$1/usr/libexec" "$1/usr/share/homelab" "$1/opt/example"
    echo x >"$1/usr/lib/systemd/system/work.service"
    echo x >"$1/usr/lib/systemd/user/work.service"
    echo x >"$1/usr/libexec/work"
    echo x >"$1/usr/share/homelab/work.json"
    echo x >"$1/opt/example/work"
}

# The labeler needs a filesystem that keeps security.selinux; a mount without
# SELinux support refuses the xattr, and there is nothing to assert then.
can_label() {
    : >"$BATS_TEST_TMPDIR/probe"
    setfattr -n security.selinux -v 'system_u:object_r:usr_t:s0' -- \
        "$BATS_TEST_TMPDIR/probe" 2>/dev/null
}

@test "the labeler refuses a root that is not a /usr tree" {
    run "$label" --root "$BATS_TEST_TMPDIR"
    assert_failure 2
    assert_output --partial 'must be a /usr tree'
}

@test "the labeler refuses a specification the payload can outrun" {
    command -v setfiles >/dev/null || skip "setfiles (policycoreutils) is absent"
    # Without a filesystem that keeps security.selinux the labeler stops before
    # it reaches the path the specification misses, and the refusal this test
    # names never happens: on such a host it is the other message.
    can_label || skip "the filesystem refuses security.selinux"
    payload "$BATS_TEST_TMPDIR/payload"
    printf '/usr/libexec(/.*)?\tsystem_u:object_r:bin_t:s0\n' \
        >"$BATS_TEST_TMPDIR/fc"

    run "$label" --root "$BATS_TEST_TMPDIR/payload" --file-contexts "$BATS_TEST_TMPDIR/fc"
    assert_failure 2
    assert_output --partial 'leaves this path unlabeled'
}

@test "the labeler takes every label from the target specification" {
    command -v setfiles >/dev/null || skip "setfiles (policycoreutils) is absent"
    can_label || skip "the filesystem refuses security.selinux"
    write_fixture
    payload "$BATS_TEST_TMPDIR/payload"

    run "$label" --root "$BATS_TEST_TMPDIR/payload" --file-contexts "$BATS_TEST_TMPDIR/fc"
    assert_success

    local got=$BATS_TEST_TMPDIR/payload
    assert_equal "$(getfattr --only-values -n security.selinux "$got/usr/lib/systemd/system/work.service")" \
        'system_u:object_r:systemd_unit_file_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$got/usr/lib/systemd/user/work.service")" \
        'system_u:object_r:systemd_unit_file_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$got/usr/libexec/work")" \
        'system_u:object_r:bin_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$got/usr/share/homelab/work.json")" \
        'system_u:object_r:usr_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$got/opt/example/work")" \
        'system_u:object_r:usr_t:s0'
    # The directories are the half that a table gets wrong: a merged directory
    # takes the extension's label over the host's.
    assert_equal "$(getfattr --only-values -n security.selinux "$got/usr/lib")" \
        'system_u:object_r:lib_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$got/usr/lib/systemd")" \
        'system_u:object_r:lib_t:s0'
    assert_equal "$(getfattr --only-values -n security.selinux "$got/opt")" \
        'system_u:object_r:usr_t:s0'
}

@test "the recipe stores the payload's labels in the DDI" {
    command -v mkfs.erofs >/dev/null || skip "mkfs.erofs (erofs-utils) is absent"
    command -v sfdisk >/dev/null || skip "sfdisk (util-linux) is absent"
    command -v setfiles >/dev/null || skip "setfiles (policycoreutils) is absent"
    can_label || skip "the filesystem refuses security.selinux"
    write_fixture
    local src=$BATS_TEST_TMPDIR/src
    payload "$src"
    local key=$BATS_TEST_TMPDIR/key.pem cert=$BATS_TEST_TMPDIR/cert.pem
    openssl req -x509 -newkey rsa:2048 -keyout "$key" -out "$cert" \
        -days 1 -nodes -subj '/CN=sysext-label' >/dev/null 2>&1

    run "$build" --host server --source "$src" --out "$BATS_TEST_TMPDIR/out" \
        --file-contexts "$BATS_TEST_TMPDIR/fc" --key "$key" --cert "$cert" \
        --release-image quay.io/fedora/fedora-bootc:45
    assert_success

    # The DDI is a GPT disk; section 1 is the erofs payload.
    local raw=$BATS_TEST_TMPDIR/out/server.sysext.raw start
    start=$(sfdisk -d "$raw" |
        awk -F'start=[ ]*' '/start=/{split($2, a, ","); print a[1]; exit}')
    run dump.erofs --offset=$((start * 512)) \
        --path=/usr/lib/systemd/system/work.service "$raw"
    assert_success
    refute_output --partial 'Xattr size: 0'
    run dump.erofs --offset=$((start * 512)) \
        --path=/opt/example/work "$raw"
    assert_success
    refute_output --partial 'Xattr size: 0'
}
