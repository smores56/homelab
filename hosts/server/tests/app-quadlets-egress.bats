#!/usr/bin/env bats
# bats file_tags=core
# The egress gate, plus every unit the image enables.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# hosts/server/tests/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats hosts/server/tests/app-quadlets-egress.bats
load ../../../tests/helpers
load ../../../tests/helpers-register
load ./app-quadlets-lib

load ./app-quadlets-register-lib
load ./app-quadlets-checks-lib
load ./app-quadlets-images-lib
setup_file() { aq_setup_file; }
setup() { aq_setup; }

# 8d. The egress gate: an internal network with the allowlist proxy as its only
#     peer, and a policy that lives in the image. A collector's reach is a
#     reviewed fact, not something a container can edit, and nothing is published.
@test "the browsing network is internal and addressed" {
  local ffs_net=apps/materia/components/agent/agent-ffs.network
  [[ -f $ffs_net ]] && grep -qxF 'Internal=true' "$ffs_net" && grep -qE '^Subnet=' "$ffs_net"
}

@test "the egress policy grants the FxA endpoints the Sync reader dials" {
  python3 - hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json <<'PYJSON'
import json, sys
document = json.load(open(sys.argv[1], encoding="utf-8"))
# The reader is `ffsclient`, not a browser, and its hosts are the ones it
# actually dials -- measured, not assumed: `ffsclient login` sends a CONNECT to
# https://api.accounts.firefox.com/v1, its anti-bot fallback fetches
# https://accounts.firefox.com/, the token exchange is
# https://token.services.mozilla.com/1.0/sync/1.5, and the token server answers
# with a per-account node under sync.services.mozilla.com. The API host is named
# exactly, not as `*.accounts.firefox.com`: the suffix grant would also admit the
# browser's OAuth page, which no process here opens.
assert list(document["sources"]) == ["ffs"], document["sources"]
assert document["sources"]["ffs"]["allow"] == [
    "accounts.firefox.com:443",
    "api.accounts.firefox.com:443",
    "token.services.mozilla.com:443",
    "*.sync.services.mozilla.com:443",
]
PYJSON
}

egress_gate() { # gate
  printf 'apps/materia/components/agent/agent-egress-%s.container\n' "$1"
}

egress_gate_joins_only_the_internal_network() { # gate
  # Two attachments and no third: the internal bridge it answers on, and the
  # collectors' network it reaches upstream through. The deleted responder shared
  # exactly these two.
  local file
  file=$(egress_gate "$1")
  assert_equal "$(grep -cE '^Network=' "$file")" 2
  grep -qxF 'Network=agent-collect.network' "$file"
}

egress_gate_is_on_the_internal_network() { # gate
  grep -qE '^Network=agent-ffs\.network(:ip=[0-9.]+)?$' "$(egress_gate "$1")"
}

egress_gate_reaches_upstream_on_the_collectors_network() { # gate
  grep -qxF 'Network=agent-collect.network' "$(egress_gate "$1")"
}

egress_gate_reads_the_policy_read_only() { # gate
  grep -qF 'egress-policy.json:/etc/homelab/agent/egress-policy.json:ro' "$(egress_gate "$1")"
}

quadlet_runs_a_pinned_image() { # quadlet
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
  local image
  image=$(grep -oE '^Image=.*' "$1" | cut -d= -f2-)
  image_is_pinned_in_the_table "$image"
}

# One gate, so no loop: the DNS responder that used to be the peer here is
# deleted with the browser (it was never in a container's path).
readonly gate_unit=apps/materia/components/agent/agent-egress-proxy.container
registered "the egress gate exists" file_exists "$gate_unit"
registered "the egress gate joins the internal network" \
  egress_gate_joins_only_the_internal_network proxy
registered "the egress gate is on the internal network" egress_gate_is_on_the_internal_network proxy
registered "the egress gate reaches upstream on the collectors' network" \
  egress_gate_reaches_upstream_on_the_collectors_network proxy
