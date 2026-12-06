#!/usr/bin/env bats
# bats file_tags=lint
# tests/skips.sh holds a bats run to tests/skips.tsv: a skip without a budget
# row, or one over its budget, is a failure. These pin the mapping and both
# failure modes without running a real suite.
load helpers

skips=$repo_root/tests/skips.sh

setup() {
    budget=$BATS_TEST_TMPDIR/budget.tsv
    report=$BATS_TEST_TMPDIR/report.xml
    : >"$budget"
}

write_report() { # <testsuite name> <skipped>
    printf '<?xml version="1.0"?>\n<testsuites><testsuite name="%s" tests="1" failures="0" errors="0" skipped="%s" time="0.1"></testsuite></testsuites>\n' \
        "$1" "$2" >"$report"
}

@test "a suite that skips without a budget row fails" {
    write_report "core/foo.bats" 1
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/gate.bats
    assert_failure
    assert_output --partial "tests/core/foo.bats has 1 skipped but no budget row"
}

@test "a suite within its budget passes" {
    printf 'tests/core/foo.bats\t2\tnft is absent\n' >"$budget"
    write_report "core/foo.bats" 1
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/gate.bats
    assert_success
    assert_output --partial "tests/core/foo.bats has 1/2"
}

@test "a suite over its budget fails" {
    printf 'tests/core/foo.bats\t0\tnft is absent\n' >"$budget"
    write_report "core/foo.bats" 1
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/gate.bats
    assert_failure
    assert_output --partial "budget 0"
}

@test "a report with no skips passes without a row" {
    write_report "core/foo.bats" 0
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/gate.bats
    assert_success
    assert_output "skips: none"
}

@test "a suite name maps through the first suite's directory" {
    printf 'tests/core/foo.bats\t2\tnft is absent\n' >"$budget"
    write_report "foo.bats" 1
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/core/gate.bats
    assert_success
    assert_output --partial "tests/core/foo.bats has 1/2"
}

@test "an absolute suite path maps to the repository-relative path" {
    printf 'tests/foo.bats\t2\tnft is absent\n' >"$budget"
    write_report "$repo_root/tests/foo.bats" 1
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/gate.bats
    assert_success
    assert_output --partial "tests/foo.bats has 1/2"
}

@test "duplicate suite rows are summed against one budget" {
    printf 'tests/core/foo.bats\t2\tnft is absent\n' >"$budget"
    printf '<?xml version="1.0"?>\n<testsuites>\n<testsuite name="core/foo.bats" tests="1" failures="0" errors="0" skipped="2" time="0.1"></testsuite>\n<testsuite name="core/foo.bats" tests="1" failures="0" errors="0" skipped="2" time="0.1"></testsuite>\n</testsuites>\n' >"$report"
    run env SKIPS_TSV="$budget" sh "$skips" "$report" tests/gate.bats
    assert_failure
    assert_output --partial "has 4 skipped, budget 2"
}

@test "a relative report path resolves from the caller's cwd" {
    printf 'tests/core/foo.bats\t2\tnft is absent\n' >"$budget"
    write_report "core/foo.bats" 1
    run sh -c "cd '$BATS_TEST_TMPDIR' && SKIPS_TSV='$budget' sh '$skips' report.xml tests/gate.bats"
    assert_success
    assert_output --partial "tests/core/foo.bats has 1/2"
}
