#!/usr/bin/env bash
# Load, flush or print the fixed-listener guards for the assistant gateway and
# proxy bridges plus the agent MCP tools bridge.
#
# The policy is a property of a bridge's fixed listener, not of a container:
# host routing can reach bridge addresses even when the containers' own
# no-default-route networks do not. Each network unit runs this in its
# ExecStartPost (see units/hosts/server/state/rootfs/etc/systemd/system/
# agent-{gateway,proxy,tools}-network.service.d/), so the table is in place
# after `podman network create` and before any container that Requires/After
# the network starts, and a network recreate re-renders it.
#
#   agent-gateway-guard apply gateway   # load the assistant broker listener guard
#   agent-gateway-guard flush gateway   # drop the assistant broker listener guard
#   agent-gateway-guard rules gateway   # print the assistant broker policy
#   agent-gateway-guard apply proxy     # load the assistant egress proxy guard
#   agent-gateway-guard flush proxy     # drop the assistant egress proxy guard
#   agent-gateway-guard rules proxy     # print the assistant egress proxy policy
#   agent-gateway-guard apply tools     # load the agent MCP listener guard
#   agent-gateway-guard flush tools     # drop the agent MCP listener guard
#   agent-gateway-guard rules tools     # print the agent MCP listener policy
set -euo pipefail

policy_dir=${AGENT_GATEWAY_GUARD_POLICY_DIR:-/var/lib/materia/components/agent}
nft_bin=${NFT_BIN:-nft}
action=${1:-}
network=${2:-}
table=''
policy=''
service_address=''
service_port=''
serve_port=''
client_address=''
client_uid=''
serve_uid=''

die() {
  printf 'agent-gateway-guard: %s\n' "$*" >&2
  exit 1
}

select_network() {
  case $1 in
    gateway)
      table=agent_gateway_guard
      policy=$policy_dir/agent-gateway-guard.nft
      service_address=10.89.75.2
      service_port=18011
      client_address=10.89.75.3
      ;;
    proxy)
      table=agent_proxy_guard
      policy=$policy_dir/agent-proxy-guard.nft
      service_address=10.89.78.2
      service_port=18012
      client_address=10.89.78.3
      ;;
    tools)
      table=agent_tools_guard
      policy=$policy_dir/agent-tools-guard.nft
      service_address=10.89.79.2
      service_port=18014
      serve_port=18015
      client_uid=1000
      serve_uid=0
      ;;
    *)
      printf 'usage: %s apply|flush|rules gateway|proxy|tools\n' "${0##*/}" >&2
      exit 2
      ;;
  esac
}

case $action in
  apply | flush | rules)
    select_network "$network"
    ;;
  *)
    printf 'usage: %s apply|flush|rules gateway|proxy|tools\n' "${0##*/}" >&2
    exit 2
    ;;
esac

table_exists() {
  "$nft_bin" list table inet "$table" >/dev/null 2>&1
}

# nft -f returns 0 for an empty or comment-only file, and an empty table has no
# drop rules at all. Validate the committed policy shape and each required rule
# before touching an existing table, then require the table to exist after load.
validate_policy() {
  local rules output forward drop accept drop_agent drop_serve accept_agent accept_serve
  [[ -r $policy ]] || die "policy file $policy is not readable"
  rules=$(<"$policy")
  [[ $rules == *"table inet $table {"* ]] ||
    die "policy file $policy does not define table inet $table"
  [[ $rules == *"chain output {"* ]] ||
    die "policy file $policy has no output chain"
  [[ $rules == *"chain forward {"* ]] ||
    die "policy file $policy has no forward chain"
  output=${rules#*"chain output {"}
  [[ $output == *"chain forward {"* ]] ||
    die "policy file $policy has no forward chain after output"
  output=${output%%"chain forward {"*}
  forward=${rules#*"chain forward {"}
  if [[ $network == tools ]]; then
    accept_agent="meta skuid $client_uid ip daddr $service_address tcp dport $service_port accept"
    drop_agent="ip daddr $service_address tcp dport $service_port drop"
    accept_serve="meta skuid $serve_uid ip daddr $service_address tcp dport $serve_port accept"
    drop_serve="ip daddr $service_address tcp dport $serve_port drop"
    [[ $output == *"$accept_agent"* ]] ||
      die "policy file $policy output chain has no coding-agent accept"
    [[ $output == *"$drop_agent"* ]] ||
      die "policy file $policy output chain has no direct listener drop"
    [[ $output == *"$accept_serve"* ]] ||
      die "policy file $policy output chain has no Serve accept"
    [[ $output == *"$drop_serve"* ]] ||
      die "policy file $policy output chain has no Serve listener drop"
    [[ $forward == *"$drop_agent"* ]] ||
      die "policy file $policy forward chain has no direct listener drop"
    [[ $forward == *"$drop_serve"* ]] ||
      die "policy file $policy forward chain has no Serve listener drop"
    [[ $forward != *" accept "* ]] ||
      die "policy file $policy forward chain accepts MCP listener traffic"
    return 0
  fi
  drop="ip daddr $service_address tcp dport $service_port drop"
  accept="ip saddr $client_address ip daddr $service_address tcp dport $service_port accept"
  [[ $output == *"$drop"* ]] ||
    die "policy file $policy output chain has no listener drop"
  [[ $output != *" accept "* ]] ||
    die "policy file $policy output chain accepts listener traffic"
  [[ $forward == *"$accept"* ]] ||
    die "policy file $policy forward chain has no assistant accept"
  [[ $forward == *"$drop"* ]] ||
    die "policy file $policy forward chain has no routed-peer drop"
}

apply() {
  validate_policy
  if table_exists; then
    "$nft_bin" delete table inet "$table"
  fi
  if ! "$nft_bin" -f "$policy"; then
    die "cannot load table inet $table"
  fi
  if ! table_exists; then
    die "table inet $table did not load"
  fi
  printf 'agent-gateway-guard: applied %s (%s)\n' "$network" "$table"
}

flush() {
  if table_exists; then
    "$nft_bin" delete table inet "$table"
    printf 'agent-gateway-guard: table inet %s removed\n' "$table"
  fi
}

rules() {
  [[ -r $policy ]] || die "policy file $policy is not readable"
  cat "$policy"
}

case $action in
  apply)
    apply
    ;;
  flush)
    flush
    ;;
  rules)
    rules
    ;;
esac
