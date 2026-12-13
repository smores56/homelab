#!/usr/bin/env bats
# bats file_tags=core
# Unit checks for the payload table reader (SDLC #1377, T6, step 3).
#
# The reader adds the table's meaning -- two columns, a resolved trailing slash,
# exact membership -- on top of the validated parse in tsv.bash. These cases
# pin both halves: the parse still owns comments, blanks, CRLF, a leading tab
# and arity, and the helpers must name both lines of a duplicate.

load ../../../../tests/helpers

payload_lib=$repo_root/infra/lib/shell/payload.bash

setup() {
    table=$BATS_TEST_TMPDIR/payload.tsv
}

@test "payload_rows prints rows and skips comments, blanks and CRLF" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf '# a header\n\nsrv/a\t/usr/libexec/a\r\nsrv/b\t/usr/share/homelab/b\n' >"$table"
    run payload_rows "$table"
    assert_success
    assert_output $'srv/a\t/usr/libexec/a\nsrv/b\t/usr/share/homelab/b'
    run payload_sources "$table"
    assert_success
    assert_output $'srv/a\nsrv/b'
    run payload_destinations "$table"
    assert_success
    assert_output $'/usr/libexec/a\n/usr/share/homelab/b'
}

@test "payload_rows rejects a row that begins with a tab" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf '\t/usr/libexec/a\n' >"$table"
    run payload_rows "$table"
    assert_failure
    assert_output --partial "$table:1: row begins with a tab, expected 2"
}

@test "payload_rows rejects a one-field row" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf 'srv/a\n' >"$table"
    run payload_rows "$table"
    assert_failure
    assert_output --partial "$table:1: 1 fields, expected 2"
}

@test "payload_rows rejects a three-field row" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf 'srv/a\t/usr/libexec/a\textra\n' >"$table"
    run payload_rows "$table"
    assert_failure
    assert_output --partial "$table:1: 3 fields, expected 2"
}

@test "payload_rows rejects an empty source and an empty destination" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    # An empty source is a tab-led row, which the parse already refuses.
    printf '\t/usr/libexec/a\n' >"$table"
    run payload_rows "$table"
    assert_failure
    assert_output --partial "row begins with a tab"
    # An empty destination is a complete two-field row whose second field is
    # empty, so the payload layer has to refuse it.
    printf 'srv/a\t\n' >"$table"
    run payload_rows "$table"
    assert_failure
    assert_output --partial "$table: row without a destination"
}

@test "payload_rows and payload_destinations resolve a trailing slash" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf 'hosts/server/rootfs/usr/libexec/tool\t/usr/libexec/\nkeep/path\t/usr/share/keep/name\n' >"$table"
    run payload_rows "$table"
    assert_success
    assert_output $'hosts/server/rootfs/usr/libexec/tool\t/usr/libexec/tool\nkeep/path\t/usr/share/keep/name'
    run payload_destinations "$table"
    assert_success
    assert_output $'/usr/libexec/tool\n/usr/share/keep/name'
}

@test "payload_validate --unique names both lines of a duplicate destination" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    # Line 4 resolves to the same destination as line 2: a different source,
    # a trailing slash, one installed path.
    printf '# header\nsrv/tool\t/usr/libexec/tool\n\nother/tool\t/usr/libexec/\n' >"$table"
    run payload_validate "$table" --unique
    assert_failure
    assert_output --partial "$table:4: duplicate destination /usr/libexec/tool, first at line 2"
    # The duplicate check is opt-in: a caller that allows it still validates.
    run payload_validate "$table"
    assert_success
}

@test "payload_ships matches the destination exactly, not as a substring" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf 'srv/foo\t/usr/bin/foo\nsrv/bar\t/usr/bin/\n' >"$table"
    run payload_ships "$table" /usr/bin/foo
    assert_success
    run payload_ships "$table" /usr/bin/bar
    assert_success
    run payload_ships "$table" /usr/bin/fo
    assert_failure
    run payload_ships "$table" /usr/bin/foobar
    assert_failure
}

@test "payload_has_row matches both columns of a resolved row" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    printf 'srv/foo\t/usr/bin/foo\nsrv/foo\t/usr/bin/bar\nsrv/other\t/usr/bin/\n' >"$table"
    run payload_has_row "$table" srv/foo /usr/bin/foo
    assert_success
    run payload_has_row "$table" srv/other /usr/bin/other
    assert_success
    # The destination is shipped, but by another source.
    run payload_has_row "$table" srv/other /usr/bin/foo
    assert_failure
    # The source is shipped, but not to this destination.
    run payload_has_row "$table" srv/foo /usr/bin/baz
    assert_failure
}

@test "payload_rows refuses an unreadable file" {
    # shellcheck source=/dev/null
    source "$payload_lib"
    run payload_rows "$BATS_TEST_TMPDIR/missing.tsv"
    assert_failure
    assert_output --partial "$BATS_TEST_TMPDIR/missing.tsv: cannot read"
}
