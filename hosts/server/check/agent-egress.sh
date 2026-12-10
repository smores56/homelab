# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The agent-general bridge's egress policy (SDLC: agent sandbox,
# agent-general-egress).
#
# What this proves is one network-wide rule set, not a per-container one: the
# policy file and its renderer ride the image, the bridge's generated network
# unit loads the table after `podman network create` and before any container
# that joins the bridge, the bridge's own subnet and DNS are allowed, both
# proxies keep working, public egress keeps working, and the tailnet, RFC1918,
# link-local and loopback destinations are dropped. The live reachability proof
# from agent-general and agent-opencode is §7.5 of the runbook; this section
# holds the tree to the mechanism the boot uses.

agent_egress_script=hosts/server/scripts/agent-general-egress.sh
agent_egress_policy=hosts/server/rootfs/usr/share/homelab/nftables/agent-general.nft
agent_egress_dropin=hosts/server/rootfs/etc/systemd/system/agent-general-network.service.d/10-egress.conf
agent_egress_runbook=hosts/server/runbook.md
agent_egress_bridge_units=(
  hosts/server/units/quadlet/agent-general.container
  hosts/server/units/quadlet/agent-opencode.container
  hosts/server/units/quadlet/agent-proxy.container
  hosts/server/units/quadlet/tinyfish-proxy.container
)
agent_egress_blocked=(
  100.64.0.0/10
  10.0.0.0/8
  172.16.0.0/12
  192.168.0.0/16
  169.254.0.0/16
  127.0.0.0/8
)

agent_egress_not_payload() { # destination
  ! payload_ships "$sysext_manifest" "$1"
}

