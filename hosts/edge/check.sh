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
# of at boot on a box whose console is a provider's VNC page.
caddyfile=$root/usr/share/homelab/Caddyfile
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
  grep -qE '^ExecStartPre=/usr/bin/caddy validate --config /usr/share/homelab/Caddyfile' \
    "$caddy_unit" || return 1
  $doctrine || return 0
  # The config is a payload row (SDLC #1244), so the image does not ship the file
  # the unit validates: the build stages this host's payload and parses the file
  # out of that, and the runtime validates it again before caddy loads it.
  grep -qF 'stage.sh --manifest /run/build/payload.abs.tsv' "$containerfile" || return 1
  grep -qF 'caddy validate --config "$config" --adapter caddyfile' "$containerfile"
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
exactly_nine_names() {
  local names
  names=$(grep -E '^[a-z0-9.-]+[[:space:]]*\{' "$caddyfile" |
    sed 's/[[:space:]]*{$//' | sort | tr '\n' ' ')
  [[ $names == 'bootstrap.sammohr.dev keyboards.sammohr.dev mta-sts.sammohr.dev opds.sammohr.dev photos.sammohr.dev recovery.sammohr.dev resume.sammohr.dev sammohr.dev www.sammohr.dev ' ]]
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
  [[ -f $caddyfile ]] || return 1
  [[ ! -e $root/etc/caddy/Caddyfile ]] || return 1
  grep -qF -- '--config /usr/share/homelab/Caddyfile' "$caddy_unit" || return 1
  # Both packaged Exec lines are reset, or the unit validates one file and runs
  # another.
  grep -qE '^ExecStartPre=$' "$caddy_unit" || return 1
  grep -qE '^ExecStart=$' "$caddy_unit" || return 1
  $doctrine || return 0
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
  for unit in caddy firewalld tailscaled firewall-zones \
    firewall-public firewall-tailscale tailscale-up; do
    grep -qF -- "$unit.service" "$containerfile" || return 1
  done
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
  ! grep -qE '^(ProtectSystem|ProtectHome|PrivateTmp|PrivateMounts|PrivateDevices|PrivateUsers|ProtectClock|MountFlags|ReadWritePaths|ProtectKernelTunables|ProtectKernelModules|ProtectControlGroups)=' \
    "$root/usr/lib/systemd/system/recovery.service"
}

