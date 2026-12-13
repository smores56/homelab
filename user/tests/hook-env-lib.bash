# shellcheck shell=sh
# The git environment a hook exports, dropped so a test that makes a fixture
# repository does not commit into the checkout that is being pushed. Sourced by
# tests/helpers.bash, .githooks/pre-push, and the hook-env suite, so it stays
# POSIX.

unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY \
    GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_NAMESPACE \
    GIT_PREFIX GIT_QUARANTINE_PATH
