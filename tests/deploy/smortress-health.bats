#!/usr/bin/env bats
# bats file_tags=deploy
# smortress's greenboot check (SDLC #939): what "this host works" means.
#
# It reads the image-owned list greenboot's check reads, so the properties to
# hold are that the list is honoured, that the pool is part of "serving", and
# that a slow boot is waited out rather than rolled back. Since SDLC #1378 the
# data units are a wanted.d check plus a paging timer, not a reason to roll the
# image back: a LUKS or pool fault would boot into itself.
#
# The check is the shared program (lib/greenboot/required.d) and what it asserts
# is this host's file (lib/greenboot/assertions.d/server), which is the file the
# image installs into /etc/greenboot/assertions.d (SDLC #1024). The suite points
# the program at the host's directory, so what runs here is what greenboot runs
# on smortress, not a copy of it.
#
#   bats tests/deploy/smortress-health.bats
load ../helpers

check=lib/greenboot/required.d/10-health.sh
assertions=lib/greenboot/assertions.d/server/10-health.sh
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
    export GREENBOOT_ASSERTIONS_DIR=$repo_root/lib/greenboot/assertions.d/server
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
exit 0
STUB
    chmod 0755 "$bin"/*
    export PATH=$bin:$PATH
}

@test "a serving host passes" {
    run "$check"
    assert_success
}

@test "a pool that is not ONLINE fails the deployment" {
    STUB_POOL=DEGRADED run "$check"
    assert_failure
    assert_contains "$output" "zpool: DEGRADED"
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

# --- the boot verdict split (SDLC #1378, T3) --------------------------------
# The required list is the image half: a unit whose absence a rollback can fix.
# The data units are asserted by a wanted.d check, which greenboot logs and does
# not spend the boot counter on, and by data-health.timer, which pages. The two
# lists are a partition of deploy-units.txt, so a unit cannot be dropped from
# both and quietly stop being checked.
@test "the image and data lists partition deploy-units" {
    deploy=hosts/server/rootfs/usr/share/homelab/deploy-units.txt
    image=hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
    data=lib/greenboot/check/wanted.d/10-data.sh

    mapfile -t image_units < <(grep -vE '^[[:space:]]*(#|$)' "$image" | sort -u)
    mapfile -t data_units < <(
        sed -n '/^for unit in \\$/,/; do$/p' "$data" |
            sed -e '1d' -e 's/; do$//' -e "s/[[:space:]\\\\']//g" -e '/^$/d' | sort -u
    )
    mapfile -t deploy_units < <(grep -vE '^[[:space:]]*(#|$)' "$deploy" | sort -u)

    union=$(printf '%s\n' "${image_units[@]}" "${data_units[@]}" | grep -v '^$' | sort -u)
    deploy_sorted=$(printf '%s\n' "${deploy_units[@]}" | grep -v '^$' | sort -u)
    assert_equal "$union" "$deploy_sorted"
    overlap=$(comm -12 \
        <(printf '%s\n' "${image_units[@]}" | grep -v '^$' | sort -u) \
        <(printf '%s\n' "${data_units[@]}" | grep -v '^$' | sort -u))
    assert_equal "$overlap" ""
}

@test "the required check reads the image list, not the deploy list" {
    grep -qF 'units_file=${GREENBOOT_UNITS_FILE:-/usr/share/homelab/greenboot-units.txt}' \
        "$assertions" || fail "the assertion does not default to greenboot-units.txt"
}

@test "a data unit that is down does not spend the boot counter" {
    export GREENBOOT_UNITS_FILE=$repo_root/hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
    STUB_INACTIVE=data-init.service run "$check"
    assert_success
}

@test "a data fault is named by the wanted check, which greenboot does not require" {
    data=lib/greenboot/check/wanted.d/10-data.sh
    [[ $(dirname -- "$data") == */wanted.d ]] ||
        fail "$data is not a wanted.d check: greenboot would spend the boot counter on it"
    assert [ -x "$data" ]
    STUB_INACTIVE=data-init.service run sh "$data"
    assert_failure
    assert_output --partial "data-init.service is not active"
}

@test "the data timer pages the declared check when a data unit is down" {
    stage=$BATS_TEST_TMPDIR/health
    install -d "$stage"
    cp "$repo_root/hosts/server/scripts/data-health.sh" "$stage/data-health"
    ln -s "$repo_root/scripts/lib/log.sh" "$stage/log.sh"
    ln -s "$repo_root/scripts/lib/notify.sh" "$stage/notify.sh"
    export DEPLOY_PING_SECRET=$BATS_TEST_TMPDIR/notify.yaml
    printf 'smortress-data: https://notify.invalid/smortress-data\n' >"$DEPLOY_PING_SECRET"
    curl_log=$BATS_TEST_TMPDIR/curl.log
    cat >"$bin/curl" <<STUB
#!/usr/bin/env bash
printf '%s\n' "\$(cat)" >>"$curl_log"
exit 0
STUB
    chmod 0755 "$bin/curl"
    export DEPLOY_CURL_BIN=$bin/curl
    export STUB_INACTIVE=data-init.service
    run "$stage/data-health"
    assert_failure
    assert_output --partial "data-init.service is not active"
    assert grep -qF 'https://notify.invalid/smortress-data/fail' "$curl_log"
}

@test "the data timer and its page row are shipped together" {
    service=hosts/server/units/systemd/data-health.service
    timer=hosts/server/units/systemd/data-health.timer
    row=$(grep '^smortress-data' lib/notify/checks.tsv)
    [[ -n $row ]] || fail "lib/notify/checks.tsv declares no smortress-data check"
    assert grep -qF 'hosts/server/scripts/data-health.sh' <<<"$row"
    assert grep -qF 'ExecStart=/usr/libexec/data-health' "$service"
    assert grep -qF 'WantedBy=timers.target' "$timer"
}
