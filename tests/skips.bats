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

target_root() { # the smallest checkout tests/bats-target.sh needs for a suite
    target=$BATS_TEST_TMPDIR/target
    mkdir -p "$target/tests" "$target/suite"
    cp "$repo_root/tests/bats-target.sh" "$repo_root/tests/skips.sh" "$target/tests/"
    printf '%s\n' '@test "skipped" { skip "the tool is absent here"; }' \
        >"$target/suite/demo.bats"
}

@test "the target wrapper fails a suite whose skip has no budget row" {
    target_root
    : >"$target/tests/skips.tsv"
    run env -u SKIPS_TSV CHROOT="$target" "$target/tests/bats-target.sh" suite/demo.bats
    assert_failure
    assert_output --partial "skips: suite/demo.bats has 1 skipped but no budget row"
}

@test "the target wrapper passes a suite whose skip is within its budget" {
    target_root
    printf 'suite/demo.bats\t1\tthe tool is absent here\n' >"$target/tests/skips.tsv"
    run env -u SKIPS_TSV CHROOT="$target" "$target/tests/bats-target.sh" suite/demo.bats
    assert_success
    assert_output --partial "skips: suite/demo.bats has 1/1"
    jq -e '.suite == "suite/demo.bats" and .skipped == 1 and .exit == 0 and
        (.seconds | type) == "number" and (.finished_at | type) == "number"' \
        "$target/gate-artifact.json"
}

@test "the target wrapper writes a failing artifact when the skip budget fails" {
    target_root
    : >"$target/tests/skips.tsv"
    run env -u SKIPS_TSV CHROOT="$target" "$target/tests/bats-target.sh" suite/demo.bats
    assert_failure
    assert_output --partial "no budget row"
    jq -e '.suite == "suite/demo.bats" and .skipped == 1 and .exit != 0' \
        "$target/gate-artifact.json"
}

@test "the workspace target writes its artifact through the gate scratch directory" {
    target_root
    scratch=$BATS_TEST_TMPDIR/scratch
    scratch_artifacts=$scratch/artifacts
    mkdir -p "$target/.pants.d" "$scratch_artifacts"
    ln -s "$scratch_artifacts" "$target/.pants.d/gate-artifacts"
    printf 'suite/demo.bats\t1\tthe tool is absent here\n' >"$target/tests/skips.tsv"
    run env -u SKIPS_TSV -u CHROOT "$target/tests/bats-target.sh" suite/demo.bats
    assert_success
    count=$(find "$scratch_artifacts" -maxdepth 1 -type f -name '*.json' | wc -l | tr -d ' ')
    assert_equal "$count" 1
    artifact=$(find "$scratch_artifacts" -maxdepth 1 -type f -name '*.json')
    jq -e '.suite == "suite/demo.bats" and .skipped == 1 and .exit == 0' "$artifact"
}
