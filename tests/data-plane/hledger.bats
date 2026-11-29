#!/usr/bin/env bats
# bats file_tags=data-plane
# The ledger derivation: collector state and raw replica rows folded into hledger
# entries. It is its own suite because it is the one module here that reads the
# collector side of the package, so a collector change selects this suite and not
# the broker's.
#
# Static only: the input is fixture rows and the output is written to a temporary
# directory.
#
#   bats tests/data-plane/hledger.bats
#
# The module is the group of assertions and its cases are untouched, so a failure
# names the module it came from instead of a line in one shared log.
load ../helpers

group=data-plane

# lib/python/ is where the tests import from, and the suite before the split
# put only that on the path: a module has to resolve the same way here.
setup() {
    export PYTHONPATH="$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
}

# module_passes <test module>: discover over that one file, as the suite
# discovered the directory, and read the exit status. assert_success prints the
# module's own output, so a failure still carries unittest's traceback.
module_passes() {
    run python3 -m unittest discover -s "tests/$group" -t "tests/$group" -p "$1"
    assert_success
}

register "test_derived_hledger.py passes" module_passes "test_derived_hledger.py"
