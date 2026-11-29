#!/usr/bin/env bats
# bats file_tags=deploy
# Offline checks for the deploy state library: the atomic write, the fsynced
# journal that rotates, the denylist, the held/apply/pending records, the queue
# order and its same-repo coalescing, the lock that keeps the drain, the poll and
# the CLI from losing each other's write, and the one resolver they all run a
# tool through.
#
# One file of the suite that was tests/deploy/state.bats, split so bats can run
# the sections in parallel (a single file is one job); the stubs, the
# without-a-clock helpers and the queue and journal fixtures are in
# state-lib.bash, and the drain's own sections are tests/deploy/state-drain.bats
# and tests/deploy/state-drain-defer.bats.
#
#   bats tests/deploy/state.bats
load ../helpers
load ./state-lib

setup_file() { state_setup_file; }
setup() { state_setup; }

# --- deploy_state_init -------------------------------------------------------
@test "deploy_state_init creates the tree" {
    run deploy_state_init
    assert_success
}

@test "the state root is root-only" {
    deploy_state_init
    assert_equal "$(stat -c %a "$DEPLOY_STATE_DIR")" 700
}

@test "the queue directory is root-only" {
    deploy_state_init
    assert_equal "$(stat -c %a "$DEPLOY_STATE_DIR/queue")" 700
}

@test "the work directory exists" {
    deploy_state_init
    assert [ -d "$DEPLOY_STATE_DIR/work" ]
}

# --- atomic_write ------------------------------------------------------------
@test "atomic_write writes the file" {
    deploy_state_init
    run atomic_write "$DEPLOY_STATE_DIR/state.json" <<<'first'
    assert_success
}

@test "atomic_write keeps the content" {
    deploy_state_init
    printf 'first\n' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    assert_equal "$(cat "$DEPLOY_STATE_DIR/state.json")" "first"
}

@test "atomic_write writes 0600" {
    deploy_state_init
    printf 'first\n' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    assert_equal "$(stat -c %a "$DEPLOY_STATE_DIR/state.json")" 600
}

@test "atomic_write leaves no temp file" {
    deploy_state_init
    printf 'first\n' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    assert_equal "$(find "$DEPLOY_STATE_DIR" -maxdepth 1 -name '.*.tmp' | wc -l)" 0
}

@test "atomic_write replaces in place" {
    deploy_state_init
    printf 'first\n' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    printf 'second\n' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    assert_equal "$(cat "$DEPLOY_STATE_DIR/state.json")" "second"
}

# --- state read and field ----------------------------------------------------
seed_platform_state() {
    deploy_state_init
    jq -nc --arg commit "$platform_commit" \
        '{schema:1,repos:{"homelab-platform":{commit:$commit,indexDigest:null,manifestDigest:null}},
          apps:{unitsHash:null,secretsHash:null}}' | atomic_write "$DEPLOY_STATE_DIR/state.json"
}

@test "state_field reads a nested field" {
    seed_platform_state
    assert_equal "$(state_field repos.homelab-platform.commit)" "$platform_commit"
}

@test "state_field fails on a missing field" {
    seed_platform_state
    run state_field repos.homelab-apps.commit
    assert_failure
}

@test "state_read prints the record" {
    seed_platform_state
    assert_equal "$(state_read | jq -r .schema)" 1
}

@test "state_read fails when the record is absent" {
    deploy_state_init
    run state_read
    assert_failure
}

# --- journal -----------------------------------------------------------------
@test "journal_append writes a record" {
    deploy_state_init
    run journal_append 'drain-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    assert_success
}

@test "the journal carries the event" {
    deploy_state_init
    journal_append 'drain-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    assert_equal "$(jq -r .event <<<"$(tail -n 1 "$DEPLOY_STATE_DIR/journal.jsonl")")" drain-start
}

@test "the journal carries the details" {
    deploy_state_init
    journal_append 'drain-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    assert_equal "$(jq -r .id <<<"$(tail -n 1 "$DEPLOY_STATE_DIR/journal.jsonl")")" x
}

