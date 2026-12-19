#!/usr/bin/env bats
# bats file_tags=core
# The one-time apps retirement (2026-12-07): the account, the state dataset and
# the tenant's cache tree go, and the project quota that named the tenant is
# cleared from `tank/cache`. Everything is rooted under $BATS_TEST_TMPDIR, and
# the fake `zfs` refuses an inherit of a quota property the way the real one
# does, so no pool, account or systemd is touched.
#
#   bats hosts/server/tests/apps-removal.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
script=hosts/server/scripts/migrate-apps-removal.sh

setup() {
    [ -r "$script" ]
    root=$BATS_TEST_TMPDIR
    export APPS_USER=apps
    export APPS_STATE_DATASET=tank/state/apps
    export APPS_STATE_MOUNT=$root/var/lib/state/apps
    export APPS_CACHE_TREE=$root/var/lib/cache/apps
    export APPS_CACHE_DATASET=tank/cache
    export APPS_CACHE_PROJECT=7002
    export MIGRATE_ALLOW_ACTIVE=1
    export SYSUSERS_DIR=$root/etc/sysusers.d
    mkdir -p "$APPS_STATE_MOUNT" "$APPS_CACHE_TREE/immich/media" "$SYSUSERS_DIR"
    printf 'blob\n' >"$APPS_CACHE_TREE/immich/media/blob"
    printf 'tank/state/apps\ntank/cache\n' >"$root/datasets"
    printf '1G\n' >"$root/quota"
    install_zfs
}

# The fake keeps the two facts the migration reads -- which datasets exist and
# what the quota holds -- and records every argv in $ZFS_LOG, so a suite can
# assert the property call rather than the script's own report of it. `inherit`
# fails as it does on zfs 2.4: `projectquota@<id>` is a user property with no
# inheritable parent, so `zfs inherit` reports it as invalid.
install_zfs() {
    bin=$root/bin
    mkdir -p "$bin"
    export ZFS_LOG=$root/zfs.log
    export ZFS_DATASETS=$root/datasets
    export ZFS_QUOTA_FILE=$root/quota
    cat >"$bin/zfs" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$ZFS_LOG"
case $1 in
    list)
        grep -qxF -- "${*: -1}" "$ZFS_DATASETS" && printf '%s\n' "${*: -1}" || exit 1 ;;
    holds) exit 0 ;;
    get) cat "$ZFS_QUOTA_FILE" ;;
    destroy)
        grep -vxF -- "$2" "$ZFS_DATASETS" >"$ZFS_DATASETS.tmp" || true
        mv "$ZFS_DATASETS.tmp" "$ZFS_DATASETS" ;;
    set)
        case ${3%%=*} in
            projectquota@*) printf -- '-\n' >"$ZFS_QUOTA_FILE" ;;
        esac ;;
    inherit)
        printf "invalid property '%s'\n" "$2" >&2
        exit 2 ;;
    *) exit 2 ;;
esac
SH
    chmod +x "$bin/zfs"
    # The tree removal has no argv of its own, so it lands in the same log the
    # fake zfs writes: a suite can assert where it fell among the zfs calls.
    real_rm=$(command -v rm)
    cat >"$bin/rm" <<SH
#!/usr/bin/env bash
printf 'rm %s\n' "\$*" >>"\$ZFS_LOG"
exec $real_rm "\$@"
SH
    chmod +x "$bin/rm"
    export PATH="$bin:$PATH"
    # The account is absent, so no user manager or removal is in play.
    printf '#!/bin/sh\nexit 1\n' >"$bin/getent"
    printf '#!/bin/sh\nexit 1\n' >"$bin/systemctl"
    chmod +x "$bin/getent" "$bin/systemctl"
    export ZFS=$bin/zfs
    export GETENT=$bin/getent
    export SYSTEMCTL_BIN=$bin/systemctl
}

@test "apply clears the tenant's project quota with set, not inherit" {
    run bash "$script" --apply
    assert_success
    refute_output --partial "could not clear projectquota@7002"
    assert_equal "$(count_in "$ZFS_LOG" '^inherit ')" 0
    assert_equal "$(count_in "$ZFS_LOG" '^set projectquota@7002=none tank/cache$')" 1
    assert [ ! -e "$APPS_CACHE_TREE" ]
    assert_equal "$(count_in "$ZFS_DATASETS" '^tank/state/apps$')" 0
}

@test "a quota that is already cleared is left alone" {
    printf -- '-\n' >"$ZFS_QUOTA_FILE"
    run bash "$script" --apply
    assert_success
    assert_equal "$(count_in "$ZFS_LOG" '^set \|^inherit ')" 0
    assert [ ! -e "$APPS_CACHE_TREE" ]
}

