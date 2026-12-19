# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# services: the machine services the image ships and the runbook steps that
# grant their access.

# Syncthing is the file plane's second copy. It is a user service, so the unit
# is enabled globally at build time: there is no logged-in user to preset it
# for, and without the symlink the first login would start nothing. The folder
# lives in the owner's ~/Sync, which dotfiles creates; the image declares no
# /var/srv/files, since nothing here writes a $HOME path or a share in its place.
if grep -qE '^ +(.* )?syncthing[ ;]' Containerfile &&
  grep -q 'systemctl --global enable syncthing.service' Containerfile &&
  ! grep -q '/var/srv/files' rootfs/usr/lib/tmpfiles.d/homelab.conf; then
  ok "syncthing is installed and enabled globally, and the image declares no file root"
else
  bad "syncthing is installed and enabled globally, and the image declares no file root"
fi

# The zone is the image's, not the base's: firewalld reads /etc and /etc is never
# overlaid, so the tree ships the zone and a unit installs it before firewalld
# starts. Syncthing needs 22000 on the LAN -- a peer that cannot dial in leaves
# both ends relaying, and outbound-only dials look healthy while it happens --
# while the tailnet stays Tailscale's: netfilter-mode=on means its own rules
# accept tailscale0, gated by the tailnet ACL, so no zone may bind that
# interface.
zone=rootfs/usr/share/homelab/firewalld/zones/public.xml
unit=$repo/units/platform/state/systemd/units/firewall-zones.service.in
if grep -qF '<port port="22000" protocol="tcp"/>' "$zone" &&
  grep -qF '<port port="22000" protocol="udp"/>' "$zone" &&
  grep -qF '<service name="ssh"/>' "$zone" &&
  grep -qF '<service name="mdns"/>' "$zone" &&
  grep -qF '<service name="dhcpv6-client"/>' "$zone"; then
  ok "the laptop's public zone opens Syncthing's port and keeps the base's services"
else
  bad "the laptop's public zone opens Syncthing's port and keeps the base's services"
fi
if grep -qF 'install -D -m 0644 /usr/share/homelab/firewalld/zones/public.xml /etc/firewalld/zones/public.xml' \
  rootfs/usr/libexec/firewall-zones &&
  grep -qxF 'Before=firewalld.service' "$unit" &&
  grep -qxF 'WantedBy=firewalld.service' "$unit" &&
  grep -qxF 'ExecStart=/usr/libexec/firewall-zones' "$unit" &&
  grep -qF 'units/platform/state/systemd/units/firewall-zones.service.in' Containerfile &&
  grep -qF 'firewall-zones.service' Containerfile; then
  ok "the zone is installed before firewalld starts, and the image enables that unit"
else
  bad "the zone is installed before firewalld starts, and the image enables that unit"
fi
if grep -rqF 'interface name="tailscale0"' rootfs/usr/share/homelab/firewalld/ 2>/dev/null; then
  bad "no shipped zone binds tailscale0, which Tailscale's own rules own"
else
  ok "no shipped zone binds tailscale0, which Tailscale's own rules own"
fi

# The Noctalia Tailnet widget runs the CLI as smores. Tailscale only persists
# the operator preference once a profile exists: an ExecStartPost on
# tailscaled runs before the first login, and the root-run first `tailscale up`
# clears it. The state-file condition is the post-login boundary; the runbook
# passes the same grant on a fresh join.
unit=rootfs/usr/lib/systemd/system/tailscale-operator.service
if grep -qx 'Type=oneshot' "$unit" 2>/dev/null &&
  grep -qx 'ExecStart=/usr/bin/tailscale set --operator=smores' "$unit" &&
  grep -qx 'ConditionPathExists=/var/lib/tailscale/tailscaled.state' "$unit" &&
  grep -qx 'After=tailscaled.service' "$unit" &&
  grep -qx 'Wants=tailscaled.service' "$unit" &&
  grep -qx 'WantedBy=multi-user.target' "$unit" &&
  ! grep -qE '^(Restart|PartOf)=' "$unit" &&
  ! grep -rq 'ExecStartPost=.*tailscale set --operator' \
    rootfs/usr/lib/systemd/system/tailscaled.service.d 2>/dev/null &&
  grep -qE '^ +tailscale-operator.service \\$' Containerfile; then
  ok "the Tailscale operator grant is a state-gated oneshot, not a tailscaled hook"
else
  bad "the Tailscale operator grant is a state-gated oneshot, not a tailscaled hook"
fi

# xdg-utils supplies xdg-open for the admin console; xdg-user-dirs supplies
# xdg-user-dir for the Taildrop folder. Declared explicitly: no browser in the
# image pulls them in as a dependency.
if grep -qE '(^|[[:space:]])xdg-user-dirs([[:space:]]|$)' Containerfile &&
  grep -qE '(^|[[:space:]])xdg-utils([[:space:]]|$)' Containerfile; then
  ok "the image declares the Tailnet widget's xdg helpers"
else
  bad "the image declares the Tailnet widget's xdg helpers"
fi

if grep -qF 'sudo tailscale up --operator=smores' "$repo/hosts/laptop/runbook.md" &&
  grep -qF 'sudo tailscale set --operator=smores' "$repo/hosts/laptop/runbook.md"; then
  ok "the runbook grants operator on first join and on an existing host"
else
  bad "the runbook grants operator on first join and on an existing host"
fi