@test "the journal carries a UTC timestamp" {
    deploy_state_init
    journal_append 'drain-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    run jq -e '.ts | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T")' "$DEPLOY_STATE_DIR/journal.jsonl"
    assert_success
}

@test "journal_append refuses details that are not a JSON object" {
    deploy_state_init
    run journal_append 'broken' 'not-json'
    assert_failure
}

# Rotation: a bounded journal cannot grow without limit on a host that deploys
# for years. The rotated file keeps the oldest records; the live one keeps the
# newest, and no record is lost across the boundary.
rotate_journal() {
    deploy_state_init
    deploy_journal_max=512
    : >"$DEPLOY_STATE_DIR/journal.jsonl"
    rm -f "$DEPLOY_STATE_DIR/journal.1.jsonl"
    appended=0
    for i in $(seq 1 20); do
        journal_append 'rotate-probe' "$(jq -nc --argjson i "$i" \
            '{i:$i,pad:"0123456789012345678901234567890123456789"}')" || break
        appended=$((appended + 1))
        [[ -f $DEPLOY_STATE_DIR/journal.1.jsonl ]] && break
    done
}

@test "the journal rotates past its limit" {
    rotate_journal
    assert [ -s "$DEPLOY_STATE_DIR/journal.1.jsonl" ]
}

@test "the live journal stays under its limit" {
    rotate_journal
    assert [ "$(stat -c %s "$DEPLOY_STATE_DIR/journal.jsonl")" -lt 512 ]
}

# A single rotation must lose nothing: every record is in one of the two files,
# in order, and the live file holds the newest one.
@test "a rotation loses no record" {
    rotate_journal
    assert_equal "$(cat "$DEPLOY_STATE_DIR"/journal.1.jsonl "$DEPLOY_STATE_DIR"/journal.jsonl | wc -l)" \
        "$appended"
}

@test "the live journal holds the newest record" {
    rotate_journal
    assert_equal "$(tail -n 1 "$DEPLOY_STATE_DIR/journal.jsonl" | jq -r .i)" "$appended"
}

# --- denylist ----------------------------------------------------------------
@test "denylist_has is false before any entry" {
    deploy_state_init
    run denylist_has commit "$denylisted_commit"
    assert_failure
}

@test "denylist_add records a commit" {
    deploy_state_init
    run denylist_add commit "$denylisted_commit" 'failed the boot gate'
    assert_success
}

@test "denylist_add records a digest" {
    deploy_state_init
    run denylist_add digest 'sha256:1111111111111111111111111111111111111111111111111111111111111111' 'unsigned'
    assert_success
}

seed_denylist() {
    deploy_state_init
    denylist_add commit "$denylisted_commit" 'failed the boot gate'
    denylist_add digest 'sha256:1111111111111111111111111111111111111111111111111111111111111111' 'unsigned'
}

@test "denylist_has finds a denied commit" {
    seed_denylist
    run denylist_has commit "$denylisted_commit"
    assert_success
}

@test "denylist_has ignores a value that was never added" {
    seed_denylist
    run denylist_has digest 'sha256:2222222222222222222222222222222222222222222222222222222222222222'
    assert_failure
}

@test "the denylist keeps the reason" {
    seed_denylist
    assert_equal "$(jq -r ".commits[\"$denylisted_commit\"].reason" "$DEPLOY_STATE_DIR/denylist.json")" \
        'failed the boot gate'
}

@test "denylist_add refuses an unknown kind" {
    deploy_state_init
    run denylist_add nonsense value
    assert_failure
}

# --- held, apply and pending are distinct records ----------------------------
# seed_records writes the four documents the drain may write and the denylist it
# reads before it acts; the round-trip tests below each assert one of them lands.
seed_records() {
    deploy_state_init
    jq -nc '{schema:1,repos:{},apps:{}}' | atomic_write "$DEPLOY_STATE_DIR/state.json"
    jq -nc '{phase:"staged",commit:"cccc",digest:"sha256:aa",budget:300}' | pending_write
    jq -nc '{phase:"pulling",previous:{apps:[]},intended:{apps:["opdshelf"]}}' | apply_write
    jq -nc '{digest:"sha256:bb",missing:["photos"]}' | held_write
    denylist_add commit "$denylisted_commit" 'failed the boot gate'
}

