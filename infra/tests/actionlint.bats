#!/usr/bin/env bats
# bats file_tags=actionlint
# The workflow linter, run the way CI's check job runs every selected suite.
#
#   bats infra/tests/actionlint.bats
#
# actionlint is a mise tool, not a host one, so a host without it reports a skip
# that names the reason instead of passing on an absent binary. CI installs the
# pinned version, so a workflow edit is linted there instead of skipping.
load ../../tests/helpers

@test "the workflows pass actionlint" {
    command -v actionlint >/dev/null 2>&1 ||
        skip "actionlint is not on PATH (mise installs it; CI installs the pinned binary)"
    run actionlint
    assert_success
}
