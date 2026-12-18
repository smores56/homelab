#!/usr/bin/env bats
# bats file_tags=python
# The raw collectors' command contract (SDLC #1000, #1212): the API collectors
# that each write their own feed, and nothing else.
#
# The four that walked a local tree -- notes, tasks, photos and music -- are
# deleted. The vault, the todo list and the two libraries are mounted where they
# already live, so a pass that copied them into a replica was a second copy
# nothing read (design #1204), and the data is in the backup repositories already. The
# Maildir subcommand went the same way: the stream writes that feed (SDLC #1209).
#
# Their behavior tests went with them. What is left is the tripwire, because a
# subcommand is one line to add back and the replica store behind it is a surface
# nothing would read -- an absence this cheap to undo is worth a red test.
#
# The `browsing` subcommand that read a browser's `places.sqlite` went the same
# way when the browser did: the account's Sync history is the only source now, and
# it is read as JSON rather than out of a database file.
load ../../../../../tests/helpers

setup() {
    export PYTHONPATH="$repo_root/infra/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
}

raw() { # <arguments...>
    run python3 -m data_plane.collectors.raw "$@"
}

@test "the subcommands are the API collectors" {
    # argparse prints the choices in the usage line, so this is the whole
    # surface a unit can name: anything else here is a deleted collector back.
    assert_equal "$(python3 -m data_plane.collectors.raw --help 2>&1 |
        sed -n 's/.*{\(.*\)}.*/\1/p' | head -1)" 'thundermail,finance,browsing-sync'
}

@test "the deleted local-tree and Maildir subcommands are gone" {
    local name
    for name in mail notes tasks photos music browsing; do
        raw "$name" --entities /nowhere
        assert_equal "$status" 2
        [[ $output == *"invalid choice: '$name'"* ]] || {
            printf '%s was accepted again: %s\n' "$name" "$output" >&2
            return 1
        }
    done
}

@test "the collector takes no replica root" {
    # The store that root named -- objects, a version, a snapshot, a cursor and a
    # garbage-collection marker per source -- is deleted with the collectors that
    # committed into it. A `--root` argparse still accepted is the first half of
    # it coming back.
    raw thundermail --url https://example.invalid/dav/ --user u --key-file /nowhere \
        --feed /nowhere --root "$BATS_TEST_TMPDIR/replica"
    assert_equal "$status" 2
    [[ $output == *'unrecognized arguments: --root'* ]] || {
        printf -- '--root was accepted again: %s\n' "$output" >&2
        return 1
    }
}

@test "the package carries no replica store" {
    local hits
    hits=$(grep -rlE --include='*.py' 'ReplicaState|commit_pass|state\.sqlite|\.gc-pending' \
        "$repo_root/infra/lib/python/data_plane/" || true)
    assert_equal "$hits" ""
}
