#!/usr/bin/env bats
# Sourcing hook-env-lib.bash must drop the git environment a hook exports, or a
# test that makes a fixture repo commits into the checkout that is being pushed.
load helpers

@test "sourcing hook-env-lib.bash drops the hook's git environment" {
    run env GIT_DIR=/nope GIT_WORK_TREE=/nope GIT_INDEX_FILE=/nope bash -c \
        '. "$1/tests/hook-env-lib.bash"; printf "%s|%s|%s\n" "${GIT_DIR:-}" "${GIT_WORK_TREE:-}" "${GIT_INDEX_FILE:-}"' \
        sh "$dotfiles_root"
    assert_success
    assert_output "||"
}
