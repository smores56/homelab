#!/usr/bin/env bats
# bats file_tags=core
# The agent-egress bridge's egress policy.
#
# The table is network-wide: it matches the bridge's source subnet, not a
# container or an interface, so a second egress-only peer is covered without a
# new rule. It is loaded by the generated network unit's
# ExecStartPost, after `podman network create` and before any container that
# Requires/After the unit. The image file carries the reviewed protected ranges;
# the renderer fills only the allocator's subnet and gateway. These tests run
# the renderer against a fake podman and nft, so they prove the rules the host
# would load without needing podman, nft or root.
#
#   bats hosts/server/tests/agent-egress.bats
load ../../../tests/helpers

policy=apps/materia/components/agent/agent-egress.nft
renderer=apps/materia/components/agent/agent-egress.sh
dropin=hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
blocked=(100.64.0.0/10 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 127.0.0.0/8)

setup() {
  tools=$BATS_TEST_TMPDIR
  nft_log=$tools/nft.log
  nft_stdin=$tools/nft.stdin
  podman_json=$tools/network.json
  : >"$nft_log"

  cat >"$tools/podman" <<'SH'
#!/usr/bin/env bash
cat "${PODMAN_JSON:?}"
SH
  cat >"$tools/nft" <<'SH'
#!/usr/bin/env bash
{
  printf 'args:'
  printf ' %s' "$@"
  printf '\n'
} >>"${NFT_LOG:?}"
if [[ ${1:-} == -f ]]; then
  cat >"${NFT_STDIN:?}"
  exit 0
fi
if [[ ${1:-} == list ]]; then
  exit "${NFT_LIST_STATUS:-1}"
fi
exit 0
SH
  chmod 0755 "$tools/podman" "$tools/nft"
}

# network_document <subnet> <gateway> [<ipv6 subnet> <ipv6 gateway>]
network_document() {
  python3 - "$1" "$2" "${3:-}" "${4:-}" >"$podman_json" <<'PY'
import json
import sys

ipv4 = {"subnet": sys.argv[1], "gateway": sys.argv[2]}
subnets = [ipv4]
if sys.argv[3]:
    subnets.insert(0, {"subnet": sys.argv[3], "gateway": sys.argv[4]})
print(json.dumps([{"name": "systemd-agent-egress", "subnets": subnets}]))
PY
}

run_renderer() { # verb
  run env \
    PODMAN_BIN="$tools/podman" \
    NFT_BIN="$tools/nft" \
    NFT_LOG="$nft_log" \
    NFT_STDIN="$nft_stdin" \
    PODMAN_JSON="$podman_json" \
    NFT_LIST_STATUS="${NFT_LIST_STATUS:-1}" \
    AGENT_EGRESS_POLICY="$policy" \
    bash "$renderer" "$1"
}

# A bare `! grep` in a @test is SC2314 (the negation does not fail the test);
# this helper is the command whose nonzero status the test body sees.
refute_grep() {
  ! grep "$@"
}

@test "the policy rides the network unit's start transaction" {
  [ -f "$dropin" ]
  [ "$(grep -c '^ExecStartPost=' "$dropin")" = 1 ]
  grep -qxF 'ExecStartPost=/var/lib/materia/scripts/agent-egress.sh apply' "$dropin"
  grep -qxF 'ExecStopPost=-/var/lib/materia/scripts/agent-egress.sh flush' "$dropin"
  # A pre-start would run before `podman network create` and could not inspect
  # the bridge; a replaced ExecStart would never create it at all.
  refute_grep -q '^ExecStartPre=' "$dropin"
  refute_grep -q '^ExecStart=' "$dropin"
}

@test "the egress bridge keeps a default route and is recreated on stop" {
  bridge=apps/materia/components/agent/agent-egress.network
  grep -qxF 'NetworkDeleteOnStop=true' "$bridge"
  refute_grep -qE '^Internal=true|^Subnet=|^Options=.*no_default_route' "$bridge"
}

@test "the policy is sourced from the bridge and not from a container" {
  grep -qxF 'Network=agent-egress.network' \
    apps/materia/components/agent/tinyfish-proxy.container
  refute_grep -qE 'iifname|oifname|agent-browser|agent-local' "$policy"
  refute_grep -qE 'iifname|oifname|agent-browser|agent-local' "$renderer"
}

@test "the policy and renderer are installed by the agent component, not a payload row" {
  [ -f "$policy" ]
  [ -f "$renderer" ]
  grep -qF 'Scripts = ["agent-egress.sh"' apps/materia/components/agent/MANIFEST.toml
  grep -qF '/var/lib/materia/components/agent/agent-egress.nft' "$renderer"
  refute_grep -qF 'agent-egress.nft' hosts/server/sysext/payload.tsv
  refute_grep -qF '/usr/libexec/agent-egress' hosts/server/sysext/payload.tsv
}

