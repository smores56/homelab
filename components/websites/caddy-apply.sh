#!/usr/bin/env bash
# Apply the Caddy configuration after the shared websites component installed.
#
# The gateway component owns the Caddyfile and recovery runtime; the websites
# component owns the static site and shared stylesheet/font/favicon. A sync
# replaces files under the running container and Materia installs resources
# through a rune-based text diff, so binary assets (JPEG, ICO, WOFF2) otherwise
# land with every non-UTF-8 byte replaced by U+FFFD. Before validating, restore
# the entire websites tree byte-for-byte from the synced source clone. The same
# restore runs on the fresh-install setup hook, before site.env exists, so the
# first bootstrap starts Caddy with real assets and smortress has good shared
# assets before its web UI starts. Then three steps when site.env exists:
#
#   1. validate -- run `caddy validate` inside a one-shot container from the
#      pinned upstream image with the installed Caddyfile and site.env mounted
#      read-only. A file that does not parse stops here, so the configuration
#      the box is serving stays the one it was serving and the failed run pages.
#   2. load -- `systemctl restart caddy.service`, the Quadlet's generated unit,
#      not a reload: the file sets `admin off`, so there is no admin API and a
#      reload would be a success that changed nothing.
#   3. probe -- the names this deployment owns answer with the answer each one
#      owns, on the box's own 443, through the same handler a stranger reaches.
#      A name that does not answer fails the run. The application names proxied
#      to smortress are probed once and reported as advisory: their status is
#      the upstream's, and a sleeping server is not this config's fault.
#
# The operator's bootstrap validates and restarts Caddy for the first install;
# afterwards a resource change in websites or the gateway Caddyfile makes
# Materia restart the lazy caddy-apply.service through RestartedBy triggers.
#
# The knobs exist for units/hosts/edge/tests/test_caddy_apply.py; the unit supplies none.
set -euo pipefail

say() { printf 'caddy-apply: %s\n' "$*"; }
warn() { printf 'caddy-apply: %s\n' "$*" >&2; }

podman=${PODMAN_BIN:-podman}
caddy_image=${CADDY_IMAGE:-docker.io/library/caddy:2}
systemctl_bin=${SYSTEMCTL_BIN:-systemctl}
curl_bin=${CURL_BIN:-curl}
config=${CADDY_CONFIG:-/var/lib/materia/components/gateway/Caddyfile}
env_file=${CADDY_ENV_FILE:-/etc/caddy/site.env}
site_root=${CADDY_SITE:-/var/lib/materia/components/websites}
default_site_source=/var/lib/materia/source/components/websites
# Transition fallback for the pre-state-branch source layout on main.
if [[ ! -d $default_site_source && -d /var/lib/materia/source/units/materia/state/components/websites ]]; then
  default_site_source=/var/lib/materia/source/units/materia/state/components/websites
fi
site_source=${CADDY_SITE_SOURCE:-$default_site_source}
address=${CADDY_PROBE_ADDRESS:-127.0.0.1}
names=(sammohr.dev resume.sammohr.dev keyboards.sammohr.dev www.sammohr.dev bootstrap.sammohr.dev mta-sts.sammohr.dev)

if [[ ! -d $site_source ]]; then
  warn "$site_source is absent: cannot restore websites content from the synced source"
  exit 1
fi
[[ -d $site_root ]] || install -d -m 0755 "$site_root"
# Copy the entire tree rather than a hardcoded asset list, so a new binary
# resource added under websites/ is restored without editing this script.
cp -R -f -- "$site_source/." "$site_root/"

# The operator's file carries the ACME address and the Service upstreams, so it
# is part of whether the config parses at all. Without it caddy.container is
# skipped by its ConditionPathExists: nothing is running to replace, and a sync
# that landed before the bootstrap is a step not taken yet, not a fault.
if [[ ! -r $env_file ]]; then
  say "$env_file is absent: caddy.service is skipped until the bootstrap stages it; nothing to apply"
  exit 0
fi

# Validate inside the same image the Quadlet runs, with the exact files it
# mounts. Pull when missing: Materia can restart this apply service before the
# caddy Quadlet has ever pulled the image, while a cached copy is reused.
"$podman" run --rm --network=none \
  --security-opt label=disable \
  --volume "$config:$config:ro" \
  --volume "$env_file:$env_file:ro" \
  --entrypoint /usr/bin/caddy \
  "$caddy_image" validate --config "$config" --adapter caddyfile --envfile "$env_file" || {
  warn "$config does not validate: caddy keeps the configuration it is running"
  exit 1
}

# The Quadlet is generated from caddy.container; restarting its systemd unit
# replaces the container with the mounted config, then readiness returns once
# caddy has loaded it and signalled readiness.
"$systemctl_bin" restart caddy.service

