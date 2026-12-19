#!/usr/bin/env bats
# bats file_tags=core
# The one-time merge of the per-group raw datasets into tank/raw (SDLC #1380 T4).
# The ZFS orchestration is the runbook's; this proves the copy, the measured
# order, the refusal of a collision, and that a second apply is a no-op.
#
#   bats hosts/server/tests/raw-root-migration.bats

load ../../../tests/helpers

setup() {
    root=$BATS_TEST_TMPDIR
    export MIGRATE_FIXTURE=1
    export MIGRATE_ALLOW_ACTIVE=1
    export RAW_ROOT=$root/srv
    export MIGRATE_LEGACY_ROOT=$root/legacy
    export MIGRATE_STATE_ROOT=$root/state
    export RAW_MERGE_ORDER='raw/calendar raw/photos'
    mkdir -p "$RAW_ROOT" "$MIGRATE_LEGACY_ROOT/calendar" "$MIGRATE_LEGACY_ROOT/photos/2024"
    printf 'one\n' >"$MIGRATE_LEGACY_ROOT/calendar/birthday.ics"
    printf 'two\n' >"$MIGRATE_LEGACY_ROOT/photos/2024/photo.jpg"
    script=hosts/server/scripts/migrate-raw-root.sh
}

@test "a plan names the order and moves nothing" {
    run bash "$script" --plan
    assert_success
    assert_output --partial "calendar"
    assert_output --partial "photos"
    assert [ -f "$MIGRATE_LEGACY_ROOT/calendar/birthday.ics" ]
    assert [ ! -e "$RAW_ROOT/calendar/birthday.ics" ]
}

@test "apply moves each tree into the raw root" {
    run bash "$script" --apply
    assert_success
    assert_equal "$(cat "$RAW_ROOT/calendar/birthday.ics")" one
    assert_equal "$(cat "$RAW_ROOT/photos/2024/photo.jpg")" two
    assert [ ! -e "$MIGRATE_LEGACY_ROOT/calendar" ]
    assert [ ! -e "$MIGRATE_LEGACY_ROOT/photos" ]
}

@test "apply refuses while a backup timer instance is active" {
    unset MIGRATE_ALLOW_ACTIVE
    mkdir -p "$BATS_TEST_TMPDIR/bin"
    cat >"$BATS_TEST_TMPDIR/bin/systemctl" <<'SH'
#!/bin/sh
for arg in "$@"; do
    case $arg in
        immich-backup@photos-backup-ssd.timer) exit 0 ;;
    esac
done
exit 1
SH
    chmod 0755 "$BATS_TEST_TMPDIR/bin/systemctl"
    run env PATH="$BATS_TEST_TMPDIR/bin:$PATH" bash "$script" --apply
    assert_failure
    assert_output --partial "immich-backup@photos-backup-ssd.timer"
}

@test "a second apply is a no-op" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --apply
    assert_success
    assert_equal "$(cat "$RAW_ROOT/photos/2024/photo.jpg")" two
    assert_output --partial "already a directory"
}

@test "a target with different data is refused" {
    mkdir -p "$RAW_ROOT/calendar"
    printf 'other\n' >"$RAW_ROOT/calendar/birthday.ics"
    run bash "$script" --apply
    assert_failure
    assert_output --partial "both"
    assert [ -f "$MIGRATE_LEGACY_ROOT/calendar/birthday.ics" ]
}

@test "verify fails while a legacy tree is still present" {
    run bash "$script" --verify
    assert_failure
    assert_output --partial "legacy source"
}

@test "verify passes after the move" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --verify
    assert_success
    assert_output --partial "every raw group is a directory"
}

@test "rollback moves the trees back" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --rollback
    assert_success
    assert_equal "$(cat "$MIGRATE_LEGACY_ROOT/photos/2024/photo.jpg")" two
}

@test "the measured order puts the largest dataset last" {
    unset RAW_MERGE_ORDER
    # A larger file than calendar's one byte; every other table row is absent
    # and sorts first at zero.
    head -c 4096 /dev/zero >"$MIGRATE_LEGACY_ROOT/photos/2024/large.jpg"
    run bash "$script" --plan
    assert_success
    order=$(printf '%s\n' "$output" | sed -n 's/^  \([a-z/]*\).*/\1/p')
    assert_equal "$(printf '%s\n' "$order" | tail -n 1)" raw/photos
}
