#!/usr/bin/env bats
# bats file_tags=deploy
# What the poll enqueues, and what it refuses to enqueue (SDLC #798, T6; cadence
# per #1014): the tip check against the API, the already-queued and deployed tips,
# the denylist, the unseeded repository, the API's failures and the queue's limit.
#
# One file of the suite that was tests/deploy/poll.bats, split along its fixtures
# so bats can run the halves in parallel (a single file is one job); the fake
# `curl`, the per-test fixture and the drivers are in poll-lib.bash.
#
#   bats tests/deploy/poll.bats
load ../helpers
load ./poll-lib

# entry_count: the requests waiting in the queue, one file each as the drain
# reads them.
entry_count() {
    find "$queue" -maxdepth 1 -type f -name '*.json' | wc -l | tr -d ' '
}

last_entry() { # <jq-filter>
    local file
    file=$(find "$queue" -maxdepth 1 -type f -name '*.json' | head -n1)
    [[ -n $file ]] || return 1
    jq -r "$1" "$file" 2>/dev/null
}

expect_failure() {
    ((rc != 0)) && return 0
    cat "$BATS_TEST_TMPDIR/stderr" >&2 || true
    return 1
}

# A denylisted tip: the receiver refused this commit, so the poll must leave the
# queue alone and page.
denylist_tip() {
    jq -cn --arg commit "$sha_ahead" \
        '{schema: 1, commits: {($commit): {reason: "boot-gate", at: "2026-01-01T00:00:00Z"}}, digests: {}}' \
        >"$state/denylist.json"
}

# --- the tip ahead of the deployed commit is enqueued once -------------------

@test "a poll against a newer tip succeeds" {
    poll_once
    assert_equal "$rc" 0
}

@test "a newer tip enqueues one request" {
    poll_once
    assert_equal "$(entry_count)" 1
}

@test "the request names the repository" {
    poll_once
    assert_equal "$(last_entry '.repo')" homelab-apps
}

@test "the request names the tip" {
    poll_once
    assert_equal "$(last_entry '.commit')" "$sha_ahead"
}

@test "the request records that the poll raised it" {
    poll_once
    assert_equal "$(last_entry '.source')" poll
}

@test "the request id is a uuid the drain accepts" {
    poll_once
    assert_equal "$(last_entry '.id | test("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")')" true
}

@test "the request carries a queue time" {
    poll_once
    assert_equal "$(last_entry '.queued_at | type')" number
}

@test "the enqueue is journaled" {
    poll_once
    assert_equal "$(journal_events poll-enqueued)" 1
}

# The listener's entries carry a nonce it spent; a poll has none to replay, so
# its entry is the same shape without one.
@test "the entry is the listener's shape, without a nonce" {
    poll_once
    assert_equal "$(last_entry 'keys_unsorted | join(",")')" 'schema,id,repo,commit,queued_at,source'
}

# A second poll before the drain ran must not add a second request for the same
# commit: the queue is one decision, and a duplicate would drain it twice.
@test "a tip already queued is not enqueued again" {
    poll_once
    poll_once
    assert_equal "$(entry_count)" 1
}

@test "the repeat is journaled as already queued" {
    poll_once
    poll_once
    assert_equal "$(journal_events poll-queued)" 1
}

# --- a tip that is already deployed is not enqueued --------------------------

@test "a poll with nothing to do succeeds" {
    seed_apps_state homelab-apps "$sha_ahead"
    poll_once
    assert_equal "$rc" 0
}

@test "a deployed tip enqueues nothing" {
    seed_apps_state homelab-apps "$sha_ahead"
    poll_once
    assert_equal "$(entry_count)" 0
}

@test "the no-op is journaled" {
    seed_apps_state homelab-apps "$sha_ahead"
    poll_once
    assert_equal "$(journal_events poll-current)" 1
}

# --- a denylisted tip pages and enqueues nothing -----------------------------

@test "a denylisted tip is not enqueued" {
    denylist_tip
    poll_once
    assert_equal "$(entry_count)" 0
}

