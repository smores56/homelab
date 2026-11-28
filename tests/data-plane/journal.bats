#!/usr/bin/env bats
# bats file_tags=data-plane
# The write path as it is recorded: an intent built and applied, the append-only
# event log, and the broker's journal of what it did and what it refused. The
# three are one suite because each is the other's reader -- an intent is meaningless
# without the entry it appends, and the journal is replayed through the log.
#
# Static only: every log is a temporary directory and the clock is injected.
#
#   bats tests/data-plane/journal.bats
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
# selects, so the reader of `broker.py` and the reader of `intents.py` are
# separate files and a glob would put every module in every one of them.
register "test_intents.py passes" module_passes "test_intents.py"
register "test_event_log.py passes" module_passes "test_event_log.py"
register "test_broker_journal.py passes" module_passes "test_broker_journal.py"
