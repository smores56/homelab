#!/usr/bin/env bats
# bats file_tags=deploy
# The poll's own records: its 120 s cache and the resets that invalidate both
# readers, the deploy dead-man's verdicts and pages (#1019), and the timer and
# service it ships.
#
# One file of the suite that was tests/deploy/poll.bats, split along its fixtures
# so bats can run the halves in parallel (a single file is one job); the fake
# `curl`, the per-test fixture and the drivers are in poll-lib.bash.
#
#   bats tests/deploy/poll-liveness.bats
load ../helpers
load ./poll-lib

api_calls() { # calls the poll made to the anonymous API
    grep -c 'api.test' "$log" || true
}

# The verifier's own reader of the same rule, from its module and the window its
# policy table names: the cache is the server's row of that table, not a constant
# in the program, so the suite reads the row rather than restating it.
verify_cache_get() { # <url> -> hit|miss
    python3 - "$verify" "$policy" "$state/cache.json" "$1" <<'PY'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("deploy_verify", sys.argv[1])
module = importlib.util.module_from_spec(spec)
sys.modules["deploy_verify"] = module
spec.loader.exec_module(module)
with open(sys.argv[2], encoding="utf-8") as handle:
    ttl = json.load(handle)["api_cache_ttl"]
print("miss" if module.Cache(sys.argv[3], ttl).get(sys.argv[4]) is None else "hit")
PY
}

# One API reset, the way the drain does it when it forgets a tip.
cache_clear_deploy_state() {
    bash -c 'source "$1"; cache_clear' _ "$lib"
}

# --- the 120 s cache keeps a hand-run from spending the budget ---------------

@test "the first poll calls the API once" {
    poll_once
    assert_equal "$(api_calls)" 1
}

@test "a second poll inside the cache window calls the API not at all" {
    poll_once
    calls_after_first=$(api_calls)
    poll_once
    assert_equal "$(api_calls)" "$calls_after_first"
}

@test "the poll keeps its own cache" {
    poll_once
    assert [ -s "$DEPLOY_POLL_CACHE" ]
}

# Each repository's write rewrites the file from what it just read, so a prune
# that dropped the other repository's entry would make the next run pay for it
# again -- and a filter that raised would empty the file outright.
@test "both repositories' entries survive a refresh" {
    poll_both_repos
    poll_once
    cached=$(jq -r '(.entries // {}) | keys | length' "$DEPLOY_POLL_CACHE" 2>/dev/null) || cached=0
    assert_equal "$cached" 2
}

@test "both surviving entries are fresh" {
    poll_both_repos
    poll_once
    assert_equal "$(jq -r --argjson now "$(date +%s)" \
        '[.entries[] | select($now - .at <= 120)] | length' "$DEPLOY_POLL_CACHE" 2>/dev/null)" 2
}

# A stamp that is not a number is one entry to drop, not a reason to lose the
# cache: the poll would otherwise re-spend its whole budget on every run.
@test "an unreadable entry does not empty the cache around it" {
    poll_both_repos
    poll_once
    jq -c --argjson now "$(date +%s)" \
        '.entries["http://api.test/repos/smores56/homelab-platform/git/ref/heads/main"].at = "nonsense"' \
        "$DEPLOY_POLL_CACHE" >"$BATS_TEST_TMPDIR/cache.tmp" && mv "$BATS_TEST_TMPDIR/cache.tmp" "$DEPLOY_POLL_CACHE"
    : >"$log"
    poll_once
    assert_equal "$(jq -r '.entries | has("http://api.test/repos/smores56/homelab-apps/git/ref/heads/main")' \
        "$DEPLOY_POLL_CACHE" 2>/dev/null)" true
}

@test "the dropped entry is the only one fetched again" {
    poll_both_repos
    poll_once
    jq -c --argjson now "$(date +%s)" \
        '.entries["http://api.test/repos/smores56/homelab-platform/git/ref/heads/main"].at = "nonsense"' \
        "$DEPLOY_POLL_CACHE" >"$BATS_TEST_TMPDIR/cache.tmp" && mv "$BATS_TEST_TMPDIR/cache.tmp" "$DEPLOY_POLL_CACHE"
    : >"$log"
    poll_once
    assert_equal "$(grep -c 'homelab-platform/git/ref' "$log" || true)" 1
}

