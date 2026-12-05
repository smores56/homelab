#!/usr/bin/env bash
# Record which restart the update window took (SDLC #1334, T2).
#
#   /usr/libexec/update-restart          # ExecStartPre: what this window starts in
#   /usr/libexec/update-restart after    # ExecStartPost: this window finished
#
# A soft reboot keeps the kernel, so the journal's boot id does not change, and the
# unit that asked for the restart is killed before it can report anything: the only
# evidence is what the next window sees. So `before` writes the window's start
# into /var/lib/homelab/update/attempt, `after` marks that attempt finished, and
# the next `before` appends one line to /var/lib/homelab/update/restarts.tsv:
#
#   <timestamp>  none   the previous window finished: it restarted nothing
#   <timestamp>  full   it did not finish and the boot id moved
#   <timestamp>  soft   it did not finish and the soft-reboot count moved instead
#   <timestamp>  none   it did not finish and neither moved (a killed run)
#
# The timestamp is the recorded window's start, not the observation's: it names
# the window whose restart this is. The `after` marker is what keeps a window that
# staged nothing from being charged with a later reboot or a hand-run soft reboot:
# a finished window restarted nothing, so it is `none` however the box moved
# afterwards.
#
# UPDATE_RESTART_STATE, UPDATE_RESTART_BOOT_ID and UPDATE_RESTART_SYSTEMCTL exist
# for the suite: they name the state directory, the file carrying the kernel's
# boot id, and the reader of SoftRebootsCount.
set -euo pipefail

state=${UPDATE_RESTART_STATE:-/var/lib/homelab/update}
boot_id_file=${UPDATE_RESTART_BOOT_ID:-/proc/sys/kernel/random/boot_id}
systemctl_bin=${UPDATE_RESTART_SYSTEMCTL:-systemctl}
mode=${1:-before}

die() {
  printf 'update-restart: %s\n' "$*" >&2
  exit 1
}

case $mode in
  before | after) ;;
  *) die "unknown mode: $mode" ;;
esac

boot_id=$(tr -d '[:space:]' <"$boot_id_file") || die "cannot read $boot_id_file"
[[ $boot_id =~ ^[0-9a-f][0-9a-f-]*$ ]] || die "not a boot id: ${boot_id:-empty}"
soft=$("$systemctl_bin" show -p SoftRebootsCount --value) ||
  die 'cannot read SoftRebootsCount'
[[ $soft =~ ^[0-9]+$ ]] || die "SoftRebootsCount is not a number: $soft"
stamp=$(date -u +%FT%TZ)

mkdir -p -- "$state"
attempt=$state/attempt
log=$state/restarts.tsv

if [[ $mode == after ]]; then
  printf '%s %s %s done\n' "$stamp" "$boot_id" "$soft" >"$attempt"
  exit 0
fi

if [[ -r $attempt ]]; then
  read -r was_stamp was_boot was_soft was_done <"$attempt" || true
  # A torn or corrupt record is dropped, not compared: it is one missing label,
  # where a half-read one would be a wrong one.
  if [[ ${was_stamp:-} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T ]] &&
    [[ ${was_boot:-} =~ ^[0-9a-f][0-9a-f-]*$ ]] &&
    [[ ${was_soft:-} =~ ^[0-9]+$ ]]; then
    if [[ ${was_done:-} == "done" ]]; then
      outcome=none
    elif [[ $was_boot != "$boot_id" ]]; then
      outcome=full
    elif ((soft > was_soft)); then
      outcome=soft
    else
      outcome=none
    fi
    printf '%s\t%s\n' "$was_stamp" "$outcome" >>"$log"
  fi
fi

printf '%s %s %s\n' "$stamp" "$boot_id" "$soft" >"$attempt"
