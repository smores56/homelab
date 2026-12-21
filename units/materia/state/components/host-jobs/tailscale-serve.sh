#!/usr/bin/env bash
# Declare the Tailscale Serve routes that front the loopback-published
# applications. Serve state lives in tailscaled's state file, which is not part
# of a recovery group and not worth backing up: it is re-declared on every boot.
#
# Each core application answers on a Service name of its own (`svc:immich` and
# friends, design #834), because none of them supports being served under a
# subpath: the name is the interface, and the per-port host routes that stood in
# for it until every client had moved are gone (task #1030). 443 is the host's own
# name, and what lives there has no root path to itself -- the wallpaper tree is a
# static directory under `/wallpapers`.
#
# The wallpaper library is a fourth core route and the only one with no
# application behind it: `/srv/wallpapers` is a directory, so Serve publishes it
# as static files under `/wallpapers` on 443. An absolute path is Serve's
# static-file target -- a URL would be a proxy instead -- and Serve appends the
# trailing slash itself, so `https://<host>.<tailnet>.ts.net/wallpapers/` is
# exactly what this declares.
#
# Nothing here is Funnel: Serve answers tailnet clients only.
#
# No route here is inbound: every one of them is the host publishing what it
# serves, and none of them is a forward to a listener that a node outside the
# fleet reaches (design #1010).
#
# The applications are published as Services (design #834) rather than as host
# ports alone: OPDShelf was the first to leave the per-port scheme, because the
# name belongs to the application instead of to a port on the host. Each Service
# is advertised over HTTPS, so Tailscale terminates TLS and provisions the
# certificate for the name, and the host routes stay declared as the rollback.
set -euo pipefail

# The CLI is the base image's, behind /var/lib/materia/scripts/tailscale-cli.sh,
# the wrapper that execs /usr/bin/tailscale (SDLC #1299, T14). The wrapper
# rides the host-jobs component; this script stays on the host, where jq is.
tailscale_bin=${TAILSCALE_BIN:-/var/lib/materia/scripts/tailscale-cli.sh}
wallpapers=${WALLPAPERS_DIR:-/srv/wallpapers}

fail() {
  echo "tailscale-serve: $*" >&2
  exit 1
}

command -v jq >/dev/null 2>&1 || fail "jq is missing"

# https port -> loopback port. Only 443 survives, and it is not one application's:
# Immich answers on its root, the wallpaper tree hangs off it, and a box's own
# clients read it there. The per-port routes that used to front the other core
# applications served the owner's tailnet clients while the `svc:` names were the
# interface, and task #1030 retired them: every one of those applications answers
# on its Service now, and the reconcile below turns a port a box still carries
# off. The public edge never read them; it proxies `svc:immich`, `svc:opds`
# and `svc:cache` instead (design #725), because the edge may not use 443,
# which also carries the wallpaper tree, and a port-scoped tailnet rule cannot
# express a path. The
# Syncthing GUI has no host port either: since #897 T2 its only route is the
# `svc:sync` Service below. The wallpaper library is absent here: it is a
# directory published as static files under a path on 443, not a loopback port
# with a root path.
declare -A core_routes=(
  [443]=2283
)

# Core ingress first: whatever is wrong with the Serve status, the core
# applications, the two OpenCode servers and the wallpaper tree must stay
# reachable. Nothing below this point may run before these declarations.
for https in "${!core_routes[@]}"; do
  backend=http://127.0.0.1:${core_routes[$https]}
  if ! "$tailscale_bin" serve --bg --https="$https" "$backend"; then
    fail "could not serve $backend on https/$https"
  fi
done

# The wallpaper library is declared here, with the rest of the core ingress. The
# directory has to exist when Serve is asked for it -- Serve stats the target
# and rejects it otherwise -- which is what makes a missing dataset a failed
# unit rather than an empty listing.
[[ -d $wallpapers ]] || fail "$wallpapers is missing"
if ! "$tailscale_bin" serve --bg --https=443 --set-path=/wallpapers "$wallpapers"; then
  fail "could not serve $wallpapers on https/443/wallpapers"
fi

