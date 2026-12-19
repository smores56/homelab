#!/usr/bin/env bats
# bats file_tags=core
# Every loopback listener has a Serve route, the one host-networked container
# is bounded by the firewall, and every publish is loopback-only.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# hosts/server/tests/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats hosts/server/tests/app-quadlets-listeners.bats
load ../../../tests/helpers
load ../../../tests/helpers-register
load ./app-quadlets-lib

load ./app-quadlets-register-lib
load ./app-quadlets-list-lib
setup_file() { aq_setup_file; }
setup() { aq_setup; }

# Ports that are published on loopback for the operator's own curl and are
# deliberately not a Serve route. 18009 is the TinyFish MCP proxy, which holds
# the search key, so a tailnet path to it would widen who can spend it. 9222 is
# the agent browser's CDP
# socket: it authenticates nobody, so a route would hand every tailnet peer a
# browser, and its only client runs on this host. The assistant's WebUI is not
# here: it answers on its own Service (49376).
readonly no_serve_ports=(18009 9222)

# Loopback listeners that reach the tailnet through a proxy the image ships rather
# than through a route of their own. The Syncthing GUI refuses a foreign Host, so
# 8384 sits behind Caddy on 8385 (design #897): the Serve table names the proxy,
# and the proxy is what makes the GUI reachable at all.
# A list, not an associative array: the test bodies in this file are registered
# through `bats_test_function`, and an associative array declared here does not
# survive into them (a readonly indexed one does).
readonly proxied_pairs=(8384:8385)

# 4. Every loopback listener is fronted by a Serve route, and there is no route
#    to nothing. The Syncthing GUI is a listener too, even though it is not a
#    published port: it runs in the host network namespace.
published_ports() {
  {
    grep -h '^PublishPort=127\.0\.0\.1:' "${app_quadlets[@]}" | cut -d: -f2
    grep -h '^Environment=STGUIADDRESS=127\.0\.0\.1:' "${app_quadlets[@]}" | cut -d: -f2
  } | sort -u
}

serve_route_ports() {
  grep -oE '\[[^]]*\]=[0-9]+' apps/materia/components/host-jobs/tailscale-serve.sh | cut -d= -f2 | sort -u
}

# The targets of the named routes. A listener can be fronted without a host port
# (`--service=svc:sync --https=443 http://127.0.0.1:8385`), and those targets are
# not all Quadlet listeners: the zellij terminal is a mise-declared user unit, so
# this set is read only when asking whether a *listener* has a route, never the
# reverse.
serve_service_ports() {
  grep -oE -- '--service=[^ ]+ --https=[0-9]+ http://127\.0\.0\.1:[0-9]+' \
    apps/materia/components/host-jobs/tailscale-serve.sh | grep -oE '[0-9]+$' | sort -u
}

# Both directions of the listener/Serve map live in this check: the shell suite
# only printed a line when a route pointed at no listener, so the reverse
# direction rides along here rather than standing as an ok of its own.
port_has_a_serve_route() { # port
  local port=$1 front stray route_port pair
  front=$port
  for pair in "${proxied_pairs[@]}"; do
    [[ ${pair%%:*} == "$port" ]] && front=${pair##*:}
  done
  if [[ " ${no_serve_ports[*]} " != *" $port "* ]]; then
    if ! { serve_route_ports; serve_service_ports; } | grep -qx -- "$front"; then
      printf 'no Serve route for %s (through %s)\n' "$port" "$front" >&2
      return 1
    fi
  fi
  stray=''
  for route_port in $(serve_route_ports); do
    grep -qw "$route_port" <<<"$(published_ports)" && continue
    for pair in "${proxied_pairs[@]}"; do
      [[ ${pair##*:} == "$route_port" ]] && continue 2
    done
    stray="$stray $route_port"
  done
  if [[ -n $stray ]]; then
    printf 'Serve route to no loopback listener:%s\n' "$stray" >&2
    return 1
  fi
}

for _port in $(published_ports); do
  if [[ " ${no_serve_ports[*]} " == *" $_port "* ]]; then
    registered "port $_port is loopback-only diagnostics, not a Serve route" \
      port_has_a_serve_route "$_port"
  else
    registered "port $_port has a Serve route" port_has_a_serve_route "$_port"
  fi
done
unset _port route_port

# 5. The one non-HTTP container publishes nothing and is bounded by the
#    firewall instead; nothing may auto-update a pinned application image.
@test "syncthing uses host networking" {
  grep -q '^Network=host' apps/materia/components/syncthing/syncthing.container
}

@test "syncthing publishes no port" {
  ! grep -q '^PublishPort=' apps/materia/components/syncthing/syncthing.container
}

@test "firewall permits 22000 on the tailscale zone only" {
  local zone=hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
  grep -q '<port port="22000" protocol="tcp"/>' "$zone" &&
    grep -q '<port port="22000" protocol="udp"/>' "$zone" &&
    grep -q '<interface name="tailscale0"/>' "$zone"
}

@test "every application image re-resolves its tag" {
  # SDLC #1282: a stateful Quadlet floats like every other one. What makes that
  # safe is the pre-update snapshot (`state-snapshot.service`), not a pin here:
  # without `AutoUpdate=registry` the host would run whatever the last deploy
  # left locally and never see a published image at all.
  local q
  for q in "${app_quadlets[@]}"; do
    if ! grep -qxF 'AutoUpdate=registry' "$q"; then
      printf '%s does not re-resolve its tag\n' "$q" >&2
      return 1
    fi
  done
}

# A quadlet is a generated unit: [Install] is the only thing that starts it, and
# the check has to be per file or one good file hides five that never start.
starts_from_install() { # quadlet
  grep -q '^\[Install\]' "$1" && grep -q '^WantedBy=multi-user.target' "$1"
}

for _q in "${app_quadlets[@]}"; do
  registered "$_q starts from [Install]" starts_from_install "$_q"
done
unset _q

@test "no application unit is enabled at build time" {
  ! grep -qE 'systemctl enable (immich|opdshelf|syncthing)' hosts/server/Containerfile
}

# 2. Every published port is loopback only, and the Serve route matches the host
#    port rather than the container port.
#
# 7c. A published port on an internal network is silently dead: netavark skips
#     DNAT (`if !setup_portfw.internal`) and adds bidirectional isolation drops.
#     The container listens, the unit is green, and the host cannot connect --
#     the personal gateway and web UI were unreachable this way. Any container
#     that publishes must therefore be off every `Internal=true` network. The
#     shell suite only printed on failure, so it rides along in this check.
@test "every publish is loopback-only" {
  local offending spec net dead=''
  offending=$(grep -h '^PublishPort=' "${app_quadlets[@]}" | grep -v '^PublishPort=127\.0\.0\.1:' || true)
  if [[ -n $offending ]]; then
    printf '%s\n' "$offending" >&2
    return 1
  fi
  for q in hosts/server/units/quadlet/*.container apps/materia/components/*/*.container; do
    if ! grep -q '^PublishPort=' "$q"; then
      continue
    fi
    while IFS= read -r spec; do
      net=${spec%%:*}
      net_file=$(compgen -G "hosts/server/units/quadlet/$net" || true)
      [[ -n $net_file ]] || net_file=$(compgen -G "apps/materia/components/*/$net" | head -n 1 || true)
      if [[ -n $net_file ]] && grep -qxF 'Internal=true' "$net_file"; then
        dead="$dead $q($net)"
      fi
    done < <(sed -n 's/^Network=//p' "$q")
  done
  if [[ -n $dead ]]; then
    printf 'publishes from a network that forwards:%s\n' "$dead" >&2
    return 1
  fi
}
