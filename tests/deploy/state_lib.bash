# The shared half of the deploy state suite: the preamble, the stubs, the
# helpers that wait without a clock, and the queue and journal fixtures (the
# preamble of the suite that was tests/deploy/state.bats, split by section for
# parallel files).
#
# The drain is the only writer of state.json, so the pieces it stands on are
# driven against a throwaway state directory. No root, no bootc, no network.
#
# Sourced by tests/deploy/state*.bats through `load ./state_lib`; bats sources it
# afresh for every test, so it only defines functions and the paths they read.
# `repo_root` comes from tests/helpers.bash, and the fixture helpers here are
# read by the section files that source this one, so a check of this file alone
# sees them unassigned or unused.
# shellcheck disable=SC2154,SC2034

state_lib=scripts/deploy-state.sh
drain=scripts/deploy-drain.sh

# The identity the queue, denylist and state fixtures use. queued_at is epoch
# seconds, so the fixtures pick small numbers and the order is explicit.
id_a=11111111-1111-4111-8111-111111111111
id_b=22222222-2222-4222-8222-222222222222
id_c=33333333-3333-4333-8333-333333333333
id_d=99999999-9999-4999-8999-999999999999
id_e=00000000-0000-4000-8000-000000000000
id_park=55555555-5555-4555-8555-555555555555
sha_old=1111111111111111111111111111111111111111
sha_new=2222222222222222222222222222222222222222
platform_commit=0123456789abcdef0123456789abcdef01234567
denylisted_commit=deadbeefdeadbeefdeadbeefdeadbeefdeadbeef

# The stubs are the same for every test, so they are written once per file; the
# per-test state directory, the logs and the library below are per test.
state_setup_file() {
    install_stubs
}

state_setup() {
    export DEPLOY_STATE_DIR=$BATS_TEST_TMPDIR/state
    export DEPLOY_LOCK_FILE=$BATS_TEST_TMPDIR/deploy.lock
    export DEPLOY_JOURNAL_MAX_BYTES=5242880
    export DEPLOY_DRAIN_RESCAN_PAUSE=0
    export FAKE_PLATFORM_LOG=$BATS_TEST_TMPDIR/platform-calls
    export FAKE_APPS_LOG=$BATS_TEST_TMPDIR/apps-calls
    export FAKE_VERIFY_LOG=$BATS_TEST_TMPDIR/verify-calls
    export FAKE_TIP_FILE=$BATS_TEST_TMPDIR/tip
    export DEPLOY_VERIFY_BIN=$BATS_FILE_TMPDIR/stubs/fake-verify
    export DEPLOY_PLATFORM_BIN=$BATS_FILE_TMPDIR/stubs/fake-platform
    export DEPLOY_APPS_BIN=$BATS_FILE_TMPDIR/stubs/fake-apps
    stubs=$BATS_FILE_TMPDIR/stubs
    : >"$FAKE_PLATFORM_LOG"
    : >"$FAKE_APPS_LOG"
    : >"$FAKE_VERIFY_LOG"
    # The library reads its paths at source time, so it is sourced after the
    # environment above; every test body then calls the library directly.
    # shellcheck source=/dev/null
    source "$state_lib"
}

# --- the drain's collaborators -----------------------------------------------
# Verification is an external program (T2), and this suite is about the queue
# mechanics around it, so the drain is pointed at a stub that accepts everything:
# the verdicts themselves are tests/deploy/verify.sh. The platform snapshot gate
# (T3) and the apps apply/revert (T5) get the same treatment -- what is asserted
# here is what the drain hands them. Every tool resolves through deploy_resolve,
# which prefers the environment override these exports set.
install_stubs() {
    local bin=$BATS_FILE_TMPDIR/stubs
    mkdir -p "$bin"
    cat >"$bin/fake-verify" <<'STUB'
#!/usr/bin/env bash
repo= commit=
while (($#)); do
  case $1 in
    --repo) repo=$2; shift 2 ;;
    --commit) commit=$2; shift 2 ;;
    *) shift ;;
  esac
done
digests=null
if [[ $repo == homelab-platform ]]; then
  digests='{"index":"sha256:1111111111111111111111111111111111111111111111111111111111111111","manifest":"sha256:2222222222222222222222222222222222222222222222222222222222222222"}'
fi
printf '{"verdict":"verified","repo":"%s","commit":"%s","digests":%s}\n' "$repo" "$commit" "$digests"
STUB
    cat >"$bin/fake-platform" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_PLATFORM_LOG"
# prepare and stage are separate decisions: the gate can be green while the
# switch is an outage, and the drain must treat those differently.
if [[ ${1:-} == stage ]]; then exit "${FAKE_STAGE_EXIT:-0}"; fi
exit "${FAKE_PLATFORM_EXIT:-0}"
STUB
    cat >"$bin/fake-apps" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_APPS_LOG"
