#!/usr/bin/env bash
# Static checks for the public edge image (design #939, T5).
#
#   hosts/edge/check.sh [--root DIR] [--lint|--no-lint]
#
# The image is the edge's whole configuration, so the shape an on-box verify
# proved at runtime is asserted here against the tree the
# image ships: hosts/edge/rootfs, the Containerfile that copies it, the pins it
# builds from, and the workflow that publishes it. hosts/edge/tests/edge-image.bats
# drives this file and reverts each invariant one at a time, so a check that
# cannot fail for the reason it exists is a failing test rather than a silent one.
#
# One check has no image-side equivalent and is reported as a `skip` row instead of
# being dropped: unattended upgrades on the old hand-installed box became bootc's
# update path (T7/T10), whose proof is a deploy and greenboot's check that judges
# it, never a static tree. Caddy's storage directory was the second until T15 moved its
# creation into the image (the tmpfiles fragment, and the unit-path row below that
# proves something creates it).
#
# `bootc container lint` is the image's own static analysis and only makes sense
# inside the built image: against a tree it fails on an empty /dev and /sysroot
# (measured 2026-11-25: "Missing API filesystem base directory: /dev"). The step
# therefore runs when this script is inside the image, or when --lint asks for it,
# and prints a skip row everywhere else -- so CI proves every assertion in this
# file and runs no lint, and the lint is a separate command on the built artifact.
# The same split applies to the build-side rows: inside the image there is no
# repository checkout to read, so they report a skip rather than a pass.
# The Caddyfile's {$PLACEHOLDER}s, the Containerfile's ${BASE_DIGEST} and the skip
# rows' backticked commands are the literal text being asserted, not expansions.
# shellcheck disable=SC2016
set -uo pipefail

usage() {
  printf 'usage: %s [--root DIR] [--lint|--no-lint]\n' "${0##*/}"
}

die() {
  printf 'edge-check: %s\n' "$*" >&2
  exit 2
}

root=''
lint=auto
while (($#)); do
  case $1 in
    --root)
      [[ -n ${2:-} ]] || die '--root needs a directory'
      root=$2
      shift
      ;;
    --root=*) root=${1#*=} ;;
    --lint) lint=yes ;;
    --no-lint) lint=no ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument $1 (try --help)" ;;
  esac
  shift
done

# The repository is two levels above the checker (hosts/edge/check.sh), so
# a copy of the tree -- which is what the mutation test builds -- reads its own
# copy. Inside the image the script is mounted somewhere with no checkout above
# it, which is the one case the build-side rows skip.
here=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(CDPATH='' cd -- "$here/../.." && pwd -P)
if [[ -z $root ]]; then
  if [[ -d $repo/hosts/edge/rootfs ]]; then
    root=$repo/hosts/edge/rootfs
  else
    root=/
  fi
fi
[[ -d $root ]] || die "no such root: $root"
doctrine=false
if [[ -f $repo/hosts/edge/Containerfile ]]; then doctrine=true; fi

# The paths every assertion below names, so a moved file fails here once instead
# of at boot on a box whose console is a provider's VNC page. The Caddyfile,
# site, apply program and the file server/reader units are generated Materia
# component content under apps/materia/components/gateway, not image files.
component=$repo/apps/materia/components/gateway
caddyfile=$component/Caddyfile
caddy_unit=$root/usr/lib/systemd/system/caddy.service.d/10-homelab.conf
zones=$root/usr/share/homelab/firewalld/zones
public_zone=$zones/public.xml
tailscale_zone=$zones/tailscale.xml
zones_helper=$root/usr/libexec/firewall-zones
sshd_dropin=$root/etc/ssh/sshd_config.d/05-edge-hardening.conf
containerfile=$repo/hosts/edge/Containerfile
pins=$repo/infra/lib/pins.env
build_script=$repo/infra/scripts/build-image.sh
# The definition the caller invokes, not the caller: the digest resolution and the
# `.sig` assertion live there since both hosts share them, and the caller holds
# only this host's trigger.
publish_workflow=$repo/.github/workflows/publish-bootc.yml

ran=0
failed=0
ok() { printf 'ok   %s\n' "$1"; }
bad() {
  printf 'FAIL %s\n' "$1"
  failed=$((failed + 1))
}
note() { printf 'skip %s\n' "$1"; }
check() { # check <name> <command...>
  local name=$1
  shift
  ran=$((ran + 1))
  if "$@"; then ok "$name"; else bad "$name"; fi
}
# check_build <name> <command...>: a row that reads the repository (Containerfile,
# pins, workflows). Inside the image there is no checkout, so it reports a skip
# instead of a failure it cannot mean.
check_build() {
  local name=$1
  shift
  if ! $doctrine; then
    note "$name (build-side: no repository checkout at $repo)"
    return 0
  fi
  check "$name" "$@"
}
count() { grep -cE -- "$1" "$2" 2>/dev/null || true; }