registered "the egress gate reads the policy read-only" egress_gate_reads_the_policy_read_only proxy
registered "the egress gate publishes nothing" quadlet_publishes_nothing "$gate_unit"
registered "the egress gate runs a pinned image from the table" quadlet_runs_a_pinned_image "$gate_unit"
registered "the agent component ships the gate" image_installs agent-egress-proxy.container

@test "the collector network ships in the agent component" {
  assert [ -f apps/materia/components/agent/agent-collect.network ]
  grep -qF 'Service = "agent-collect-network.service"' apps/materia/components/agent/MANIFEST.toml
}

secret_is_a_component_vault_entry() { # secret
  grep -qF "\"$1\"" apps/materia/components/agent/MANIFEST.toml
}

secret_is_mounted_by_the_finance_collector() { # secret
  grep -qF -- "--secret materia-$1,type=mount,target=/run/secrets/$1" \
    apps/materia/components/agent/agent-collect-finance.service
}

registered "simplefin-access-url is an agent component secret" secret_is_a_component_vault_entry simplefin-access-url
registered "simplefin-access-url is mounted by the finance collector" \
  secret_is_mounted_by_the_finance_collector simplefin-access-url
unset _secret

# The proxy's address is the one the Sync pull is told before it starts. It is
# read out of the Quadlet rather than repeated: moving the proxy has to fail this
# section as well as the collector's.
egress_proxy_ip() {
  sed -n 's/^Network=agent-ffs\.network:ip=\([0-9.]*\)$/\1/p' apps/materia/components/agent/agent-egress-proxy.container
}

@test "the egress proxy is addressed on the browsing network" {
  local proxy_ip
  proxy_ip=$(egress_proxy_ip)
  [[ -n $proxy_ip ]] || {
    printf 'the proxy names no address\n' >&2
    return 1
  }
}

# `systemctl enable` on a unit with no [Install] section is a silent no-op: the
# build succeeds, `is-enabled` reports "static", and nothing starts it at boot.
# The mail stream and the browsing seed shipped that way and stayed dead until an
# operator started them by hand on every boot, so every unit the image enables
# has to be enableable. Template instances in the list come from packaged units
# and are skipped.
@test "every smortress unit the image enables declares [Install]" {
  local enable_block never_starts=() unit
  enable_block=$(sed -n '/systemctl enable \\$/,/;[[:space:]]*\\$/p' hosts/server/Containerfile)
  while read -r unit; do
    if [[ $unit == *@* ]]; then
      continue
    fi
    if [[ ! -f hosts/server/units/systemd/$unit ]]; then
      continue
    fi
    if ! grep -qx '\[Install\]' "hosts/server/units/systemd/$unit"; then
      never_starts+=("$unit")
    fi
  done < <(grep -oE '[a-z0-9.-]+\.(service|timer|path)' <<<"$enable_block" | sort -u)
  if ((${#never_starts[@]} != 0)); then
    printf '%s\n' "${never_starts[*]}" >&2
    return 1
  fi
}

# A unit that runs the data plane has to hand the container the package, not
# only the facade tree: `-m data_plane` with `/usr/lib/data-plane` alone is
# `No module named data_plane` on every tick. The calendar collector shipped
# that way and failed its first real run after a clean dump.
puts_the_data_plane_on_pythonpath() { # unit
  if ! grep -q -- '--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane' "$1"; then
    printf '%s\n' "$(grep -n 'PYTHONPATH' "$1" || echo 'no PYTHONPATH at all')" >&2
    return 1
  fi
}

for _unit in hosts/server/units/systemd/*.service \
  apps/materia/components/agent/agent-collect-*.service \
  apps/materia/components/agent/agent-mail-stream.service; do
  [[ -f $_unit ]] || continue
  _runs_data_plane=0
  while IFS= read -r _line; do
    case $_line in
      *'-m data_plane'*)
        _runs_data_plane=1
        break
        ;;
    esac
  done <"$_unit"
  if ((!_runs_data_plane)); then
    continue
  fi
  registered "$_unit puts the data plane on PYTHONPATH" puts_the_data_plane_on_pythonpath "$_unit"
done
unset _unit _line _runs_data_plane
