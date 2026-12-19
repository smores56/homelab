#!/usr/bin/env bats
# bats file_tags=lint
# The lint group's chain, one test per command it runs.
#
#   bats infra/tests/lint.bats
#
# The group chains its commands with `&&`, so the first failure hides every one
# behind it; here each is its own test and a run reports all that fail. The
# command lines stay byte-identical to the group table's and build their file
# lists from `git ls-files` the same way, so a test fails for the reason the
# group would. SC2046 is waived on those lines: the word split the group's own
# unquoted command substitutions perform is the behaviour under test.
load ../../tests/helpers

load ../../tests/helpers-git
@test "the tracked yaml passes yamllint" {
    # shellcheck disable=SC2046
    run yamllint -c .yamllint.yaml $(machine_files '*.yaml' '*.yml')
    assert_success
}

@test "every shell script passes shellcheck" {
    # shellcheck disable=SC2046
    run shellcheck infra/scripts/*.sh infra/scripts/lib/*.sh infra/scripts/check/*.sh infra/lib/shell/*.bash .githooks/* hosts/*/scripts/*.sh hosts/*/check.sh hosts/*/check/*.sh apps/materia/components/*/*.sh $(machine_files 'tests/*.sh' 'tests/*/*.sh' 'tests/*.bash' 'tests/*/*.bash')
    assert_success
}

@test "every bats file passes shellcheck at warning severity" {
    # shellcheck disable=SC2046
    run shellcheck --severity=warning -e SC2030,SC2031,SC2034,SC2154 $(machine_files '*.bats')
    assert_success
}

@test "no retired agent framework brand remains" {
    assert_no_retired_agent_brand
}

@test "every remote action is pinned to a full commit sha" {
    run infra/scripts/check/action-pins.sh
    assert_success
}

@test "no pull_request workflow reads a secret outside the exempt one" {
    run infra/scripts/check/pr-secret-boundary.sh
    assert_success
}

@test "CODEOWNERS and the critical doc agree" {
    run infra/scripts/check/codeowners.sh
    assert_success
}

# The checker is the only reader of the two lists, and the doc is the human
# copy: a pattern that grew on one side has to fail. Each fixture is a throwaway
# git root because the checker cd's to `git rev-parse --show-toplevel`.
codeowners_fixture() {  # codeowners doc
    fixture=$BATS_TEST_TMPDIR/repo
    mkdir -p "$fixture/infra/scripts/check" "$fixture/docs"
    cp infra/scripts/check/codeowners.sh "$fixture/infra/scripts/check/"
    printf '%s' "$1" >"$fixture/CODEOWNERS"
    printf '%s' "$2" >"$fixture/docs/kanbei-critical.md"
    git -C "$fixture" init -q
}

codeowners_run() {
    run bash -c 'cd "$1" && bash infra/scripts/check/codeowners.sh' _ "$fixture"
}

@test "the CODEOWNERS check refuses a pattern only CODEOWNERS lists" {
    codeowners_fixture '* @smores56
hosts/ @smores56
' '| Pattern | Owner | Why it is Kanbei-critical |
| --- | --- | --- |
'
    codeowners_run
    assert_failure
    assert_output --partial "missing row for CODEOWNERS pattern 'hosts/'"
}

@test "the CODEOWNERS check refuses a pattern only the critical doc lists" {
    codeowners_fixture '* @smores56
' '| Pattern | Owner | Why it is Kanbei-critical |
| --- | --- | --- |
| `hosts/` | @smores56 | a host image |
'
    codeowners_run
    assert_failure
    assert_output --partial "missing owner entry for 'hosts/'"
}

@test "the CODEOWNERS check refuses a file without the default owner" {
    codeowners_fixture 'hosts/ @smores56
' '| Pattern | Owner | Why it is Kanbei-critical |
| --- | --- | --- |
| `hosts/` | @smores56 | a host image |
'
    codeowners_run
    assert_failure
    assert_output --partial "missing owner entry for '*'"
}

@test "every image has a declared owner beside its source" {
    run infra/scripts/check/app-images.sh
    assert_success
}

@test "every path follows the naming, layout, unit and image conventions" {
    run infra/scripts/check/conventions.sh
    assert_success
}

@test "no python module is imported by no code and no test" {
    run infra/scripts/check/orphans.py
    assert_success
}

@test "the python is formatted with ruff" {
    run uv run --frozen ruff format --check .
    assert_success
}

@test "ruff finds nothing" {
    run uv run --frozen ruff check .
    assert_success
}

@test "ty finds nothing" {
    run uv run --frozen ty check
    assert_success
}

@test "the tracked shell is formatted with shfmt" {
    # shellcheck disable=SC2046  # the group's own word split is under test
    run shfmt -d $(machine_files '*.sh' 'infra/lib/shell/*.bash')
    assert_success
}

@test "the branch adds no whitespace errors" {
    run diff_check
    assert_success
}

# diff_check: the group's compound verbatim, against ${BASE:-origin/main} when
# that ref exists and HEAD^1 otherwise. SC1075 is waived because the `else if`
# is the table's own text, kept so the two cannot drift.
diff_check() {
    # shellcheck disable=SC1075
    if git rev-parse --verify -q "${BASE:-origin/main}" >/dev/null; then git diff --check "${BASE:-origin/main}" -- . ':(exclude)user/**'; else if ! git diff --check HEAD^1 -- . ':(exclude)user/**' 2>/dev/null; then git diff --check -- . ':(exclude)user/**'; fi; fi
}
