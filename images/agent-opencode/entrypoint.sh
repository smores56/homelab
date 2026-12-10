#!/bin/sh
# The OpenCode server's entrypoint: read the server password from the Podman
# secret mounted by the Quadlet, let the volume updater choose a tree, then exec
# that tree.
#
# The password never enters the image, the unit file or argv. `opencode serve`
# reads OPENCODE_SERVER_PASSWORD and answers basic auth with the `opencode`
# username, which is the same shape the host user service already uses.
#
# The running tree is not image content. The image ships a checksum-pinned
# bootstrap, and agent-opencode-update seeds the mounted /opt/opencode volume
# from it on the first start. At every start the updater checks the official
# release, stages a verified tree, and swaps it with the previous tree kept as
# last-good. The update is best effort and bounded: a failed download, a bad
# `--version` or a timeout leaves the tree that already answers runnable, and
# the fallback below starts current, last-good or the bootstrap in that order.
# The server therefore never waits on the network for longer than the timeout
# and never fails because an update did.
set -eu

password_file=${OPENCODE_SERVER_PASSWORD_FILE:-/run/secrets/opencode-server-password}
if [ ! -r "$password_file" ]; then
  printf 'agent-opencode: %s is unreadable; the server password secret is not mounted\n' \
    "$password_file" >&2
  exit 1
fi
OPENCODE_SERVER_PASSWORD=$(cat "$password_file")
if [ -z "$OPENCODE_SERVER_PASSWORD" ]; then
  printf 'agent-opencode: %s is empty\n' "$password_file" >&2
  exit 1
fi
export OPENCODE_SERVER_PASSWORD
unset OPENCODE_SERVER_PASSWORD_FILE

volume=${OPENCODE_VOLUME:-/opt/opencode}
bootstrap=${OPENCODE_BOOTSTRAP:-/usr/lib/opencode/bootstrap}
update_bin=${OPENCODE_UPDATE_BIN:-/usr/local/bin/agent-opencode-update}
update_timeout=${OPENCODE_UPDATE_TIMEOUT:-60}

# timeout(1) bounds both the release check and a slow asset download. The kill
# grace is for a stuck curl; the renames the updater makes are atomic, so a
# interrupted swap leaves current or last-good runnable.
if command -v timeout >/dev/null 2>&1; then
  if ! timeout --kill-after=5 "$update_timeout" "$update_bin"; then
    printf 'agent-opencode: startup update failed or timed out; starting the last runnable tree\n' >&2
  fi
else
  # The image's Debian userland always has timeout; this keeps a hand-run
  # container without it on the same fallback contract.
  if ! "$update_bin"; then
    printf 'agent-opencode: startup update failed; starting the last runnable tree\n' >&2
  fi
fi

runnable() { # tree
  [ -x "$1/bin/opencode" ] || return 1
  "$1/bin/opencode" --version >/dev/null 2>&1
}

tree=
for candidate in "$volume/running" "$volume/current" "$volume/last-good" "$bootstrap"; do
  if runnable "$candidate"; then
    tree=$candidate
    break
  fi
done
if [ -z "$tree" ]; then
  printf 'agent-opencode: no runnable OpenCode tree under %s or the image bootstrap\n' \
    "$volume" >&2
  exit 1
fi

# PATH makes subprocesses use the same release. XDG_CACHE_HOME is where OpenCode
# keeps installed plugin packages, so putting it inside the selected tree makes
# the plugin set move and roll back with the binary.
export PATH="$tree/bin:$PATH"
case $tree in
  "$volume"/*) export XDG_CACHE_HOME="$tree/cache" ;;
  *) export XDG_CACHE_HOME=/var/lib/opencode/cache ;;
esac
export OPENCODE_DISABLE_AUTOUPDATE=true

exec "$tree/bin/opencode" "$@"
