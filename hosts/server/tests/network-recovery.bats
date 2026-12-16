#!/usr/bin/env bats
# bats file_tags=core
# The shared Materia networks and the operator recovery procedures for them.
# The static half holds every shared network to NetworkDeleteOnStop, its bridge
# shape, its generated service and the exact consumers that must restart. The
# executable half extracts the runbook's missing-network and blocked-removal
# blocks and runs them against a fake systemd/podman state, including a stopped
# foreign container that blocks network removal and must not be deleted.
#
#   bats hosts/server/tests/network-recovery.bats
load ../../../tests/helpers

runbook=hosts/server/runbook.md
state_component=apps/materia/components/agent
immich_component=apps/materia/components/immich

@test "every shared network is recreated and keeps its bridge shape" {
    local net
    for net in agent-local agent-collect agent-egress agent-ffs; do
        grep -qxF 'NetworkDeleteOnStop=true' "$state_component/$net.network"
        refute grep -q '^NetworkName=' "$state_component/$net.network"
    done
    grep -qxF 'NetworkDeleteOnStop=true' "$immich_component/immich.network"
    refute grep -q '^NetworkName=' "$immich_component/immich.network"
    grep -qxF 'Options=no_default_route=true' "$state_component/agent-local.network"
    refute grep -qxF 'Internal=true' "$state_component/agent-local.network"
    grep -qxF 'Subnet=10.89.73.0/24' "$state_component/agent-ffs.network"
    grep -qxF 'Internal=true' "$state_component/agent-ffs.network"
    refute grep -q '^Subnet=' "$state_component/agent-collect.network"
    refute grep -q '^Subnet=' "$state_component/agent-egress.network"
    refute grep -q '^Options=' "$state_component/agent-collect.network"
    refute grep -q '^Options=' "$state_component/agent-egress.network"
    refute grep -q '^Options=' "$immich_component/immich.network"
}

@test "every network service and exact consumer set is declared in the component manifests" {
    python3 - "$state_component/MANIFEST.toml" "$immich_component/MANIFEST.toml" <<'PY'
import sys
import tomllib
from pathlib import Path

agent = tomllib.loads(Path(sys.argv[1]).read_text())
immich = tomllib.loads(Path(sys.argv[2]).read_text())
agent_services = {row["Service"]: row for row in agent["Services"]}
immich_services = {row["Service"]: row for row in immich["Services"]}

network_services = {
    "agent-local.network": (agent_services, "agent-local-network.service"),
    "agent-egress.network": (agent_services, "agent-egress-network.service"),
    "agent-collect.network": (agent_services, "agent-collect-network.service"),
    "agent-ffs.network": (agent_services, "agent-ffs-network.service"),
    "immich.network": (immich_services, "immich-network.service"),
}
for netfile, (services, wanted) in network_services.items():
    assert wanted in services, f"{wanted} is missing from its component manifest"
    assert netfile in services[wanted].get("RestartedBy", []), f"{wanted} does not name {netfile}"

expected = {
    "agent-local.network": {
        "agent-local.service", "agent-model.service", "tinyfish-proxy.service",
    },
    "agent-egress.network": {"tinyfish-proxy.service"},
    "agent-collect.network": {
        "agent-egress-proxy.service", "agent-media.service",
        "agent-collect-calendar.service", "agent-collect-finance.service",
        "agent-mail-stream.service",
    },
    "agent-ffs.network": {
        "agent-egress-proxy.service", "agent-collect-sync.service",
        "agent-collect-calendar.service",
    },
    "immich.network": {
        "agent-media.service", "immich-postgres.service", "immich-valkey.service",
        "immich-machine-learning.service", "immich-server.service",
    },
}
for netfile, want in expected.items():
    got = set()
    for services in (agent_services, immich_services):
        for name, row in services.items():
            if name.endswith("-network.service"):
                continue
            if netfile in row.get("RestartedBy", []):
                got.add(name)
    assert got == want, f"{netfile}: got {sorted(got)}, want {sorted(want)}"

assert agent_services["agent-media.service"]["RestartedBy"] == [
    "agent-media.container", "agent-collect.network"
]
row = immich_services["agent-media.service"]
assert row.get("State") == "lazy", "agent-media foreign trigger must be lazy"
assert row.get("RestartedBy") == ["immich.network"], "foreign trigger must follow immich.network"
PY
}