# --- one reset invalidates both readers --------------------------------------
# The verifier and the poll keep the same 120 s cache schema in two files, one
# per writer (the poll runs outside the deploy lock, so a shared file would lose
# one of the two). A reset that cleared only one would leave the other serving
# the stale tip the caller tried to forget, so cache_clear drops both and both
# readers observe it.
@test "the verifier reader starts cold" {
    poll_once
    assert_equal "$(verify_cache_get "$cache_url")" miss
}

@test "the verifier reader sees a fresh entry" {
    poll_once
    python3 - "$state/cache.json" "$cache_url" "$sha_ahead" <<'PY'
import json, sys, time
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump({"schema": 1, "entries": {sys.argv[2]: {
        "at": int(time.time()), "value": {"object": {"sha": sys.argv[3]}}}}}, handle)
PY
    assert_equal "$(verify_cache_get "$cache_url")" hit
}

@test "the poll reader sees the same fresh entry" {
    poll_once
    calls_before=$(api_calls)
    poll_once
    assert_equal "$(api_calls)" "$calls_before"
}

@test "a reset invalidates the verifier reader" {
    poll_once
    python3 - "$state/cache.json" "$cache_url" "$sha_ahead" <<'PY'
import json, sys, time
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump({"schema": 1, "entries": {sys.argv[2]: {
        "at": int(time.time()), "value": {"object": {"sha": sys.argv[3]}}}}}, handle)
PY
    cache_clear_deploy_state
    assert_equal "$(verify_cache_get "$cache_url")" miss
}

@test "a reset invalidates the poll reader" {
    poll_once
    cache_clear_deploy_state
    : >"$log"
    poll_once
    assert_equal "$(grep -c 'homelab-apps/git/ref' "$log" || true)" 1
}

# --- the poll is the deploy dead-man (#1019) --------------------------------

# queue_seed <id> <queued_at>: an entry the drain has not taken, in the shape the
# poll and the drain both read.
queue_seed() { # <id> <queued_at>
    jq -cn --arg id "$1" --argjson at "$2" \
        '{schema: 1, id: $id, repo: "homelab-apps", commit: "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
          queued_at: $at, source: "event"}' >"$queue/$1.json"
}

# hold_lock: the deploy lock held the way a drain in the middle of an apply holds
# it -- a separate process, because the poll has to see a lock its own parent is
# not carrying, with its stdio on /dev/null so bats is not left reading a pipe.
hold_lock() {
    bash -c 'exec 9>"$1" || exit 1; flock -x 9 || exit 1; exec sleep 60' _ \
        "$DEPLOY_LOCK_FILE" >/dev/null 2>&1 &
    lock_pid=$!
    for _ in $(seq 1 200); do
        flock -n "$DEPLOY_LOCK_FILE" true 2>/dev/null || return 0
        sleep 0.05
    done
    return 1
}

teardown() {
    if [[ -n ${lock_pid:-} ]]; then kill "$lock_pid" 2>/dev/null || true; fi
    return 0
}

# verdict: one run, then its verdict and the reason it carried, from the journal:
# the endpoint is only half of what a page says.
verdict() {
    poll_once
    jq -r 'select(.event == "poll-liveness") | "\(.verdict)|\(.reason)"' \
        "$state/journal.jsonl" 2>/dev/null | tail -n 1
}

@test "a run marks the check started before it decides anything" {
    poll_once
    assert_equal "$(head -n 1 "$pings")" "$ping_url/start"
}

@test "a healthy run ends the check green" {
    poll_once
    assert_equal "$(tail -n 1 "$pings")" "$ping_url"
}

