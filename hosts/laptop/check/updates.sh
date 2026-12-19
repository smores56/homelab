# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# updates: stage-only bootc updates and the session reminder that announces one.

# The laptop never reboots itself: the rendered image-update.service runs the
# plain `bootc upgrade`, so a run stages a deployment and returns, and
# ostree-finalize-staged applies it at a shutdown a person asked for, relinking
# the SELinux policy store as it does -- a moved policy.35 mtime after that
# shutdown is expected, not a local write. A user unit tells that person it is
# waiting. The live half -- `systemctl list-timers` naming
# image-update.timer, `rpm-ostree status` showing a staged deployment, the
# notification in a fresh session -- is a publish and a reboot, and is written
# down in runbook.md.

# The update path is this repository's, not the base's. The unit is rendered from
# units/platform/state/systemd/units/image-update.service.in, so the tree cannot read it: what
# the tree states is this host's facts, the build assertion that the render
# carries them, and the mask that keeps the vendor updater out of the way. The
# vendor timer is `bootc upgrade --apply` an hour after boot and every 8h with
# jitter, which is a laptop rebooting mid-session into the disk's FIDO2 prompt.
facts=$repo/units/platform/state/hosts.d/laptop.env
if grep -qxF 'PLANE_UPGRADE_ARGS=""' "$facts" &&
  grep -qxF 'PLANE_ONCALENDAR="daily"' "$facts" &&
  grep -qxF 'PLANE_TIMER_PERSISTENT=true' "$facts" &&
  grep -qE '^ +image-update\.timer \\$' Containerfile &&
  grep -qF 'systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer' Containerfile &&
  grep -qF "grep -qxF 'ExecStart=/usr/bin/bootc upgrade' /usr/lib/systemd/system/image-update.service" Containerfile &&
  grep -qF 'test -e /etc/systemd/system/timers.target.wants/image-update.timer' Containerfile &&
  grep -qF 'test -L /etc/systemd/system/bootc-fetch-apply-updates.timer' Containerfile &&
  [[ ! -e rootfs/usr/lib/systemd/system/bootc-fetch-apply-updates.service.d &&
    ! -e rootfs/usr/lib/systemd/system/bootc-fetch-apply-updates.timer.d ]]; then
  ok "the daily window is this host's fact, its render stages, and the vendor updater is masked"
else
  bad "the daily window is this host's fact, its render stages, and the vendor updater is masked" \
    "the enabled timer, the rendered ExecStart and the vendor mask are the update path; one of them is gone"
fi

reminder_unit=rootfs/usr/lib/systemd/user/bootc-update-reminder.service
reminder_script=rootfs/usr/libexec/bootc-update-reminder
if grep -qx 'Type=oneshot' "$reminder_unit" 2>/dev/null &&
  grep -qx 'ExecStart=/usr/libexec/bootc-update-reminder' "$reminder_unit" &&
  grep -q 'Description=.*image-update' "$reminder_unit" &&
  grep -qx 'WantedBy=default.target' "$reminder_unit" &&
  [[ -x $reminder_script ]] &&
  grep -qE '^ +systemctl --global enable bootc-update-reminder\.service;' Containerfile &&
  grep -qE '^ +(.* )?libnotify[ ;]' Containerfile &&
  grep -q 'test -x /usr/bin/notify-send' Containerfile; then
  ok "the reminder names the unit that stages, and is a user unit enabled globally"
else
  bad "the reminder names the unit that stages, and is a user unit enabled globally" \
    "a per-user preset cannot work: a bootc build has no logged-in user, and greetd's autologin session has no login shell for /etc/profile.d"
fi

# The marker is the prompt's interface, so it has to be derived on every run
# rather than trusted: a file left behind by the session that staged the update
# would have the prompt ask for a reboot that no longer applies.
status_line=$(grep -n 'rpm-ostree status' "$reminder_script" 2>/dev/null | head -n1 | cut -d: -f1)
# shellcheck disable=SC2016 # the literal "$marker" is what the script reads
marker_read=$(grep -n '"$marker"' "$reminder_script" 2>/dev/null | head -n1 | cut -d: -f1)
other_writers=$(grep -rlF 'bootc-update-pending' rootfs 2>/dev/null | grep -vx "$reminder_script")
if [[ -n $status_line && -n $marker_read ]] && ((status_line < marker_read)) &&
  grep -qF 'rpm-ostree status --json' "$reminder_script" &&
  grep -q 'notify-send --app-name=bootc' "$reminder_script" &&
  [[ -z $other_writers ]]; then
  ok "the marker is read from rpm-ostree every session, and only the reminder writes it"
else
  bad "the marker is read from rpm-ostree every session, and only the reminder writes it" \
    "status=${status_line:-none} marker=${marker_read:-none} other writers=${other_writers:-none}"
fi

# shellcheck disable=SC2088 # a literal ~ in prose is the path a prompt opens
if grep -qF '~/.local/state/bootc-update-pending' "$repo/hosts/laptop/runbook.md" &&
  grep -qF '~/.local/state/bootc-update-pending' README.md; then
  ok "the docs name the marker path the reminder writes"
else
  bad "the docs name the marker path the reminder writes"
fi
