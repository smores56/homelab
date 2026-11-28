#!/usr/bin/env bats
# bats file_tags=data-plane
# Workload identity and the source contract beneath it: signed claims, the
# capability plane a profile may reach, expiry and tamper refusals, the canonical
# encoding every signature is taken over, and the contract model those claims are
# checked against.
#
# Static only: the key is a test constant and the clock is injected, so nothing
# here reads a secret store or waits for a deadline.
#
#   bats tests/data-plane/identity.bats
#
# Each test module is its own test -- the module is the group of assertions and
# its cases are untouched -- so a failure names the module it came from instead of
# a line in one shared log.
load ../helpers

group=data-plane

# libs/ is where the tests import from, and the suite before the split put only
# that on the path: a module has to resolve the same way here.
setup() {
    export PYTHONPATH="$repo_root/libs${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
}

# module_passes <test module>: discover over that one file, as the suite
# discovered the directory, and read the exit status. assert_success prints the
# module's own output, so a failure still carries unittest's traceback.
module_passes() {
    run python3 -m unittest discover -s "tests/$group" -t "tests/$group" -p "$1"
    assert_success
}

# The modules are listed rather than globbed: a suite is what a changed path
# selects, so the reader of `identity.py` and the reader of `broker.py` are
# separate files and a glob would put every module in every one of them.
register "test_identity.py passes" module_passes "test_identity.py"
register "test_model.py passes" module_passes "test_model.py"
