#!/usr/bin/env bats
# bats file_tags=core
# The one-time state-root migration (SDLC #1380 T3). The host half is the
# runbook procedure; this proves the script's own contract on a scratch tree:
# a dry run changes nothing, a second apply skips completed services, and a
# destination nobody marked is refused rather than overwritten.
load ../helpers

setup() {
    host=$BATS_TEST_TMPDIR/host
    state_root=$host/var/lib/state
    mkdir -p "$state_root"
    export STATE_ROOT=$state_root
    export MIGRATE_ROOT=$host
    export MIGRATE_ALLOW_UNMOUNTED=1
    export MIGRATE_MARKER_DIR=$state_root/.migrate
    script=$repo_root/hosts/server/scripts/migrate-state-root.sh
    [[ -x $script ]]
}

@test "a dry run plans the copy and leaves the tree untouched" {
    mkdir -p "$host/var/lib/navidrome"
    printf 'db\n' >"$host/var/lib/navidrome/navidrome.db"
    run "$script"
    assert_success
    assert_output --partial "would copy $host/var/lib/navidrome -> $state_root/navidrome"
    [[ ! -e $state_root/navidrome ]]
}

@test "apply copies a service and a second apply skips it" {
    mkdir -p "$host/var/lib/opdshelf/cache"
    printf 'index\n' >"$host/var/lib/opdshelf/cache/index"
    run "$script" --apply
    assert_success
    assert_output --partial "copied opdshelf"
    assert_equal "$(cat "$state_root/opdshelf/cache/index")" index
    [[ -f $state_root/.migrate/opdshelf.complete ]]
    source_hash=$(sha256sum "$state_root/opdshelf/cache/index")
    run "$script" --apply
    assert_success
    assert_output --partial "already migrated opdshelf"
    assert_equal "$(sha256sum "$state_root/opdshelf/cache/index")" "$source_hash"
}

@test "an unmarked non-empty destination is refused" {
    mkdir -p "$host/var/lib/navidrome" "$state_root/navidrome"
    printf 'source\n' >"$host/var/lib/navidrome/navidrome.db"
    printf 'destination\n' >"$state_root/navidrome/navidrome.db"
    run "$script" --apply
    assert_failure
    assert_output --partial "holds files but"
    assert_equal "$(cat "$state_root/navidrome/navidrome.db")" destination
}

@test "a service with no legacy contents is skipped" {
    run "$script" --apply
    assert_success
    assert_output --partial "skip navidrome: no legacy contents"
    [[ ! -e $state_root/navidrome ]]
}

@test "verify fails until every source has a completion marker" {
    mkdir -p "$host/var/lib/navidrome"
    printf 'db\n' >"$host/var/lib/navidrome/navidrome.db"
    run "$script" --verify
    assert_failure
    run "$script" --apply
    assert_success
    run "$script" --verify
    assert_success
}

@test "the state root and tenant child are not copied as services" {
    # state/apps is a child dataset moved with zfs mountpoint, and the two
    # cache-bound trees belong to T2. The migration names none of them.
    run "$script" --apply
    assert_success
    [[ ! -e $state_root/apps ]]
    [[ ! -e $state_root/immich/media ]]
    [[ ! -e $state_root/agent/model ]]
}

@test "the runbook carries the migration and its rollback" {
    runbook=hosts/server/runbook.md
    assert grep -qF 'Migrate the state root' "$runbook"
    assert grep -qF 'migrate-state-root.sh --apply' "$runbook"
    assert grep -qF 'sudo zfs set mountpoint=/var/lib/state tank/state' "$runbook"
    assert grep -qF 'sudo zfs set mountpoint=/var/lib/state/apps tank/state/apps' "$runbook"
    assert grep -qF 'sudo zfs set mountpoint=/var/lib/apps tank/state/apps' "$runbook"
}