@test "one run is one start and one verdict" {
    poll_once
    assert_equal "$(grep -cx "$ping_url/start" "$pings" || true)" 1
    assert_equal "$(grep -cx "$ping_url" "$pings" || true)" 1
    assert_equal "$(wc -l <"$pings")" 2
}

@test "no ping goes anywhere but the deploy check" {
    poll_once
    assert_equal "$(grep -vc "^$ping_url" "$pings" || true)" 0
}

@test "the verdict is journaled" {
    assert_equal "$(verdict)" 'green|'
}

@test "a queue entry a drain could still be working on is green" {
    queue_seed 11111111-1111-4111-8111-111111111111 "$(($(date +%s) - 60))"
    assert_equal "$(verdict)" 'green|'
}

@test "queued work nothing is applying pages red" {
    queue_seed 22222222-2222-4222-8222-222222222222 "$(($(date +%s) - 1900))"
    poll_once
    assert_equal "$rc" 1
    assert grep -qx "$ping_url/fail" "$pings"
}

@test "the page names the entry, the wait and the limit" {
    queue_seed 22222222-2222-4222-8222-222222222222 "$(($(date +%s) - 1900))"
    body=$(verdict)
    [[ $body == red\|* ]] || fail "expected a red verdict, got: $body"
    [[ $body == *22222222-2222-4222-8222-222222222222* ]] || fail "the page does not name the entry: $body"
    [[ $body == *limit* ]] || fail "the page does not name the limit: $body"
}

# The wedge the heartbeat existed for, at the speed the design asks for: a request
# nothing is applying has to be old enough to page within the tick after the limit,
# so the limit is the poll interval itself and not a heartbeat-sized window.
@test "a wedge pages within one interval: the limit is one timer period" {
    limit=$(grep -oE '^liveness_max_age=\$\{DEPLOY_LIVENESS_MAX_AGE:-[0-9]+' "$poll" |
        grep -oE '[0-9]+$')
    [[ $limit =~ ^[0-9]+$ ]] || fail "no DEPLOY_LIVENESS_MAX_AGE default in $poll"
    minute=$(sed -nE 's|^OnCalendar=\*-\*-\* \*:0/([0-9]+):00$|\1|p' "$timer")
    [[ $minute =~ ^[0-9]+$ ]] || fail "no cadence in $timer"
    ((limit <= 60 * minute))
}

# A drain inside an honest deploy holds the lock for hours: the snapshot gate plus
# an apps apply. An entry it has in hand is not stuck, and a limit low enough to
# call it stuck would page every healthy platform deploy.
@test "an apply in flight keeps a long entry green" {
    queue_seed 33333333-3333-4333-8333-333333333333 "$(($(date +%s) - 7200))"
    hold_lock
    assert_equal "$(verdict)" 'green|'
}

@test "the in-flight run is journaled as applying" {
    queue_seed 33333333-3333-4333-8333-333333333333 "$(($(date +%s) - 7200))"
    hold_lock
    verdict >/dev/null
    assert_equal "$(jq -r 'select(.event == "poll-liveness") | .applyRunning' \
        "$state/journal.jsonl" | tail -n 1)" true
}

# A hold is the deploy path stopped on a person by design: it pages until the
# operator releases it, on `deploy`'s own check and not on a second one.
@test "an unreleased hold pages red and names the reason" {
    jq -cn '{schema: 1, digest: "sha256:aa", commit: "cccc", reason: "snapshot-not-fresh",
             missingUnits: ["music"], heldAt: "2026-11-20T00:00:00Z", released: false}' \
        >"$state/held.json"
    body=$(verdict)
    [[ $body == red\|* ]] || fail "an unreleased hold did not go red: $body"
    [[ $body == *snapshot-not-fresh* ]] || fail "the page does not name the hold reason: $body"
}

@test "a released hold does not keep the check red" {
    jq -cn '{schema: 1, digest: "sha256:aa", commit: "cccc", reason: "snapshot-not-fresh",
             heldAt: "2026-11-20T00:00:00Z", released: true, releasedBy: "alice"}' \
        >"$state/held.json"
    assert_equal "$(verdict)" 'green|'
}