# The drop-in must be the network unit's: any other stem would apply the policy
# to a unit that never creates the bridge, or to a container that misses the
# traffic of its siblings.
agent_egress_dropin_is_the_bridge_unit() {
  local unit=${agent_egress_dropin#*/etc/systemd/system/}
  unit=${unit%%.service.d/*}
  [[ $unit.service == agent-general-network.service ]]
}

# Quadlet's generated container units get their own Requires/After from the
# Network= line. A container that joins by another name, or a second network,
# would carry the policy only by accident.
agent_egress_all_join_the_general_bridge() {
  local unit
  for unit in "${agent_egress_bridge_units[@]}"; do
    grep -qxF 'Network=agent-general.network' "$unit" || return 1
  done
}

# A rule that names an interface or a container is the shape this task rules
# out: the sidecar that joins later would miss it. The policy matches only the
# source subnet, which every container on the bridge carries.
agent_egress_is_network_wide() {
  ! grep -qE 'iifname|oifname|agent-browser|agent-local' "$agent_egress_policy" &&
    ! grep -qE 'iifname|oifname|agent-browser|agent-local' "$agent_egress_script"
}

agent_egress_ordered_before() { # <first> <second> <file>
  local first second
  first=$(grep -nF -- "$1" "$3" | head -n 1 | cut -d: -f1)
  second=$(grep -nF -- "$2" "$3" | head -n 1 | cut -d: -f1)
  [[ -n $first && -n $second && $first -lt $second ]]
}

# The input chain's host drop is named distinctly from the forward chain's, so
# "DNS before the host drop" compares the two lines a container's resolver
# actually meets.
agent_egress_host_drop='comment "host destinations"'

agent_egress_apply_is_not_ignored() {
  ! grep -qE '^-[[:space:]]*ExecStartPost=' "$agent_egress_dropin"
}

agent_egress_hooks_before_filter() {
  local hooks
  hooks=$(grep -cE 'hook (forward|input) priority -10; policy accept;' "$agent_egress_policy" || true)
  [[ $hooks -eq 2 ]]
}

agent_egress_drops_every_protected_range() {
  local range
  for range in "${agent_egress_blocked[@]}"; do
    grep -qF -- "$range" "$agent_egress_policy" || return 1
  done
}

# The one public policy is the absence of a default drop: the chains accept
# everything the two protected sets do not name, and no rule names 0.0.0.0/0.
agent_egress_keeps_public_egress() {
  ! grep -qE '0\.0\.0\.0/0.*drop' "$agent_egress_policy" &&
    [[ $(grep -cF 'policy accept' "$agent_egress_policy") -eq 2 ]]
}

# --- the image ---------------------------------------------------------------

check "the agent-general egress policy rides the image" \
  test -f "$agent_egress_policy"
check "the payload does not ship a second copy of the policy" \
  agent_egress_not_payload /usr/share/homelab/nftables/agent-general.nft
check "the agent-general egress renderer rides the image" \
  has 'hosts/server/scripts/agent-general-egress.sh' hosts/server/Containerfile
check "the payload does not ship a second copy of the renderer" \
  agent_egress_not_payload /usr/libexec/agent-general-egress
check "the agent-general egress renderer is executable" \
  test -x "$agent_egress_script"

# --- the ordering ------------------------------------------------------------

check "the policy is installed by agent-general's network unit" \
  agent_egress_dropin_is_the_bridge_unit
check "the policy loads after the bridge exists" \
  grep -qxF 'ExecStartPost=/usr/libexec/agent-general-egress apply' "$agent_egress_dropin"
check "a failed apply keeps the network unit failed" \
  agent_egress_apply_is_not_ignored
check "the policy never replaces the network's own create" \
  lacks 'ExecStart=' "$agent_egress_dropin"
check "a network stop removes the policy table" \
  grep -qxF 'ExecStopPost=-/usr/libexec/agent-general-egress flush' "$agent_egress_dropin"
check "every container on the bridge joins the network" \
  agent_egress_all_join_the_general_bridge

# --- the policy --------------------------------------------------------------

check "the policy is one network-wide table" \
  grep -qxF 'table inet agent_general_egress {' "$agent_egress_policy"
check "the policy matches the bridge's source subnet, not a container" \
  agent_egress_is_network_wide
check "the renderer reads the allocator's subnet and gateway" \
  has 'network inspect "$network"' "$agent_egress_script"
check "the policy carries the allocator placeholders" \
  has '@AGENT_GENERAL_SUBNET@' "$agent_egress_policy"
check "the policy carries the DNS gateway placeholder" \
  has '@AGENT_GENERAL_GATEWAY@' "$agent_egress_policy"
check "the forward and input hooks run before filter's own accepts" \
  agent_egress_hooks_before_filter
check "the bridge's own subnet is allowed before any private drop" \
  agent_egress_ordered_before \
  'ip saddr @agent_general_subnets ip daddr @agent_general_subnets accept' \
  'ip saddr @agent_general_subnets ip daddr @agent_general_blocked drop' \
  "$agent_egress_policy"
check "DNS over UDP is allowed before the host drop" \
  agent_egress_ordered_before \
  'udp dport 53 accept' \
  "$agent_egress_host_drop" \
  "$agent_egress_policy"
check "DNS over TCP is allowed before the host drop" \
  agent_egress_ordered_before \
  'tcp dport 53 accept' \
  "$agent_egress_host_drop" \
  "$agent_egress_policy"
check "replies to host-published ports pass before the host drop" \
  agent_egress_ordered_before \
  'ct state established,related accept' \
  "$agent_egress_host_drop" \
  "$agent_egress_policy"
check "the policy drops every protected range" \
  agent_egress_drops_every_protected_range
check "the policy keeps public egress" \
  agent_egress_keeps_public_egress
check "the policy does not carry the personal agent's bridge" \
  lacks 'agent-local' "$agent_egress_policy"

# --- the runbook -------------------------------------------------------------

check "the runbook names the egress helper" \
  has 'agent-general-egress' "$agent_egress_runbook"
check "the runbook's live check reads the table" \
  has 'nft list table inet agent_general_egress' "$agent_egress_runbook"
check "the runbook proves the policy from both agent containers" \
  has 'for c in agent-general agent-opencode; do' "$agent_egress_runbook"
check "the runbook does not name the dropped browser sidecar" \
  lacks 'agent-browser' "$agent_egress_runbook"
