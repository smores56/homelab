#!/usr/bin/env bash
# Record which restart the update window took (SDLC #1334, T2).
#
#   /usr/libexec/update-restart      # platform-update runs it before bootc stages
#
# A soft reboot keeps the kernel, so the journal's boot id does not change, and the
# unit that asked for the restart is killed before it can report anything: the only
# evidence is what the next run sees. So this records the boot it is running in
# before the update, and the next run compares and appends one line to
# /var/lib/homelab/update/restarts.tsv:
#
#   <date>  soft   the same boot, one more soft reboot
#   <date>  full   a different boot
#   <date>  none   the same boot and the same count: nothing restarted
#
# The date is the recorded run's: it names the window whose restart this is, not
# the observation's. A window that rebooted therefore answers one window later,
# which the report's window covers; a restart nobody recorded stays `unknown`
# there rather than being guessed.
#
# UPDATE_RESTART_STATE, UPDATE_RESTART_BOOT_ID and UPDATE_RESTART_SYSTEMCTL exist
# for the suite: they name the state directory, the file carrying the kernel's
# boot id, and the reader of SoftRebootsCount.
set -euo pipefail

state=${UPDATE_RESTART_STATE:-/var/lib/homelab/update}
boot_id_file=${UPDATE_RESTART_BOOT_ID:-/proc/sys/kernel/random/boot_id}
systemctl_bin=${UPDATE_RESTART_SYSTEMCTL:-systemctl}

die() {
  printf 'update-restart: %s\n' "$*" >&2
  exit 1
}

boot_id=$(tr -d '[:space:]' <"$boot_id_file") || die "cannot read $boot_id_file"
[[ -n $boot_id ]] || die "empty boot id in $boot_id_file"
soft=$("$systemctl_bin" show -p SoftRebootsCount --value) ||
  die 'cannot read SoftRebootsCount'
[[ $soft =~ ^[0-9]+$ ]] || die "SoftRebootsCount is not a number: $soft"
today=$(date -u +%F)

mkdir -p -- "$state"
attempt=$state/attempt
log=$state/restarts.tsv

if [[ -r $attempt ]]; then
  read -r was_date was_boot was_soft <"$attempt" || true
  if [[ -n ${was_date:-} && -n ${was_boot:-} && -n ${was_soft:-} ]]; then
    if [[ $was_boot != "$boot_id" ]]; then
      outcome=full
    elif ((soft > was_soft)); then
      outcome=soft
    else
      outcome=none
    fi
    printf '%s\t%s\n' "$was_date" "$outcome" >>"$log"
  fi
fi

printf '%s %s %s\n' "$today" "$boot_id" "$soft" >"$attempt"
