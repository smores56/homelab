#!/usr/bin/env bats
# bats file_tags=data-plane
# The source contract: per-field authority, capabilities, fidelity limits, and
# the validation every replica relies on. The broker stack that shared this
# package was deleted with the retired access layer (#995, #988); the model
# still guards the collectors and the ledger derivation.
#
#   bats tests/data-plane/model.bats
load ../helpers

group=data-plane

setup() {
    export PYTHONPATH="$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
}

@test "test_model.py passes" {
    run python3 -m unittest discover -s "tests/$group" -t "tests/$group" -p test_model.py
    assert_success
}
