#!/usr/bin/env bash
# Converge the host's SELinux policy store to the image's, writing only a piece
# that is missing. The image installs the local `homelab` module at priority 400
# and the two Caddy port labels at build time (SDLC #1374), so a healthy boot
# reads the store and exits without a write: the booted /etc/selinux keeps the
# image default's bytes under /usr/etc, the pair bootc compares at staging
# before it calls a deployment soft-reboot capable. The finalizer's relink moves
# only the mtime.
#
#   selinux-policy-converge module
#   selinux-policy-converge ports
#
# A repair is the exceptional path. It writes the missing piece, reloads the
# policy before the container that needs it starts, and logs why, so a recurrence
# names the image defect instead of hiding in a silent rewrite every boot.
set -euo pipefail

module_cil=/usr/share/selinux/homelab/homelab.cil
proxy_ports=(8385 8384)

usage() {
  echo "usage: selinux-policy-converge module|ports" >&2
  exit 2
}

# One store read per run, parsed once: `semodule -lfull` is the only thing a
# converged host does here.
converge_module() {
  local listing priority name rest
  local -a homelab_priorities=() map_priorities=()
  local at_400=0 changed=0

  listing=$(semodule -lfull)
  while read -r priority name rest; do
    case $name in
      homelab) homelab_priorities+=("$priority") ;;
      agent-nvidia-map) map_priorities+=("$priority") ;;
    esac
  done <<<"$listing"

  for priority in "${homelab_priorities[@]}"; do
    if [[ $priority == 400 ]]; then
      at_400=1
      continue
    fi
    echo "selinux-policy-converge: removing homelab at priority $priority" >&2
    semodule -X "$priority" -r homelab
    changed=1
  done

  # agent-nvidia-map carries the same allow rule as homelab and is retired; a
  # host that booted the previous image still has it at some priority.
  for priority in "${map_priorities[@]}"; do
    echo "selinux-policy-converge: removing obsolete agent-nvidia-map at priority $priority" >&2
    semodule -X "$priority" -r agent-nvidia-map
    changed=1
  done

  if [[ $at_400 == 0 ]]; then
    echo "selinux-policy-converge: installing homelab at priority 400" >&2
    semodule -X 400 -i "$module_cil"
    changed=1
  fi

  # Only a repair refreshes: a no-op --refresh is a write, and the point of this
  # helper is that a converged boot performs none.
  if ((changed)); then
    semodule --refresh
  fi
}

converge_ports() {
  local listing port
  local -a missing=()

  listing=$(semanage port -l)
  for port in "${proxy_ports[@]}"; do
    if ! awk -v port="$port" '
      $1 == "http_port_t" && $2 == "tcp" {
        for (i = 3; i <= NF; i++) {
          found_port = $i
          gsub(/,/, "", found_port)
          if (found_port == port) found = 1
        }
      }
      END { exit !found }
    ' <<<"$listing"; then
      missing+=("$port")
    fi
  done

  for port in "${missing[@]}"; do
    echo "selinux-policy-converge: labelling tcp/$port http_port_t" >&2
    # `-a` fails once the port is defined and `-m` fails until it is, so the pair
    # is the idempotent form; the commit reloads the policy by itself.
    semanage port -a -t http_port_t -p tcp "$port" ||
      semanage port -m -t http_port_t -p tcp "$port"
  done
}

case ${1:-} in
  module) converge_module ;;
  ports) converge_ports ;;
  *) usage ;;
esac
