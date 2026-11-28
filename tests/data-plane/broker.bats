#!/usr/bin/env bats
# bats file_tags=data-plane
# The broker and the effect surface it guards: read authorization per workload
# identity, an intent written through the broker, approval and confirmation
# before a consequential effect, and the journal entries those writes leave.
#
# Static only: no cluster, no credentials, no network. Fixtures are in memory and
# every effect is a stand-in, so a refusal is proved without a packet leaving the
# process.
#
#   bats tests/data-plane/broker.bats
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
# selects, so the reader of `broker.py` and the reader of `identity.py` are
# separate files and a glob would put every module in every one of them.
register "test_broker.py passes" module_passes "test_broker.py"
register "test_broker_effects.py passes" module_passes "test_broker_effects.py"
register "test_approval.py passes" module_passes "test_approval.py"
register "test_confirmation.py passes" module_passes "test_confirmation.py"
