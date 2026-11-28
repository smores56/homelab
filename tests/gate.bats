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
    # The real lock directory belongs to whatever gate is running this suite;
    # a run of this file by gate.sh would otherwise block on its own lock.
    export GATE_LOCK_DIR="$BATS_FILE_TMPDIR/locks"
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

planned() {  # planned: the suites a plan printed, in order
    printf '%s\n' "$output" | awk 'seen { print } /^suites: / { seen = 1 }'
}

held() {  # held: the worktree lock file this checkout's gate takes
    printf '%s/worktree-%s.lock' "$GATE_LOCK_DIR" "$(printf '%s' "$repo_root" | cksum | cut -d' ' -f1)"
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
    jq -e --arg suite "$passing" '.suites[$suite] | has("seconds")' "$GATE_CACHE/timings.json"
    jq -e '.last.exit == 0' "$GATE_CACHE/timings.json"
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
    # Wait for the holder to take the lock, not for a fixed sleep: a loaded
    # machine must not turn this into a race.
    for _ in $(seq 1 50); do
        flock -n "$(held)" true 2>/dev/null || break
        sleep 0.1
    done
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
@test "a fallback needs a path that selects everything on its own" {
    # `.gitignore` is in `none` and selects nothing; paired with a harness file
    # it must not make the plan look like the table failed open.
    total=$(find tests -name '*.bats' -type f | wc -l)
    run sh "$gate" plan .gitignore tests/helpers.bash
    assert_success
    assert_line "source: affected"
    assert_line "suites: $total"
}

@test "run works from a subdirectory of the checkout" {
    run bash -c "cd '$repo_root/tests' && sh '$gate' plan tests/lint.bats"
    assert_success
    assert_line "source: affected"
    assert_line "tests/lint.bats"
}

@test "a one-job pool runs instead of failing" {
    # bats refuses --no-parallelize-within-files below two jobs; the runner
    # must not ask for it there.
    run env BATS_JOBS=1 sh "$gate" run --suite "$passing"
    assert_success
    assert_output --partial "exit 0"
}

@test "suites in different directories are recorded under their own paths" {
    mkdir -p "$BATS_TEST_TMPDIR/a" "$BATS_TEST_TMPDIR/b"
    printf '@test "one" { true; }\n' >"$BATS_TEST_TMPDIR/a/one.bats"
    printf '@test "two" { true; }\n' >"$BATS_TEST_TMPDIR/b/two.bats"
    run sh "$gate" run --suite "$BATS_TEST_TMPDIR/a/one.bats" --suite "$BATS_TEST_TMPDIR/b/two.bats"
    assert_success
    jq -e --arg a "$BATS_TEST_TMPDIR/a/one.bats" --arg b "$BATS_TEST_TMPDIR/b/two.bats" \
        '(.suites | has($a)) and (.suites | has($b))' "$GATE_CACHE/timings.json"
}

@test "two plans at once never hand each other their suite list" {
    # The cache is shared by every worktree, so anything a plan writes under a
    # fixed name in it can be swapped for another gate's plan.
    for _ in 1 2 3 4 5; do
        sh "$gate" plan --full >"$BATS_TEST_TMPDIR/full.out" &
        one=$!
        sh "$gate" plan tests/lint.bats >"$BATS_TEST_TMPDIR/one.out" &
        two=$!
        wait "$one" "$two"
        grep -qx "tests/lint.bats" "$BATS_TEST_TMPDIR/one.out" || return 1
        grep -qx "suites: 1" "$BATS_TEST_TMPDIR/one.out" || return 1
        grep -qx "source: full" "$BATS_TEST_TMPDIR/full.out" || return 1
    done
}

@test "a suite that leaves a daemon does not hold the locks" {
    # The lock descriptors are the runner's: a background process a suite
    # started must not inherit them, or the next push waits out the timeout.
    daemon=$BATS_TEST_TMPDIR/daemon.bats
    printf '@test "bg" { sleep 5 & }\n' >"$daemon"
    run sh "$gate" run --suite "$daemon"
    assert_success
    run flock -n "$(held)" true
    assert_success
}

# --- the hook -----------------------------------------------------------------
# git gives a pre-push hook the refs it is about to update on stdin. Which ref
# decides the plan: a push to main runs everything, a feature branch runs what
# its diff selects, and a delete runs nothing.

hook=$repo_root/.githooks/pre-push

hook_repo() {  # hook_repo: a checkout whose only gate is the hook and a stub runner
    hrepo=$BATS_TEST_TMPDIR/hookrepo
    calls=$BATS_TEST_TMPDIR/hook.calls
    mkdir -p "$hrepo/.githooks" "$hrepo/tests"
    cp "$hook" "$hrepo/.githooks/pre-push"
    cat >"$hrepo/tests/gate.sh" <<SH
#!/bin/sh
printf '%s\\n' "\$*" >>"$calls"
exit "\${STUB_EXIT:-0}"
SH
    chmod +x "$hrepo/tests/gate.sh"
    : >"$calls"
}

hook_push() {  # hook_push <stdin line>: run the hook as git would
    printf '%s\n' "$1" | sh "$hrepo/.githooks/pre-push"
}

zero=0000000000000000000000000000000000000000

@test "a feature branch push runs the affected plan" {
    hook_repo
    run hook_push "refs/heads/topic aaaa refs/heads/topic bbbb"
    assert_success
    assert_equal "$(cat "$calls")" "run --base origin/main"
}

@test "a push that updates main runs everything" {
    hook_repo
    run hook_push "refs/heads/main aaaa refs/heads/main bbbb"
    assert_success
    assert_equal "$(cat "$calls")" "run --base origin/main --full"
}

@test "a push to main among several refs still runs everything" {
    hook_repo
    printf '%s\n' "refs/heads/topic aaaa refs/heads/topic bbbb" | sh "$hrepo/.githooks/pre-push"
    : >"$calls"
    printf '%s\n' \
        "refs/heads/topic aaaa refs/heads/topic bbbb" \
        "refs/heads/main cccc refs/heads/main dddd" | sh "$hrepo/.githooks/pre-push"
    assert_equal "$(cat "$calls")" "run --base origin/main --full"
}

@test "GATE_FULL=1 forces the full plan on a feature branch" {
    hook_repo
    run env GATE_FULL=1 sh -c "printf '%s\\n' 'refs/heads/topic aaaa refs/heads/topic bbbb' | sh '$hrepo/.githooks/pre-push'"
    assert_success
    assert_equal "$(cat "$calls")" "run --base origin/main --full"
}

@test "a push that only deletes a ref runs nothing" {
    hook_repo
    run hook_push "refs/heads/main $zero refs/heads/gone bbbb"
    assert_success
    assert_equal "$(cat "$calls")" ""
}

@test "the hook hands the runner's verdict to git" {
    hook_repo
    run env STUB_EXIT=3 sh -c "printf '%s\\n' 'refs/heads/topic aaaa refs/heads/topic bbbb' | sh '$hrepo/.githooks/pre-push'"
    assert_failure 3
}