@test "agent-media keeps only the immich and agent-collect topology" {
    grep -qxF 'Network=immich.network' "$state_component/agent-media.container"
    grep -qxF 'Network=agent-collect.network' "$state_component/agent-media.container"
    assert_equal "$(grep -c '^Network=' "$state_component/agent-media.container")" 2
    refute grep -qE '^Network=(agent-local|agent-egress|agent-ffs)\.network' \
        "$state_component/agent-media.container"
}

@test "the runbook holds the migration and both recovery procedures" {
    section=$(sed -n '/^### 5\.28 Runtime secrets vault and shared-network recovery/,/^## 6\. Recover/p' "$runbook")
    grep -qF 'infra/scripts/materia-vault.py migrate' <<<"$section"
    grep -qF 'infra/scripts/materia-vault.py check' <<<"$section"
    for net in agent-local agent-collect agent-egress agent-ffs immich; do
        grep -qF "\`$net.network\`" <<<"$section"
    done
    grep -qF 'Recover a missing shared network' <<<"$section"
    grep -qF 'Clear a refused network removal' <<<"$section"
    grep -qF 'stopped container' <<<"$section"
    grep -qF 'foreign container' <<<"$section"
    grep -qF 'podman network disconnect' <<<"$section"
    grep -qF 'podman ps -a --filter' <<<"$section"
    [ -n "$(runbook_block missing)" ]
    [ -n "$(runbook_block blocked)" ]
}

runbook_block() { # marker name under network-recovery:
    awk -v marker="<!-- network-recovery:$1 -->" '
        index($0, marker) { found = 1; next }
        found && /^```sh/ { collecting = 1; next }
        collecting && /^```/ { exit }
        collecting { print }
    ' "$runbook"
}

# simulation_setup creates fake sudo/systemctl/podman commands and per-test state
# under $sim. The commands record service starts/stops and network operations;
# systemd refuses to start a consumer whose bridge is absent, and podman refuses
# to remove a bridge while any attachment (including a stopped foreign one)
# remains.
simulation_setup() {
    sim=$BATS_TEST_TMPDIR/sim
    mkdir -p "$sim/bin" "$sim/state/bridges" "$sim/state/attachments"
    : >"$sim/state/events.log"
    : >"$sim/state/systemctl.log"
    : >"$sim/state/started.log"
    : >"$sim/state/stopped.log"
    cat >"$sim/bin/sudo" <<'SH'
#!/bin/sh
exec "$@"
SH
    cat >"$sim/bin/systemctl" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
state=${SIM_STATE:?}
printf '%s\n' "$*" >>"$state/systemctl.log"
cmd=$1
shift
case $cmd in
  start | stop)
    for svc in "$@"; do
      if [[ $cmd == start ]]; then
        bridge=''
        case $svc in
          agent-local-network.service) bridge=systemd-agent-local ;;
          agent-egress-network.service) bridge=systemd-agent-egress ;;
          agent-collect-network.service) bridge=systemd-agent-collect ;;
          agent-ffs-network.service) bridge=systemd-agent-ffs ;;
          immich-network.service) bridge=systemd-immich ;;
        esac
        if [[ -n $bridge ]]; then
          : >"$state/bridges/$bridge"
          printf 'start-network %s\n' "$svc" >>"$state/events.log"
          continue
        fi
        need=''
        case $svc in
          agent-local.service | agent-model.service | tinyfish-proxy.service)
            need=systemd-agent-local
            ;;
          agent-egress-proxy.service | agent-media.service | agent-mail-stream.service | \
            agent-collect-calendar.service | agent-collect-finance.service | agent-collect-sync.service)
            need=systemd-agent-collect
            ;;
          immich-postgres.service | immich-valkey.service | immich-machine-learning.service | \
            immich-server.service)
            need=systemd-immich
            ;;
        esac
        if [[ -n $need && ! -e $state/bridges/$need ]]; then
          printf 'systemctl: %s requires missing bridge %s\n' "$svc" "$need" >&2
          exit 1
        fi
        printf 'start %s\n' "$svc" >>"$state/events.log"
        printf '%s\n' "$svc" >>"$state/started.log"
      else
        printf 'stop %s\n' "$svc" >>"$state/events.log"
        printf '%s\n' "$svc" >>"$state/stopped.log"
      fi
    done
    ;;
  is-active)
    exit 0
    ;;
