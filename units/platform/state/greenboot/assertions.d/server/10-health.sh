# shellcheck shell=bash
# shellcheck disable=SC2034
# What "this host works" means on smortress, for greenboot (SDLC #939).
#
# The check that runs this file is units/platform/state/greenboot/required.d/10-health.sh; the
# image installs it as /etc/greenboot/assertions.d/10-health.sh. Everything that
# differs between hosts is here — the name the verdict carries, the budget, and
# what is probed — so the shared check has no host in it.
#
# "Serving" is the list greenboot's check reads:
# /usr/share/homelab/greenboot-units.txt names the image-owned units a healthy
# host keeps active; the pool and the data units are wanted.d's and the
# smortress-data timer's, not the boot counter's. deploy-units.txt is the deploy ordering and wait list and
# also names the data units, which must not spend the boot counter: a rollback
# cannot fix a LUKS or pool fault. The data half is
# units/platform/state/greenboot/check/wanted.d/10-data.sh and data-health.timer.
check_name=10-server-health
# The 300 s budget is the one the old post-boot check used for the same wait, and
# the greenboot-healthcheck drop-in raises the unit's timeout to cover it
# (units/hosts/server/state/systemd/greenboot-healthcheck.service.d/10-timeout.conf).
budget=${GREENBOOT_SERVER_BUDGET:-300}
units_file=${GREENBOOT_UNITS_FILE:-/usr/share/homelab/greenboot-units.txt}

assertions() {
  # The pool is not judged here. A pool fault is a data fault: it cannot be
  # fixed by rolling the image back, so the boot counter must not spend on it.
  # units/platform/state/greenboot/check/wanted.d/10-data.sh asserts it (logged, non-fatal) and
  # data-health.timer pages it. The image half is what this check waits for.
  if [[ ! -r $units_file ]]; then
    report units "$units_file is missing or unreadable"
    return
  fi

  mapfile -t pending < <(grep -vE '^[[:space:]]*(#|$)' "$units_file")
  # The first pass always runs: a budget of zero means "do not wait", not "do
  # not look", and a loop that skipped the check would pass a host that is not
  # serving.
  while :; do
    still=()
    for unit in "${pending[@]}"; do
      systemctl is-active --quiet "$unit" || still+=("$unit")
    done
    pending=(${still[@]+"${still[@]}"})
    ((${#pending[@]})) || return
    expired && break
    wait_step
  done

  for unit in "${pending[@]}"; do
    report "$unit" "not active"
  done
}
