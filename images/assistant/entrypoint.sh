#!/bin/sh
# Start the assistant's OpenCode from the newest tree that runs.
#
# The host updater writes /opt/data/opencode/bin/current and keeps the previous
# tree as last-good. The image's pinned bootstrap is the offline fallback for a
# first boot, a failed update or a current tree that cannot answer --version.
# Each candidate is validated before exec, so a half-written swap cannot leave
# the container crash-looping with no fallback.
set -eu

state=${OPENCODE_STATE:-/opt/data/opencode}

for candidate in \
  "$state/bin/current/opencode" \
  "$state/bin/last-good/opencode" \
  /opt/opencode/bootstrap/opencode; do
  [ -x "$candidate" ] || continue
  if "$candidate" --version >/dev/null 2>&1; then
    exec "$candidate" "$@"
  fi
done

printf 'assistant-entrypoint: no runnable OpenCode binary under %s or the bootstrap\n' "$state" >&2
exit 1
