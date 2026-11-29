# The shared half of the poll suite (SDLC #798, T6; cadence per #1014; the deploy
# dead-man per #1019): the preamble paths, the fake `curl`, the per-test fixture
# and the drivers both files run the poll through.
#
# The poll is the backstop, not a decider: it resolves `main` for each repository
# through the anonymous GitHub API, and it enqueues a request only when the tip
# differs from the deployed commit. The API is a fixture directory behind a fake
# `curl`, the state and the queue are throwaway paths, and the journal, the queue
# entries and the command line are real. No network, no root, no image.
#
# Sourced by tests/deploy/poll.bats and tests/deploy/poll-liveness.bats through
# `load ./poll-lib`; bats sources it afresh for every test, so it only defines
# functions and the values they read. `repo_root` comes from tests/helpers.bash,
# and the fixture vars and drivers here are read by the suites that source this
# one, so a check of this file alone sees them unassigned or unused.
# shellcheck disable=SC2154,SC2034

poll=scripts/deploy-poll.sh
lib=scripts/deploy-state.sh
verify=lib/python/deploy/verify.py
policy=lib/deploy/policy.d/server.json
timer=hosts/server/units/systemd/smortress-deploy-poll.timer
service=hosts/server/units/systemd/smortress-deploy-poll.service
ping_url=http://ping.test/deploy

sha_current=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
sha_ahead=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
cache_url=http://api.test/repos/smores56/homelab-apps/git/ref/heads/main

# The fake curl answers the API from the fixture directory, keyed by the request
# path, and records every Healthchecks ping instead of sending it. A 403 and a
# connect failure are kept apart (`network` is exit 7, as the real curl reports
# it) because only one of the two is worth a page.
setup_file() {
    bin=$BATS_FILE_TMPDIR/bin
    mkdir -p "$bin"
    cat >"$bin/curl" <<'CURL'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\n' "$*" >>"$FAKE_CURL_LOG"
out=/dev/stdout
write_out=
url=
while (($#)); do
  case $1 in
    --output | -o) out=$2; shift 2 ;;
    --write-out) write_out=$2; shift 2 ;;
    --data-binary | -d | -H | --header | --max-time | --config) shift 2 ;;
    -*) shift ;;
    *) url=$1; shift ;;
  esac
done
if [[ -z $url ]]; then
  url=$(sed -n 's/^url = "\(.*\)"$/\1/p' | head -n 1)
fi
case ${url:-} in
  *api.test*)
    status=$(cat "$FAKE_API_STATUS" 2>/dev/null) || status=200
    [[ $status == network ]] && exit 7
    answer='{}'
    rel=${url#*api.test/}
    file=$FAKE_API_BODIES/${rel//\//_}.json
    [[ -s $file ]] && answer=$(cat -- "$file")
    [[ -n $write_out ]] && printf '%s' "$status"
    if [[ $out == /dev/stdout ]]; then printf '%s' "$answer"; else printf '%s' "$answer" >"$out"; fi
    exit 0
    ;;
esac
printf '%s\n' "${url:-}" >>"$FAKE_PING_LOG"
exit 0
CURL
    chmod 0755 "$bin/curl"
}

# Every test starts from the same fixture -- the API's tip ahead of the deployed
# commit -- and changes only the part it is about. bats runs a file's tests in
# parallel, so the state, the queue, the cache and the logs are per test.
setup() {
    api=$BATS_TEST_TMPDIR/api
    state=$BATS_TEST_TMPDIR/state
    queue=$state/queue
    log=$BATS_TEST_TMPDIR/log
    pings=$BATS_TEST_TMPDIR/pings
    mkdir -p "$api" "$queue"
    : >"$log"
    : >"$pings"
    export PATH="$BATS_FILE_TMPDIR/bin:$PATH"
    export FAKE_CURL_LOG=$log
    export FAKE_PING_LOG=$pings
    export FAKE_API_STATUS=$BATS_TEST_TMPDIR/api-status
    export FAKE_API_BODIES=$api
    export DEPLOY_STATE_DIR=$state
    export DEPLOY_LOCK_FILE=$BATS_TEST_TMPDIR/deploy.lock
    export DEPLOY_PING_SECRET=$BATS_TEST_TMPDIR/deploy-ping-url.yaml
    export DEPLOY_GITHUB_API=http://api.test
    export DEPLOY_POLL_CACHE=$state/poll-cache.json
    export DEPLOY_POLL_REPOS=homelab-apps
    printf '%s\n' "$ping_url" >"$DEPLOY_PING_SECRET"
    # shellcheck source=/dev/null
    source "$lib"
    api_tip homelab-apps "$sha_ahead"
    seed_apps_state homelab-apps "$sha_current"
}

# The API answer for `main` of one repository, named the way the fake curl looks
# it up: the request path with its slashes turned into underscores.
api_tip() { # <repo> <sha>
    jq -cn --arg sha "$2" '{object: {sha: $sha, type: "commit"}}' \
        >"$api/repos_smores56_${1}_git_ref_heads_main.json"
}

# seed_apps_state <repo> <commit>: merges, so both repositories can be seeded.
seed_apps_state() {
    local current
    current=$(cat "$state/state.json" 2>/dev/null) || current='{"schema":1,"apps":{}}'
    jq --arg repo "$1" --arg commit "$2" \
        '.repos = ((.repos // {}) | .[$repo] = {commit: $commit})' <<<"$current" \
        >"$state/state.json"
}

journal_events() { # <event> -> count
    grep -c "\"event\":\"$1\"" "$state/journal.jsonl" 2>/dev/null || true
}

# poll_once: one run of the poll, its status in `rc` and its streams beside the
# fixture. bats owns `run`, so the shell suite's name is not reused.
poll_once() {
    rc=0
    bash "$poll" >"$BATS_TEST_TMPDIR/stdout" 2>"$BATS_TEST_TMPDIR/stderr" || rc=$?
}

# Two repositories polled at once, both with a new tip and both seeded.
poll_both_repos() {
    export DEPLOY_POLL_REPOS='homelab-platform homelab-apps'
    api_tip homelab-platform "$sha_ahead"
    seed_apps_state homelab-platform "$sha_current"
    seed_apps_state homelab-apps "$sha_current"
}