# systemd keys are case-sensitive and an unknown one is only a journal line:
# `LimitCore=0` in a unit is silently ignored, so a unit that looks hardened is
# not -- measured on the live edge. The units are held to the spelling systemd
# reads, and the image's own grep names it.
unit_limits_spelled_right() {
  ! grep -qE '^LimitCore=' "$root"/usr/lib/systemd/system/*.service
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
    for path in hosts/edge/Containerfile hosts/edge/rootfs/usr/share/homelab/Caddyfile infra/lib/pins.env; do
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

copyparty_service=$root/usr/lib/systemd/system/copyparty.service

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

# --- the runtime plane (SDLC #1244) -------------------------------------------

# The Caddy runtime is the extension's: its config, the reader and file server
# that serve it, and the program the updater runs after a merge. The image keeps
# the boot contract -- firewalld, the tailnet join, the boot counter, sshd and the
# reader's own program and blob -- and stops shipping these rows with
# infra/lib/sysext/prune-image.sh, so no file is in two planes at once.
payload=$repo/hosts/edge/sysext/payload.tsv
# The two rows that read the table go through the one reader, which lives in the
# checkout; inside the image there is nothing to source and check_build skips
# them.
if $doctrine; then
  # shellcheck source=/dev/null
  source "$repo/infra/lib/shell/payload.bash"
fi

payload_ships_the_caddy_runtime() {
  local row source dest tab=$'\t'
  for row in \
    "hosts/edge/rootfs/usr/lib/systemd/system/copyparty.service${tab}/usr/lib/systemd/system/copyparty.service" \
    "hosts/edge/rootfs/usr/lib/systemd/system/recovery.service${tab}/usr/lib/systemd/system/recovery.service" \
    "hosts/edge/rootfs/usr/share/homelab/Caddyfile${tab}/usr/share/homelab/Caddyfile" \
    "hosts/edge/rootfs/usr/libexec/caddy-apply${tab}/usr/libexec/caddy-apply"; do
    IFS=$tab read -r source dest <<<"$row"
    payload_has_row "$payload" "$source" "$dest" || return 1
  done
}

# The blob is the one file the extension must never carry: the DDI is a public
# release asset, and a secret inside it lands at a /usr path the policy has no
# rule for, merged as usr_t and readable by anything with files_read_usr_files.
# The reader's program and its blob stay in the image with the boot contract, and
# the config is all the extension ships of the recovery plane.
payload_never_carries_the_recovery_blob() {
  # The comment above explains the blob by name; only a row ships it.
  # payload_rows refuses a malformed table, and a refused read is not a clean
  # bill: a row that cannot be parsed fails here instead of reading as "no blob".
  local rows
  rows=$(payload_rows "$payload") || return 1
  ! grep -qF 'recovery.secret' <<<"$rows" &&
    [[ -f $root/usr/share/homelab/recovery.secret ]]
}

# A boot needs firewalld, the tailnet join, the counter and sshd before the
# extension has ever merged; the two units the payload ships cannot be enabled by
# an image that does not ship them, and the prune step is what removes them.
image_keeps_the_boot_contract() {
  local enabled unit
  # The instructions, not the prose: a comment naming a unit enables nothing, and
  # a pipe into `grep -q` would die of SIGPIPE under pipefail once the match is
  # found (the hazard check.sh's own note names).
  enabled=$(grep -vE '^[[:space:]]*#' "$containerfile")
  for unit in caddy firewalld tailscaled tailscale-up firewall-zones \
    boot-counter boot-counter-arm boot-rw; do
    grep -qE "^[[:space:]]+$unit\.service" <<<"$enabled" || return 1
  done
  ! grep -qE "^[[:space:]]+(copyparty|recovery)\.service" <<<"$enabled" ||
    return 1
  grep -qF 'prune-image.sh --manifest /run/build/payload.tsv' "$containerfile"
}

# A wants symlink at the /usr path the merge installs is how a payload unit starts
# on the first boot with no extension as well: the link dangles, systemd skips it,
# and the first merge fills it in.
payload_units_start_from_tmpfiles() {
  local fragment=$root/etc/tmpfiles.d/homelab.conf unit
  for unit in copyparty.service recovery.service; do
    grep -qxF "L /etc/systemd/system/multi-user.target.wants/$unit - - - - /usr/lib/systemd/system/$unit" \
      "$fragment" || return 1
  done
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
    "$root/usr/share/homelab/Caddyfile"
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
    "$root/usr/share/homelab/Caddyfile"
}

# The apex is the one public name with no upstream: its bytes are the extension's,
# served from the directory the payload rows install. The three headers are the
# values the retired personal-site image's Caddyfile carried.
personal_site_serves() {
  local block served file rel site=hosts/edge/personal-site
  block=$(personal_site_block) || return 1
  [[ -n $block ]] || return 1
  served=$(sed -nE 's#^[[:space:]]*root \* (/[^[:space:]]+)[[:space:]]*$#\1#p' <<<"$block")
  [[ $served == /usr/share/personal-site ]] || return 1
  grep -qE '^[[:space:]]*file_server$' <<<"$block" || return 1
  grep -qF 'Content-Security-Policy "default-src '\''self'\''; img-src '\''self'\'' data:; style-src '\''self'\''; base-uri '\''none'\''; form-action '\''none'\''; frame-ancestors '\''none'\''"' <<<"$block" || return 1
  grep -qF 'Referrer-Policy "strict-origin-when-cross-origin"' <<<"$block" || return 1
  grep -qF 'X-Content-Type-Options "nosniff"' <<<"$block" || return 1
  ! grep -qF 'reverse_proxy' <<<"$block" || return 1
  # The served directory is the extension's, so every byte under it is a payload
  # row at the path Caddy reads. A root the manifest does not back would serve an
  # empty page on a box whose image no longer carries the site.
  $doctrine || return 0
  # Those rows sit outside rootfs/, and stage.sh resolves them against /run/build,
  # so the build must copy this tree in beside the rootfs. Without it the build
  # fails at "missing source" before the payload ever reaches an image.
  grep -qF "COPY $site/ /run/build/site/" "$containerfile" || return 1
  while IFS= read -r file; do
    rel=${file#"$repo/$site/"}
    payload_has_row "$payload" "$site/$rel" "$served/$rel" || return 1
  done < <(find "$repo/$site" -type f)
}

resume_redirect() {
  local block
  block=$(awk '/^resume\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$root/usr/share/homelab/Caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'header X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qE '^[[:space:]]*redir https://github\.com/smores56/resume/releases/latest/download/samuel-mohr-resume\.pdf 302$' <<<"$block"
}

keyboards_redirect() {
  local block
  block=$(awk '/^keyboards\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$root/usr/share/homelab/Caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'header X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qE '^[[:space:]]*redir https://github\.com/smores56/keyboards 301$' <<<"$block"
}

www_redirect() {
  local block
  block=$(awk '/^www\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$root/usr/share/homelab/Caddyfile") || return 1
  [[ -n $block ]] || return 1
  grep -qF 'header X-Robots-Tag noindex' <<<"$block" || return 1
  grep -qE '^[[:space:]]*redir https://sammohr\.dev\{uri\} 301$' <<<"$block"
}

mta_sts_block() {
  awk '/^mta-sts\.sammohr\.dev \{/ { f = 1 } f { print } f && /^\}/ { exit }' \
    "$root/usr/share/homelab/Caddyfile"
}

# The heredoc's body, from its first line to the marker: the marker line is where
# a status token would sit, and `POLICY 500` leaves every keyword in place.
mta_sts_document() {
  awk '/^[[:space:]]*respond \/\.well-known\/mta-sts\.txt <<POLICY$/ { f = 1; next }
       f && /^POLICY$/ { exit }
       f { print }' "$root/usr/share/homelab/Caddyfile"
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
    "$root/usr/share/homelab/Caddyfile"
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
  local file=$root/usr/share/homelab/Caddyfile
  [ "$(grep -c '^[[:space:]]*tls {' "$file")" -eq 9 ] || return 1
  [ "$(grep -c '^[[:space:]]*key_type p384$' "$file")" -eq 9 ] || return 1
  [ "$(grep -c '^[[:space:]]*protocols tls1\.2 tls1\.3$' "$file")" -eq 9 ]
}

check 'the Caddyfile validates at build and before every start' caddyfile_validated
check 'every public name requests a P-384 certificate' pq_certificates
check 'Caddy serves photos.sammohr.dev' serves photos.sammohr.dev
check 'Caddy serves opds.sammohr.dev' serves opds.sammohr.dev
check 'Caddy serves recovery.sammohr.dev' serves recovery.sammohr.dev
check 'Caddy serves bootstrap.sammohr.dev' serves bootstrap.sammohr.dev
check 'the bootstrap name redirects to the user bootstrap script' bootstrap_redirect
check 'Caddy serves mta-sts.sammohr.dev' serves mta-sts.sammohr.dev
check 'Caddy serves sammohr.dev' serves sammohr.dev
check 'the apex serves the personal-site bytes' personal_site_serves
check 'Caddy serves resume.sammohr.dev' serves resume.sammohr.dev
check 'the resume name redirects to the release asset' resume_redirect
check 'Caddy serves keyboards.sammohr.dev' serves keyboards.sammohr.dev
check 'the keyboards name redirects to the repository' keyboards_redirect
check 'Caddy serves www.sammohr.dev' serves www.sammohr.dev
check 'the www name redirects to the apex, path preserved' www_redirect
check 'the recovery blob is present and is ciphertext only' recovery_blob
check 'Caddy proxies Immich to the Service upstream' proxies '{$IMMICH_UPSTREAM}'
check 'Caddy proxies OPDShelf to the Service upstream' proxies '{$OPDS_UPSTREAM}'
check 'Caddy serves the recovery view from the local file server' local_recovery
check 'the copyparty unit serves the view read-only from loopback' copyparty_unit
check_build 'the build proves the shipped copyparty serves the view' copyparty_smoke_at_build
check_build 'the Containerfile RUN chains are intact' run_chains_intact
check 'the core limit is spelled the way systemd reads it' unit_limits_spelled_right
check 'the reader mounts the view where the file server can see it' reader_mounts_on_the_host
check 'Caddy never answers the HTTP-01 challenge' http01_never_answered
check 'Caddy has no admin API' admin_off
check 'the MTA-STS name serves the edge policy and nothing else' mta_sts_policy
check 'Caddy serves exactly the nine public names' exactly_nine_names
check 'no site proxies 443' no_site_proxies_443
check 'no site answers plain HTTP' no_plain_http_site
check 'Caddy never binds port 80' no_port_80
check "the Caddy environment file is the operator's, at /etc/caddy/site.env" operator_env_file
check 'the Caddyfile ships outside /etc' caddyfile_outside_etc
check 'the default firewalld zone is drop' default_zone_drop
check 'the public zone carries no service' public_zone_carries_no_service
check '443 is the only public service' public_zone_ports_are_the_reviewed_two
check '41641/udp is open for a direct WireGuard path' direct_wireguard_open
check '22 is never accepted from a public interface' no_public_ssh
check 'the tailnet interface is the only interface accepted' tailnet_is_the_only_interface
check 'the public zone accepts ICMP echo, by block inversion' public_zone_accepts_icmp_echo
check_build 'the shipped zones are parsed by firewalld at build' zones_parse_at_build
check 'sshd refuses passwords' sshd_refuses_passwords
check 'sshd refuses a root password login' sshd_refuses_a_root_password
check 'every unit the edge needs is enabled' units_enabled
check_build 'no secret, key or operator file is in the image' no_secret_in_the_image
check_build 'the base is a stream tag and the build records its digest' base_is_a_stream_tag
check_build 'a pull_request workflow runs this checker on the edge tree' pull_request_runs_this_checker
check 'the daily image update ships' image_update_ships
check_build 'every path the units name is created before boot' unit_paths_check
# A boot with no network still needs the Caddy runtime: the reader, the file
# server and the config all ride the extension, so the image carries this host's
# payload signed and a local build stages nothing. The shared build signs it
# before the image (publish-bootc.yml), and the boot path installs it before the
# units that read the plane start.
# The extension's release is the release image's tag, not a host fact (SDLC
# #1389): every caller passes the image its payload came from, and systemd's
# silent log_debug mismatch has nothing left to disagree with.
sysext_release_derived() {
  grep -qF -- '--release-image' infra/lib/sysext/build.sh || return 1
  # shellcheck disable=SC2016 # the literal $host is build.sh's own parameter
  grep -qF 'extension-release.$host' infra/lib/sysext/build.sh || return 1
  ! grep -rqF 'SYSEXT_VERSION_ID' infra/lib/hosts.d || return 1
  grep -qF -- '--release-image "$RELEASE"' .github/workflows/publish-sysext.yml || return 1
  grep -qF -- '--release-image "$RELEASE"' .github/workflows/publish-bootc.yml
}

signed_baseline_at_build() {
  grep -qxF 'COPY build/baseline/ /run/build/baseline/' "$containerfile" || return 1
  grep -qF 'if [ -s /run/build/baseline/edge.sysext.raw ]' "$containerfile" || return 1
  grep -qF 'install -D -m 0644 /run/build/baseline/edge.sysext.raw /usr/share/sysext-baseline.raw' \
    "$containerfile" || return 1
  grep -qF "inputs.image == 'edge'" "$publish_workflow" || return 1
  grep -qF 'infra/lib/sysext/baseline.sh --host "$IMAGE"' "$publish_workflow"
}

check_build 'the extension ships the Caddy runtime' payload_ships_the_caddy_runtime
check_build 'the image ships the baseline CI signs for it' signed_baseline_at_build
check_build 'the extension release is derived from the payload release image' \
  sysext_release_derived
check_build 'the extension never ships the recovery blob' payload_never_carries_the_recovery_blob
check_build 'the image keeps the boot contract and drops what the extension ships' \
  image_keeps_the_boot_contract
check 'the file server and the reader start from the wants symlinks' \
  payload_units_start_from_tmpfiles

# --- the publish trigger (SDLC #1234, T9) ------------------------------------

# The trigger is derived, not trusted: infra/scripts/check/publish-scope.sh reads this
# host's Containerfile, the payload table that prunes rows back out and the
# definitions that build and sign, and fails when the caller does not delegate
# its trigger to classify-push.yml. The derivation reads git's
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