@test "pending_write round-trips" {
    seed_records
    assert_equal "$(pending_read | jq -r .phase)" staged
}

@test "apply_write round-trips" {
    seed_records
    assert_equal "$(apply_read | jq -r .phase)" pulling
}

@test "held_write round-trips" {
    seed_records
    assert_equal "$(held_read | jq -r '.missing[0]')" photos
    for name in state held apply pending denylist; do
        assert [ -s "$DEPLOY_STATE_DIR/$name.json" ]
    done
}

@test "pending_clear removes the record" {
    seed_records
    pending_clear
    run pending_read
    assert_failure
}

@test "the generic writer refuses the listener's own files" {
    deploy_state_init
    run record_write nonces
    assert_failure
}

# --- queue -------------------------------------------------------------------
# Three pending requests, two of them for the same repository: homelab-apps at
# 30 and 20, homelab-platform at 10, so FIFO by queued_at is b, c, a.
seed_queue() {
    deploy_state_init
    queue_seed "$id_a" homelab-apps 30
    queue_seed "$id_b" homelab-platform 10
    queue_seed "$id_c" homelab-apps 20
}

@test "queue_list is FIFO by queued_at" {
    seed_queue
    assert_equal "$(queue_list | tr '\n' ' ')" "${id_b} ${id_c} ${id_a} "
}

@test "queue_count counts the entries" {
    seed_queue
    assert_equal "$(queue_count)" 3
}

@test "queue_field reads the entry" {
    seed_queue
    assert_equal "$(queue_field "$id_a" repo)" homelab-apps
}

@test "queue_pop refuses an id that is not a uuid" {
    seed_queue
    run queue_pop '../state'
    assert_failure
}

@test "a refused queue_pop removes nothing" {
    seed_queue
    run queue_pop '../state'
    assert_equal "$(queue_count)" 3
}

# Coalescing: two pending requests for one repository are one deploy. The older
# entry is dropped and the newer one keeps its place in the queue.
@test "queue_coalesce reports the superseded entry" {
    seed_queue
    assert_equal "$(queue_coalesce)" "$id_c"
}

@test "queue_coalesce keeps the newest per repo" {
    seed_queue
    queue_coalesce >/dev/null
    assert_equal "$(queue_list | tr '\n' ' ')" "${id_b} ${id_a} "
}

@test "queue_coalesce removes the superseded entry" {
    seed_queue
    queue_coalesce >/dev/null
    assert_equal "$(queue_count)" 2
}

