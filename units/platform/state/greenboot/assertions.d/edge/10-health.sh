# shellcheck shell=bash
# shellcheck disable=SC2034
# What "this deployment works" means on the edge (SDLC #939, Materia-first).
#
# The check that runs this file is units/platform/state/greenboot/required.d/10-health.sh; the
# image installs it as /etc/greenboot/assertions.d/10-health.sh. Everything that
# differs between hosts is here — the name the verdict carries, the budget, and
# what is probed — so the shared check has no host in it.
#
# The edge no longer ships a baseline sysext: its Caddy configuration, static
# site, caddy-apply, copyparty and recovery units come from Materia on the first
# successful sync. The controller's ExecStartPost writes the marker named below,
# greenboot-healthcheck.service is ordered after the controller, and the boot
# verdict waits for the marker before probing the names this deployment owns.
# A pending sync is therefore never a rollback trigger; a failed sync pages via
# OnFailure, and a synced edge whose routes or services are wrong still fails.
#
# The assertions are deliberately about the edge's own job and nothing else:
# Caddy and the local recovery services running, the names whose bytes or
# redirects this deployment owns, and the tailnet joined. The names Caddy
# proxies to smortress are probed once and reported as advisory, never required:
# their status is the upstream's, and a check that fails for a reason the image
# cannot fix only buys a rollback loop.
check_name=10-edge-health
# greenboot-healthcheck.service carries TimeoutStartSec=600 through its
# 10-materia.conf drop-in; the budget stays well inside that bound and leaves
# room for the probe overshoot.
budget=${GREENBOOT_EDGE_BUDGET:-120}
sync_marker=${GREENBOOT_EDGE_SYNC_MARKER:-/var/lib/materia/first-sync.complete}

assertions() {
  # Wait for the first successful Materia sync before probing. The healthcheck
  # is ordered after gateway-update.service, so normally the marker is already
  # there; the loop keeps a slow/restarted controller from racing the verdict
  # within the one budget.
  while :; do
    [[ -f $sync_marker ]] && break
    if expired; then
      report materia "first sync not complete within ${budget}s"
      return
    fi
    wait_step
  done

  # Caddy reloads certificates and tailscaled joins after the network is up, so
  # every probe is retried inside the one budget rather than failed on first look.
  #
  # One local request per name, resolved to the loopback so the probe exercises
  # the listener, the certificate and the route without needing DNS or hairpin
  # NAT. The Host/SNI name is the real one, so a certificate that does not cover
  # it fails here rather than in a browser. `path` is the one endpoint a name
  # answers when its root is deliberately not the served document.
  probe_name() {
    local name=$1 expect=$2 path=${3:-/} status
    while :; do
      status=$(curl --silent --show-error --max-time 10 --output /dev/null \
        --write-out '%{http_code}' --resolve "$name:443:127.0.0.1" "https://$name$path" 2>/dev/null) || status=000
      [[ $status == "$expect" ]] && return 0
      if expired; then
        report "$name" "answered ${status:-nothing}, expected $expect"
        return 1
      fi
      wait_step
    done
  }

  # The names this deployment serves itself: its redirects, the static apex, the
  # MTA-STS policy document, and the bootstrap installer. A 200 is the served
  # page, and each redirect answers the status the Caddyfile gives it.
  probe_name bootstrap.sammohr.dev 302
  probe_name sammohr.dev 200
  probe_name resume.sammohr.dev 302
  probe_name keyboards.sammohr.dev 301
  probe_name mta-sts.sammohr.dev 200 /.well-known/mta-sts.txt

  # The names Caddy proxies to smortress. One request each, reported with the
  # status it returned, and never counted as a failure: a sleeping Immich or a
  # migration still running at boot is the server's business, and rolling the
  # edge back cannot fix it. 3 s each: the budget overshoot plus 3 x 3 s stays
  # inside the healthcheck timeout.
  probe_advisory() {
    local name=$1 status
    status=$(curl --silent --show-error --max-time 3 --output /dev/null \
      --write-out '%{http_code}' --resolve "$name:443:127.0.0.1" "https://$name/" 2>/dev/null) || status=000
    printf '%s: %s: answered %s (advisory, proxied to smortress)\n' \
      "$check_name" "$name" "$status" >&2
  }
  probe_advisory photos.sammohr.dev
  probe_advisory opds.sammohr.dev
  probe_advisory recovery.sammohr.dev

  # The application services the Materia component owns must be active before
  # the routes can be believed; caddy is the image's package unit with the
  # component-pointing drop-in, recovery and copyparty come from the sync.
  if ! systemctl is-active --quiet caddy; then
    report caddy "not active"
  fi
  if ! systemctl is-active --quiet recovery; then
    report recovery "not active"
  fi
  if ! systemctl is-active --quiet copyparty; then
    report copyparty "not active"
  fi

  # The tailnet is how the operator reaches this box at all: sshd listens there
  # and the deploy plane used to. A host that booted without it is a console trip
  # even though Caddy answers, so it is a required check rather than a wanted one.
  while :; do
    if tailscale status --peers=false >/dev/null 2>&1; then
      break
    fi
    if expired; then
      report tailscale "not joined within ${budget}s"
      break
    fi
    wait_step
  done
}