if [[ ${1:-} == revert ]]; then
  rm -f "$DEPLOY_STATE_DIR/apply.json"
fi
exit "${FAKE_APPS_EXIT:-0}"
STUB
    cat >"$bin/fake-verify-infra" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_VERIFY_LOG"
printf '{"verdict":"infra-failure","reason":"rate-limited"}\n'
exit 4
STUB
    # A stand-in with the verifier's own 120 s cache: it answers from
    # cache.json when the drain has not cleared it, so a stale tip is visible.
    cat >"$bin/fake-verify-cached" <<'STUB'
#!/usr/bin/env bash
repo= commit=
while (($#)); do
  case $1 in
    --repo) repo=$2; shift 2 ;;
    --commit) commit=$2; shift 2 ;;
    *) shift ;;
  esac
done
url=https://api.invalid/repos/smores56/$repo/git/ref/heads/main
tip=
if [[ -s $DEPLOY_STATE_DIR/cache.json ]]; then
  tip=$(jq -r --arg u "$url" '.entries[$u].value.object.sha // ""' \
    "$DEPLOY_STATE_DIR/cache.json" 2>/dev/null)
fi
if [[ -z $tip ]]; then
  tip=$(cat "$FAKE_TIP_FILE")
  jq -cn --arg u "$url" --arg sha "$tip" --argjson at "$(date +%s)" \
    '{schema:1,entries:{($u):{at:$at,value:{object:{sha:$sha}}}}}' \
    >"$DEPLOY_STATE_DIR/cache.json"
fi
if [[ $tip != "$commit" ]]; then
  printf '{"verdict":"rejected","reason":"tip-mismatch","repo":"%s","commit":"%s"}\n' "$repo" "$commit"
  exit 3
fi
printf '{"verdict":"verified","repo":"%s","commit":"%s","digests":null}\n' "$repo" "$commit"
STUB
    cat >"$bin/fake-verify-noimage" <<'STUB'
#!/usr/bin/env bash
printf '{"verdict":"not-deployable","reason":"tag-missing","repo":"%s","commit":"%s"}\n' "$2" "$4"
exit 5
STUB
    chmod 0755 "$bin"/fake-verify "$bin"/fake-platform "$bin"/fake-apps \
        "$bin"/fake-verify-infra "$bin"/fake-verify-cached "$bin"/fake-verify-noimage
}

# --- waiting without a clock -------------------------------------------------
# Nothing in this suite waits on the clock: every point where the shell suite
# guessed at a duration is a handshake instead, and a handshake that breaks has
# to fail rather than hang. A fifo opened read-write never reports EOF, so
# `read -t` on it is a bounded pause of that length.
tick() { # a 10 ms pause
    if [[ -z ${tick_fd:-} ]]; then
        mkfifo "$BATS_TEST_TMPDIR/tick"
        exec {tick_fd}<>"$BATS_TEST_TMPDIR/tick"
    fi
    read -r -t 0.01 -u "$tick_fd" || :
    return 0
}

wait_until() { # <predicate...>: poll it for 2 s, then fail the test
    local i
    for ((i = 0; i < 200; i++)); do
        "$@" && return 0
        tick
    done
    printf 'timed out waiting for: %s\n' "$*" >&2
    return 1
}

# --- fixtures ----------------------------------------------------------------
# queue_seed <id> <repo> <queued_at> [commit]: one accepted request in the shape
# the listener writes.
queue_seed() {
    jq -nc --arg id "$1" --arg repo "$2" --argjson at "$3" \
        --arg commit "${4:-1111111111111111111111111111111111111111}" \
        '{schema:1,id:$id,repo:$repo,commit:$commit,queued_at:$at,source:"event"}' |
        atomic_write "$DEPLOY_STATE_DIR/queue/$1.json"
}

journal_field() { # <event> <jq-path>
    jq -r "select(.event==\"$1\") | $2" "$DEPLOY_STATE_DIR/journal.jsonl"
}

journal_events() { # <event> -> count
    grep -c "\"event\":\"$1\"" "$DEPLOY_STATE_DIR/journal.jsonl" 2>/dev/null || true
}

journal_has() { # <event>: what the drain's own start record is waited for
    grep -qF "\"event\":\"$1\"" "$DEPLOY_STATE_DIR/journal.jsonl" 2>/dev/null
}

# drain_once [VAR=value ...]: one bounded run of the drain; its exit code in
# $drain_rc. A drain that hangs is a failing unit, so it runs under timeout.
drain_once() {
    drain_rc=0
    env "$@" timeout "${drain_timeout:-30}" bash "$drain" >/dev/null 2>&1 || drain_rc=$?
}
