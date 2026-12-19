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

# Run the user domain's checked-in Pants targets selected by the diff from
# <base>, unioning the always-run statics targets. Pants addresses are rooted
# at the repository root, and its workspaces carry the user toolchain from PATH.
gate_pants_changed() {
  base=${1:-origin/main}
  repo=$(git rev-parse --show-toplevel) || return 1
  compare=$(git -C "$repo" merge-base "$base" HEAD) || {
    echo "gate: $base has no merge base with HEAD" >&2
    return 2
  }
  changed_targets=$(cd "$repo" && TMPDIR=${TMPDIR:-/var/tmp} pants \
    --changed-since="$compare" --changed-dependents=transitive list \
    --filter-target-type=test_shell_command \
    --filter-address-regex='^user(/|:)') || return 1
  static_targets=$(cd "$repo" && TMPDIR=${TMPDIR:-/var/tmp} pants list \
    --filter-target-type=test_shell_command \
    --filter-address-regex='^user/tests:bats-statics-') || return 1
  targets=$(printf '%s\n%s\n' "$changed_targets" "$static_targets" |
    sed '/^$/d' | sort -u)
  [ -n "$targets" ] || return 0
  set --
  while IFS= read -r target; do
    [ -n "$target" ] && set -- "$@" "$target"
  done <<EOF
$targets
EOF
  (cd "$repo" && TMPDIR=${TMPDIR:-/var/tmp} pants test "$@")
}

# Run the full user domain graph in one Pants invocation.
gate_pants_full() {
  repo=$(git rev-parse --show-toplevel) || return 1
  (cd "$repo" && TMPDIR=${TMPDIR:-/var/tmp} pants test user::)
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
