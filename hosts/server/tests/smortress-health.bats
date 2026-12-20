#!/usr/bin/env bats
# bats file_tags=deploy
# smortress's greenboot check (SDLC #939): what "this host works" means.
#
# It reads the same deploy-units list greenboot's check reads, so the properties
# to hold are that the list is honoured, that the pool is part of "serving", and
# that a slow boot is waited out rather than rolled back.
#
# The check is the shared program (units/platform/state/greenboot/required.d) and what it asserts
# is this host's file (units/platform/state/greenboot/assertions.d/server), which is the file the
# image installs into /etc/greenboot/assertions.d (SDLC #1024). The suite points
# the program at the host's directory, so what runs here is what greenboot runs
# on smortress, not a copy of it.
#
#   bats hosts/server/tests/smortress-health.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
load ../../../tests/helpers-systemd
check=units/platform/state/greenboot/required.d/10-health.sh
assertions=units/platform/state/greenboot/assertions.d/server/10-health.sh
drop_in=hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
counter_unit=$BATS_TEST_TMPDIR/plane/boot-counter.service
containerfile=hosts/server/Containerfile

setup() {
    render_plane server "$BATS_TEST_TMPDIR/plane"
    bin=$BATS_TEST_TMPDIR/bin
    root=$BATS_TEST_TMPDIR/root
    rm -rf "$bin" "$root"
    mkdir -p "$bin" "$root"
    printf '# a comment\n\nfirewalld.service\ntailscaled.service\n' >"$root/units.txt"
    export GREENBOOT_UNITS_FILE=$root/units.txt
    export GREENBOOT_SERVER_BUDGET=0
    export GREENBOOT_ASSERTIONS_DIR=$repo_root/units/platform/state/greenboot/assertions.d/server
    cat >"$bin/zpool" <<'STUB'
#!/usr/bin/env bash
# `zpool list` prints a degraded pool and still exits 0; only an unreadable pool
# fails, which is what $STUB_POOL_FAIL stands in for.
[[ ${STUB_POOL_FAIL:-0} == 1 ]] && exit 1
printf '%s\n' "${STUB_POOL:-ONLINE}"
STUB
    cat >"$bin/systemctl" <<'STUB'
#!/usr/bin/env bash
for argument; do last=$argument; done
[[ " ${STUB_INACTIVE:-} " == *" $last "* ]] && exit 3
exit 0
STUB
    cat >"$bin/cryptsetup" <<'STUB'
#!/usr/bin/env bash
[[ ${STUB_LUKS_DOWN:-0} == 1 ]] && exit 1
exit 0
STUB
    chmod 0755 "$bin"/*
    export PATH=$bin:$PATH
}

@test "a serving host passes" {
    run "$check"
    assert_success
}

# The pool is a data fault: rolling the image back cannot fix it, so the boot
# verdict must pass and the non-fatal check must report it.
@test "a pool that is not ONLINE is not the boot verdict's to fail" {
    STUB_POOL=DEGRADED run "$check"
    assert_success
    STUB_POOL=DEGRADED run "$wanted"
    assert_failure
    assert_contains "$output" "zpool tank is DEGRADED"
}

@test "a unit the list names but is not active fails the deployment" {
    STUB_INACTIVE=tailscaled.service run "$check"
    assert_failure
    assert_contains "$output" "tailscaled.service: not active"
    # The unit that is active is not blamed for it.
    [[ $output != *"firewalld.service: not active"* ]] ||
        fail "an active unit was reported as not active"
}

@test "a missing serving list fails instead of passing blind" {
    rm -f "$root/units.txt"
    run "$check"
    assert_failure
    assert_contains "$output" "missing or unreadable"
}

@test "the check ships executable, which is what makes greenboot run it" {
    [[ -x $check ]] || fail "$check is not executable: greenboot would skip it silently"
}

# The budget is this host's, so it lives in the assertion file, and a program
# with no assertions must not pass a host nobody checked.
@test "the shared check refuses to run without this host's assertions" {
    GREENBOOT_ASSERTIONS_DIR=$BATS_TEST_TMPDIR/none run "$check"
    assert_failure
    assert_contains "$output" "expected exactly one"
}

@test "the budget stays inside the timeout the drop-in gives the unit" {
    local budget limit
    budget=$(grep -o 'GREENBOOT_SERVER_BUDGET:-[0-9]*' "$assertions" | grep -o '[0-9]*$')
    limit=$(grep -o 'TimeoutStartSec=[0-9]*' "$drop_in" | grep -o '[0-9]*$')
    [[ -n $budget ]] || fail "the budget is not a literal"
    [[ -n $limit ]] || fail "the drop-in sets no timeout"
    ((budget < limit)) || fail "a ${budget}s budget outlives the unit's ${limit}s limit"
}

@test "the counter unit names the snippet path this image ships" {
    # The installer is shared with the edge, whose snippet lives elsewhere; the
    # first boot of this image proved what happens when this unit stays silent.
    grep -qxF 'Environment=BOOT_COUNTER_SNIPPET=/usr/share/homelab/boot-counter.cfg' "$counter_unit" ||
        fail "the counter unit does not name this image's snippet"
}

# greenboot 0.16 (Rust) renamed its staged-deployment unit to
# greenboot-set-rollback-trigger.service, and the unit still hangs off
# ostree-finalize-staged.service as a RequiredBy= link. Since 0.16 it records the
# staged deployment id rather than arming boot_counter, so the counter is re-armed
# at rest by boot-counter-arm.service; what the link still buys is
# greenboot making a bootloader fallback permanent. The enablement is that link,
# and the image asserts it.
@test "the image enables greenboot's rollback trigger, which records the staged deployment" {
    grep -qE '^[[:space:]]+greenboot-set-rollback-trigger\.service[[:space:]]*\\$' "$containerfile" ||
        fail "the Containerfile does not enable greenboot-set-rollback-trigger.service: a deployment the bootloader dropped would boot again instead of being made permanent"
    grep -qF -- 'test -e /etc/systemd/system/ostree-finalize-staged.service.requires/greenboot-set-rollback-trigger.service' "$containerfile" ||
        fail "the build does not assert the rollback trigger dependency link"
}

# --- the data half (SDLC #1378, T3) ----------------------------------------

required=hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
deploy=hosts/server/rootfs/usr/share/homelab/deploy-units.txt
wanted=units/platform/state/greenboot/check/wanted.d/10-data.sh
probe=units/tooling/src/homelab/tooling/data_health.py

@test "the required list is the image-owned subset of the deploy wait list" {
    while IFS= read -r unit; do
        case $unit in '' | '#'*) continue ;; esac
        grep -qxF -- "$unit" "$deploy" ||
            fail "$unit is in greenboot-units.txt but not deploy-units.txt"
    done <"$required"
}

@test "the data units do not spend the boot counter" {
    for unit in \
        sops-decrypt.service crypttab-fix.service data-init.service \
        zpool.service zfs-ready@state.service quadlet-secrets.service \
        user-password.service; do
        ! grep -qxF -- "$unit" "$required" ||
            fail "$unit is required: a LUKS or pool fault would roll the image back"
    done
}

@test "the retired tenant readiness instance is named nowhere" {
    for file in "$required" "$deploy" "$wanted" "$probe"; do
        ! grep -qF 'zfs-ready@state-apps' "$file" ||
            fail "$file still names the retired tenant readiness instance"
    done
}

@test "the image ships the non-fatal data check and the timer that pages" {
    [[ -x $wanted ]] || fail "$wanted is not executable"
    grep -qF '/etc/greenboot/check/wanted.d/10-data.sh' "$containerfile" ||
        fail "the image does not install the wanted.d check"
    grep -qF 'data-health.timer' "$containerfile" ||
        fail "the image does not enable the data-health timer"
    grep -qP '^smortress-data\t' units/platform/state/notify/checks.tsv ||
        fail "no smortress-data row declares the page"
}

@test "the wanted check passes on a serving host" {
    run "$wanted"
    assert_success
}

@test "the wanted check fails on a data unit that is down" {
    STUB_INACTIVE=sops-decrypt.service run "$wanted"
    assert_failure
    assert_contains "$output" 'sops-decrypt.service is not active'
}

@test "the wanted check fails when LUKS is not open" {
    STUB_LUKS_DOWN=1 run "$wanted"
    assert_failure
    assert_contains "$output" 'LUKS mapper data is not active'
}

ping_stub() {
    cat >"$BATS_TEST_TMPDIR/ping" <<PING
#!/usr/bin/env bash
cat >"$BATS_TEST_TMPDIR/url.txt"
printf 'ping %s\\n' "\${*}" >>"$BATS_TEST_TMPDIR/ping.log"
exit 0
PING
    chmod 0755 "$BATS_TEST_TMPDIR/ping"
    printf 'smortress-data: http://example.invalid/data\n' >"$BATS_TEST_TMPDIR/notifications.yaml"
}

@test "the data probe pages smortress-data when the pool is degraded" {
    ping_stub
    run env DEPLOY_PING_SECRET=$BATS_TEST_TMPDIR/notifications.yaml \
        DEPLOY_CURL_BIN=$BATS_TEST_TMPDIR/ping \
        STUB_POOL=DEGRADED PYTHONPATH="$repo_root/units/tooling/src" \
        python3 -m homelab.tooling.cli data-health
    assert_failure
    grep -qF 'http://example.invalid/data/fail' "$BATS_TEST_TMPDIR/url.txt" ||
        fail "the probe did not page the failed check"
}

@test "the data probe pings success on a serving host" {
    ping_stub
    run env DEPLOY_PING_SECRET=$BATS_TEST_TMPDIR/notifications.yaml \
        DEPLOY_CURL_BIN=$BATS_TEST_TMPDIR/ping \
        PYTHONPATH="$repo_root/units/tooling/src" \
        python3 -m homelab.tooling.cli data-health
    assert_success
    grep -qF 'http://example.invalid/data' "$BATS_TEST_TMPDIR/url.txt" ||
        fail "the probe did not ping the check"
}
