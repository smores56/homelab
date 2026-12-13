# shellcheck shell=sh
# The gate's pass stamp: one exact tree and base, written only by a clean run
# whose suites and statics all passed. `mise run check`/`check:changed` write it
# and .githooks/pre-push reads it, so commit-then-gate-then-push does not pay
# for the same suites twice. A new commit, amend, rebase, or moved base changes
# the key and misses; a dirty tree cannot stamp because it is not HEAD's tree.
#
# Source this file. GATE_BASE names the base (default origin/main).
#
# The stamp lives under `git rev-parse --git-path gate`, so it is per worktree
# and dies with it.

gate_stamp_key() {
    local tree base
    tree=$(git rev-parse --verify 'HEAD^{tree}') || return 1
    base=$(git merge-base "${GATE_BASE:-origin/main}" HEAD) || return 1
    printf '%s-%s\n' "$tree" "$base"
}

gate_stamp_path() {
    local key
    key=$(gate_stamp_key) || return 1
    printf '%s/%s.ok\n' "$(git rev-parse --git-path gate)" "$key"
}

gate_stamp_match() {
    local path
    path=$(gate_stamp_path) || return 1
    [ -f "$path" ]
}

gate_stamp_write() {
    local path
    [ -z "$(git status --porcelain)" ] || return 1
    path=$(gate_stamp_path) || return 1
    mkdir -p "${path%/*}" && : >"$path"
}

# gate_lock <path>: hold the machine's one gate lock for the rest of this shell.
# A directory, not flock(1), so the gate runs the same on Linux and macOS; a
# lock whose recorded holder has died is taken over, and the wait is bounded so
# a stuck holder fails loudly. GATE_LOCK_WAIT is in seconds.
gate_lock() {
    GATE_LOCK_DIR=$1.d
    waited=0
    while ! mkdir "$GATE_LOCK_DIR" 2>/dev/null; do
        holder=$(cat "$GATE_LOCK_DIR/pid" 2>/dev/null || :)
        if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then
            rm -rf "$GATE_LOCK_DIR"
            continue
        fi
        if [ "$waited" -ge "${GATE_LOCK_WAIT:-1800}" ]; then
            echo "gate: $1 was held for $waited seconds" >&2
            return 1
        fi
        sleep 1
        waited=$((waited + 1))
    done
    printf '%s\n' "$$" >"$GATE_LOCK_DIR/pid"
    trap 'rm -rf "$GATE_LOCK_DIR"' EXIT
}
