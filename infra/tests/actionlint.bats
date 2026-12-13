#!/usr/bin/env bats
# bats file_tags=actionlint
# The workflow linter, run the way CI's check job runs every selected suite.
#
#   bats infra/tests/actionlint.bats
#
# actionlint is a mise tool, not a host one, so a host without it reports a skip
# that names the reason instead of passing on an absent binary.
load ../../tests/helpers

@test "the workflows pass actionlint" {
    command -v actionlint >/dev/null 2>&1 ||
        skip "actionlint is not on PATH (mise installs it; CI runs this suite without it and the run skips)"
    run actionlint
    assert_success
}