# --- a host without the ping URL is not a broken deploy ---------------------

# The decrypt step writes the URL; a host mid-bootstrap has none, and the poll must
# journal the skip rather than page or fail.
@test "a missing ping URL is a journaled skip, not a failure" {
    rm -f "$DEPLOY_PING_SECRET"
    poll_once
    assert_equal "$rc" 0
    assert_equal "$(journal_events notify-skipped)" 2
}

# --- the poll decides nothing ------------------------------------------------

@test "the poll never writes the deployed state" {
    before=$(cat "$state/state.json")
    poll_once
    assert_equal "$(cat "$state/state.json")" "$before"
}

@test "the poll runs no verifier, no drain and no bootc" {
    poll_once
    assert_equal "$(grep -c 'deploy-verify\|deploy-drain\|bootc' "$log" || true)" 0
}

@test "the poll neither records a deployment nor removes a queue entry" {
    refute grep -qE 'state_record_verified|queue_pop' "$poll"
}

# --- the unit runs it every fifteen minutes ----------------------------------

@test "the poll timer ships" {
    assert [ -s "$timer" ]
}

@test "the poll service ships" {
    assert [ -s "$service" ]
}

# The poll is the only trigger once the receiver retires (design #1010), so the
# cadence is the whole of the delay between a merge and its deployment: any
# interval but the fifteen minutes is either a stale host or a hot API budget.
@test "the poll runs every fifteen minutes" {
    assert grep -qxF 'OnCalendar=*-*-* *:0/15:00' "$timer"
    assert grep -qxF 'AccuracySec=1min' "$timer"
}

@test "the description claims a cadence, not one window a day" {
    refute grep -qiE '^Description=.*(daily|nightly|window)' "$timer"
}

# Not persistent: a missed tick must not turn into a deploy on the way up.
@test "a missed tick is not owed at boot" {
    assert grep -qxF 'Persistent=false' "$timer"
}

@test "the timer starts the poll service and is enabled at boot" {
    assert grep -qxF 'Unit=smortress-deploy-poll.service' "$timer"
    assert grep -qxF 'WantedBy=timers.target' "$timer"
}

# The receiver, the listener, the forward and the heartbeat are the units #1018
# and #1019 delete: a dependency on any of them would retire the poll with them,
# or wait for a unit that no longer exists. The poll's own ordering (the decrypt it reads
# the ping URL from, the boot gate that writes the state it reads) is the whole
# list.
@test "the poll depends on none of the receiver's units" {
    refute grep -qE '^(Wants|Requires|BindsTo|PartOf|Upholds|Requisite|After|Before)=.*(deploy-receiver|deploy-listener|deploy-forward|deploy-heartbeat)' "$service"
}

@test "the poll's ordering is the decrypt, the network and the boot gate" {
    assert_equal "$(grep -E '^After=' "$service" | sort | tr '\n' ' ')" \
        'After=network-online.target After=smortress-boot-gate.service After=smortress-sops-decrypt.service After=systemd-tmpfiles-setup.service '
}

# The poll is the deploy plane's only unit of its own since #1019: the drain is
# queue-triggered and the heartbeat is gone, so this is the whole of it.
@test "the service runs the installed script" {
    assert grep -qE '^ExecStart=/usr/libexec/deploy-poll$' "$service"
}

@test "the poll is bounded" {
    assert grep -qE '^TimeoutStartSec=' "$service"
}

# Enablement is the image's to state, and it has to be the enable list, not a
# mention: the host's /etc carries a disabled override that only a window deploy
# clears (#1014), so a name anywhere else in the file would prove nothing.
@test "the image enables the poll timer" {
    assert grep -qE '^[[:space:]]+smortress-deploy-poll\.timer \\$' hosts/server/Containerfile
}

@test "the build fails if the poll timer is not enabled" {
    assert grep -qF 'test -e /etc/systemd/system/timers.target.wants/smortress-deploy-poll.timer' \
        hosts/server/Containerfile
}
