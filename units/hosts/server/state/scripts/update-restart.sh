#!/bin/sh
# Record which restart the update window took: before writes the window start
# and labels the previous window from the boot id and soft-reboot count; after
# marks the current window finished so a later reboot is not charged to it.
set -u

PROG=update-restart
state=${UPDATE_RESTART_STATE:-/var/lib/homelab/update}
boot_id_file=${UPDATE_RESTART_BOOT_ID:-/proc/sys/kernel/random/boot_id}
systemctl_bin=${UPDATE_RESTART_SYSTEMCTL:-systemctl}
mode=${1:-before}

die() {
  printf '%s: %s\n' "$PROG" "$*" >&2
  exit 1
}

case $mode in
  before | after) ;;
  *) die "unknown mode: $mode" ;;
esac

if [ ! -r "$boot_id_file" ]; then
  die "cannot read $boot_id_file"
fi
boot_id=$(tr -d '[:space:]' <"$boot_id_file" 2>/dev/null) || die "cannot read $boot_id_file"
case $boot_id in
  '' | *[!0-9a-f-]*) die "not a boot id: ${boot_id:-empty}" ;;
esac
case $boot_id in
  [0-9a-f]*) ;;
  *) die "not a boot id: ${boot_id:-empty}" ;;
esac

if ! soft=$("$systemctl_bin" show -p SoftRebootsCount --value 2>/dev/null); then
  die "cannot read SoftRebootsCount"
fi
case $soft in
  '' | *[!0-9]*) die "SoftRebootsCount is not a number: $soft" ;;
esac
stamp=$(date -u +%Y-%m-%dT%H:%M:%SZ)

if ! mkdir -p "$state" 2>/dev/null; then
  printf '%s: cannot create %s\n' "$PROG" "$state" >&2
  exit 1
fi
attempt="$state/attempt"
log="$state/restarts.tsv"

if [ "$mode" = after ]; then
  printf '%s %s %s done\n' "$stamp" "$boot_id" "$soft" >"$attempt" || exit 1
  exit 0
fi

if [ -f "$attempt" ]; then
  first=""
  IFS= read -r first <"$attempt" || first=""
  # Fields: stamp boot-id soft-count done
  set -f
  # shellcheck disable=SC2086
  set -- $first
  set +f
  was_stamp=${1:-}
  was_boot=${2:-}
  was_soft=${3:-}
  was_done=${4:-}
  if [ "${#was_stamp}" -ge 11 ] &&
    expr "$was_stamp" : '^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T' >/dev/null &&
    expr "$was_boot" : '^[0-9a-f][0-9a-f-]*$' >/dev/null &&
    expr "$was_soft" : '^[0-9][0-9]*$' >/dev/null; then
    if [ "$was_done" = "done" ]; then
      outcome=none
    elif [ "$was_boot" != "$boot_id" ]; then
      outcome=full
    elif [ "$soft" -gt "$was_soft" ] 2>/dev/null; then
      outcome=soft
    else
      outcome=none
    fi
    printf '%s\t%s\n' "$was_stamp" "$outcome" >>"$log" || exit 1
  fi
fi

printf '%s %s %s\n' "$stamp" "$boot_id" "$soft" >"$attempt" || exit 1