@test "apply clears the cache before it destroys the state dataset" {
    run bash "$script" --apply
    assert_success
    quota_line=$(grep -n -- '^set projectquota@7002=none tank/cache$' "$ZFS_LOG" | cut -d: -f1)
    tree_line=$(grep -n -- "^rm -rf -- $APPS_CACHE_TREE$" "$ZFS_LOG" | cut -d: -f1)
    destroy_line=$(grep -n -- '^destroy tank/state/apps$' "$ZFS_LOG" | cut -d: -f1)
    assert [ -n "$quota_line" ]
    assert [ -n "$tree_line" ]
    assert [ -n "$destroy_line" ]
    assert [ "$quota_line" -lt "$tree_line" ]
    assert [ "$tree_line" -lt "$destroy_line" ]
}

# The sysusers unit is what recreates the account: `systemd-sysusers` runs on
# every boot, so a retirement that only removed the account left the account
# itself behind on the next reboot. Verify must fail on the unit alone, with the
# account and both trees already gone.
@test "verify fails while the sysusers unit can recreate the account" {
    rm -rf "$APPS_CACHE_TREE"
    rm -rf -- "$APPS_STATE_MOUNT"
    : >"$ZFS_DATASETS"
    printf 'u apps - "apps tenant"\n' >"$SYSUSERS_DIR/smortress-apps.conf"
    run bash "$script" --verify
    assert_failure
    assert_output --partial "$SYSUSERS_DIR/smortress-apps.conf still exists"
}

@test "apply removes the sysusers unit that would recreate the account" {
    printf 'u apps - "apps tenant"\n' >"$SYSUSERS_DIR/smortress-apps.conf"
    run bash "$script" --apply
    assert_success
    assert [ ! -e "$SYSUSERS_DIR/smortress-apps.conf" ]
}

# A dated backup is the same unit one boot away from being installed.
@test "verify fails on a dated backup of the sysusers unit" {
    rm -rf "$APPS_CACHE_TREE"
    rm -rf -- "$APPS_STATE_MOUNT"
    : >"$ZFS_DATASETS"
    stale="$SYSUSERS_DIR/smortress-apps.conf.bak-20261119-021233"
    printf 'u apps - "apps tenant"\n' >"$stale"
    run bash "$script" --verify
    assert_failure
    assert_output --partial "$stale still exists"
}

@test "apply removes a dated backup of the sysusers unit" {
    stale="$SYSUSERS_DIR/smortress-apps.conf.bak-20261119-021233"
    printf 'u apps - "apps tenant"\n' >"$stale"
    run bash "$script" --apply
    assert_success
    assert [ ! -e "$stale" ]
}

@test "verify passes when the account, the sysusers unit and the mountpoint are gone" {
    rm -rf "$APPS_CACHE_TREE"
    rm -rf -- "$APPS_STATE_MOUNT"
    : >"$ZFS_DATASETS"
    run bash "$script" --verify
    assert_success
    assert_output --partial "verify passed"
}

@test "verify fails while the empty retired mountpoint remains" {
    # A destroy takes the dataset and leaves its mountpoint as a plain empty
    # directory; that leftover is exactly what verify has to catch.
    printf 'tank/cache\n' >"$ZFS_DATASETS"
    rm -rf -- "$APPS_CACHE_TREE"
    run bash "$script" --verify
    assert_failure
    assert_output --partial "$APPS_STATE_MOUNT still exists"
}

@test "verify passes once the retired mountpoint is gone" {
    printf 'tank/cache\n' >"$ZFS_DATASETS"
    rm -rf -- "$APPS_CACHE_TREE" "$APPS_STATE_MOUNT"
    run bash "$script" --verify
    assert_success
}

@test "plan names the empty mountpoint it will remove" {
    run bash "$script"
    assert_success
    assert_output --partial "plan: remove the $APPS_STATE_MOUNT mountpoint"
}

@test "apply removes the empty mountpoint the destroy leaves behind" {
    run bash "$script" --apply
    assert_success
    assert [ ! -e "$APPS_STATE_MOUNT" ]
}

@test "apply refuses to remove a non-empty mountpoint" {
    printf 'keep\n' >"$APPS_STATE_MOUNT/keep"
    run bash "$script" --apply
    assert_failure
    assert_output --partial "$APPS_STATE_MOUNT is not empty"
    assert [ -f "$APPS_STATE_MOUNT/keep" ]
}
