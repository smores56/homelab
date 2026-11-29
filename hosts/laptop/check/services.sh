# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# services: the machine services the image ships and the runbook steps that
# grant their access.

# Syncthing is the file plane's second copy. It is a user service, so the unit
# is enabled globally at build time: there is no logged-in user to preset it
# for, and without the symlink the first login would start nothing. The folder
# root and the todo directory are tmpfiles entries so bootc regenerates them
# with the right owner instead of carrying unpacked /var content in the image.
if grep -qE '^ +(.* )?syncthing[ ;]' Containerfile \
    && grep -q 'systemctl --global enable syncthing.service' Containerfile \
    && grep -qxF 'd /var/srv/files 0700 smores smores -' rootfs/usr/lib/tmpfiles.d/smorespro.conf \
    && grep -qxF 'd /var/srv/files/todos 0700 smores smores -' rootfs/usr/lib/tmpfiles.d/smorespro.conf; then
  ok "syncthing is installed, enabled globally, and the file roots are declared"
else
  bad "syncthing is installed, enabled globally, and the file roots are declared"
fi

# The Noctalia Tailnet widget runs the CLI as smores. Tailscale only persists
# the operator preference once a profile exists: an ExecStartPost on
# tailscaled runs before the first login, and the root-run first `tailscale up`
# clears it. The state-file condition is the post-login boundary; the runbook
# passes the same grant on a fresh join.
unit=rootfs/usr/lib/systemd/system/smorespro-tailscale-operator.service
if grep -qx 'Type=oneshot' "$unit" 2>/dev/null \
    && grep -qx 'ExecStart=/usr/bin/tailscale set --operator=smores' "$unit" \
    && grep -qx 'ConditionPathExists=/var/lib/tailscale/tailscaled.state' "$unit" \
    && grep -qx 'After=tailscaled.service' "$unit" \
    && grep -qx 'Wants=tailscaled.service' "$unit" \
    && grep -qx 'WantedBy=multi-user.target' "$unit" \
    && ! grep -qE '^(Restart|PartOf)=' "$unit" \
    && ! grep -rq 'ExecStartPost=.*tailscale set --operator' \
        rootfs/usr/lib/systemd/system/tailscaled.service.d 2>/dev/null \
    && grep -qE '^ +smorespro-tailscale-operator\.service \\$' Containerfile; then
  ok "the Tailscale operator grant is a state-gated oneshot, not a tailscaled hook"
else
  bad "the Tailscale operator grant is a state-gated oneshot, not a tailscaled hook"
fi

# xdg-utils supplies xdg-open for the admin console; xdg-user-dirs supplies
# xdg-user-dir for the Taildrop folder. Relying on Brave's hard dependency
# would drop xdg-utils if Brave ever leaves the image.
if grep -qE '(^|[[:space:]])xdg-user-dirs([[:space:]]|$)' Containerfile \
    && grep -qE '(^|[[:space:]])xdg-utils([[:space:]]|$)' Containerfile; then
  ok "the image declares the Tailnet widget's xdg helpers"
else
  bad "the image declares the Tailnet widget's xdg helpers"
fi

if grep -qF 'sudo tailscale up --operator=smores' "$repo/hosts/laptop/runbook.md" \
    && grep -qF 'sudo tailscale set --operator=smores' "$repo/hosts/laptop/runbook.md"; then
  ok "the runbook grants operator on first join and on an existing host"
else
  bad "the runbook grants operator on first join and on an existing host"
fi