esac
SH
    cat >"$sim/bin/podman" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
state=${SIM_STATE:?}
cmd=$1
shift
case $cmd in
  network)
    sub=$1
    shift
    case $sub in
      exists)
        [[ -e $state/bridges/${1:-} ]]
        ;;
      inspect)
        net=${1:-}
        [[ -e $state/bridges/$net ]] || {
          echo "network $net not found" >&2
          exit 125
        }
        echo "$net {} []"
        ;;
      rm)
        net=${1:-}
        att=$state/attachments/$net
        if [[ -s $att ]]; then
          echo "Error: network $net has attached containers" >&2
          exit 125
        fi
        rm -f "$state/bridges/$net"
        printf 'rm-network %s\n' "$net" >>"$state/events.log"
        ;;
      disconnect)
        net=$1
        name=$2
        att=$state/attachments/$net
        if [[ -f $att ]]; then
          grep -v -E "^${name//./\\.}([[:space:]]|$)" "$att" >"$att.tmp" || true
          mv "$att.tmp" "$att"
        fi
        printf 'disconnect %s %s\n' "$net" "$name" >>"$state/events.log"
        ;;
      *)
        exit 2
        ;;
    esac
    ;;
  ps)
    net=''
    args=("$@")
    for ((i = 0; i < ${#args[@]}; i++)); do
      if [[ ${args[i]} == --filter && ${args[i + 1]} == network=* ]]; then
        net=${args[i + 1]#network=}
      fi
    done
    if [[ -f $state/attachments/$net ]]; then
      cat "$state/attachments/$net"
    fi
    ;;
  rm)
    for arg in "$@"; do
      case $arg in -*) continue ;; esac
      printf 'rm %s\n' "$arg" >>"$state/events.log"
      for att in "$state"/attachments/*; do
        [[ -f $att ]] || continue
        grep -v -E "^${arg//./\\.}([[:space:]]|$)" "$att" >"$att.tmp" || true
        mv "$att.tmp" "$att"
      done
    done
    ;;
  *)
    exit 2
    ;;
esac
SH
    chmod 0755 "$sim/bin/sudo" "$sim/bin/systemctl" "$sim/bin/podman"
}

run_block() { # marker
    local script
    script=$(runbook_block "$1")
    run env PATH="$sim/bin:$PATH" SIM_STATE="$sim/state" \
        bash -euo pipefail -c "$script"
}

@test "the runbook recovers a missing network and restarts only its consumers" {
    simulation_setup
    run_block missing
    assert_success
    [ -e "$sim/state/bridges/systemd-agent-local" ]
    assert_equal "$(cat "$sim/state/events.log")" \
        "$(printf '%s\n' \
            'start-network agent-local-network.service' \
            'start agent-local.service' \
            'start agent-model.service' \
            'start tinyfish-proxy.service')"
    assert [ ! -s "$sim/state/stopped.log" ]
    refute grep -qE 'immich|agent-media|collect|browser|egress' "$sim/state/started.log"
}

@test "blocked removal disconnects a stopped foreign container without deleting it" {
    simulation_setup
    : >"$sim/state/bridges/systemd-agent-local"
    cat >"$sim/state/attachments/systemd-agent-local" <<'EOF'
agent-local running
agent-model running
tinyfish-proxy running
foreign-db Exited (0) 2 hours ago
EOF
    run_block blocked
    assert_success
    [ -e "$sim/state/bridges/systemd-agent-local" ]
    assert [ ! -s "$sim/state/attachments/systemd-agent-local" ]
    assert_equal "$(sort "$sim/state/stopped.log" | paste -sd' ')" \
        "agent-local.service agent-model.service tinyfish-proxy.service"
    assert_equal "$(sort "$sim/state/started.log" | paste -sd' ')" \
        "agent-local.service agent-model.service tinyfish-proxy.service"
    grep -qxF 'disconnect systemd-agent-local foreign-db' "$sim/state/events.log"
    grep -qxF 'rm-network systemd-agent-local' "$sim/state/events.log"
    refute grep -qxF 'rm foreign-db' "$sim/state/events.log"
    grep -qxF 'start-network agent-local-network.service' "$sim/state/events.log"
    refute grep -qE 'immich|agent-media|browser' "$sim/state/started.log" "$sim/state/stopped.log"
}
