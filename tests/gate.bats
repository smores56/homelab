#!/usr/bin/env bats
# bats file_tags=lint
# tests/gate.sh says which suites run and keeps a local ledger of what each
# suite cost. These hold the plan to tests/tags.sh and the run to the plan: a
# plan that prints N suites must execute N suites, with no skip and no cache in
# between, and a fallback says so rather than reading as an affected plan.
load helpers

gate=$repo_root/tests/gate.sh

setup() {
    # The outer gate may be a full run; a nested gate in these tests must not
    # inherit that or its own plan. The pytest overrides are per test too.
    unset GATE_FULL GATE_PYTEST_PYTHON GATE_PYTEST_VENV SKIPS_TSV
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

planned() {  # planned: the suites a plan printed, in order
    printf '%s\n' "$output" | awk 'seen { print } /^suites: / { seen = 1 }'
}

suite_count() {  # every machine suite in the tree, wherever it lives
    git -C "$repo_root" ls-files --cached --others --exclude-standard |
        awk '/\.bats$/ && $0 !~ /^user\//' | wc -l
}

pytest_dirs() {  # every tests directory pytest would collect, by its defaults
    find infra/lib/python apps -type d -name tests \
        -not -path '*/.venv/*' -not -path '*/__pycache__/*' |
        while IFS= read -r dir; do
            find "$dir" -type f \( -name 'test_*.py' -o -name '*_test.py' \) -print -quit |
                grep -q . && printf '%s\n' "$dir"
        done
}

@test "plan prints the affected plan and where it came from" {
    run sh "$gate" plan infra/tests/lint.bats
    assert_success
    assert_line "source: affected"
    assert_line "suites: 1"
    assert_line "infra/tests/lint.bats"
}

@test "plan --full names every suite in the tree" {
    run sh "$gate" plan --full
    assert_success
    assert_line "source: full"
    total=$(suite_count)
    assert_line "suites: $total"
    assert_equal "$(planned | wc -l)" "$total"
}

@test "a path no row claims is reported as a fallback, not as affected" {
    # The table's safety net runs everything; the plan has to say why, or the
    # next unclaimed path costs a full run with no signal.
    total=$(suite_count)
    run sh "$gate" plan no/such/path.txt
    assert_success
    assert_line "source: fallback"
    assert_line "suites: $total"
}

@test "a harness change is an affected plan that happens to be every suite" {
    # tests/helpers.bash is in the `all` row, which is a claim like any other.
    total=$(suite_count)
    run sh "$gate" plan tests/helpers.bash
    assert_success
    assert_line "source: affected"
    assert_line "suites: $total"
}

@test "the shared helper resolves the checkout from a sandbox root" {
    # A hermetic Pants target sets CHROOT={chroot}; the helper must take that
    # root and its declared vendored libraries instead of $HOME.
    sandbox=$BATS_TEST_TMPDIR/sandbox
    mkdir -p "$sandbox"
    run env -u BATS_LIB_DEST CHROOT="$sandbox" BATS_TEST_DIRNAME="$sandbox/tests" bash -c '
        bats_load_library() { :; }
        source "$1"
        printf "%s\n%s\n" "$repo_root" "$BATS_LIB_PATH"
    ' _ "$repo_root/tests/helpers.bash"
    assert_success
    assert_line "$sandbox"
    assert_line "$sandbox/tests/vendor/bats"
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

# A failing suite's junit time covers only the tests bats reached before it went
# red, and a suite that dies in its first seconds records ~0.06s. Folding that
# over a real cost is how the plan loses the length-first ordering it exists for,
# so a failure keeps the last cost recorded and says the suite is failing.
@test "a failing run keeps the cost the suite passed with" {
    suite=$BATS_TEST_TMPDIR/flaky.bats
    printf '@test "flaky" { [ -z "${FAIL:-}" ]; }\n' >"$suite"
    run sh "$gate" run --suite "$suite"
    assert_success
    printf '{"version":1,"suites":{"%s":{"seconds":42}}}\n' "$suite" >"$GATE_CACHE/timings.json"

    run env FAIL=1 sh "$gate" run --suite "$suite"
    assert_failure
    jq -e --arg suite "$suite" '.suites[$suite].seconds == 42' "$GATE_CACHE/timings.json"
    jq -e --arg suite "$suite" '.suites[$suite].failed' "$GATE_CACHE/timings.json"
}

@test "a suite that has never passed is still recorded when it fails" {
    run sh "$gate" run --suite "$failing"
    assert_failure
    jq -e --arg suite "$failing" \
        '(.suites[$suite].seconds | type) == "number" and .suites[$suite].failed' \
        "$GATE_CACHE/timings.json"
}

# The ledger is machine-local and never pruned itself: it held 179 entries for 81
# suites, all of them for files that no longer exist, which the plan then reads
# as suites to order. A write drops what the tree no longer has.
@test "a write drops the entries of suites that no longer exist" {
    printf '{"version":1,"suites":{"tests/core/gone.bats":{"seconds":9},"infra/tests/lint.bats":{"seconds":1}}}\n' \
        >"$GATE_CACHE/timings.json"

    run sh "$gate" run --suite "$passing"
    assert_success
    jq -e '.suites | has("tests/core/gone.bats") | not' "$GATE_CACHE/timings.json"
    jq -e '.suites | has("infra/tests/lint.bats")' "$GATE_CACHE/timings.json"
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

@test "status says when the tree is the one that last passed, and still runs nothing" {
    run sh "$gate" run --suite "$passing"
    assert_success
    run sh "$gate" status
    assert_success
    assert_output --partial "same tree as the last green run"
    # It is information: status prints it and runs nothing.
    assert_output --partial "every planned suite ran"
    assert_equal "$(find "$GATE_CACHE/runs" -mindepth 1 -maxdepth 1 -type d | wc -l)" 1
}

@test "the plan is exactly what tests/tags.sh selects" {
    # Ordering and naming are the runner's; the membership is the selector's.
    for path in infra/tests/lint.bats hosts/server/tests/app-quadlets-images.bats docs/secrets.md infra/scripts/deploy-state.sh; do
        run sh "$gate" plan "$path"
        assert_success
        selected=$(sh "$repo_root/tests/tags.sh" "$path" | sed '/^$/d' | sort)
        assert_equal "$(planned | sed '/^$/d' | sort)" "$selected"
    done
}
@test "a fallback needs a path that selects everything on its own" {
    # `.gitignore` is in `none` and selects nothing; paired with a harness file
    # it must not make the plan look like the table failed open.
    total=$(suite_count)
    run sh "$gate" plan .gitignore tests/helpers.bash
    assert_success
    assert_line "source: affected"
    assert_line "suites: $total"
}

@test "run works from a subdirectory of the checkout" {
    run bash -c "cd '$repo_root/tests' && sh '$gate' plan infra/tests/lint.bats"
    assert_success
    assert_line "source: affected"
    assert_line "infra/tests/lint.bats"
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
        sh "$gate" plan infra/tests/lint.bats >"$BATS_TEST_TMPDIR/one.out" &
        two=$!
        wait "$one" "$two"
        grep -qx "infra/tests/lint.bats" "$BATS_TEST_TMPDIR/one.out" || return 1
        grep -qx "suites: 1" "$BATS_TEST_TMPDIR/one.out" || return 1
        grep -qx "source: full" "$BATS_TEST_TMPDIR/full.out" || return 1
    done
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

@test "plan selects pytest directories by package" {
    run sh "$gate" plan infra/lib/python/data_plane/model.py
    assert_success
    assert_line "pytest: 1 directory"
    assert_line "infra/lib/python/data_plane/tests"

    run sh "$gate" plan apps/agent_media/mail.py
    assert_success
    assert_line "pytest: 1 directory"
    assert_line "apps/agent_media/tests"

    total=$(pytest_dirs | wc -l)
    run sh "$gate" plan pyproject.toml
    assert_success
    assert_line "pytest: $total directories"

    run sh "$gate" plan infra/tests/lint.bats
    assert_success
    assert_line "pytest: none"
}

@test "run executes the selected pytest directories and records them" {
    fake=$BATS_TEST_TMPDIR/fake-pytest
    printf '#!/bin/sh\nexit 0\n' >"$fake"
    chmod +x "$fake"

    run env GATE_PYTEST_PYTHON="$fake" sh "$gate" run apps/agent_egress/proxy.py
    assert_success
    assert_output --partial "gate: pytest apps/agent_egress/tests"
    jq -e '.pytest.last.exit == 0' "$GATE_CACHE/timings.json"
    jq -e '.pytest.last.dirs == ["apps/agent_egress/tests"]' "$GATE_CACHE/timings.json"
    jq -e '.last.pytest_dirs == 1' "$GATE_CACHE/timings.json"
}

@test "a pytest failure fails the run and is recorded" {
    fake=$BATS_TEST_TMPDIR/failing-pytest
    printf '#!/bin/sh\nexit 1\n' >"$fake"
    chmod +x "$fake"

    run env GATE_PYTEST_PYTHON="$fake" sh "$gate" run apps/agent_egress/proxy.py
    assert_failure
    jq -e '.pytest.last.exit != 0' "$GATE_CACHE/timings.json"
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
}

@test "pytest-dirs selects package tests and falls back to all" {
    run sh -c "printf '%s\n' infra/lib/python/data_plane/model.py | sh tests/pytest-dirs.sh"
    assert_success
    assert_output "infra/lib/python/data_plane/tests"

    run sh -c "printf '%s\n' apps/agent_media/mail.py | sh tests/pytest-dirs.sh"
    assert_success
    assert_output "apps/agent_media/tests"

    run sh -c "printf '%s\n' apps/_shared/proxy_core.py | sh tests/pytest-dirs.sh"
    assert_success
    assert_line "apps/_shared/tests"
    assert_line "apps/tinyfish_proxy/tests"

    # A tests directory with no Python test file is not pytest's: the Pkl and
    # bats suite beside the OPDShelf model must not select pytest.
    run sh -c "printf '%s\n' apps/opdshelf/opdshelf.pkl | sh tests/pytest-dirs.sh"
    assert_success
    assert_output ""

    run sh tests/pytest-dirs.sh --all
    assert_success
    refute_line "apps/opdshelf/tests"

    total=$(pytest_dirs | wc -l)
    run sh -c "printf '%s\n' pyproject.toml | sh tests/pytest-dirs.sh"
    assert_success
    assert_equal "$(printf '%s\n' "$output" | sed '/^$/d' | wc -l)" "$total"

    run sh -c "printf '%s\n' infra/tests/lint.bats | sh tests/pytest-dirs.sh"
    assert_success
    assert_output ""
}

@test "a red bats phase stays red when pytest passes" {
    fake_bin=$BATS_TEST_TMPDIR/bats-bin
    mkdir -p "$fake_bin"
    cat >"$fake_bin/bats" <<'SH'
#!/bin/sh
out=''
while [ $# -gt 0 ]; do
    case $1 in
        -o) out=$2; shift 2 ;;
        *) shift ;;
    esac
done
mkdir -p "$out"
cat >"$out/report.xml" <<'XML'
<?xml version="1.0"?>
<testsuites><testsuite name="fake" tests="1" failures="1" errors="0" time="0.1"><testcase name="fake"><failure/></testcase></testsuite></testsuites>
XML
exit 1
SH
    chmod +x "$fake_bin/bats"
    pass=$BATS_TEST_TMPDIR/pass-pytest
    printf '#!/bin/sh\nexit 0\n' >"$pass"
    chmod +x "$pass"

    run env PATH="$fake_bin:$PATH" GATE_PYTEST_PYTHON="$pass" \
        sh "$gate" run apps/agent_egress/proxy.py
    assert_failure
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
    jq -e '.pytest.last.exit == 0' "$GATE_CACHE/timings.json"
}

@test "an explicit usable pytest venv is trusted" {
    venv=$BATS_TEST_TMPDIR/explicit-venv
    mkdir -p "$venv/bin"
    printf '#!/bin/sh\ncase "$1" in -c) exit 0 ;; esac\nexit 0\n' >"$venv/bin/python"
    chmod +x "$venv/bin/python"

    run env GATE_PYTEST_VENV="$venv" sh "$gate" run apps/agent_egress/proxy.py
    assert_success
    assert_output --partial "gate: pytest apps/agent_egress/tests"
}

@test "a missing pytest interpreter fails instead of skipping" {
    run env GATE_PYTEST_PYTHON="$BATS_TEST_TMPDIR/missing" \
        sh "$gate" run apps/agent_egress/proxy.py
    assert_failure
    assert_output --partial "not executable"
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
}

@test "a skip without a budget row fails the gate and the ledger" {
    suite=$BATS_TEST_TMPDIR/skipping.bats
    printf '@test "skips" { skip "no tool"; }\n' >"$suite"

    run sh "$gate" run --suite "$suite"
    assert_failure
    assert_output --partial "the skip budget failed"
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
    jq -e '.last.skipped == 1' "$GATE_CACHE/timings.json"
}
