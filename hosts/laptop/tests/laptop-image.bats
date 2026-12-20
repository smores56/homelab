#!/usr/bin/env bats
# bats file_tags=image
# The laptop image's checker, and the wiring that publishes it (SDLC #1023).
#
# hosts/laptop/check.sh carries the laptop's static invariants onto the image:
# the base-tag doctrine, the package set the session calls, the NymVPN vendoring,
# the display re-probe, the `login` and `sudo` PAM stacks with the FIDO2 mapping
# behind them, and `bootc container lint`. It runs in the `image` area beside the
# server's and the edge's checkers, and its check/<subject>.sh sections are
# sourced by that one driver.
#
# The checker is a plain shell script that prints its own `ok`/`FAIL` rows and
# exits 0, so what this file adds is the verdict, the mode CI invokes it by, and
# the fact that the workflow publishing it still covers the tree it reads: every
# bootc host has a trigger file of its own over the one shared definition, and a
# classifier that stopped treating hosts/laptop/** as boot would leave the image stale
# with every check still green.
#
#   bats hosts/laptop/tests/laptop-image.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
checker=hosts/laptop/check.sh
# The trigger is this host's file; the build is the one shared definition, as it
# is for the server and the edge.
workflow=.github/workflows/publish-laptop-image.yml
bootc=.github/workflows/publish-bootc.yml

# contains <text> <file>: a failure names the line that went missing instead of a
# bare status, because these assertions read files rather than run commands.
contains() {
    grep -qF -- "$1" "$2" || fail "missing '$1' in $2"
}

@test "the laptop checker passes on the tree as committed" {
    run bash "$checker"
    assert_success
    refute_output --partial 'FAIL'
    # The lint is the image's own analysis: outside the image the run proves the
    # assertions and says so, rather than skipping silently.
    assert_output --partial '0 failed'
}

# CI invokes it by path, so the mode is part of the contract.
@test "the laptop checker is tracked as an executable" {
    run git ls-files -s "$checker"
    assert_output --partial '100755'
}

# The workflow is the only thing that publishes this image, and it builds through
# the one program every host builds through, so what it can no longer carry is the
# Containerfile path: that is homelab-tooling build-image's. The checker asserts the
# build arguments; this asserts the workflow still runs at all, and that a change
# to the program republishes what it built.
@test "the laptop publish workflow covers the tree it builds" {
    # The filter is the derived boot set (T9): the session rootfs, not the
    # whole host tree -- hosts/laptop/sysext is the extension's.
    contains 'uses: ./.github/workflows/classify-push.yml' "$workflow"
    contains 'uses: ./.github/workflows/publish-bootc.yml' "$workflow"
    contains 'image: laptop' "$workflow"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli publish-scope --sets --host laptop
    assert_success
    assert_output --partial "boot"$'\t'"hosts/laptop/rootfs/**"
    assert_output --partial "boot"$'\t'"units/tooling/src/homelab/tooling/images.py"
    assert_output --partial "boot"$'\t'".github/workflows/publish-bootc.yml"
    assert_output --partial "boot"$'\t'"units/platform/state/containers/policy.d/laptop.json"
    assert_output --partial "boot"$'\t'"units/platform/state/sudoers/10-human-gate"
    # Only main publishes and moves `latest`: a branch dispatch must not sign
    # with the production key.
    contains "if: needs.classify.outputs.image == 'true' && github.ref == 'refs/heads/main'" "$workflow"
    contains './hosts/laptop/check.sh' "$bootc"
    contains 'run: PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" python3 -m homelab.tooling.cli build-image "$IMAGE"' "$bootc"
    contains 'hosts/laptop/Containerfile' units/tooling/src/homelab/tooling/images.py
    contains '. hosts/laptop/pins.env' "$bootc"
    # The build context is the repository root: the key, the policy and the
    # sudoers gate live in units/platform/state/ (SDLC #1024).
    contains 'units/platform/state/containers/cosign.pub' "$bootc"

    # The updater the boot unit runs, and the Python tooling source it uses.
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli publish-scope --sets --host laptop
    assert_success
    assert_output --partial "boot"$'\t'"units/tooling/src/**"
    assert_output --partial "boot"$'\t'"hosts/laptop/scripts/sysext-update.sh"
}

# The repository CI pushes to is the laptop's own fact, like every other host's.
# It used to sit in hosts/laptop/pins.env, a file whose job is the versions that
# move together, and it carried a second name for the same idea on the edge.
@test "the laptop repository is a host fact, not a pin" {
    contains 'IMAGE_REPO=ghcr.io/smores56/homelab/laptop' units/platform/state/hosts.d/laptop.env
    refute grep -q '^IMAGE_REPO=' hosts/laptop/pins.env
    contains '. units/platform/state/hosts.d/laptop.env' "$bootc"
}

