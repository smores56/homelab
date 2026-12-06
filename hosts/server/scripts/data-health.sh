#!/usr/bin/env bash
# Probe the data plane on a clock and page when it is not serving.
#
# The required greenboot verdict names only image-owned units, so the data units
# (pool, LUKS, the decrypted secrets) no longer spend the boot counter: a data
# fault that rolled the image back would boot into the same fault. This timer is
# the compensating control: one page naming what is wrong, once per run, while
# the host stays up and recoverable.
set -uo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
_smolib=$self_dir/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"
_notify=$self_dir/notify.sh
[[ -r $_notify ]] || _notify=/usr/libexec/lib/notify.sh
# shellcheck source=/dev/null
source "$_notify"

# The check name is literal so the declaration checker can see the call site.
problems=()

health=$(zpool list -H -o health tank 2>/dev/null) || health=''
[[ $health == ONLINE ]] || problems+=("zpool tank is ${health:-unreadable}")

cryptsetup status data >/dev/null 2>&1 || problems+=("LUKS mapper data is not active")

for unit in \
  sops-decrypt.service \
  crypttab-fix.service \
  data-init.service \
  zpool.service \
  zfs-ready@state-apps.service \
  quadlet-secrets.service; do
  systemctl is-active --quiet "$unit" || problems+=("$unit is not active")
done

if ((${#problems[@]})); then
  printf 'data-health: %s\n' "${problems[@]}" >&2
  body=$(mktemp) || body=''
  if [[ -n $body ]]; then
    printf '%s\n' "${problems[@]}" >"$body"
    notify_ping smortress-data fail --body "$body"
    rm -f -- "$body"
  else
    notify_ping smortress-data fail
  fi
  exit 1
fi

notify_ping smortress-data success
