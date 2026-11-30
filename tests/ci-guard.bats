#!/usr/bin/env bats
# bats file_tags=lint
# The owner guard for the code that decides what CI runs (scripts/check/ci-owner-guard.sh).
#
# A same-repo pull request runs the head's copy of the workflow file, and the
# workflow plus the selector decide which suites the one required check runs, so
# a diff that edits any of them must come from the owner. The guard is a script
# and not a workflow step so this suite can hold it to that.
#
#   bats tests/ci-guard.bats
load helpers

guard=scripts/check/ci-owner-guard.sh
owner=smores56

setup() {
    [[ -x $guard ]] || fail "$guard is missing or not executable"
}

guard_on() {  # guard_on <actor> <path...>: the guard's status and output
    local actor=$1
    shift
    run bash -c 'printf "%s\n" "$@" | scripts/check/ci-owner-guard.sh "$0" "$1"' \
        "$actor" "$owner" "$@"
}

@test "the owner may edit the selector" {
    guard_on "$owner" tests/tags.sh
    assert_success
    assert_output ''
}

@test "another actor may not edit the selector" {
    guard_on someone tests/tags.sh
    assert_failure 1
    assert_output --partial "tests/tags.sh decides this check"
}

@test "another actor may not edit the selector's table" {
    guard_on someone tests/tags.tsv
    assert_failure 1
    assert_output --partial "tests/tags.tsv decides this check"
}

@test "another actor may not tier a suite out of the push" {
    guard_on someone tests/nightly.txt
    assert_failure 1
    assert_output --partial "tests/nightly.txt decides this check"
}

@test "another actor may not edit a workflow" {
    guard_on someone .github/workflows/ci.yml
    assert_failure 1
    assert_output --partial ".github/workflows/ci.yml decides this check"
}

@test "another actor may land a diff that touches none of the guarded paths" {
    guard_on someone docs/apps-tenant.md scripts/deploy-update.sh
    assert_success
    assert_output ''
}

@test "a diff with no paths passes for any actor" {
    run bash -c 'scripts/check/ci-owner-guard.sh "$0" "$1" </dev/null' someone "$owner"
    assert_success
    assert_output ''
}

@test "one guarded path among many fails the guard" {
    guard_on someone docs/apps-tenant.md tests/tags.tsv scripts/deploy-update.sh
    assert_failure 1
}

@test "the guard without its two arguments is a usage error" {
    run bash -c 'scripts/check/ci-owner-guard.sh </dev/null'
    assert_failure 2
    assert_output --partial "usage:"
}