# Native Waterfox rides the runtime extension: the image carries no install, the
# sysext definition pins the tarball and lands the app tree, policy, manifests
# and allowlist Waterfox's 1Password integration needs.
@test "native Waterfox rides the runtime extension, not the image" {
    contains 'WATERFOX_' hosts/laptop/sysext/waterfox.env
    contains 'hosts/laptop/sysext/usr/share/applications/waterfox.desktop	/usr/share/applications/waterfox.desktop' hosts/laptop/sysext/payload.tsv
    contains 'hosts/laptop/sysext/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json	/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json' hosts/laptop/sysext/payload.tsv
    contains '"installation_mode": "force_installed"' hosts/laptop/sysext/waterfox/distribution/policies.json
    contains '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' hosts/laptop/sysext/waterfox/distribution/policies.json
    contains '"path": "/opt/1Password/1Password-BrowserSupport"' hosts/laptop/sysext/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json
    contains '"allowed_extensions": ["{d634138d-c276-4fc8-924b-40a0ea21d284}"]' hosts/laptop/sysext/usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json
    run grep -qx 'waterfox' hosts/laptop/rootfs/etc/1password/custom_allowed_browsers
    assert_success
    run grep -qx 'waterfox-bin' hosts/laptop/rootfs/etc/1password/custom_allowed_browsers
    assert_success
    run grep -q '^WATERFOX_' hosts/laptop/pins.env
    assert_failure
    run grep -q 'cdn\.waterfox\.com' hosts/laptop/Containerfile
    assert_failure
    run test -e hosts/laptop/rootfs/opt/waterfox
    assert_failure
    run test -e hosts/laptop/rootfs/usr/share/applications/waterfox.desktop
    assert_failure
    run find hosts/laptop/rootfs -name 'com.1password.1password.json' -print
    assert_output ''
}

# The reminder's decision is rpm-ostree's own staged deployment, and its two
# outputs are a notification and a marker the prompt reads, so the suite runs the
# shipped script against a stub `rpm-ostree` and a stub `notify-send` instead of
# grepping it: a script that trusted a marker someone else wrote, or that told the
# session about a download that never staged, would pass a grep and lie to the
# person deciding when to reboot.
reminder=hosts/laptop/rootfs/usr/libexec/bootc-update-reminder
marker_rel=.local/state/bootc-update-pending

# reminder_run <rpm-ostree status --json>: a private HOME, a stub PATH and a log
# of every stub call. `stubs`, `home` and `calls` stay visible to the test.
reminder_run() {
    stubs=$BATS_TEST_TMPDIR/stubs
    home=$BATS_TEST_TMPDIR/home
    calls=$BATS_TEST_TMPDIR/calls
    mkdir -p "$stubs" "$home"
    : >"$calls"
    cat >"$stubs/rpm-ostree" <<'EOS'
#!/bin/sh
printf 'rpm-ostree %s\n' "$*" >>"$STUB_CALLS"
printf '%s\n' "$STUB_STATUS_JSON"
EOS
    cat >"$stubs/notify-send" <<'EOS'
#!/bin/sh
printf 'notify-send %s\n' "$*" >>"$STUB_CALLS"
EOS
    chmod +x "$stubs/rpm-ostree" "$stubs/notify-send"
    # jq is the script's, not a stub. A mise-managed jq cannot read its config
    # under the fixture HOME, so the system directory comes before the shims;
    # the stubs still come first.
    run env -u XDG_STATE_HOME HOME="$home" STUB_CALLS="$calls" \
        STUB_STATUS_JSON="$1" PATH="$stubs:/usr/bin:$PATH" bash "$reminder"
}

@test "the reminder announces the still-staged update a reboot would apply" {
    reminder_run '{"deployments":[{"booted":true,"staged":false,"version":"45.1.4"},{"booted":false,"staged":true,"version":"45.2.0"}]}'
    assert_success
    assert_equal "$(cat "$home/$marker_rel")" \
        "$(printf 'version=45.2.0\ncommand=sudo systemctl reboot')"
    assert_equal "$(grep -c '^notify-send ' "$calls")" 1
    assert_contains "$(cat "$calls")" '45.2.0'
    # The staged deployment is read from rpm-ostree, never inferred.
    assert_contains "$(cat "$calls")" 'rpm-ostree status --json'
}

@test "the reminder clears the marker when no deployment is staged" {
    mkdir -p "$BATS_TEST_TMPDIR/home/$(dirname "$marker_rel")"
    printf 'version=45.0\ncommand=sudo systemctl reboot\n' >"$BATS_TEST_TMPDIR/home/$marker_rel"
    reminder_run '{"deployments":[{"booted":true,"staged":false,"version":"45.1.4"},{"booted":false,"staged":false,"version":"45.1.3"}]}'
    assert_success
    [ -e "$BATS_TEST_TMPDIR/home/$marker_rel" ] \
        && fail "a stale marker survived: $(cat "$BATS_TEST_TMPDIR/home/$marker_rel")"
    ! grep -q '^notify-send ' "$calls" || fail "the session was told about an update that is not staged"
    return 0
}
