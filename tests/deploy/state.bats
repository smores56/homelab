#!/usr/bin/env bats
# bats file_tags=deploy
# Offline checks for the deploy state library: the atomic write, the fsynced
# journal that rotates, the denylist, the held/apply/pending records, the lock
# that keeps two writers from losing each other's write, and the one resolver
# every deploy script runs a tool through.
#
#   bats tests/deploy/state.bats
load ../helpers

state_lib=scripts/deploy-state.sh
platform_commit=0123456789abcdef0123456789abcdef01234567
denylisted_commit=deadbeefdeadbeefdeadbeefdeadbeefdeadbeef

# Every test runs against a throwaway state directory. The library reads its
# paths at source time, so it is sourced after the environment below; no test
# needs root, bootc or the network.
setup() {
    export DEPLOY_STATE_DIR=$BATS_TEST_TMPDIR/state
    export DEPLOY_LOCK_FILE=$BATS_TEST_TMPDIR/deploy.lock
    export DEPLOY_JOURNAL_MAX_BYTES=5242880
    # shellcheck source=/dev/null
    source "$state_lib"
}

# Nothing in this suite waits on the clock: the lock tests hand-shake on a fifo
# instead of sleeping. A fifo opened read-write never reports EOF, so `read -t`
# on it is a bounded pause of that length.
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

# --- deploy_state_init -------------------------------------------------------
@test "deploy_state_init creates the tree" {
    run deploy_state_init
    assert_success
}

@test "the state root is root-only" {
    deploy_state_init
    assert_equal "$(stat -c %a "$DEPLOY_STATE_DIR")" 700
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
    run journal_append 'update-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    assert_success
}

@test "the journal carries the event" {
    deploy_state_init
    journal_append 'update-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    assert_equal "$(jq -r .event <<<"$(tail -n 1 "$DEPLOY_STATE_DIR/journal.jsonl")")" update-start
}

@test "the journal carries the details" {
    deploy_state_init
    journal_append 'update-start' "$(jq -nc --arg id 'x' '{id:$id}')"
    assert_equal "$(jq -r .id <<<"$(tail -n 1 "$DEPLOY_STATE_DIR/journal.jsonl")")" x
}

@test "the journal carries a UTC timestamp" {
    deploy_state_init
    journal_append 'update-start' "$(jq -nc --arg id 'x' '{id:$id}')"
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
# seed_records writes the documents this library owns; the round-trip tests below
# each assert one of them lands.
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

# --- timers -------------------------------------------------------------------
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

# --- bootc runs with the scratch it needs, and nothing wider -----------------
# bootc creates /run/bootc/storage while it stages a pull; ProtectSystem=strict
# leaves /run read-only, and the failure is a staging exit on every deploy.
check_bootc_runtime_dir() { # <unit> <dir>
    run grep -qx "RuntimeDirectory=$2" "$1"
    assert_success
}

for dir in bootc ostree; do
    register "the boot gate gives bootc /run/$dir" check_bootc_runtime_dir \
        hosts/server/units/systemd/smortress-boot-gate.service "$dir"
done

# --- the deploy lock ---------------------------------------------------------
# The daily update, the boot gate and the CLI all write these records; the lock
# is what keeps one of them from losing another's write.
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

# The lock's home, and the unit that creates it. /run/smortress holds the
# decrypted secrets: a lock file there would be a write the unit has to allow
# inside the ciphertexts' own tree, so the lock has its own RuntimeDirectory and
# the unit may not name /run/smortress as a writable path.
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

# Directive lines only: the file explains the move in a comment.
check_no_smortress_wide_path() { # <unit>
    run grep -vE '^[[:space:]]*#' "$1"
    refute_output --partial '/run/smortress'
}

gate_unit=hosts/server/units/systemd/smortress-boot-gate.service
register "the boot gate creates the lock's runtime directory" \
    check_lock_runtime_directory "$gate_unit"
register "the boot gate keeps the runtime directory across its exits" \
    check_runtime_directory_preserved "$gate_unit"
register "the boot gate never widens /run/smortress" check_no_smortress_wide_path "$gate_unit"

# A hand-run command has no unit, so the library creates the directory itself;
# without that, every CLI command on a host whose unit has not run yet reports
# "another deploy holds the lock".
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

# Every tool a deploy script runs -- apps-schema, deploy-apps,
# smortress-restic-verify, smortress-restic-backup and storage-layout -- resolves
# through one function, so a fix to the order reaches every caller.
@test "deploy_resolve has one definition" {
    assert_equal "$(grep -c '^deploy_resolve()' scripts/*.sh | awk -F: '{ sum += $2 } END { print sum }')" 1
}

@test "the per-script resolver copies are gone" {
    assert_equal "$(grep -c '^resolve_tool()' scripts/*.sh | awk -F: '{ sum += $2 } END { print sum }')" 0
}

# No deploy script may carry an inline `/usr/libexec` probe for a tool; only the
# state-library bootstrap may name that path.
check_no_inline_resolver() { # <script>
    run grep -qE 'if \[\[ -[xr] /usr/libexec/(deploy-|apps-schema|smortress-restic|storage-layout)' "$1"
    assert_failure
}

register "deploy-apps.sh resolves tools through deploy_resolve" \
    check_no_inline_resolver scripts/deploy-apps.sh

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