@test "apply renders the bridge's allocated subnet and gateway" {
  network_document 10.89.75.0/24 10.89.75.1
  run_renderer apply
  assert_success
  assert_output --partial 'applied to 10.89.75.0/24'
  grep -qF 'elements = { 10.89.75.0/24 }' "$nft_stdin"
  grep -qF 'ip daddr 10.89.75.1 udp dport 53 accept' "$nft_stdin"
  grep -qF 'ip daddr 10.89.75.1 tcp dport 53 accept' "$nft_stdin"
  grep -qF 'args: list table inet agent_egress' "$nft_log"
  grep -qF 'args: -f -' "$nft_log"
}

@test "apply uses the bridge's IPv4 subnet when an IPv6 one is present" {
  network_document 10.89.75.0/24 10.89.75.1 fd00::/64 fd00::1
  run_renderer apply
  assert_success
  grep -qF 'elements = { 10.89.75.0/24 }' "$nft_stdin"
  refute_grep -qF 'fd00::' "$nft_stdin"
}

@test "apply replaces an existing table instead of failing on it" {
  network_document 10.89.75.0/24 10.89.75.1
  NFT_LIST_STATUS=0 run_renderer apply
  assert_success
  grep -qF 'args: delete table inet agent_egress' "$nft_log"
  local delete_line load_line
  delete_line=$(grep -nF 'args: delete table inet agent_egress' "$nft_log" | cut -d: -f1)
  load_line=$(grep -nF 'args: -f -' "$nft_log" | cut -d: -f1)
  [ -n "$delete_line" ] && [ -n "$load_line" ] && [ "$delete_line" -lt "$load_line" ]
}

@test "the bridge's own peers and DNS are allowed before any private drop" {
  network_document 10.89.75.0/24 10.89.75.1
  run_renderer rules
  assert_success
  printf '%s\n' "$output" >"$tools/rules"
  # The set order and the comment make the two drop sites distinguishable: the
  # forward rule is the only one whose comment starts with "private", the input
  # rule is the only one whose comment is exactly "host destinations".
  awk '
    /ip saddr @agent_egress_subnets ip daddr @agent_egress_subnets accept/ { peers = NR }
    /comment "private, link-local and host destinations"/ { forward_drop = NR }
    /ct state established,related accept/ { established = NR }
    /udp dport 53 accept/ { udp = NR }
    /tcp dport 53 accept/ { tcp = NR }
    /comment "host destinations"/ { host_drop = NR }
    END { exit !(peers && forward_drop && established && udp && tcp && host_drop &&
                 peers < forward_drop && established < host_drop &&
                 udp < host_drop && tcp < host_drop) }
  ' "$tools/rules"
}

@test "the policy denies every protected range" {
  network_document 10.89.75.0/24 10.89.75.1
  run_renderer rules
  assert_success
  local range
  for range in "${blocked[@]}"; do
    grep -qF -- "$range" <<<"$output"
  done
}

@test "the policy keeps public egress by default" {
  network_document 10.89.75.0/24 10.89.75.1
  run_renderer rules
  assert_success
  [ "$(grep -cF 'policy accept' <<<"$output")" = 2 ]
  refute_grep -q 'policy drop' <<<"$output"
  refute_grep -qE '0\.0\.0\.0/0.*drop' <<<"$output"
  # The only dropped destinations are the reviewed ranges: exactly the forward
  # and input drop rules, nothing else.
  [ "$(grep -cF ' drop comment' <<<"$output")" = 2 ]
}

@test "a bridge podman cannot describe fails the apply closed" {
  printf '[]\n' >"$podman_json"
  run_renderer apply
  assert_failure
  assert_output --partial 'cannot read the IPv4 subnet'
  refute_grep -qF 'args: -f -' "$nft_log"
}

@test "a bridge without an IPv4 address fails the apply closed" {
  printf '[{"name":"systemd-agent-egress","subnets":[]}]\n' >"$podman_json"
  run_renderer apply
  assert_failure
  assert_output --partial 'cannot read the IPv4 subnet'
  refute_grep -qF 'args: -f -' "$nft_log"
}

@test "flush removes the table without consulting podman" {
  NFT_LIST_STATUS=0 run_renderer flush
  assert_success
  grep -qF 'args: delete table inet agent_egress' "$nft_log"
  refute_grep -qF 'args: -f -' "$nft_log"
}

@test "flush is idempotent when the table is already gone" {
  run_renderer flush
  assert_success
  refute_grep -qF 'args: delete table inet agent_egress' "$nft_log"
}