# OPDShelf's own Service, the first application off the per-port scheme: the name
# belongs to the application rather than to a port on the host, and Tailscale
# terminates TLS and provisions the certificate for that name. Declared after the
# host routes, so a Service the tailnet does not have yet costs this route alone.
# Its per-port host route was the rollback until task #1030 retired it with the rest.
if ! "$tailscale_bin" serve --bg --service=svc:opds --https=443 http://127.0.0.1:8083; then
  fail "could not advertise the OPDShelf Service on svc:opds https/443"
fi

# The other core applications off the per-port scheme, the same `--https` form as
# the catalogue's: Serve terminates TLS and Tailscale issues and renews the
# certificate for each service name. A Service that is a few minutes old prints
# "approval from an admin is required" and answers nothing until the tailnet's
# auto-approver (units/tofu/state/tailscale.tf) has taken it, so a pending advertisement is
# not a failed one. Syncthing's GUI is advertised as a Service below, through the
# loopback proxy that rewrites the Host Serve forwards unchanged (design #897,
# T1/T2), and it has no host route: 10000 was retired with the bypass.
if ! "$tailscale_bin" serve --bg --service=svc:immich --https=443 http://127.0.0.1:2283; then
  fail "could not advertise the Immich Service on svc:immich https/443"
fi
if ! "$tailscale_bin" serve --bg --service=svc:navidrome --https=443 http://127.0.0.1:4533; then
  fail "could not advertise the Navidrome Service on svc:navidrome https/443"
fi
if ! "$tailscale_bin" serve --bg --service=svc:assistant --https=443 http://127.0.0.1:49376; then
  fail "could not advertise the personal assistant on svc:assistant https/443"
fi
# The Syncthing GUI, on a Service and nothing else, through the loopback proxy this
# host runs in front of it (design #897, T1/T2): the GUI's Host check is on, so
# Serve's unchanged Host is rewritten to the address the GUI trusts. There is no
# 10000 host route and no `insecureSkipHostcheck`: the Service name is the only way
# in, and `syncthing-hostcheck.service` is what keeps the bypass off.
if ! "$tailscale_bin" serve --bg --service=svc:sync --https=443 http://127.0.0.1:8385; then
  fail "could not advertise the Syncthing GUI Service on svc:sync https/443"
fi

# OpenCode's server (runbook §7.3): the phone app pairs against the Service
# name. The host user service binds 127.0.0.1:49374 from the owner's home, so
# this Service and that unit are the only pair.
if ! "$tailscale_bin" serve --bg --service=svc:agent --https=443 http://127.0.0.1:49374; then
  fail "could not advertise the OpenCode server on svc:agent https/443"
fi

# The Beszel dashboard: the hub binds 127.0.0.1:8090 and Serve terminates TLS
# for the Service name. There is no Funnel and no host port.
if ! "$tailscale_bin" serve --bg --service=svc:dashboard --https=443 http://127.0.0.1:8090; then
  fail "could not advertise the Beszel dashboard on svc:dashboard https/443"
fi

# The mise remote build cache. The build-cache component publishes mbx-cache on
# loopback 18080, and Serve terminates TLS for the Service name so the public
# edge can proxy cache.sammohr.dev to it. Only tag:vps holds a grant on this
# Service (units/tofu/state/tailscale.tf): mbx-cache enforces GitHub OIDC bearer auth
# and the protected-branch write rule itself, so the tailnet grant is just the
# edge's path to the cache.
if ! "$tailscale_bin" serve --bg --service=svc:cache --https=443 http://127.0.0.1:18080; then
  fail "could not advertise the remote build cache on svc:cache https/443"
fi

# The agent-facing MCP broker: smorespro's coding agent reaches the
# GitHub/TinyFish tool surface over this owner-only Service. The broker binds
# the loopback-published 18015 listener behind the agent-tools guard; the
# direct smortress coding agent uses the guarded internal listener instead.
if ! "$tailscale_bin" serve --bg --service=svc:agent-tools --https=443 http://127.0.0.1:18015; then
  fail "could not advertise the agent MCP broker on svc:agent-tools https/443"
fi

# The Warpgate admin UI. The broker listens loopback HTTPS 18020 with its
# generated self-signed certificate, so Serve terminates the tailnet
# certificate for svc:access and proxies to the loopback listener with
# https+insecure. Only group:owner has a grant on the Service (tailscale.tf);
# there is no Funnel, no public route and no host port.
if ! "$tailscale_bin" serve --bg --service=svc:access --https=443 https+insecure://127.0.0.1:18020; then
  fail "could not advertise the Warpgate admin UI on svc:access https/443"
