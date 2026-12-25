#!/usr/bin/env bash
# Root-only Warpgate grant/revoke/status/known-host/sync-agent-key wrapper.
#
# Runs on smortress as root via sudo (with the forwarded SSH agent so pam_rssh
# can ask for a hardware touch when configured). The static admin token lives in
# the materia-warpgate-admin-token Podman secret and is read only to a pipe: it
# never enters argv, a temporary file, an environment variable or a log line.
# The explicit image venv interpreter receives the token on stdin and talks
# HTTPS to Warpgate's loopback admin listener.
set -euo pipefail

if ((EUID != 0)); then
  echo "warpgate-access: must run as root" >&2
  exit 1
fi

podman_bin=${PODMAN_BIN:-podman}
secret=materia-warpgate-admin-token

if ! command -v "$podman_bin" >/dev/null 2>&1; then
  echo "warpgate-access: $podman_bin is not installed" >&2
  exit 1
fi
if [[ ! -x /usr/libexec/homelab/venv/bin/python ]]; then
  echo "warpgate-access: /usr/libexec/homelab/venv/bin/python is missing" >&2
  exit 1
fi

# Read the secret to stdout and hand it straight to the wrapper's stdin. The
# podman argv names only the secret; the shell creates no intermediate file.
# Podman's secret inspect report exposes the revealed value as SecretData; the
# older .Secret template field fails on Podman 6.
"$podman_bin" secret inspect --showsecret --format '{{.SecretData}}' "$secret" 2>/dev/null |
  /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli warpgate-access "$@"