# Every image assertion of this host that is not a row of its own lives in a
# section under check/, so the driver stays one list of rows and each section
# owns the facts it holds. The section ships beside the driver: a checkout has it
# and the copy that runs inside the built image has neither, which the row that
# calls it reports rather than this file.
if [[ -d $here/check ]]; then
  for section in "$here"/check/*.sh; do
    # shellcheck source=/dev/null
    source "$section"
  done
fi

# --- Caddy: the whole of what the edge serves ---------------------------------

# The retired on-box verify's first check, moved to where the failure is cheap:
# the unit validates the same file it runs, and the build validates it before it
# is in an image.
caddyfile_validated() {
  grep -qE '^ExecStartPre=/usr/bin/caddy validate --config /var/lib/materia/components/gateway/Caddyfile' \
    "$caddy_unit" || return 1
  grep -qE '^ExecStart=/usr/bin/caddy run --environ --config /var/lib/materia/components/gateway/Caddyfile' \
    "$caddy_unit" || return 1
  $doctrine || return 0
  # The runtime config is generated Materia content, validated by caddy-apply
  # before each load and by the drop-in's ExecStartPre before every start.
  grep -qF "config=\${CADDY_CONFIG:-/var/lib/materia/components/gateway/Caddyfile}" "$component/caddy-apply.sh" || return 1
  grep -qF '"$caddy" validate --config "$config" --adapter caddyfile' "$component/caddy-apply.sh" || return 1
  grep -qF 'ExecStart=/var/lib/materia/scripts/caddy-apply.sh' "$component/caddy-apply.service" || return 1
  grep -qF 'ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete' \
    "$repo/hosts/edge/units/systemd/gateway-update.service"
}

# Exactly one ACME issuer per public name, and each of them refuses HTTP-01: the
# box never opens 80, so an HTTP challenge is an outage dressed as a slow order.
http01_never_answered() {
  local challenges issuers
  challenges=$(count '^[[:space:]]*disable_http_challenge$' "$caddyfile")
  issuers=$(count '^[[:space:]]*issuer acme \{' "$caddyfile")
  [[ -n $challenges && -n $issuers ]] || return 1
  ((challenges > 0)) && ((challenges == issuers))
}

serves() { grep -qxF "$1 {" "$caddyfile"; }

proxies() { grep -qF "reverse_proxy $1" "$caddyfile"; }

# admin off is what makes a Caddyfile change a commit and a deploy rather than a
# restart on the box: there is no second answer to "what is Caddy serving".
admin_off() { grep -qE '^[[:space:]]*admin off[[:space:]]*$' "$caddyfile"; }

# Every positive grep above still passes with one more site appended, and one
# more site is a name published by accident. The list is the whole public set,
# so adding a name is a change here and in the runbook together.
exactly_ten_names() {
  local names
  names=$(grep -E '^[a-z0-9.-]+[[:space:]]*\{' "$caddyfile" |
    sed 's/[[:space:]]*{$//' | sort | tr '\n' ' ')
  [[ $names == 'bootstrap.sammohr.dev builder.sammohr.dev keyboards.sammohr.dev mta-sts.sammohr.dev opds.sammohr.dev photos.sammohr.dev recovery.sammohr.dev resume.sammohr.dev sammohr.dev www.sammohr.dev ' ]]
}

# 443 on the host's own name carries the agent gateway APIs and /wallpapers/, so
# no name may proxy there; the two public names go to their own Services.
no_site_proxies_443() { ! grep -qF ':443' "$caddyfile"; }

# Anchored: an `http://` upstream inside a TLS site is expected (the recovery
# guard is loopback). A site whose address starts with http:// is a listener with
# no TLS at all.
no_plain_http_site() { ! grep -qE '^http://' "$caddyfile"; }

# Port 80 is never opened, so Caddy must not bind it or redirect to it. Comments
# are dropped: the file explains why it does not bind :80.
no_port_80() {
  grep -qE '^[[:space:]]*auto_https disable_redirects[[:space:]]*$' "$caddyfile" || return 1
  ! grep -vE '^[[:space:]]*#' "$caddyfile" | grep -qE ':80([^0-9]|$)'
}

# The retired on-box verify proved the file is 0640 on the box; in the image the
# invariant is that it is absent. The ACME address and the two Service names are derived from the
# tailnet domain, so they are the operator's and can never be image content.
operator_env_file() {
  grep -qE '^EnvironmentFile=/etc/caddy/site.env$' "$caddy_unit" || return 1
  [[ ! -e $root/etc/caddy/site.env ]] || return 1
  $doctrine || return 0
  grep -qF 'test ! -e /etc/caddy/site.env' "$containerfile"
}

# The Caddyfile is image content under /usr, and the unit is told so with --config.
# A Caddyfile under /etc/caddy would be frozen at the install's version: bootc
# merges /etc once and keeps it, so no deploy could ever change a route.
caddyfile_outside_etc() {
  $doctrine || return 0
  [[ -f $caddyfile ]] || return 1
  [[ ! -e $root/etc/caddy/Caddyfile ]] || return 1
  grep -qF -- '--config /var/lib/materia/components/gateway/Caddyfile' "$caddy_unit" || return 1
  # Both packaged Exec lines are reset, or the unit validates one file and runs
  # another.
  grep -qE '^ExecStartPre=$' "$caddy_unit" || return 1
  grep -qE '^ExecStart=$' "$caddy_unit" || return 1
  # The image does not ship the component config; it comes from the sync.
  ! grep -qE '^COPY .*apps/materia|^COPY .*Caddyfile' "$containerfile" || return 1
  grep -qF 'rm -rf /etc/caddy' "$containerfile"
}

# --- firewalld: the public surface --------------------------------------------

# `drop` is the default because both real bindings are added at runtime: an
# interface firewalld has not been told about yet is refused, not published.
default_zone_drop() {
  grep -qF 'DefaultZone=drop' "$zones_helper" || return 1
  $doctrine || return 0
  grep -qF -- '--set-default-zone=drop' "$containerfile"
}

# The stock public zone ships ssh, mdns and dhcpv6-client, so an image that kept
# that list would publish sshd on the internet the moment the NIC was bound.
public_zone_carries_no_service() {
  ! grep -qF '<service' "$public_zone" &&
    ! grep -qF '<source' "$public_zone" &&
    ! grep -qF '<interface' "$public_zone"
}

# Pinned whole rather than one port at a time: a port added here is a port open on
# the internet-facing interface.
public_zone_ports_are_the_reviewed_two() {
  local ports
  ports=$(grep -oE '<port port="[0-9]+" protocol="[a-z]+"/>' "$public_zone" | tr '\n' ' ')
  [[ $ports == '<port port="443" protocol="tcp"/> <port port="41641" protocol="udp"/> ' ]]
}

# Without 41641/udp every proxied byte is relayed through DERP and Immich uploads
# crawl; the panel's rule is gone, so this zone is the only place it is stated.
direct_wireguard_open() { grep -qF '<port port="41641" protocol="udp"/>' "$public_zone"; }

# 22 is the operator's shell and it exists on exactly one zone: the tailnet's.
no_public_ssh() {
  local zone
  if grep -qF '<port port="22"' "$public_zone"; then return 1; fi
  if grep -qE '<service[[:space:]]+name="ssh"' "$public_zone"; then return 1; fi
  for zone in "$zones"/*.xml; do
    [[ ${zone##*/} == tailscale.xml ]] && continue
    [[ -e $zone ]] || continue
    if grep -qF '<port port="22"' "$zone"; then return 1; fi
  done
  return 0
}