# Two requests that land in the same second: queued_at is equal and the listener
# and the poll both mint a random uuid, so only the file's own mtime says which
# arrived last. The uuid order below is the wrong way round on purpose: ordering
# by it would coalesce onto the older commit and deploy the one main had moved
# past.
seed_same_second() {
    seed_queue
    for entry in "$DEPLOY_STATE_DIR"/queue/*.json; do rm -f "$entry"; done
    queue_seed "$id_d" homelab-platform 50 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
    queue_seed "$id_e" homelab-platform 50 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
    touch -d '2026-01-01 00:00:00.100000000' "$DEPLOY_STATE_DIR/queue/$id_d.json"
    touch -d '2026-01-01 00:00:00.900000000' "$DEPLOY_STATE_DIR/queue/$id_e.json"
}

@test "a same-second queue is ordered by mtime, not by uuid" {
    seed_same_second
    assert_equal "$(queue_list | tr '\n' ' ')" "${id_d} ${id_e} "
}

@test "the same-second older request is the one superseded" {
    seed_same_second
    assert_equal "$(queue_coalesce)" "$id_d"
}

@test "the same-second newer commit is the one kept" {
    seed_same_second
    queue_coalesce >/dev/null
    assert_equal "$(queue_field "$id_e" commit)" bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
}

@test "the same-second older entry is removed" {
    seed_same_second
    queue_coalesce >/dev/null
    assert_equal "$(queue_count)" 1
}

# An infrastructure failure is not a verdict about the commit: the entry stays,
# stamped with when it may be tried again, and the drain exits 0 so the path unit
# is not re-fired into a loop that spends the start limit and freezes the queue.
seed_deferred_entry() {
    deploy_state_init
    queue_seed "$id_a" homelab-platform 60
}

@test "a fresh entry carries no retry stamp" {
    seed_deferred_entry
    retry_at=$(queue_field "$id_a" retry_at 2>/dev/null) || retry_at=""
    assert_equal "$retry_at" ""
}

@test "queue_defer stamps the entry" {
    seed_deferred_entry
    run queue_defer "$id_a" "$(($(date +%s) + 300))" verify-infra-failure
    assert_success
}

@test "a deferral counts the attempt" {
    seed_deferred_entry
    queue_defer "$id_a" "$(($(date +%s) + 300))" verify-infra-failure
    assert_equal "$(queue_field "$id_a" attempts)" 1
}

@test "a deferred entry is not ready before its retry_at" {
    seed_deferred_entry
    queue_defer "$id_a" "$(($(date +%s) + 300))" verify-infra-failure
    run queue_ready "$id_a"
    assert_failure
}

@test "a deferred entry is ready once its retry_at passes" {
    seed_deferred_entry
    queue_defer "$id_a" "$(($(date +%s) - 1))" verify-infra-failure
    run queue_ready "$id_a"
    assert_success
}

@test "each deferral counts an attempt" {
    seed_deferred_entry
    queue_defer "$id_a" "$(($(date +%s) + 300))" verify-infra-failure
    queue_defer "$id_a" "$(($(date +%s) - 1))" verify-infra-failure
    assert_equal "$(queue_field "$id_a" attempts)" 2
}

# --- the queue-directory contract, shared with the Python receiver ------------
# Count regular `.json` files one level deep and nothing else: a directory or a
# non-JSON name is not a queued request. tests/deploy/receiver.sh asserts the
# Python listener's count agrees on the same fixture.
@test "queue_count ignores a directory and a non-json file" {
    deploy_state_init
    queue_seed "$id_e" homelab-platform 50
    queue_seed "$id_a" homelab-platform 60
    mkdir -p "$DEPLOY_STATE_DIR/queue/not-an-entry.json"
    : >"$DEPLOY_STATE_DIR/queue/entry.txt"
    assert_equal "$(queue_count)" 2
}

@test "queue_has finds a queued revision" {
    seed_deferred_entry
    run queue_has homelab-platform 1111111111111111111111111111111111111111
    assert_success
}

@test "queue_has refuses a revision that is not queued" {
    seed_deferred_entry
    run queue_has homelab-platform 2222222222222222222222222222222222222222
    assert_failure
}

@test "queue_oldest names the oldest entry" {
    deploy_state_init
    queue_seed "$id_e" homelab-platform 50
    queue_seed "$id_a" homelab-platform 60
    read -r oldest_age oldest_id < <(queue_oldest)
    assert_equal "$oldest_id" "$id_e"
}

# An entry nobody can read is a record the drain must reach, so it counts as
# infinitely old rather than as fresh.
@test "queue_oldest treats an unreadable entry as oldest" {
    deploy_state_init
    queue_seed "$id_e" homelab-platform 50
    queue_seed "$id_a" homelab-platform 60
    printf 'not json\n' | atomic_write "$DEPLOY_STATE_DIR/queue/unreadable.json"
    read -r _ oldest_id < <(queue_oldest)
    assert_equal "$oldest_id" unreadable
}

@test "queue_oldest reports an empty queue as age 0" {
    deploy_state_init
    read -r oldest_age oldest_id < <(queue_oldest)
    assert_equal "$oldest_age $oldest_id" "0 "
}

# --- timers and caches ------------------------------------------------------
# `timeout 0` is no limit at all, so a zeroed knob or an exhausted budget must
# still reach the child as a one-second bound.
@test "a zero timeout is clamped to one second" {
    assert_equal "$(clamp_timeout 0)" 1
}

@test "a negative timeout is clamped to one second" {
    assert_equal "$(clamp_timeout -5)" 1
}

@test "a positive timeout is left alone" {
    assert_equal "$(clamp_timeout 30)" 30
}

@test "an unset timeout is clamped to one second" {
    assert_equal "$(clamp_timeout nonsense)" 1
}

@test "cache_clear drops the verifier's and the poll's cache" {
    deploy_state_init
    : >"$DEPLOY_STATE_DIR/cache.json"
    : >"$DEPLOY_STATE_DIR/poll-cache.json"
    cache_clear
    assert [ ! -e "$DEPLOY_STATE_DIR/cache.json" ]
    assert [ ! -e "$DEPLOY_STATE_DIR/poll-cache.json" ]
}

# --- bootc runs with the scratch it needs, and nothing wider -----------------
# bootc creates /run/bootc/storage while it stages a pull; ProtectSystem=strict
# leaves /run read-only, and the failure is a staging exit on every deploy.
check_bootc_runtime_dir() { # <unit> <dir>
    run grep -qx "RuntimeDirectory=$2" "$1"
    assert_success
}

for unit in hosts/server/units/systemd/smortress-deploy.service hosts/server/units/systemd/smortress-boot-gate.service; do
    for dir in bootc ostree; do
        register "$(basename "$unit") gives bootc /run/$dir" check_bootc_runtime_dir "$unit" "$dir"
    done
done

# --- the deploy lock ---------------------------------------------------------
# The drain unit, the hourly poll and the CLI all write state.json; the lock is
# what keeps one of them from losing another's write.
#
# The shell suite this replaced held the lock in a child for three seconds and
# raced the parent's half-second pause. Instead the child touches $lock_ready
# only once it holds the lock -- and blocks until the parent writes to the fifo
# -- so the assertion below runs while the lock is provably held, and on a slow
# machine it still does.
hold_lock() {
    lock_fifo=$BATS_TEST_TMPDIR/hold
    lock_ready=$BATS_TEST_TMPDIR/ready
    mkfifo "$lock_fifo"
    bash -c '
        set -uo pipefail
        export DEPLOY_STATE_DIR DEPLOY_LOCK_FILE
        # shellcheck source=/dev/null
        source "$1" || exit 1
        deploy_lock_acquire 10 || exit 1
        : >"$2"
        # Read-write on the fifo never blocks and never sees EOF: the read below
        # returns when the parent signals, or after 30 s if the test died.
        exec {fd}<>"$3"
        read -r -t 30 -u "$fd"
    ' _ "$state_lib" "$lock_ready" "$lock_fifo" &
    holder_pid=$!
    wait_until test -e "$lock_ready"
}

release_lock_holder() {
    printf 'release\n' >"$lock_fifo"
    wait "$holder_pid"
}

@test "a held deploy lock refuses a second holder" {
    deploy_state_init
    hold_lock
    run deploy_lock_acquire 1
    assert_failure
    release_lock_holder
}

@test "the deploy lock is free once the holder exits" {
    deploy_state_init
    hold_lock
    release_lock_holder
    run deploy_lock_acquire 5
    assert_success
    deploy_lock_release
}

# The lock's home, and the units that create it. /run/smortress holds the
# decrypted secrets: a lock file there would be a write the units have to allow
# inside the ciphertexts' own tree, so the lock moved to its own RuntimeDirectory
# and neither unit may name /run/smortress as a writable path.
@test "the deploy lock defaults to its own runtime directory" {
    assert_equal \
        "$(sed -nE 's/^deploy_lock_file=\$\{DEPLOY_LOCK_FILE:-([^}]+)\}$/\1/p' "$state_lib")" \
        /run/smortress-deploy/deploy.lock
}

check_lock_runtime_directory() { # <unit>
    run grep -qxF 'RuntimeDirectory=smortress-deploy' "$1"
    assert_success
}

# A oneshot's RuntimeDirectory is removed when it exits, and a hand-run command
# holding the lock would then be locking an unlinked inode.
check_runtime_directory_preserved() { # <unit>
    run grep -qxF 'RuntimeDirectoryPreserve=yes' "$1"
    assert_success
}

# Directive lines only: both files explain the move in a comment.
check_no_smortress_wide_path() { # <unit>
    run grep -vE '^[[:space:]]*#' "$1"
    refute_output --partial '/run/smortress'
}

for unit in hosts/server/units/systemd/smortress-deploy.service hosts/server/units/systemd/smortress-boot-gate.service; do
    register "$(basename -- "$unit") creates the lock's runtime directory" \
        check_lock_runtime_directory "$unit"
    register "$(basename -- "$unit") keeps the runtime directory across its exits" \
        check_runtime_directory_preserved "$unit"
    register "$(basename -- "$unit") never widens /run/smortress" \
        check_no_smortress_wide_path "$unit"
done

# A hand-run command has no unit, so the library creates the directory itself;
# without that, every CLI command on a host whose drain has not run yet reports
# "another drain holds the lock".
@test "the library creates the lock's directory when no unit has" {
    fresh_lock=$BATS_TEST_TMPDIR/fresh-run/deploy.lock
    run env DEPLOY_LOCK_FILE="$fresh_lock" bash -c '
        set -uo pipefail
        export DEPLOY_LOCK_FILE
        # shellcheck source=/dev/null
        source scripts/deploy-state.sh
        deploy_lock_acquire 5
    '
    assert_success
    assert [ -f "$fresh_lock" ]
}

# Every tool a deploy script runs -- apps-schema, deploy-verify.py,
# deploy-platform, deploy-apps, smortress-restic-verify, smortress-restic-backup
# and storage-layout -- resolves through one function. The gate and the apps
# apply each carried a copy, and the drain carried three inline blocks with a
# different order; a fix to one missed the others.
@test "deploy_resolve has one definition" {
    assert_equal "$(grep -c '^deploy_resolve()' scripts/*.sh | awk -F: '{ sum += $2 } END { print sum }')" 1
}

@test "the per-script resolver copies are gone" {
    assert_equal "$(grep -c '^resolve_tool()' scripts/*.sh | awk -F: '{ sum += $2 } END { print sum }')" 0
}

# The drain and the gate must not carry an inline `/usr/libexec` probe for a
# tool; only the state-library bootstrap may name that path in those scripts.
check_no_inline_resolver() { # <script>
    run grep -qE 'if \[\[ -[xr] /usr/libexec/(deploy-|apps-schema|smortress-restic|storage-layout)' "$1"
    assert_failure
}

for script in scripts/deploy-drain.sh scripts/deploy-platform.sh scripts/deploy-apps.sh; do
    register "$(basename -- "$script") resolves tools through deploy_resolve" \
        check_no_inline_resolver "$script"
done

@test "deploy_resolve keeps its environment override" {
    assert_equal "$(env DEPLOY_STATE_DIR="$DEPLOY_STATE_DIR" bash -c '
        export DEPLOY_STATE_DIR
        # shellcheck source=/dev/null
        source scripts/deploy-state.sh
        deploy_resolve overridden apps-schema /nowhere/apps-schema.py
    ')" overridden
}

@test "deploy_resolve prefers a PATH stand-in over the sibling" {
    mkdir -p "$BATS_TEST_TMPDIR/tools"
    printf '#!/usr/bin/env bash\n' >"$BATS_TEST_TMPDIR/tools/apps-schema"
    chmod 0755 "$BATS_TEST_TMPDIR/tools/apps-schema"
    assert_equal "$(env DEPLOY_STATE_DIR="$DEPLOY_STATE_DIR" PATH="$BATS_TEST_TMPDIR/tools:$PATH" bash -c '
        export DEPLOY_STATE_DIR PATH
        # shellcheck source=/dev/null
        source scripts/deploy-state.sh
        deploy_resolve "" apps-schema /nowhere/apps-schema.py
    ')" "$BATS_TEST_TMPDIR/tools/apps-schema"
}

@test "deploy_resolve falls back to the checkout sibling" {
    assert_equal "$(env DEPLOY_STATE_DIR="$DEPLOY_STATE_DIR" PATH=/usr/bin:/bin bash -c '
        export DEPLOY_STATE_DIR PATH
        # shellcheck source=/dev/null
        source scripts/deploy-state.sh
        deploy_resolve "" no-such-tool-812 /nowhere/no-such-tool-812
    ')" /nowhere/no-such-tool-812
}
