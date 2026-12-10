#!/usr/bin/env bash
# Load, flush or render the network-wide egress policy for agent-general.network.
#
# The policy is a property of the bridge, not of a container: it matches the
# bridge's source subnet, so every container on it -- the two agents, both
# proxies, and the browser sidecar that joins later -- is covered without a
# per-container rule. The network unit runs this in its ExecStartPost (see
# hosts/server/rootfs/etc/systemd/system/agent-general-network.service.d/), so
# the table is in place after `podman network create` and before any container
# that Requires/After the network starts, and a network recreate re-renders it.
#
# The subnet and gateway are the Podman allocator's, not the image's: the policy
# file carries placeholders and this program fills them from `podman network
# inspect`. The protected ranges themselves ride the image at
# /usr/share/homelab/nftables/agent-general.nft, read-only.
#
#   agent-general-egress apply   # render and replace the table (network start)
#   agent-general-egress flush   # drop the table (network stop)
#   agent-general-egress rules   # print the rules this boot would load
set -euo pipefail

readonly table=agent_general_egress
network=${AGENT_GENERAL_NETWORK:-systemd-agent-general}
policy=${AGENT_GENERAL_POLICY:-/usr/share/homelab/nftables/agent-general.nft}
podman_bin=${PODMAN_BIN:-podman}
nft_bin=${NFT_BIN:-nft}
bridge_subnet=''
bridge_gateway=''

die() {
  printf 'agent-general-egress: %s\n' "$*" >&2
  exit 1
}

# Print "<subnet> <gateway>" for the bridge's first IPv4 subnet. `podman network
# inspect` emits JSON and its key case has moved between releases, so both the
# report and the subnet keys are read either way; IPv6 is skipped because the
# bridge carries none and the policy is IPv4.
bridge_addresses() {
  "$podman_bin" network inspect "$network" | python3 -c '
import json
import sys

report = json.load(sys.stdin)
entries = report if isinstance(report, list) else [report]
if not entries:
    raise SystemExit("podman returned no network")
entry = entries[0]
subnets = entry.get("subnets") or entry.get("Subnets") or []
for item in subnets:
    subnet = item.get("subnet") or item.get("Subnet") or ""
    gateway = item.get("gateway") or item.get("Gateway") or ""
    if subnet and gateway and ":" not in subnet:
        print(subnet, gateway)
        raise SystemExit(0)
raise SystemExit("the bridge has no IPv4 subnet and gateway")
'
}

load_addresses() {
  local output
  output=$(bridge_addresses) || die "cannot read the IPv4 subnet of $network"
  read -r bridge_subnet bridge_gateway <<<"$output" || die "podman returned no IPv4 address"
  [[ $bridge_subnet =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$ ]] ||
    die "podman returned an unusable subnet: $bridge_subnet"
  [[ $bridge_gateway =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] ||
    die "podman returned an unusable gateway: $bridge_gateway"
}

# The image file is the one copy of the ranges; only the two allocator values
# are substituted. An unreadable file or a leftover placeholder fails the
# network unit, and the containers that require it do not start without a
# policy.
render_rules() {
  local subnet=$1 gateway=$2 rules
  [[ -r $policy ]] || die "policy file $policy is not readable"
  rules=$(<"$policy")
  [[ $rules == *@AGENT_GENERAL_SUBNET@* ]] || die "$policy has no subnet placeholder"
  [[ $rules == *@AGENT_GENERAL_GATEWAY@* ]] || die "$policy has no gateway placeholder"
  rules=${rules//@AGENT_GENERAL_SUBNET@/$subnet}
  rules=${rules//@AGENT_GENERAL_GATEWAY@/$gateway}
  [[ $rules != *@AGENT_GENERAL_* ]] || die "$policy left a placeholder unresolved"
  printf '%s\n' "$rules"
}

table_exists() {
  "$nft_bin" list table inet "$table" >/dev/null 2>&1
}

apply() {
  local rules
  load_addresses
  rules=$(render_rules "$bridge_subnet" "$bridge_gateway")
  if table_exists; then
    "$nft_bin" delete table inet "$table"
  fi
  printf '%s\n' "$rules" | "$nft_bin" -f -
  printf 'agent-general-egress: applied to %s (DNS at %s)\n' \
    "$bridge_subnet" "$bridge_gateway"
}

flush() {
  if table_exists; then
    "$nft_bin" delete table inet "$table"
    printf 'agent-general-egress: table inet %s removed\n' "$table"
  fi
}

case ${1:-} in
  apply)
    apply
    ;;
  flush)
    flush
    ;;
  rules)
    load_addresses
    render_rules "$bridge_subnet" "$bridge_gateway"
    ;;
  *)
    printf 'usage: %s apply|flush|rules\n' "${0##*/}" >&2
    exit 2
    ;;
esac
