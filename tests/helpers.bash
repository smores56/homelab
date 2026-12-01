# shellcheck shell=bash
# Sourced by every .bats file: the checkout the scripts run against, the pinned
# assertion libraries, and the table helper a suite needs.

# `load` may hand over a bare name, so fall back to the test's own dir.
helpers_dir=$(dirname -- "${BASH_SOURCE[0]}")
case $helpers_dir in /*) ;; *) helpers_dir=$BATS_TEST_DIRNAME ;; esac
# shellcheck disable=SC2034 # the suites read it
repo_root=$(CDPATH='' cd -- "$helpers_dir/.." && pwd -P)

# The shared packages are imported by name, the way every consumer names them:
# a suite puts lib/python on the path, exactly as an image's program resolves the
# installed package.
PYTHONPATH="$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH

# bats searches only $BATS_LIB_PATH, which defaults to /usr/lib/bats: no root
# here, and the same path on every host. Assigned, never appended: an inherited
# entry could shadow the pinned library. scripts/install-ci-tools.sh fills it.
BATS_LIB_PATH=${BATS_LIB_DEST:-${XDG_DATA_HOME:-$HOME/.local/share}/bats}
export BATS_LIB_PATH
bats_load_library bats-support
bats_load_library bats-assert

# The suites exercise scripts that expect the checkout as their cwd.
cd "$repo_root" || return 1

# assert_contains <haystack> <needle>: for output a suite captured itself
# (assert_output reads only `$output`, which `run` fills).
assert_contains() {
    if [[ $1 != *"$2"* ]]; then
        printf 'missing %q in:\n%s\n' "$2" "$1" >&2
        return 1
    fi
}

# count_in <file> <pattern>: how many lines carry the pattern. A file the subject
# never wrote is zero calls, not a reader error.
count_in() {
    local n
    n=$(grep -c -- "$2" "$1" 2>/dev/null) || n=${n:-0}
    printf '%s\n' "${n:-0}"
}

# json_is <doc> <jq-filter> <expected>: check_json's, over a document the test
# already holds.
json_is() {
    assert_equal "$(jq -r "$2" <<<"$1" 2>/dev/null)" "$3"
}

# expect_failure [<detail file>]: the last run failed. The run's own output is
# carried into the failure, or the file it wrote its streams to, so a run that
# failed for a reason the assertion did not expect shows that reason rather than
# only its exit code. `rc` and `out` are what a suite's driver set.
# shellcheck disable=SC2154
expect_failure() {
    ((rc != 0)) && return 0
    if [[ -n ${1:-} ]]; then
        cat "$1" >&2 || true
    else
        printf '%s\n' "$out" >&2
    fi
    return 1
}

# register <description> <command...>: a @test a suite generates in a loop —
# bats only understands a literal `@test`. The tag is read from the file's own
# `# bats file_tags=` line, which does not cover a test registered this way, so
# a suite's area is written once. bats resolves the description with `eval`, so
# it must stay a literal or a value from the tree, never plan or tenant data.
# The tag is derived from the path, not read from the file: every test of every
# file sources this file and re-runs its registration loops, so a subprocess here
# costs one fork per registered test (97 per app-quadlets test, which hung the
# gate). tests/tags.bats holds this table to the `# bats file_tags=` lines.
register() {
    # A nested suite's area is its first directory at any depth: matching
    # `*/tests/*/*.bats` in a `case` would stop at two levels and drop a deeper
    # suite into the `lint` default, where its tests run in the wrong job.
    local rel=${BATS_TEST_FILENAME##*tests/}
    if [[ $rel == */* ]]; then
        tag=${rel%%/*}
    else
        case $rel in
            lint.bats | tags.bats | ci-gate.bats | gate.bats) tag=lint ;;
            docs.bats) tag=docs ;;
            actionlint.bats) tag=actionlint ;;
            tofu-fmt.bats) tag=tofu ;;
            *) tag=lint ;;
        esac
    fi
    bats_test_function --tags "$tag" --description "$1" -- "${@:2}"
}

# bats identifies a test by its command and arguments, so both must be unique:
# the description travels as an argument for that reason.
bats_skip() { skip "$2"; }

# register_skip <description> <reason>: a test this host cannot run. It is
# reported as skipped rather than omitted, so a closed host gate is visible and
# never mistaken for a proof.
register_skip() { register "$1" bats_skip "$1" "$2"; }

# journal_field <event> <jq-path>: a field from every journal record with that
# event. Every deploy suite exports DEPLOY_STATE_DIR, so one definition covers
# the server gate, the edge gate, the apps plane and the deploy CLI.
journal_field() {
    jq -r "select(.event==\"$1\") | $2" "${DEPLOY_STATE_DIR:?}/journal.jsonl" 2>/dev/null
}

# journal_events <event>: how many journal records carry that event. Every deploy
# suite exports DEPLOY_STATE_DIR, so one definition covers the drain, the poll and
# the gates; a journal the subject never wrote is zero, not a reader error.
journal_events() {
    grep -c "\"event\":\"$1\"" "${DEPLOY_STATE_DIR:?}/journal.jsonl" 2>/dev/null || true
}

# deploy_state_json: the recorded deploy state, or an empty object.
deploy_state_json() {
    cat "${DEPLOY_STATE_DIR:?}/state.json" 2>/dev/null || printf '{}'
}

# render_plane <host> <outdir>: the platform units are rendered into the image
# from lib/systemd/units/ and that host's facts, so a suite that asserts on one
# renders it the same way instead of grepping a copy the tree no longer holds.
render_plane() {
    python3 lib/systemd/render-units.py --facts "lib/hosts.d/$1.env" \
        --templates lib/systemd/units --out "$2"
}
