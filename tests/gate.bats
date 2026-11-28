#!/usr/bin/env bats
# bats file_tags=lint
# tests/gate.sh says which suites run and in what order, and keeps a local
# ledger of what each suite cost. These hold the plan to tests/tags.sh, the
# order to the ledger, and the run to the plan: a plan that prints N suites
# must execute N suites, with no skip and no cache in between.
load helpers

gate=$repo_root/tests/gate.sh

setup() {
    export GATE_CACHE="$BATS_TEST_TMPDIR/cache"
    export GATE_SLOTS=2
    export GATE_LOCK_TIMEOUT=2
    export GATE_ADMIT_TIMEOUT=4
    mkdir -p "$GATE_CACHE"
    passing=$BATS_TEST_TMPDIR/passing.bats
    printf '@test "passes" { [ 1 -eq 1 ]; }\n' >"$passing"
    failing=$BATS_TEST_TMPDIR/failing.bats
    printf '@test "fails" { false; }\n' >"$failing"
}

seed_ledger() {  # seed_ledger <suite> <seconds> [<suite> <seconds>]...
    {
        printf '{"version":1,"suites":{'
        sep=''
        while [ $# -ge 2 ]; do
            printf '%s"%s":{"seconds":%s}' "$sep" "$1" "$2"
            sep=','
            shift 2
        done
        printf '}}\n'
    } >"$GATE_CACHE/timings.json"
}

planned() {  # planned: the suites a plan printed, in order (the output after the header)
    printf '%s\n' "$output" | tail -n +3
}

@test "plan prints the affected plan and where it came from" {
    run sh "$gate" plan tests/lint.bats
    assert_success
    assert_line "source: affected"
    assert_line "suites: 1"
    assert_line "tests/lint.bats"
}

@test "plan --full names every suite in the tree" {
    run sh "$gate" plan --full
    assert_success
    assert_line "source: full"
    total=$(find tests -name '*.bats' -type f | wc -l)
    assert_line "suites: $total"
    assert_equal "$(planned | wc -l)" "$total"
}

@test "a path no row claims is reported as a fallback, not as affected" {
    # The table's safety net runs everything; the plan has to say why, or the
    # next unclaimed path costs a full run with no signal.
    total=$(find tests -name '*.bats' -type f | wc -l)
    run sh "$gate" plan no/such/path.txt
    assert_success
    assert_line "source: fallback"
    assert_line "suites: $total"
}

@test "a harness change is an affected plan that happens to be every suite" {
    # tests/helpers.bash is in the `all` row, which is a claim like any other.
    total=$(find tests -name '*.bats' -type f | wc -l)
    run sh "$gate" plan tests/helpers.bash
    assert_success
    assert_line "source: affected"
    assert_line "suites: $total"
}

@test "plan orders the selected suites by what they last cost" {
    seed_ledger tests/lint.bats 30 tests/docs.bats 5
    run sh "$gate" plan tests/lint.bats tests/docs.bats
    assert_success
    assert_equal "$(planned | head -n1)" "tests/lint.bats"
    assert_equal "$(planned | tail -n1)" "tests/docs.bats"
}

@test "plan reads the order from the ledger, not from the table" {
    seed_ledger tests/lint.bats 5 tests/docs.bats 30
    run sh "$gate" plan tests/lint.bats tests/docs.bats
    assert_success
    assert_equal "$(planned | head -n1)" "tests/docs.bats"
    assert_equal "$(planned | tail -n1)" "tests/lint.bats"
}

@test "a suite with no recorded cost sorts last" {
    seed_ledger tests/lint.bats 12
    run sh "$gate" plan tests/lint.bats tests/docs.bats
    assert_success
    assert_equal "$(planned | head -n1)" "tests/lint.bats"
    assert_equal "$(planned | tail -n1)" "tests/docs.bats"
}

@test "run executes the plan and records what each suite cost" {
    run sh "$gate" run --suite "$passing"
    assert_success
    assert_output --partial "gate: explicit plan, 1 suites"
    assert_output --partial "exit 0"
    jq -e --arg suite "$passing" '.suites[$suite].seconds > 0' "$GATE_CACHE/timings.json"
}

@test "run fails when a suite fails, and records the failure" {
    run sh "$gate" run --suite "$failing"
    assert_failure
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
}

@test "a failing suite does not stop the others in the same run" {
    # No skip path: everything the plan prints executes, in one bats run, even
    # when an earlier suite is red.
    run sh "$gate" run --suite "$failing" --suite "$passing"
    assert_failure
    assert_equal "$(grep -c '<testsuite ' "$GATE_CACHE"/runs/*/report.xml)" 2
}

@test "each run writes to its own directory" {
    run sh "$gate" run --suite "$passing"
    assert_success
    run sh "$gate" run --suite "$passing"
    assert_success
    assert_equal "$(find "$GATE_CACHE/runs" -mindepth 1 -maxdepth 1 -type d | wc -l)" 2
}

@test "status reports the last run and the slowest suites" {
    run sh "$gate" run --suite "$passing"
    assert_success
    run sh "$gate" status
    assert_success
    assert_output --partial "last run"
    assert_output --partial "explicit plan"
    assert_output --partial "slowest suites recorded"
    assert_output --partial "$passing"
}

@test "status reports nothing recorded before the first run" {
    run sh "$gate" status
    assert_success
    assert_output --partial "no run recorded yet"
}

@test "a second run in the same worktree waits, then says who holds it" {
    slow=$BATS_TEST_TMPDIR/slow.bats
    printf '@test "slow" { sleep 3; }\n' >"$slow"
    sh "$gate" run --suite "$slow" >/dev/null 2>&1 &
    holder=$!
    sleep 1
    run env GATE_LOCK_TIMEOUT=1 sh "$gate" run --suite "$passing"
    assert_failure
    assert_output --partial "another run holds this worktree"
    wait "$holder"
}

@test "the worktree lock is released when the run ends" {
    slow=$BATS_TEST_TMPDIR/slow.bats
    printf '@test "slow" { sleep 1; }\n' >"$slow"
    run sh "$gate" run --suite "$slow"
    assert_success
    run sh "$gate" run --suite "$passing"
    assert_success
}

@test "status says when the tree is the one that last passed, and still runs nothing" {
    run sh "$gate" run --suite "$passing"
    assert_success
    run sh "$gate" status
    assert_success
    assert_output --partial "same tree as the last green run"
    # It is information: status prints it and runs nothing.
    assert_output --partial "nothing is skipped"
    assert_equal "$(find "$GATE_CACHE/runs" -mindepth 1 -maxdepth 1 -type d | wc -l)" 1
}

@test "the plan is exactly what tests/tags.sh selects" {
    # Ordering and naming are the runner's; the membership is the selector's.
    for path in tests/lint.bats tests/core/app-quadlets-images.bats docs/core/apps-tenant.md scripts/deploy-state.sh; do
        run sh "$gate" plan "$path"
        assert_success
        selected=$(sh "$repo_root/tests/tags.sh" "$path" | sed '/^$/d' | sort)
        assert_equal "$(planned | sed '/^$/d' | sort)" "$selected"
    done
}
