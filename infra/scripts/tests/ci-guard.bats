#!/usr/bin/env bats
# bats file_tags=lint
# The owner guard for the code that decides what CI runs (infra/scripts/check/ci-owner-guard.sh).
#
# A same-repo pull request runs the head's copy of the workflow file, and the
# workflow, the mise task config and the retained guards decide which checks the
# one required check runs, so a diff that edits any of them must come from the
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

@test "the owner may edit the mise task graph" {
    guard_on "$owner" mise.toml
    assert_success
    assert_output ''
    guard_on "$owner" units/homelab/mise.toml
    assert_success
    assert_output ''
}

@test "another actor may not edit a mise task config or lockfile" {
    guard_on someone mise.toml
    assert_failure 1
    assert_output --partial "mise.toml decides this check"
    guard_on someone mise.lock
    assert_failure 1
    assert_output --partial "mise.lock decides this check"
    guard_on someone units/homelab/mise.toml
    assert_failure 1
    assert_output --partial "units/homelab/mise.toml decides this check"
}

@test "another actor may not edit the retained check guards" {
    guard_on someone infra/scripts/check/action-pins.sh
    assert_failure 1
    assert_output --partial "infra/scripts/check/action-pins.sh decides this check"
    guard_on someone infra/scripts/check/pr-secret-boundary.sh
    assert_failure 1
    assert_output --partial "infra/scripts/check/pr-secret-boundary.sh decides this check"
    guard_on someone units/tooling/src/homelab/tooling/secrets.py
    assert_failure 1
    assert_output --partial "units/tooling/src/homelab/tooling/secrets.py decides this check"
}

@test "another actor may not edit a workflow or composite action" {
    guard_on someone .github/workflows/ci.yml
    assert_failure 1
    assert_output --partial ".github/workflows/ci.yml decides this check"
    guard_on someone .github/actions/install-ci-tools/action.yml
    assert_failure 1
    assert_output --partial ".github/actions/install-ci-tools/action.yml decides this check"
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
    guard_on someone docs/secrets.md mise.toml infra/scripts/deploy-update.sh
    assert_failure 1
}

@test "the guard without its two arguments is a usage error" {
    run bash -c 'infra/scripts/check/ci-owner-guard.sh </dev/null'
    assert_failure 2
    assert_output --partial "usage:"
}
