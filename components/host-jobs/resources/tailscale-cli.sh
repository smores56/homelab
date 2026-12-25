#!/usr/bin/env bash
# The tailscale CLI, from the base image (SDLC #1299, T14).
#
# The CLI is the uCore stream's own binary, at the same path as the daemons it
# talks to: `/usr/bin/tailscale` against `/usr/bin/tailscaled`. There is no pin
# to match because there is nothing to pin against -- a stream bump moves both
# halves together, which is what keeps them speaking one protocol.
#
# The reconciler stays on the host in host-jobs: it needs jq and the
# shipped plan verifier, and neither is in the base image. It runs this wrapper
# for every declaration; the wrapper has to be a transparent stand-in for the
# binary: arguments
# verbatim, stdout and stderr inherited, exit status unchanged, and no
# assumption that a terminal is attached. `exec` is what makes all of that true
# at once, and it is all this program does.
set -euo pipefail

exec /usr/bin/tailscale "$@"
