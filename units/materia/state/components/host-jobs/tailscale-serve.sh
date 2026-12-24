#!/usr/bin/env bash
# Declare the Tailscale Serve routes that front the loopback-published
# applications. Serve state lives in tailscaled's state file, which is not part
# of a recovery group and not worth backing up: it is re-declared on every boot.
#
# Each application answers on a Service name of its own (`svc:immich` and
# friends), because none of them supports being served under a subpath: the
# name is the interface, and the per-port host routes that stood in for it are
# gone. The wallpaper library moved to `svc:wallpapers`, the static Caddy
# container on 127.0.0.1:8485 serving `/raw/wallpapers` read-only; the old
# `/wallpapers` path on the host's own 443 is retired and pruned.
#
# Every Service other than Warpgate's is fronted here, including the owner-only
# `svc:root-access` UI; the `svc:access` route stays until the timed-SSH proof
# replaces Warpgate (proof-timed-ssh-grant).
#
# Nothing here is Funnel: Serve answers tailnet clients only.
#
# No route here is inbound: every one of them is the host publishing what it
# serves, and none of them is a forward to a listener that a node outside the
# fleet reaches (design #1010).
#
# The applications are published as Services (design #834) rather than as host
# ports: each Service is advertised over HTTPS, so Tailscale terminates TLS and
# provisions the certificate for the name.
set -euo pipefail

# The CLI is the base image's, behind /var/lib/materia/scripts/tailscale-cli.sh,
# the wrapper that execs /usr/bin/tailscale (SDLC #1299, T14). The wrapper
# rides the host-jobs component; this script stays on the host, where jq is.
tailscale_bin=${TAILSCALE_BIN:-/var/lib/materia/scripts/tailscale-cli.sh}

fail() {
  echo "tailscale-serve: $*" >&2
  exit 1
}

command -v jq >/dev/null 2>&1 || fail "jq is missing"

# OPDShelf's own Service: the first application off the per-port scheme. The name
# belongs to the application rather than to a port on the host, and Tailscale
# terminates TLS and provisions the certificate for that name.
if ! "$tailscale_bin" serve --bg --service=svc:opds --https=443 http://127.0.0.1:8083; then
  fail "could not advertise the OPDShelf Service on svc:opds https/443"
fi

# The other core applications off the per-port scheme, the same `--https` form as
# the catalogue's. A Service that is a few minutes old prints "approval from an
# admin is required" and answers nothing until the tailnet's auto-approver
# (units/tofu/state/tailscale.tf) has taken it, so a pending advertisement is
# not a failed one.
if ! "$tailscale_bin" serve --bg --service=svc:immich --https=443 http://127.0.0.1:2283; then
  fail "could not advertise the Immich Service on svc:immich https/443"
fi
if ! "$tailscale_bin" serve --bg --service=svc:navidrome --https=443 http://127.0.0.1:4533; then
  fail "could not advertise the Navidrome Service on svc:navidrome https/443"
fi
if ! "$tailscale_bin" serve --bg --service=svc:assistant --https=443 http://127.0.0.1:49376; then
  fail "could not advertise the personal assistant on svc:assistant https/443"
fi

# OpenCode's server (runbook §7.3): the phone app pairs against the Service
# name. The rootful numeric coding container binds 127.0.0.1:49374 on the host,
# so this Service and that container are the only pair.
if ! "$tailscale_bin" serve --bg --service=svc:agent --https=443 http://127.0.0.1:49374; then
  fail "could not advertise the OpenCode server on svc:agent https/443"
fi

# The Beszel dashboard: the hub binds 127.0.0.1:8090 and Serve terminates TLS
# for the Service name. There is no Funnel and no host port.
if ! "$tailscale_bin" serve --bg --service=svc:dashboard --https=443 http://127.0.0.1:8090; then
  fail "could not advertise the Beszel dashboard on svc:dashboard https/443"
fi

# The wallpaper library: the wallpapers component's upstream Caddy container
# binds loopback 127.0.0.1:8485 and serves `/raw/wallpapers` read-only. The
# public edge proxies wallpapers.sammohr.dev to this Service; no credential is
# involved, and no host 443 path remains.
if ! "$tailscale_bin" serve --bg --service=svc:wallpapers --https=443 http://127.0.0.1:8485; then
  fail "could not advertise the wallpaper library on svc:wallpapers https/443"
fi

# The owner root-access UI: the unprivileged web service binds loopback
# 127.0.0.1:8091 and Serve terminates TLS for the Service name. Only
# group:owner has a grant on svc:root-access (tailscale.tf); there is no
# Funnel, no public Caddy route and no host port.
if ! "$tailscale_bin" serve --bg --service=svc:root-access --https=443 http://127.0.0.1:8091; then
  fail "could not advertise the owner root-access UI on svc:root-access https/443"
fi

# The Warpgate admin UI. The broker listens loopback HTTPS 18020 with its
# generated self-signed certificate, so Serve terminates the tailnet
# certificate for svc:access and proxies to the loopback listener with
# https+insecure. Only group:owner has a grant on the Service (tailscale.tf);
# there is no Funnel, no public route and no host port.
# GATED: Warpgate removal waits on the live timed-SSH proof; delete this route
# with the component once that proof lands.
if ! "$tailscale_bin" serve --bg --service=svc:access --https=443 https+insecure://127.0.0.1:18020; then
  fail "could not advertise the Warpgate admin UI on svc:access https/443"
fi

# The coding sandbox's static SSH broker path: Warpgate's SSH listener on
# loopback 18021 is published as raw TCP on the same Service's 2222 port.
# Only tag:smortress holds the 2222 grant (tailscale.tf); the owner keeps only
# the admin 443 grant, and neither port is Funnel or a public/host listener.
# GATED with svc:access above.
if ! "$tailscale_bin" serve --bg --service=svc:access --tcp=2222 tcp://127.0.0.1:18021; then
  fail "could not advertise the Warpgate SSH broker on svc:access tcp/2222"
fi

# The status is only needed to prune retired routes; if it cannot be read,
# declare the core routes anyway and leave the pruning to a later run.
status=$("$tailscale_bin" serve status --json) || {
  echo "tailscale-serve: could not read Serve status; not pruning retired routes" >&2
  status='{}'
}

# A host port that is no longer declared has to leave tailscaled, not just this
# file: Serve answers a handler for as long as its config names it, and nothing
# in tailscaled knows a newer script retired the route. The final table has no
# Web host routes at all, so any host port in the status is stale -- including
# 443, whose old `/wallpapers` path was replaced by the svc:wallpapers Service.
prune_ok=true
while IFS= read -r port; do
  [[ -n $port ]] || continue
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
# nothing that could refuse the handler. A name the declarations above do not
# make is cleared on the next run.
#
# This list is the declarations' index, not a second declaration: every
# `--service=` above is named here once, and the server tests fail when a
# declaration and this list disagree. `clear` removes the whole Service, which
# is what a retired name needs.
#
# 443 is the handler's port and not part of the name: `.Services` keys the entry
# `svc:assistant` and other recordings of it `svc:assistant:443`, so a key is
# reduced to the name it holds before it is compared.
declared_services=(svc:opds svc:immich svc:navidrome svc:assistant svc:agent svc:dashboard svc:wallpapers svc:root-access svc:access)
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

"$tailscale_bin" serve status || true
