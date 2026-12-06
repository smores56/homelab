#!/bin/sh
# The data plane's half of "this host works", for greenboot (SDLC #1378, T3).
#
# This is a wanted.d check, not a required one: greenboot runs it and logs a
# failure, but it does not spend the boot counter on it. A LUKS or pool fault is
# not the deployment's and a rollback cannot fix it; a red required check here
# would reboot a sick host until the counter ran out. The page is
# data-health.timer's job (hosts/server/scripts/data-health.sh), which probes the
# same set on a clock.
set -u

fail() {
  printf 'data: %s\n' "$*" >&2
  exit 1
}

health=$(zpool list -H -o health tank 2>/dev/null) || health=''
[ "$health" = ONLINE ] || fail "zpool tank is ${health:-unreadable}"

cryptsetup status data >/dev/null 2>&1 || fail 'LUKS mapper data is not active'

for unit in \
  sops-decrypt.service \
  crypttab-fix.service \
  data-init.service \
  zpool.service \
  'zfs-ready@state-apps.service' \
  quadlet-secrets.service; do
  systemctl is-active --quiet "$unit" || fail "$unit is not active"
done