# One interface element in the whole set of shipped zones, and it is tailscale0:
# the public NIC's name is not knowable at build time, so its binding is a unit.
tailnet_is_the_only_interface() {
  grep -qF '<interface name="tailscale0"/>' "$tailscale_zone" || return 1
  [[ $(grep -hoF '<interface' "$zones"/*.xml | wc -l) -eq 1 ]]
}

# firewalld can only state "accept this ICMP type" by inverting the block list, so
# echo-request is the accepted type and path-MTU diagnosis keeps working.
public_zone_accepts_icmp_echo() {
  grep -qF '<icmp-block-inversion/>' "$public_zone" &&
    grep -qF '<icmp-block name="echo-request"/>' "$public_zone"
}

# firewalld's own validator is the only thing that proves the shipped zones parse;
# the staged copies it reads are removed so no zone is left in /etc for bootc to
# freeze.
zones_parse_at_build() { grep -qF 'firewall-offline-cmd --check-config' "$containerfile"; }

# --- sshd: keys only, root by key ---------------------------------------------

# The base ships 90-enable-localhost-passwords.conf for Cockpit, so the drop-in
# sorts at 05- and repeats `no` inside its loopback Match block; nothing in the
# tree may enable a password anywhere.
sshd_refuses_passwords() {
  local dropin
  grep -qE '^PasswordAuthentication no$' "$sshd_dropin" || return 1
  for dropin in "$root"/etc/ssh/sshd_config.d/*.conf; do
    [[ -e $dropin ]] || continue
    if grep -qE '^[[:space:]]*PasswordAuthentication[[:space:]]+yes' "$dropin"; then return 1; fi
  done
  return 0
}

# No ListenAddress either: the interface is the gate, and the tailnet address is
# per node, so a listener could only be bound to every address or the wrong one.
sshd_refuses_a_root_password() {
  grep -qE '^PermitRootLogin prohibit-password$' "$sshd_dropin" || return 1
  grep -qE '^PermitEmptyPasswords no$' "$sshd_dropin" || return 1
  ! grep -qE '^[[:space:]]*ListenAddress' "$sshd_dropin"
}

# --- the boot: every unit the design depends on ------------------------------

# The retired on-box verify asked systemctl; the image's answer is the enable list
# plus the unit files themselves. A unit that is shipped but not enabled never runs, and a name
# in the enable list with no file fails the build, which is why both halves are
# asserted.
units_enabled() {
  local unit
  [[ -f $root/usr/lib/systemd/system/firewall-public.service ]] || return 1
  # The zone installer, the join and the bind unit are rendered
  # (infra/lib/systemd/units/ firewall-zones.service.in, tailscale-up.service.in,
  # firewall-tailscale.service.in), so they arrive with the plane rather than
  # with this tree.
  for unit in firewall-zones tailscale-up firewall-tailscale; do
    [[ -f $plane_units/$unit.service ]] || return 1
  done
  $doctrine || return 0
  for unit in caddy.service firewalld.service tailscaled.service firewall-zones.service \
    firewall-public.service firewall-tailscale.service tailscale-up.service \
    gateway-update.service gateway-update.timer podman.socket; do
    grep -qE "^[[:space:]]+${unit//./\\.}([[:space:];]|$)" "$containerfile" || return 1
  done
  [[ -f $repo/hosts/edge/units/systemd/gateway-update.service ]] || return 1
  [[ -f $repo/hosts/edge/units/systemd/gateway-update.timer ]] || return 1
  return 0
}

# A RUN chain broken by a lost continuation is not a shell bug the build reports
# as one: buildah hands the next indented line to the parser as an instruction
# (`Unknown instruction: "TEST"`), and that message names nothing about the edit
# that caused it. It happened, so it is checked: every line inside a continued
# instruction must end with a backslash, and the first line after a chain must not
# be indented.
run_chains_intact() {
  awk '
    /^[[:space:]]*$/ || /^[[:space:]]*#/ { next }
    inside && /^[[:space:]]/ { inside = ($0 ~ /\\$/); next }
    !inside && /^[[:space:]]/ { bad = 1; exit }
    { inside = ($0 ~ /\\$/) }
    END { exit bad ? 1 : 0 }
  ' "$containerfile"
}

# A unit that sets any of these gets its own mount namespace, and a FUSE mount
# made inside one is invisible to every other unit: the view lists, the files are
# all missing, and nothing in the logs says so. Measured live on the edge, so the
# spelling that caused it is checked out of the reader.
reader_mounts_on_the_host() {
  $doctrine || return 0
  ! grep -qE '^(ProtectSystem|ProtectHome|PrivateTmp|PrivateMounts|PrivateDevices|PrivateUsers|ProtectClock|MountFlags|ReadWritePaths|ProtectKernelTunables|ProtectKernelModules|ProtectControlGroups)=' \
    "$component/recovery.service"
}

# systemd keys are case-sensitive and an unknown one is only a journal line:
# `LimitCore=0` in a unit is silently ignored, so a unit that looks hardened is
# not -- measured on the live edge. The units are held to the spelling systemd
# reads, and the image's own grep names it.
unit_limits_spelled_right() {
  ! grep -qE '^LimitCore=' "$root"/usr/lib/systemd/system/*.service || return 1
  $doctrine || return 0
  ! grep -qE '^LimitCore=' "$component"/*.service
}

# --- the image itself: no secret, and a base that can be rebuilt --------------

# The one thing the image must never carry: the operator's auth key, the Caddy
# environment file, an age identity, or any private key. The unit reads the key as
# a systemd credential from a path bootc deliberately does not reconcile.
no_secret_in_the_image() {
  local path
  for path in etc/homelab/tailscale-authkey etc/caddy/site.env etc/sops/age/keys.txt; do
    if [[ -e $root/$path ]]; then return 1; fi
  done
  if grep -rqIE 'tskey-|BEGIN [A-Z ]*PRIVATE KEY|AGE-SECRET-KEY|^sops:' "$root"; then return 1; fi
  grep -qF 'LoadCredential=tailscale-authkey' "$plane_units/tailscale-up.service"
}

# The base is the moving uCore stream tag: a pinned digest rots the moment upstream
# garbage-collects it and `:latest` is not a stream, so both are refused here and
# in the build, and the digest the tag resolved to is recorded in a label.
base_is_a_stream_tag() {
  local base
  # shellcheck source=/dev/null
  base=$(
    set +u
    . "$pins" >/dev/null 2>&1
    printf '%s' "${EDGE_IMAGE:-}"
  )
  [[ $base =~ ^ghcr\.io/ublue-os/ucore-minimal:[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || return 1
  [[ $base != *:latest ]] || return 1
  grep -qF -- '*:latest) echo "BASE_IMAGE must be a stream tag, not :latest' "$containerfile" || return 1
  grep -qF 'BASE_IMAGE must be a stream tag, not a digest' "$containerfile" || return 1
  grep -qF 'org.opencontainers.image.base.digest="${BASE_DIGEST}"' "$containerfile" || return 1
  grep -qF 'BASE_DIGEST' "$build_script" || return 1
  grep -qF 'BASE_DIGEST' "$publish_workflow"
}

# The quoted filters of a workflow's `paths:` blocks.
workflow_filters() { sed -n '/^ *paths:/,/^ *[a-z-]*:$/p' "$1" | sed -n 's/^ *- "\(.*\)"$/\1/p'; }

# The checker is only as good as the CI that runs it. The suite that carries this
# file is hosts/edge/tests/edge-image.bats, selected through tests/tags.tsv: a
# pull_request workflow runs tests/tags.sh over the diff and executes exactly the
# suites it names. So the row has to select that suite for the edge tree, and the
# workflow that runs the selector must not filter the paths it runs on -- a filter
# that skips the job leaves the required check Pending rather than failed.
# tests/tags.bats holds every pull-request workflow to "no paths filter" and the
# table to the tree. A mutation fixture carries the workflow but not the table,
# so the table half runs only where the selector is there to read.
pull_request_runs_this_checker() {
  local workflow filter filters path hit covered selected
  if [[ -f $repo/tests/tags.sh ]]; then
    # Command substitution, not a pipe into `grep -q`: pipefail (set above) makes
    # a producer that dies of SIGPIPE after grep's early exit fail the check.
    selected=$(sh "$repo/tests/tags.sh" hosts/edge/Containerfile)
    grep -qxF hosts/edge/tests/edge-image.bats <<<"$selected" || return 1
  fi
  for workflow in "$repo"/.github/workflows/*.yml; do
    [[ -e $workflow ]] || continue
    grep -qE '^  pull_request:' "$workflow" || continue
    grep -qF 'tests/tags.sh --changed' "$workflow" || continue
    filters=$(workflow_filters "$workflow")
    [[ -n $filters ]] || return 0
    covered=1
    for path in hosts/edge/Containerfile apps/gateway/Caddyfile apps/materia/components/gateway/Caddyfile infra/lib/pins.env; do
      hit=0
      while IFS= read -r filter; do
        # shellcheck disable=SC2254 # the filter is a glob by design
        case $path in $filter) hit=1 ;; esac
      done <<<"$filters"
      [[ $hit -eq 1 ]] || covered=0
    done
    [[ $covered -eq 1 ]] && return 0
  done
  return 1
}

# --- the paths the units name (T15) ------------------------------------------

# Every path a unit writes, reads or watches is one row of
# hosts/edge/unit-paths.tsv, with what creates it. The table is the single answer
# to "who makes this directory", and check/unit-paths.sh holds both halves to the
# tree: a missing row, a stale row and a creator that is not there all return
# non-zero. It reads the repository (the rootfs, the bootstrap script and the
# manual steps), none of which is in the image, so it is a build-side row.
#
# The failures are printed verbatim: "FAIL <path>: <why>" is what names the
# directory an operator would have found on the console.

# --- the deploy triggers (T11) ------------------------------------------------

# The plane is rendered into the image at build time, so a repository checkout
# holds the templates and this host's values rather than the unit text. Render
# the set the build would install; an image root already has what it installed,
# and the path table below reads the rendered units along with the tree's.
plane_units=$root/usr/lib/systemd/system
plane_render=
# A --root run is asserted against that root: rendering from the repository here
# would hide the case the flag exists for, an image that lost a unit. Rendering
# is for the repository tree, which holds the templates and not the unit text.
if $doctrine && [[ $root == "$repo/hosts/edge/rootfs" ]] &&
  [[ ! -f $plane_units/image-update.service ]]; then
  plane_render=$(mktemp -d)
  if python3 "$repo/infra/lib/systemd/render-units.py" \
    --facts "$repo/infra/lib/hosts.d/edge.env" \
    --templates "$repo/infra/lib/systemd/units" --out "$plane_render"; then
    plane_units=$plane_render
  else
    bad "the boot plane renders"
  fi
fi
update_service=$plane_units/image-update.service
update_timer=$plane_units/image-update.timer

image_update_ships() {
  # One command, and it resolves nothing: the deployment tracks the published
  # tag, so `bootc upgrade` pulls the reference the host already boots and
  # `--apply` restarts only when the run staged something -- in userspace on a
  # capable deployment, the full boot otherwise. A `skopeo inspect` or a
  # `bootc switch` here is the digest-pinned pipeline this host retired.
  grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' "$update_service" || return 1
  ! grep -qE 'skopeo|bootc switch' "$update_service" || return 1
  grep -qxF 'OnFailure=deploy-page@%n.service' "$update_service" || return 1
  # The restart `--apply` requests is SIGTERM to a oneshot: named as success, or
  # every staged window fails and asks for a page the queued reboot drops.
  grep -qxF 'SuccessExitStatus=SIGTERM' "$update_service" || return 1
  if $doctrine; then
    # The build asserts the unit's ExecStart too, and an assert that drifts from
    # the unit only fails in the publish job: the tree check names the same
    # pieces the build greps for.
    grep -qF "grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto'" "$containerfile" || return 1
    grep -qF 'COPY infra/scripts/deploy-page.sh /usr/libexec/deploy-page' "$containerfile" || return 1
    grep -qF 'chmod 0755 /usr/libexec/deploy-page' "$containerfile" || return 1
  fi
  grep -qxF 'OnCalendar=*-*-* 03:30:00 America/New_York' "$update_timer" || return 1
  # No persistent= and no delay for this host: the facts state both as empty and
  # the renderer emits neither line.
  ! grep -qE '^(Persistent|RandomizedDelaySec)=' "$update_timer" || return 1
  grep -qxF 'WantedBy=timers.target' "$update_timer" || return 1
  $doctrine || return 0
  grep -qE '^[[:space:]]+image-update\.timer \\$' "$containerfile" &&
    grep -qE 'systemctl mask .*bootc-fetch-apply-updates\.timer' "$containerfile"
}

# --- the file server (T12) ----------------------------------------------------

copyparty_service=$component/copyparty.service

# The unit's command line is the whole of the file server's safety: `:r` is the
# only authorisation it has, `--no-bauth` stops Caddy's forwarded Authorization
# header being read as a password, and no `-e2*` indexer plus `--no-thumb` plus a
# `--hist` outside the view is what was measured to write nothing into the FUSE
# mount. Each clause below is one way that breaks, and the words are read from
# the ExecStart line alone: the unit's own comment names `-e2` to explain it, so
# a whole-file grep would refuse the explanation as well as the flag.
copyparty_unit() {
  local line word previous=''
  local -a words
  local volume='' volumes=0 hist='' indexer=0
  line=$(sed -n 's/^ExecStart=//p' "$copyparty_service") || return 1
  [[ -n $line ]] || return 1
  read -ra words <<<"$line"
  [[ ${words[0]} == /usr/bin/copyparty ]] || return 1
  for word in "${words[@]:1}"; do
    case $previous in
      -v | --vol)
        volumes=$((volumes + 1))
        volume=$word
        ;;
      --hist) hist=$word ;;
      -i) [[ $word == 127.0.0.1 ]] || return 1 ;;
      -p) [[ $word == 3923 ]] || return 1 ;;
      --unpost) [[ $word == 0 ]] || return 1 ;;
    esac
    case $word in -e2*) indexer=1 ;; esac
    previous=$word
  done
  # One volume, the view, read-only: a second volume or a writable one is either
  # corpus the reader never linked or a write path into the mount.
  [[ $volumes -eq 1 && $volume == /run/recovery/view::r ]] || return 1
  [[ $hist == /var/lib/copyparty/hist ]] || return 1
  [[ $indexer -eq 0 ]] || return 1
  for word in --http-only --no-bauth --no-thumb --no-html; do
    [[ " ${words[*]} " == *" $word "* ]] || return 1
  done
}

# --- the file server's own proof (T13) ----------------------------------------

# The unit's flags are asserted above by reading them; whether the packaged
# copyparty honours the view's shape is a runtime fact, so the build starts it and
# asks. The block is found by the scratch directory it creates, so a step that
# went away reads as a missing word rather than as the prose beside it.
smoke_block() {
  awk '/copyparty-smoke/{seen=1} seen{print} seen&&!/\\$/{exit}' "$containerfile"
}

# Every clause is one property the served view depends on: the volume's only
# entry is a symlink out of it and the linked directory lists and serves through
# it, `Range` and `PROPFIND` answer as the browsers and DAV clients expect, the
# folder archive carries the linked file, and the volume gains nothing -- which is
# the whole reason the mount can be FUSE and read-only.
copyparty_smoke_at_build() {
  local block word
  block=$(smoke_block) || return 1
  [[ -n $block ]] || return 1
  [[ $block == *'/usr/bin/copyparty -i 127.0.0.1 -p 3923'* ]] || return 1
  # The unit's flags, not a superset: an indexer or a thumbnail cache writes into
  # the mount. The words are read from the invocation, as copyparty_unit does.
  for word in --http-only --no-bauth --no-robots --no-thumb --no-html --no-readme \
    --no-logues --no-del --no-mv; do
    [[ $block == *" $word "* ]] || return 1
  done
  [[ $block == *'--unpost 0'* ]] || return 1
  [[ $block == *'--hist "$hist"'* ]] || return 1
  [[ $block == *'-v "$vol::r"'* ]] || return 1
  [[ $block != *' -e2'* ]] || return 1
  # The requests the block makes, which are its assertions: a version that stopped
  # following the view's symlinks, resumed a download, spoke WebDAV or archived a
  # folder would fail here rather than serve an empty page on a public box.
  for word in 206 207 PROPFIND '?zip'; do
    [[ $block == *"$word"* ]] || return 1
  done
  # And the write check: the volume listing is taken twice, around the requests.
  [[ $block == *'volume.before'* ]] && [[ $block == *'volume.after'* ]]
}

# --- the generated Materia gateway component and the absent sysext ------------------

# The edge runtime is generated Materia state, not an extension: the Caddy
# config, static site, apply program and the file server/reader units are owned
# by apps/gateway/gateway.pkl and installed by the controller. The edge sysext and its
# baseline DDI are gone, so this section also holds that absence.
materia_owns_edge_runtime() {
  local file
  for file in Caddyfile caddy-apply.sh caddy-apply.service copyparty.service recovery.service \
    site/index.html site/style.css site/favicon.ico site/collage.jpg site/collage-small.jpg \
    site/fonts/work-sans-latin.woff2 MANIFEST.toml; do
    [[ -f $component/$file ]] || return 1
  done
  grep -qF 'Scripts = ["caddy-apply.sh"]' "$component/MANIFEST.toml" || return 1
  for service in copyparty.service recovery.service caddy-apply.service; do
    grep -qF "Service = \"$service\"" "$component/MANIFEST.toml" || return 1
  done
  grep -qF 'State = "lazy"' "$component/MANIFEST.toml" || return 1
  grep -qF 'Oneshot = true' "$component/MANIFEST.toml" || return 1
  grep -qF 'ExecStart=/var/lib/materia/scripts/caddy-apply.sh' "$component/caddy-apply.service" || return 1
  [[ -f $repo/apps/gateway/gateway.pkl ]] || return 1
  # The component is delivered by Materia, never copied into the boot image.
  ! grep -qE '^COPY .*apps/materia|^COPY .*apps/gateway' "$containerfile" || return 1
}

edge_sysext_absent() {
  [[ ! -e $repo/hosts/edge/sysext/payload.tsv ]] || return 1
  [[ ! -e $repo/.github/workflows/publish-edge-sysext.yml ]] || return 1
  [[ ! -e $repo/hosts/edge/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf ]] || return 1
  ! grep -RqF 'edge.sysext.raw' "$containerfile" "$publish_workflow" || return 1
  ! grep -qF 'COPY build/baseline' "$containerfile" || return 1
  ! grep -qF 'sysext-baseline' "$containerfile" || return 1
  ! grep -qF 'sysext-update.timer' "$containerfile" || return 1
  ! grep -qF 'sysext-boot.service' "$containerfile" || return 1
  ! grep -qF 'sysext-first-boot.service' "$containerfile" || return 1
  ! grep -qF 'sysext-update' "$containerfile" || return 1
  ! grep -qF 'sysext-verity' "$containerfile" || return 1
  ! grep -qF 'payload.abs.tsv' "$containerfile" || return 1
  ! grep -qF 'prune-image.sh' "$containerfile" || return 1
  ! grep -qE '^SYSEXT_' "$repo/infra/lib/hosts.d/edge.env" || return 1
  ! grep -qF 'infra/lib/sysext/baseline.sh' "$publish_workflow" || return 1
  ! grep -qF "inputs.image == 'edge'" "$publish_workflow" || return 1
  return 0
}

# The boot contract and the controller remain image content. The component units
# are owned by Materia, so the image enables neither copyparty nor recovery.
image_keeps_the_boot_contract() {
  local enabled unit
  enabled=$(grep -vE '^[[:space:]]*#' "$containerfile")
  for unit in caddy.service firewalld.service tailscaled.service tailscale-up.service \
    firewall-zones.service firewall-public.service firewall-prejoin.service \
    firewall-tailscale.service boot-counter.service boot-counter-arm.service \
    boot-rw.service greenboot-healthcheck.service gateway-update.service \
    gateway-update.timer podman.socket; do
    grep -qE "^[[:space:]]+${unit//./\\.}([[:space:];]|$)" <<<"$enabled" || return 1
  done
  ! grep -qE '^[[:space:]]+copyparty\.service' <<<"$enabled" || return 1
  ! grep -qE '^[[:space:]]+recovery\.service' <<<"$enabled" || return 1
  [[ -f $root/usr/share/homelab/recovery.secret ]] || return 1
  [[ -f $repo/hosts/edge/units/systemd/gateway-update.service ]] || return 1
  [[ -f $repo/hosts/edge/units/systemd/gateway-update.timer ]] || return 1
  grep -qF "MATERIA_HOSTNAME=smoresnet" "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'OnFailure=deploy-page@%n.service' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'Requires=podman.socket' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF '[Install]' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'WantedBy=multi-user.target' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'OnFailure=' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'TimeoutStartSec=900' "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
}

greenboot_waits_for_sync() {
  local dropin=$root/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf
  grep -qxF 'Wants=gateway-update.service' "$dropin" || return 1
  grep -qxF 'After=gateway-update.service' "$dropin" || return 1
  grep -qxF 'TimeoutStartSec=600' "$dropin" || return 1
  grep -qF 'ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete' \
    "$repo/hosts/edge/units/systemd/gateway-update.service" || return 1
  grep -qF 'first-sync.complete' "$repo/infra/lib/greenboot/assertions.d/edge/10-health.sh" || return 1
}

materia_units_start_from_component() {
  local fragment=$root/etc/tmpfiles.d/homelab.conf
  ! grep -qE '^L /etc/systemd/system/multi-user.target.wants/(copyparty|recovery)\.service' "$fragment" || return 1
  grep -qxF 'd /var/lib/materia 0755 root root -' "$fragment" || return 1
  grep -qxF 'd /var/lib/materia/scripts 0755 root root -' "$fragment" || return 1
  grep -qxF 'Z /var/lib/materia/scripts - - - -' "$fragment"
}

# --- run ----------------------------------------------------------------------

# The public route (T13): Caddy asks the reader about every request, sends the one
# non-content endpoint to the reader, and sends the rest to the file server on
# loopback. The three clauses asserted as deletions are the route that came
# before copyparty: `file_server` is Caddy opening the FUSE view itself, and
# `/raw` and `/tar` are that handler's prefixed path and the reader's own archive
# stream. Any of them back is a second way to the corpus, in a site whose only
# gate is the one `forward_auth` above it.
recovery_block() {
  awk '/^recovery\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile"
}

local_recovery() {
  local block
  block=$(recovery_block) || return 1
  [[ -n $block ]] || return 1
  grep -qF 'forward_auth 127.0.0.1:9898' <<<"$block" || return 1
  grep -qF 'uri /auth' <<<"$block" || return 1
  grep -qF 'reverse_proxy 127.0.0.1:9898' <<<"$block" || return 1
  grep -qF 'reverse_proxy 127.0.0.1:3923' <<<"$block" || return 1
  grep -qF 'X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qF 'Cache-Control "private, no-store"' <<<"$block" || return 1
  # The family password stops at the gate: the file server has no accounts.
  grep -qF 'header_up -Authorization' <<<"$block" || return 1
  ! grep -qF 'file_server' <<<"$block" || return 1
  ! grep -qF '/raw' <<<"$block" || return 1
  ! grep -qF '/tar' <<<"$block" || return 1
  ! grep -qF 'RECOVERY_UPSTREAM' <<<"$block"
}

personal_site_block() {
  awk '/^sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile"
}

# The apex is the one public name with no upstream: its bytes are the extension's,
# served from the directory the payload rows install. The three headers are the
# values the retired personal-site image's Caddyfile carried.
personal_site_serves() {
  local block served file
  $doctrine || return 0
  block=$(personal_site_block) || return 1
  [[ -n $block ]] || return 1
  served=$(sed -nE 's#^[[:space:]]*root \* (/[^[:space:]]+)[[:space:]]*$#\1#p' <<<"$block")
  [[ $served == /var/lib/materia/components/gateway/site ]] || return 1
  grep -qE '^[[:space:]]*file_server$' <<<"$block" || return 1
  grep -qF 'Content-Security-Policy "default-src '\''self'\''; img-src '\''self'\'' data:; style-src '\''self'\''; base-uri '\''none'\''; form-action '\''none'\''; frame-ancestors '\''none'\''"' <<<"$block" || return 1
  grep -qF 'Referrer-Policy "strict-origin-when-cross-origin"' <<<"$block" || return 1
  grep -qF 'X-Content-Type-Options "nosniff"' <<<"$block" || return 1
  ! grep -qF 'reverse_proxy' <<<"$block" || return 1
  # The component carries the site files under site/ and is generated from
  # apps/gateway/site; a missing file would serve an empty page after a sync.
  for file in index.html style.css favicon.ico collage.jpg collage-small.jpg fonts/work-sans-latin.woff2; do
    [[ -f $component/site/$file ]] || return 1
    [[ -f $repo/apps/gateway/site/$file ]] || return 1
  done
  for file in index.html style.css; do
    cmp -s "$component/site/$file" "$repo/apps/gateway/site/$file" || return 1
  done
  for file in favicon.ico collage.jpg collage-small.jpg fonts/work-sans-latin.woff2; do
    cmp -s "$component/site/$file" "$repo/apps/gateway/site/$file" || return 1
  done
}

resume_redirect() {
  local block
  block=$(awk '/^resume\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'header X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qE '^[[:space:]]*redir https://github\.com/smores56/resume/releases/latest/download/samuel-mohr-resume\.pdf 302$' <<<"$block"
}

keyboards_redirect() {
  local block
  block=$(awk '/^keyboards\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'header X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qE '^[[:space:]]*redir https://github\.com/smores56/keyboards 301$' <<<"$block"
}

www_redirect() {
  local block
  block=$(awk '/^www\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'header X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qE '^[[:space:]]*redir https://sammohr\.dev\{uri\} 301$' <<<"$block"
}

mta_sts_block() {
  awk '/^mta-sts\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile"
}

# The heredoc's body, from its first line to the marker: the marker line is where
# a status token would sit, and `POLICY 500` leaves every keyword in place.
mta_sts_document() {
  awk '/^[[:space:]]*respond \/\.well-known\/mta-sts\.txt <<POLICY$/ { f = 1; next }
       f && /^POLICY$/ { exit }
       f { print }' "$caddyfile"
}

# Fastmail's setup flow stops at MX, DKIM and SPF, so the name a sender fetches
# is this box's to answer. The document is a contract, not a set of keywords: a
# status other than 200 is discarded (RFC 8461 §3.3), the `mx` set must be the
# hosts mail actually arrives at, and the id in the TXT is what makes a cached
# sender re-fetch. Comparing the body whole is what keeps all three visible.
mta_sts_policy() {
  local block doc
  block=$(mta_sts_block) || return 1
  [[ -n $block ]] || return 1

  doc=$(mta_sts_document) || return 1
  [[ $doc == 'version: STSv1
mode: testing
max_age: 86400
mx: us1-smtp.messagingengine.com
mx: us2-smtp.messagingengine.com' ]] || return 1

  # One path answers, and the name answers nothing else: the marker closes the
  # document alone, the catch-all is a 404, and a proxy, a file root or a
  # redirect here would be a second URL under a name fetched without credentials.
  grep -qxF 'POLICY' <<<"$block" || return 1
  grep -qE '^[[:space:]]*respond 404$' <<<"$block" || return 1
  ! grep -qE '^[[:space:]]*(reverse_proxy|file_server|redir)\b' <<<"$block"
}

# `bootstrap` redirects to the human-interactive domain's script, so the name is
# only useful while the target is this repository's main branch. It keeps the
# P-384/TLS-floor shape because Caddy still terminates TLS on this name.
bootstrap_block() {
  awk '/^bootstrap\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$caddyfile"
}

bootstrap_redirect() {
  local block
  block=$(bootstrap_block) || return 1
  [[ $block == *'redir https://raw.githubusercontent.com/smores56/homelab/main/user/scripts/bootstrap.sh 302'* ]]
}

recovery_blob() {
  local blob=$root/usr/share/homelab/recovery.secret
  test -f "$blob" || return 1
  python3 -c 'import json,sys; b=json.load(open(sys.argv[1])); assert set(b)=={"version","kdf","cipher","ciphertext"}; assert b["version"]==1; assert b["kdf"]["name"]=="scrypt"; assert b["cipher"]["name"]=="aes-256-gcm"' "$blob"
}

# CNSA 2.0 does not approve P-256 leaves; every public name must ask for P-384.
pq_certificates() {
  local file=$caddyfile
  [ "$(grep -c '^[[:space:]]*tls {' "$file")" -eq 10 ] || return 1
  [ "$(grep -c '^[[:space:]]*key_type p384$' "$file")" -eq 10 ] || return 1
  [ "$(grep -c '^[[:space:]]*protocols tls1\.2 tls1\.3$' "$file")" -eq 10 ]
}

# The builder endpoint's whole contract: public ACME TLS, client certificates
# verified against the two separate step-ca roots, CA APIs reachable without a
# certificate, gRPC routes selected by the verified client issuer (Execution,
# Capabilities and Operations to the scheduler execution listener; CAS, Action
# Cache and ByteStream to the cache listener) and re-originated with that CA's
# bridge certificate to the separate PR/main NativeLink listeners, and no
# worker/admin/health route anywhere on the public name. A missing one of these
# is a public builder that either leaks a tier or never reaches it.
builder_endpoint() {
  local block code
  block=$(awk '/^builder\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' "$caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'client_auth {' <<<"$block" || return 1
  grep -qF 'mode verify_if_given' <<<"$block" || return 1
  grep -qF 'pem_file /etc/caddy/builder/pr-root.crt' <<<"$block" || return 1
  grep -qF 'pem_file /etc/caddy/builder/main-root.crt' <<<"$block" || return 1
  grep -qF 'handle_path /ca/pr/*' <<<"$block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_PR_CA_UPSTREAM}' <<<"$block" || return 1
  grep -qF 'handle_path /ca/main/*' <<<"$block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_MAIN_CA_UPSTREAM}' <<<"$block" || return 1
  grep -qF '@builder_pr expression' <<<"$block" || return 1
  grep -qF '@builder_main expression' <<<"$block" || return 1
  grep -qF 'CN=Nativelink PR Intermediate CA' <<<"$block" || return 1
  grep -qF 'CN=Nativelink Main Intermediate CA' <<<"$block" || return 1
  grep -qF '@pr_execution path /build.bazel.remote.execution.v2.Execution/* /build.bazel.remote.execution.v2.Capabilities/* /google.longrunning.Operations/*' <<<"$block" || return 1
  grep -qF '@main_execution path /build.bazel.remote.execution.v2.Execution/* /build.bazel.remote.execution.v2.Capabilities/* /google.longrunning.Operations/*' <<<"$block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_PR_CACHE_UPSTREAM}' <<<"$block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_MAIN_CACHE_UPSTREAM}' <<<"$block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_PR_EXEC_UPSTREAM}' <<<"$block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_MAIN_EXEC_UPSTREAM}' <<<"$block" || return 1
  grep -qF 'tls_client_auth /etc/caddy/builder/pr-bridge.crt /etc/caddy/builder/pr-bridge.key' <<<"$block" || return 1
  grep -qF 'tls_client_auth /etc/caddy/builder/main-bridge.crt /etc/caddy/builder/main-bridge.key' <<<"$block" || return 1
  grep -qF 'respond 403' <<<"$block" || return 1
  code=$(grep -vE '^[[:space:]]*#' <<<"$block")
  ! grep -qE '50061|worker_api|/admin|/health' <<<"$code" || return 1
  # Each CA path is reachable without a client certificate and trusts only its
  # own root; each bridge certificate is paired with the root of its own CA,
  # never the other tier's root, and the CA paths run before the client-gated
  # gRPC handlers.
  local pr_block main_block pr_ca_block main_ca_block
  local pr_ca_line main_ca_line pr_handle_line main_handle_line
  pr_block=$(awk '/handle @builder_pr \{/ { f = 1 } f { print } f && /^\t\t\}$/ { exit }' <<<"$block")
  main_block=$(awk '/handle @builder_main \{/ { f = 1 } f { print } f && /^\t\t\}$/ { exit }' <<<"$block")
  pr_ca_block=$(awk '/handle_path \/ca\/pr\/\*/ { f = 1 } f { print } f && /^\t\t\}$/ { exit }' <<<"$block")
  main_ca_block=$(awk '/handle_path \/ca\/main\/\*/ { f = 1 } f { print } f && /^\t\t\}$/ { exit }' <<<"$block")
  [[ -n $pr_block && -n $main_block && -n $pr_ca_block && -n $main_ca_block ]] || return 1
  grep -qF 'pr-root.crt' <<<"$pr_block" || return 1
  ! grep -qF 'main-root.crt' <<<"$pr_block" || return 1
  grep -qF 'BUILDER_PR_CACHE_UPSTREAM' <<<"$pr_block" || return 1
  grep -qF 'BUILDER_PR_EXEC_UPSTREAM' <<<"$pr_block" || return 1
  grep -qF 'tls_client_auth /etc/caddy/builder/pr-bridge.crt /etc/caddy/builder/pr-bridge.key' <<<"$pr_block" || return 1
  ! grep -qF 'main-bridge' <<<"$pr_block" || return 1
  grep -qF 'main-root.crt' <<<"$main_block" || return 1
  ! grep -qF 'pr-root.crt' <<<"$main_block" || return 1
  grep -qF 'BUILDER_MAIN_CACHE_UPSTREAM' <<<"$main_block" || return 1
  grep -qF 'BUILDER_MAIN_EXEC_UPSTREAM' <<<"$main_block" || return 1
  grep -qF 'tls_client_auth /etc/caddy/builder/main-bridge.crt /etc/caddy/builder/main-bridge.key' <<<"$main_block" || return 1
  ! grep -qF 'pr-bridge' <<<"$main_block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_PR_CA_UPSTREAM}' <<<"$pr_ca_block" || return 1
  grep -qF 'pem_file /etc/caddy/builder/pr-root.crt' <<<"$pr_ca_block" || return 1
  ! grep -qF 'main-root.crt' <<<"$pr_ca_block" || return 1
  grep -qF 'reverse_proxy {$BUILDER_MAIN_CA_UPSTREAM}' <<<"$main_ca_block" || return 1
  grep -qF 'pem_file /etc/caddy/builder/main-root.crt' <<<"$main_ca_block" || return 1
  ! grep -qF 'pr-root.crt' <<<"$main_ca_block" || return 1
  pr_ca_line=$(grep -nF 'handle_path /ca/pr/*' <<<"$block" | cut -d: -f1 | head -n1)
  main_ca_line=$(grep -nF 'handle_path /ca/main/*' <<<"$block" | cut -d: -f1 | head -n1)
  pr_handle_line=$(grep -nF 'handle @builder_pr {' <<<"$block" | cut -d: -f1 | head -n1)
  main_handle_line=$(grep -nF 'handle @builder_main {' <<<"$block" | cut -d: -f1 | head -n1)
  [[ -n $pr_ca_line && -n $main_ca_line && -n $pr_handle_line && -n $main_handle_line ]] || return 1
  ((pr_ca_line < pr_handle_line && main_ca_line < main_handle_line))
}

check_build 'the Caddyfile validates at build and before every start' caddyfile_validated
check_build 'every public name requests a P-384 certificate' pq_certificates
check_build 'Caddy serves photos.sammohr.dev' serves photos.sammohr.dev
check_build 'Caddy serves opds.sammohr.dev' serves opds.sammohr.dev
check_build 'Caddy serves recovery.sammohr.dev' serves recovery.sammohr.dev
check_build 'Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API' builder_endpoint
check_build 'Caddy serves bootstrap.sammohr.dev' serves bootstrap.sammohr.dev
check_build 'the bootstrap name redirects to the user bootstrap script' bootstrap_redirect
check_build 'Caddy serves mta-sts.sammohr.dev' serves mta-sts.sammohr.dev
check_build 'Caddy serves sammohr.dev' serves sammohr.dev
check_build 'the apex serves the personal-site bytes' personal_site_serves
check_build 'Caddy serves resume.sammohr.dev' serves resume.sammohr.dev
check_build 'the resume name redirects to the release asset' resume_redirect
check_build 'Caddy serves keyboards.sammohr.dev' serves keyboards.sammohr.dev
check_build 'the keyboards name redirects to the repository' keyboards_redirect
check_build 'Caddy serves www.sammohr.dev' serves www.sammohr.dev
check_build 'the www name redirects to the apex, path preserved' www_redirect
check 'the recovery blob is present and is ciphertext only' recovery_blob
check_build 'Caddy proxies Immich to the Service upstream' proxies '{$IMMICH_UPSTREAM}'
check_build 'Caddy proxies OPDShelf to the Service upstream' proxies '{$OPDS_UPSTREAM}'
check_build 'Caddy serves the recovery view from the local file server' local_recovery
check_build 'the copyparty unit serves the view read-only from loopback' copyparty_unit
check_build 'the build proves the shipped copyparty serves the view' copyparty_smoke_at_build
check_build 'the Containerfile RUN chains are intact' run_chains_intact
check_build 'the core limit is spelled the way systemd reads it' unit_limits_spelled_right
check_build 'the reader mounts the view where the file server can see it' reader_mounts_on_the_host
check_build 'Caddy never answers the HTTP-01 challenge' http01_never_answered
check_build 'Caddy has no admin API' admin_off
check_build 'the MTA-STS name serves the edge policy and nothing else' mta_sts_policy
check_build 'Caddy serves exactly the ten public names' exactly_ten_names
check_build 'no site proxies 443' no_site_proxies_443
check_build 'no site answers plain HTTP' no_plain_http_site
check_build 'Caddy never binds port 80' no_port_80
check "the Caddy environment file is the operator's, at /etc/caddy/site.env" operator_env_file
check_build 'the Caddyfile ships outside /etc' caddyfile_outside_etc
check_build 'the default firewalld zone is drop' default_zone_drop
check 'the public zone carries no service' public_zone_carries_no_service
check '443 is the only public service' public_zone_ports_are_the_reviewed_two
check '41641/udp is open for a direct WireGuard path' direct_wireguard_open
check '22 is never accepted from a public interface' no_public_ssh
check 'the tailnet interface is the only interface accepted' tailnet_is_the_only_interface
check 'the public zone accepts ICMP echo, by block inversion' public_zone_accepts_icmp_echo
check_build 'the shipped zones are parsed by firewalld at build' zones_parse_at_build
check 'sshd refuses passwords' sshd_refuses_passwords
check 'sshd refuses a root password login' sshd_refuses_a_root_password
check_build 'every unit the edge needs is enabled' units_enabled
check_build 'no secret, key or operator file is in the image' no_secret_in_the_image
check_build 'the base is a stream tag and the build records its digest' base_is_a_stream_tag
check_build 'a pull_request workflow runs this checker on the edge tree' pull_request_runs_this_checker
check_build 'the daily image update ships' image_update_ships
check_build 'every path the units name is created before boot' unit_paths_check
check_build 'the generated gateway component owns the runtime state' materia_owns_edge_runtime
check_build 'the edge sysext and its baseline DDI are absent' edge_sysext_absent
check_build 'the image keeps the boot contract and delegates component units' image_keeps_the_boot_contract
check_build 'greenboot waits for the first successful Materia sync' greenboot_waits_for_sync
check 'the file server and reader units start from the Materia component' materia_units_start_from_component

# --- the publish trigger (SDLC #1234, T9) ------------------------------------

# The trigger is derived, not trusted: infra/scripts/check/publish-scope.sh reads this
# host's Containerfile and the definitions that build and sign, and fails when
# the caller does not delegate its trigger to classify-push.yml. The edge has no
# extension, so its runtime set is empty. The derivation reads git's
# index, so a fixture copy of the tree -- what the mutation suite builds -- is not
# a checkout it can speak for, and reports a skip instead of a verdict.
publish_scope_check() { "$repo/infra/scripts/check/publish-scope.sh" --host edge --check >/dev/null; }
publish_checkout=$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null || true)
if [[ $publish_checkout == "$repo" ]]; then
  check_build 'the caller delegates the trigger and the boot set still derives' publish_scope_check
else
  note "the caller delegates the trigger and the boot set still derives (no checkout at $repo: the derivation reads git)"
fi

# The invariant the image cannot state, kept visible so the port is not mistaken
# for the whole of the provisioned box's proof.
note 'unattended upgrades are on (runtime: bootc updates the image, T7/T10; nothing in an image to assert)'

# `bootc container lint` is the image's own analysis and only works inside it.
inside_image() { [[ -f /run/.containerenv || -f /.dockerenv ]]; }
if [[ $lint == no ]]; then
  note 'bootc container lint (disabled by --no-lint)'
elif ! command -v bootc >/dev/null 2>&1; then
  note 'bootc container lint (bootc is not installed; it runs inside the built image)'
elif [[ $lint != yes ]] && ! inside_image; then
  note 'bootc container lint (not inside the built image; run `podman run --rm <image> bootc container lint`)'
else
  check 'bootc container lint passes' bootc container lint
fi

printf '\n%d checks, %d failed\n' "$ran" "$failed"
((failed == 0))
