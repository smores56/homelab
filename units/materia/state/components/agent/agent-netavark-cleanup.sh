#!/usr/bin/env bash
# Remove netavark's per-bridge sysctl drop-ins whose bridge no longer exists.
#
# netavark writes /run/sysctl.d/10-netavark-<bridge>.conf for each managed
# bridge. Older netavark leaves that file behind when an internal network is
# torn down (containers/netavark#1497) and skips overwriting an existing file
# when a bridge name is reused, so a later external network can inherit the
# internal network's forwarding = 0. agent-ffs.network is the agent component's
# internal NetworkDeleteOnStop network; its systemd drop-in runs this before
# creating the bridge and after `podman network rm`.
#
#   agent-netavark-cleanup.sh
set -euo pipefail

sysctl_dir=${AGENT_NETAVARK_SYSCTL_DIR:-/run/sysctl.d}
net_class_dir=${AGENT_NETAVARK_NET_CLASS_DIR:-/sys/class/net}

shopt -s nullglob
for dropin in "$sysctl_dir"/10-netavark-*.conf; do
  [[ -f $dropin ]] || continue
  bridge=${dropin##*/10-netavark-}
  bridge=${bridge%.conf}
  [[ -n $bridge ]] || continue
  if [[ ! -e $net_class_dir/$bridge ]]; then
    rm -f -- "$dropin"
    printf 'agent-netavark-cleanup: removed stale %s for absent %s\n' "$dropin" "$bridge"
  fi
done
