#!/usr/bin/env bats
# bats file_tags=lint
# The owner guard for the code that decides what CI runs (infra/scripts/check/ci-owner-guard.sh).
#
# A same-repo pull request runs the head's copy of the workflow file, and the
# workflow, the selector and the Pants graph decide which suites the one
# required check runs, so a diff that edits any of them must come from the
# owner. The guard is a script and not a workflow step so this suite can hold it
# to that.
#
#   bats infra/scripts/tests/ci-guard.bats
load ../../../tests/helpers

guard=infra/scripts/check/ci-owner-guard.sh
owner=smores56

setup() {
    [[ -x $guard ]] || fail "$guard is missing or not executable"
}

guard_on() {  # guard_on <actor> <path...>: the guard's status and output
    local actor=$1
    shift
    run bash -c 'printf "%s\n" "$@" | infra/scripts/check/ci-owner-guard.sh "$0" "$1"' \
        "$actor" "$owner" "$@"
}

@test "the owner may edit the Pants graph" {
    guard_on "$owner" BUILD
    assert_success
    assert_output ''
}

@test "another actor may not edit a checked-in BUILD target graph" {
    guard_on someone BUILD
    assert_failure 1
    assert_output --partial "BUILD decides this check"
    guard_on someone hosts/server/tests/BUILD
    assert_failure 1
    assert_output --partial "hosts/server/tests/BUILD decides this check"
}

@test "another actor may not edit the ownership or policy guard" {
    guard_on someone infra/scripts/check/pants-ownership.py
    assert_failure 1
    assert_output --partial "infra/scripts/check/pants-ownership.py decides this check"
    guard_on someone infra/scripts/check/pants-target-policy.py
    assert_failure 1
    assert_output --partial "infra/scripts/check/pants-target-policy.py decides this check"
}

@test "another actor may not edit a workflow" {
    guard_on someone .github/workflows/ci.yml
    assert_failure 1
    assert_output --partial ".github/workflows/ci.yml decides this check"
}

@test "another actor may not edit the Pants configuration" {
    guard_on someone pants.toml
    assert_failure 1
    assert_output --partial "pants.toml decides this check"
}

@test "another actor may land a diff that touches none of the guarded paths" {
    guard_on someone docs/secrets.md infra/scripts/deploy-update.sh
    assert_success
    assert_output ''
}

@test "a diff with no paths passes for any actor" {
    run bash -c 'infra/scripts/check/ci-owner-guard.sh "$0" "$1" </dev/null' someone "$owner"
    assert_success
    assert_output ''
}

@test "one guarded path among many fails the guard" {
    guard_on someone docs/secrets.md pants.toml infra/scripts/deploy-update.sh
    assert_failure 1
}

@test "the guard without its two arguments is a usage error" {
    run bash -c 'infra/scripts/check/ci-owner-guard.sh </dev/null'
    assert_failure 2
    assert_output --partial "usage:"
}
