#!/usr/bin/env bats
# bats file_tags=core
# The one-time move of mail and calendar pages from the feed dataset into the
# raw datasets (#1267). State files stay behind; a collision is refused.
#
#   bats hosts/server/tests/agent-pages-migration.bats

load ../../../tests/helpers

setup() {
    root=$BATS_TEST_TMPDIR
    export FEEDS_ROOT=$root/feeds EMAIL_ROOT=$root/email CALENDAR_ROOT=$root/calendar
    uid=$(id -u)
    gid=$(id -g)
    export PAGE_OWNER="$uid:$gid"
    export MIGRATE_ALLOW_ACTIVE=1
    mkdir -p "$FEEDS_ROOT/mail/INBOX/cur" "$FEEDS_ROOT/calendar/events" \
        "$EMAIL_ROOT" "$CALENDAR_ROOT"
    printf 'one\n' >"$FEEDS_ROOT/mail/INBOX/cur/1.eml"
    printf 'two\n' >"$FEEDS_ROOT/mail/INBOX/cur/2.eml"
    printf 'state\n' >"$FEEDS_ROOT/mail/INBOX/state.json"
    printf 'event\n' >"$FEEDS_ROOT/calendar/events/e1.ics"
    printf 'calstate\n' >"$FEEDS_ROOT/calendar/state.json"
    script=hosts/server/scripts/migrate-agent-pages.sh
}

@test "a plan names the pages and moves nothing" {
    run bash "$script"
    assert_success
    assert_output --partial "plan: 2 mail pages, 1 calendar pages"
    assert [ -f "$FEEDS_ROOT/mail/INBOX/cur/1.eml" ]
    assert [ ! -e "$EMAIL_ROOT/INBOX/cur/1.eml" ]
}

@test "apply moves pages and leaves the ledgers in the feed" {
    run bash "$script" --apply
    assert_success
    assert [ "$(cat "$EMAIL_ROOT/INBOX/cur/1.eml")" = one ]
    assert [ "$(cat "$CALENDAR_ROOT/events/e1.ics")" = event ]
    assert [ ! -e "$FEEDS_ROOT/mail/INBOX/cur/1.eml" ]
    assert [ ! -e "$FEEDS_ROOT/calendar/events/e1.ics" ]
    assert [ "$(cat "$FEEDS_ROOT/mail/INBOX/state.json")" = state ]
    assert [ "$(cat "$FEEDS_ROOT/calendar/state.json")" = calstate ]
}

@test "a second apply is a no-op" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --apply
    assert_success
    assert [ "$(cat "$EMAIL_ROOT/INBOX/cur/1.eml")" = one ]
}

@test "a destination with different bytes is refused" {
    mkdir -p "$EMAIL_ROOT/INBOX/cur"
    printf 'other\n' >"$EMAIL_ROOT/INBOX/cur/1.eml"
    run bash "$script" --apply
    assert_failure
    assert [ -f "$FEEDS_ROOT/mail/INBOX/cur/1.eml" ]
}