fi

# The coding sandbox's static SSH broker path: Warpgate's SSH listener on
# loopback 18021 is published as raw TCP on the same Service's 2222 port.
# Only tag:smortress holds the 2222 grant (tailscale.tf); the owner keeps only
# the admin 443 grant, and neither port is Funnel or a public/host listener.
if ! "$tailscale_bin" serve --bg --service=svc:access --tcp=2222 tcp://127.0.0.1:18021; then
  fail "could not advertise the Warpgate SSH broker on svc:access tcp/2222"
fi

# The status is only needed to prune retired routes; if it cannot be read,
# declare the core routes anyway and leave the pruning to a later run.
status=$("$tailscale_bin" serve status --json) || {
  echo "tailscale-serve: could not read Serve status; not pruning retired routes" >&2
  status='{}'
}

# A host port this version stops declaring has to leave tailscaled, not just this
# file: Serve answers a handler for as long as its config names it, and nothing in
# tailscaled knows a newer script retired the route. So deleting an entry from
# core_routes above is enough to retire it on the next run -- without this loop the
# handler outlived the declaration. That is how the per-port routes task #1030
# retired leave a box that still carries them, and how the two ports the public
# edge used (8446 and 8447) left when the edge started reading the Services.
#
# Every https port in the status is stale unless core_routes names it. 443 is
# exempt: that is where the wallpaper tree lives, and it never retires by
# dropping an entry. Only `Web` is read: `Services` are the per-app names, which
# the loop below reconciles and are not a host port.
prune_ok=true
while IFS= read -r port; do
  [[ -n $port ]] || continue
  [[ $port == 443 ]] && continue
  [[ -n ${core_routes[$port]+x} ]] && continue
  if ! "$tailscale_bin" serve --https="$port" off; then
    echo "tailscale-serve: could not turn off the stale route https/$port" >&2
    prune_ok=false
    break
  fi
done < <(
  jq -r '[.Web // {} | keys[] | split(":") | last | select(test("^[0-9]+$"))] | unique[]' \
    <<<"$status" 2>/dev/null || true
)

# The same decay in the other map: a Service handler is answered for as long as
# tailscaled's config names it, and a Service the tailnet no longer has leaves
# nothing that could refuse the handler. `svc:agent-ui` is the proof -- the Service
# was deleted and its handler kept pointing at a Caddy that no longer exists -- so a
# name the declarations above do not make is cleared on the next run.
#
# This list is the declarations' index, not a second declaration: every `--service=`
# above is named here once, and units/server/tests/test_tailscale_serve.py fails when a
# declaration and this list disagree. `clear` removes the whole Service, which is
# what a retired name needs; the per-path `off` above would leave it behind.
#
# 443 is the handler's port and not part of the name: `.Services` keys the entry
# `svc:assistant` and other recordings of it `svc:assistant:443`, so a key is
# reduced to the name it holds before it is compared. Only `Services` is read here -- the host
# ports are the loop above.
declared_services=(svc:opds svc:immich svc:navidrome svc:assistant svc:sync svc:agent svc:dashboard svc:cache svc:agent-tools svc:access svc:terminal)
while IFS= read -r name; do
  [[ -n $name ]] || continue
  [[ " ${declared_services[*]} " == *" $name "* ]] && continue
  if ! "$tailscale_bin" serve clear "$name"; then
    echo "tailscale-serve: could not clear the stale Service $name" >&2
    prune_ok=false
    break
  fi
done < <(
  jq -r '[.Services // {} | keys[] | sub(":[0-9]+$"; "")] | unique[]' \
    <<<"$status" 2>/dev/null || true
)
$prune_ok || fail "Serve could not reconcile a retired route"

# The zellij web terminal (#954, #1058), declared last of every route: `fail()`
# aborts the script, so a terminal the tailnet will not take must not cost a
# route declared after it. The server image ships the binary and the unit is a
# mise declaration in the user domain; zellij binds loopback itself and Serve
# terminates TLS for the Service name, so this adds no host port and no
# certificate of our own.
if ! "$tailscale_bin" serve --bg --service=svc:terminal --https=443 http://127.0.0.1:8082; then
  fail "could not advertise the zellij web terminal on svc:terminal https/443"
fi

"$tailscale_bin" serve status || true
