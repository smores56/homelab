#!/bin/sh
# The OpenCode server's entrypoint: read the server password from the Podman
# secret mounted by the Quadlet, then exec the pinned binary.
#
# The password never enters the image, the unit file or argv. `opencode serve`
# reads OPENCODE_SERVER_PASSWORD and answers basic auth with the `opencode`
# username, which is the same shape the host user service already uses.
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

exec /usr/local/bin/opencode "$@"
