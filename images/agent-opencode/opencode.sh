#!/bin/sh
# The `opencode` command inside the container, for `podman exec ... opencode`.
# The server itself is exec'd by agent-opencode from the tree the updater
# selected; this wrapper keeps the operator's one-off commands on the same
# tree, including a start that fell back to last-good.
set -eu

volume=${OPENCODE_VOLUME:-/opt/opencode}
bootstrap=${OPENCODE_BOOTSTRAP:-/usr/lib/opencode/bootstrap}
tree=
for candidate in "$volume/running" "$volume/current" "$volume/last-good" "$bootstrap"; do
  if [ -x "$candidate/bin/opencode" ]; then
    tree=$candidate
    break
  fi
done
if [ -z "$tree" ]; then
  printf 'opencode: no runnable tree under %s\n' "$volume" >&2
  exit 1
fi

# Plugins are package cache inside the tree; point the CLI at the same cache the
# entrypoint gives the server so an exec cannot install a second copy in the
# session volume.
case $tree in
  "$volume"/*) export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$tree/cache}" ;;
  *) export XDG_CACHE_HOME="${XDG_CACHE_HOME:-/var/lib/opencode/cache}" ;;
esac

exec "$tree/bin/opencode" "$@"
