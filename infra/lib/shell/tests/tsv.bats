#!/usr/bin/env bats
# bats file_tags=core
# Unit checks for the shared tab-delimited table reader (SDLC #1377, T6).
#
# The point is the two failures an `IFS=$'\t'` loop hides: a leading tab, which
# shifts every column, and a short row, which leaves its last variables empty.
# Both must fail before a caller reads the table, and both must name the file and
# line that broke the contract.

load ../../../../tests/helpers

tsv_lib=$repo_root/infra/lib/shell/tsv.bash

setup() {
    table=$BATS_TEST_TMPDIR/table.tsv
}

@test "tsv_rows prints rows and skips comments and blanks" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf '# a header\n\none\ttwo\nthree\tfour\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_success
    assert_output $'one\ttwo\nthree\tfour'
}

@test "tsv_rows rejects a row that begins with a tab" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf '\tvalue\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_failure
    assert_output --partial "$table:1: row begins with a tab, expected 2"
}

@test "tsv_rows rejects a row of tabs and a tab-led comment" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf '\t\t\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_failure
    assert_output --partial "$table:1: row begins with a tab"
    printf '\t# a comment\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_failure
    assert_output --partial "$table:1: row begins with a tab"
}

@test "tsv_rows rejects a short row with file, line and count" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\ttwo\n\nthree\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_failure
    assert_output --partial "$table:3: 1 fields, expected 2"
}

@test "tsv_rows rejects a long row only when the arity is exact" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\ttwo\tthree\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_failure
    assert_output --partial "$table:1: 3 fields, expected 2"
    run tsv_rows "$table" 2 3
    assert_success
}

@test "tsv_rows counts a trailing empty field" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\t\n' >"$table"
    run tsv_rows "$table" 2 2
    assert_success
    assert_output $'one\t'
}

@test "tsv_rows with only min accepts that many or more" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\ttwo\tthree\n' >"$table"
    run tsv_rows "$table" 2
    assert_success
    assert_output $'one\ttwo\tthree'
}

@test "tsv_rows without bounds accepts any non-empty row" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\none\ttwo\n' >"$table"
    run tsv_rows "$table"
    assert_success
    assert_output $'one\none\ttwo'
}

@test "tsv_rows refuses an unreadable file" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    run tsv_rows "$BATS_TEST_TMPDIR/missing.tsv" 2 2
    assert_failure
    assert_output --partial "$BATS_TEST_TMPDIR/missing.tsv: cannot read"
}

@test "tsv_column prints one column and skips comments and blanks" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf '# header\none\ttwo\n\nthree\tfour\n' >"$table"
    run tsv_column "$table" 2
    assert_success
    assert_output $'two\nfour'
}

@test "tsv_column fails on a row without the column" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\ttwo\nthree\n' >"$table"
    run tsv_column "$table" 2
    assert_failure
    assert_output --partial "$table:2: 1 fields, expected at least 2"
}

@test "tsv_column refuses a column that is not a positive integer" {
    # shellcheck source=/dev/null
    source "$tsv_lib"
    printf 'one\ttwo\n' >"$table"
    run tsv_column "$table" 0
    assert_failure
    assert_output --partial "column 0 is not a positive integer"
}
