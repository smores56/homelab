#!/bin/sh
# Open SSH on the wired interfaces until the tailnet is enrolled. The zone is
# set on the NetworkManager connection, not on the interface.
set -u

listed=$(nmcli -t -f UUID,TYPE connection show) || exit $?
old_ifs=$IFS
IFS='
'
for line in $listed; do
  IFS=:
  # shellcheck disable=SC2086 # colon-separated fields are the point
  set -- $line
  uuid=${1:-}
  type=${2:-}
  IFS='
'
  if [ "$type" = 802-3-ethernet ] && [ -n "$uuid" ]; then
    nmcli connection modify "$uuid" connection.zone bootstrap || exit $?
  fi
done

devices=$(nmcli -t -f DEVICE,TYPE device status 2>/dev/null || true)
for line in $devices; do
  IFS=:
  # shellcheck disable=SC2086 # colon-separated fields are the point
  set -- $line
  device=${1:-}
  type=${2:-}
  IFS='
'
  if [ "$type" = ethernet ] && [ -n "$device" ]; then
    nmcli device reapply "$device" || true
  fi
done
IFS=$old_ifs

firewall-cmd --reload || exit $?
printf 'access-bootstrap: wired interfaces in the bootstrap zone until enrollment\n'
