#!/usr/bin/env bash
# Upgrade the coding agent's OpenCode binary without letting a release the
# runtime image cannot execute take the server down.
#
# The user unit runs this as the agent, so it writes only the agent's own home.
# The candidate is proven inside the same runtime image before the server is
# restarted; a failed probe restores the previous binary and leaves the running
# server alone. The assistant updater does the same, but as root over a dataset.
set -euo pipefail

bin=${1:?usage: agent-opencode-update BIN QUADLET}
quadlet=${2:?usage: agent-opencode-update BIN QUADLET}
backup=$bin.last-good

die() {
  echo "agent-opencode-update: $*" >&2
  exit 1
}

[[ -x $bin && ! -L $bin ]] || die "$bin is missing or not a regular executable"
image=$(sed -n 's/^Image=//p' "$quadlet" 2>/dev/null | head -n 1)
[[ -n $image ]] || die "no image in $quadlet"

restore() {
  if [[ -f $backup ]]; then
    cp -p "$backup" "$bin"
  fi
  systemctl --user restart agent-coding.service 2>/dev/null || true
}

probe() {
  podman run --rm --network=none --security-opt label=disable \
    --userns=keep-id:uid=1000,gid=1000 --user 1000:1000 \
    --volume "$bin:/candidate:ro" --entrypoint /candidate "$image" --version
}

# A previous run killed between the copy and the restart leaves the old tree in
# last-good; do not start from an unproven binary.
if [[ -f $backup ]] && ! probe >/dev/null 2>&1; then
  cp -p "$backup" "$bin"
fi

cp -p "$bin" "$backup"
if ! "$bin" upgrade --method curl; then
  restore
  die "opencode upgrade failed; restored last-good"
fi

if ! probe >/dev/null 2>&1; then
  restore
  die "the new opencode does not run in $image; restored last-good"
fi

systemctl --user restart agent-coding.service
served=''
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if systemctl --user is-active --quiet agent-coding.service &&
    curl -fsS -o /dev/null --max-time 5 http://127.0.0.1:49374/; then
    served=1
    break
  fi
  sleep 2
done
if [[ -z $served ]]; then
  restore
  die "the new opencode did not serve; restored last-good"
fi

echo "agent-opencode-update: upgraded and proved the coding server"