@test "a denylisted tip pings the deploy check's fail endpoint" {
    denylist_tip
    poll_once
    assert grep -qx "$ping_url/fail" "$pings"
}

@test "the refusal is journaled" {
    denylist_tip
    poll_once
    assert_equal "$(journal_events poll-denylisted)" 1
}

# --- an unseeded repository is not inferred ----------------------------------

# Bootstrap is explicit in the design: with no state, the operator runs
# `smortress-deploy bootstrap` once. A poll that enqueued anyway would ask the
# receiver to verify a commit with no ancestor to check it against.
@test "a repository with no recorded commit is not enqueued" {
    rm -f "$state/state.json"
    poll_once
    assert_equal "$(entry_count)" 0
}

@test "the missing bootstrap is journaled" {
    rm -f "$state/state.json"
    poll_once
    assert_equal "$(journal_events poll-unseeded)" 1
}

# --- the API is bounded and its failures are visible -------------------------

@test "a rate-limited poll fails the unit" {
    printf '403\n' >"$FAKE_API_STATUS"
    poll_once
    expect_failure
}

@test "a rate-limited poll enqueues nothing" {
    printf '403\n' >"$FAKE_API_STATUS"
    poll_once
    assert_equal "$(entry_count)" 0
}

@test "a rate-limited poll pages, because an exhausted budget looks like a quiet host" {
    printf '403\n' >"$FAKE_API_STATUS"
    poll_once
    assert grep -qx "$ping_url/fail" "$pings"
}

@test "the poll called the anonymous API" {
    printf '403\n' >"$FAKE_API_STATUS"
    poll_once
    assert grep -q 'api.test' "$log"
}

@test "an unreachable API fails the unit" {
    printf 'network\n' >"$FAKE_API_STATUS"
    poll_once
    expect_failure
}

@test "an unreachable API enqueues nothing" {
    printf 'network\n' >"$FAKE_API_STATUS"
    poll_once
    assert_equal "$(entry_count)" 0
}

@test "an unreachable API does not page: the deploy path has not moved either way" {
    printf 'network\n' >"$FAKE_API_STATUS"
    poll_once
    refute grep -qx "$ping_url/fail" "$pings"
}

@test "the failure is journaled" {
    printf 'network\n' >"$FAKE_API_STATUS"
    poll_once
    assert_equal "$(journal_events poll-failed)" 1
}

@test "a 500 from the API fails the unit" {
    printf '500\n' >"$FAKE_API_STATUS"
    poll_once
    expect_failure
}

@test "a 500 from the API enqueues nothing" {
    printf '500\n' >"$FAKE_API_STATUS"
    poll_once
    assert_equal "$(entry_count)" 0
}

# Every call carries a deadline: a poll that could hang would keep the unit
# active until the timer's next tick and hide the API from the next run.
@test "every API call is bounded" {
    assert grep -qE -- '--max-time' "$poll"
}

# --- a full queue does not grow ----------------------------------------------

# The queue the poll meets at its limit, one entry per file as the drain reads it.
seed_full_queue() {
    for i in $(seq 1 32); do
        jq -cn --arg id "00000000-0000-4000-8000-$(printf '%012d' "$i")" --arg repo homelab-platform \
            '{schema: 1, id: $id, repo: $repo, commit: "cccccccccccccccccccccccccccccccccccccccc",
              queued_at: 1, source: "event"}' >"$queue/00000000-0000-4000-8000-$(printf '%012d' "$i").json"
    done
}

@test "a full queue does not grow" {
    seed_full_queue
    poll_once
    assert_equal "$(entry_count)" 32
}

@test "the full queue is journaled" {
    seed_full_queue
    poll_once
    assert_equal "$(journal_events poll-queue-full)" 1
}

# --- both repositories are polled --------------------------------------------

@test "each repository with a new tip gets one request" {
    poll_both_repos
    poll_once
    assert_equal "$(entry_count)" 2
}

@test "both repositories are enqueued" {
    poll_both_repos
    poll_once
    assert_equal "$(jq -r '.repo' "$queue"/*.json | sort | tr '\n' ' ')" 'homelab-apps homelab-platform '
}
