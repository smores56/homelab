#!/bin/bash
# Static checks for the Tang Pi OS bootstrap and its declarative config files.
set -euo pipefail

PROG=tang-check
UNIT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
CONFIG="$UNIT_DIR/state/config"
BOOTSTRAP="$UNIT_DIR/state/scripts/bootstrap.sh"
failed=0

ok() { printf 'ok   %s\n' "$*"; }
fail() {
  printf 'FAIL %s\n' "$*" >&2
  failed=1
}
check_grep() {
  local pattern=$1 file=$2 label=$3
  if grep -qE -- "$pattern" "$file"; then ok "$label"; else fail "$label"; fi
}
check_absent() {
  local path=$1
  if [ ! -e "$UNIT_DIR/$path" ]; then ok "retired Tang bootc path is absent: $path"; else fail "retired Tang bootc path remains: $path"; fi
}

for retired in image state/ignition state/pins.env state/rootfs state/sysext src/homelab/tang/check.py; do
  check_absent "$retired"
done
for name in nftables.conf homelab-eth0.nmconnection 10-homelab-sshd.conf 20auto-upgrades 50unattended-upgrades tangd.socket.conf; do
  if [ -s "$CONFIG/$name" ]; then ok "config file present: $name"; else fail "config file missing: $name"; fi
done
if [ -x "$BOOTSTRAP" ]; then ok "bootstrap is executable"; else fail "bootstrap is not executable"; fi

check_grep 'policy drop' "$CONFIG/nftables.conf" "nftables defaults to drop"
check_grep 'iifname "lo" accept' "$CONFIG/nftables.conf" "nftables allows loopback"
check_grep 'ct state established,related accept' "$CONFIG/nftables.conf" "nftables allows established connections"
check_grep '10\.0\.0\.125, 10\.0\.0\.135.*tcp dport 80 accept' "$CONFIG/nftables.conf" "Tang 80 is limited to the server and laptop LAN addresses"
check_grep 'iifname "tailscale0" tcp dport 22 accept' "$CONFIG/nftables.conf" "SSH is limited to tailscale0"
check_grep 'method=manual' "$CONFIG/homelab-eth0.nmconnection" "Ethernet is static"
check_grep 'address1=10\.0\.0\.193/24' "$CONFIG/homelab-eth0.nmconnection" "Ethernet carries 10.0.0.193"
check_grep 'PasswordAuthentication no' "$CONFIG/10-homelab-sshd.conf" "sshd is key-only"
check_grep 'label=Debian-Security' "$CONFIG/50unattended-upgrades" "unattended upgrades cover security origins"
check_grep 'Unattended-Upgrade::Automatic-Reboot "false"' "$CONFIG/50unattended-upgrades" "unattended upgrades never auto-reboot"
check_grep 'ListenStream=80' "$CONFIG/tangd.socket.conf" "Tang listens on port 80"
check_grep '^HOSTNAME_VALUE=smorespi$' "$BOOTSTRAP" "hostname is smorespi"
check_grep 'tangd-keygen' "$BOOTSTRAP" "bootstrap uses tangd-keygen"
check_grep 'refusing to overwrite existing Tang keys' "$BOOTSTRAP" "bootstrap refuses key overwrite"
check_grep 'TANG_THUMBPRINT=' "$BOOTSTRAP" "bootstrap prints the thumbprint"
check_grep 'TANG_KEYS_BASE64_BEGIN' "$BOOTSTRAP" "bootstrap prints one base64 key tar"
check_grep 'tailscale up --ssh=false' "$BOOTSTRAP" "Tailscale join is documented manual --ssh=false"
check_grep '/var/lib/tailscale' "$BOOTSTRAP" "Tailscale persisted state is named"

if [ "$failed" -ne 0 ]; then
  exit 1
fi
printf '%s: all static checks passed\n' "$PROG"