work=$(mktemp -d "${TMPDIR:-/var/tmp}/caddy-apply.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

# probe <name> [path]: the status code, with the body and headers kept beside
# it. A connection that never completes is 000, which no signature below
# accepts. `path` is the one endpoint a name answers when its root is
# deliberately not the served document.
probe() {
  local name=$1 path=${2:-/} code
  code=$("$curl_bin" --silent --show-error --max-time 20 \
    --resolve "$name:443:$address" \
    --output "$work/$name.body" --dump-header "$work/$name.hdr" \
    --write-out '%{http_code}' "https://$name$path") || code=000
  printf '%s' "${code:-000}"
}

# A name whose certificate is still being issued answers 000 for a few seconds
# after the restart: Caddy has the route but the ACME order has not landed yet.
# Retry that answer, never a wrong one, so a correct config is not failed by a
# slow order. The budget is a test knob; the unit supplies none.
probe_retry_seconds=${CADDY_PROBE_RETRY_SECONDS:-10}

# probe_retry <name> [path]: probe until the answer is not 000 or the budget ends.
probe_retry() {
  local name=$1 path=${2:-/} code deadline
  deadline=$((SECONDS + probe_retry_seconds))
  while :; do
    code=$(probe "$name" "$path")
    [[ $code == 000 ]] || {
      printf '%s' "$code"
      return
    }
    ((SECONDS < deadline)) || {
      printf '%s' "$code"
      return
    }
    sleep 1
  done
}

location() {
  sed -n 's/^[Ll]ocation: *//p' "$work/$1.hdr" | tr -d '\r' | head -n1
}

passed=0
failed=0
ok() {
  passed=$((passed + 1))
  say "ok $1"
}
bad() {
  failed=$((failed + 1))
  warn "FAIL $1${2:+: $2}"
}

# expect_status <name> <expected> <label> [path]: the name answers the status it
# owns. A 000 is retried as a certificate still being issued; anything else is a
# wrong answer and fails at once.
expect_status() {
  local name=$1 expect=$2 label=$3 path=${4:-/} code
  code=$(probe_retry "$name" "$path")
  if [[ $code == "$expect" ]]; then
    ok "$name $label ($code)"
  else
    bad "$name $label" "got '$code', expected $expect"
  fi
}

# expect_redirect <name> <expected status> <expected Location> <label>: a
# redirect is right only when both the status and the target are the ones the
# Caddyfile declares, so a drifted target fails here rather than at a reader.
expect_redirect() {
  local name=$1 expect=$2 target=$3 label=$4 code loc
  code=$(probe_retry "$name")
  loc=$(location "$name")
  if [[ $code == "$expect" && $loc == "$target" ]]; then
    ok "$name $label ($code)"
  else
    bad "$name $label" "got '$code' to '$loc'"
  fi
}

# The names this deployment owns: its static apex, its redirects including the
# www name, the bootstrap installer and the MTA-STS policy. A wrong status or
# target here is this repository's fault, so it fails the apply.
expect_status sammohr.dev 200 'serves the personal site'
expect_redirect resume.sammohr.dev 302 \
  'https://github.com/smores56/resume/releases/latest/download/samuel-mohr-resume.pdf' \
  'answers the resume redirect'
expect_redirect keyboards.sammohr.dev 301 'https://github.com/smores56/keyboards' \
  'answers the keyboards redirect'
expect_redirect www.sammohr.dev 301 'https://sammohr.dev/' 'answers the apex redirect'
# The bootstrap target is the human-interactive domain's, inside this repository;
# units/homelab/tests/test_scope_boundary.py owns the one boundary exception.
# Here the name only answers the installer redirect rather than a page.
expect_status bootstrap.sammohr.dev 302 'answers the installer redirect'
expect_status mta-sts.sammohr.dev 200 'serves the MTA-STS policy' /.well-known/mta-sts.txt
# The application names Caddy proxies to smortress: one request each, reported
# with the answer it gave, and never counted as a failure. The status is the
# upstream's, and a sleeping Immich or a migration still running cannot be
# fixed by rolling the edge back. An upstream's answer is diagnostic only, so it
# gets a short timeout of its own rather than paying an owned name's --max-time.
advisory=()
advisory_timeout=3
probe_advisory() {
  local name=$1 code
  code=$("$curl_bin" --silent --show-error --max-time "$advisory_timeout" \
    --resolve "$name:443:$address" \
    --output "$work/$name.body" --dump-header "$work/$name.hdr" \
    --write-out '%{http_code}' "https://$name/") || code=000
  advisory+=("$name ${code:-000}")
}
probe_advisory photos.sammohr.dev
probe_advisory opds.sammohr.dev
probe_advisory recovery.sammohr.dev
probe_advisory wallpapers.sammohr.dev

advisory_line="proxied to smortress (advisory): ${advisory[*]}"
if ((failed > 0)); then
  warn "$failed of ${#names[@]} owned names did not answer; the installed config is loaded"
  warn "$advisory_line"
  exit 1
fi
say "caddy is serving the installed config: ${#names[@]} owned names answered; $advisory_line"
