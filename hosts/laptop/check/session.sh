# shellcheck shell=bash
# shellcheck disable=SC2154  # repo, host and publish_workflow come from hosts/laptop/check.sh
# --- session (the fallback niri config, the image's apps) ----------------------

if grep -q 'spawn-at-startup "noctalia"' rootfs/etc/niri/config.kdl 2>/dev/null; then
  ok "the fallback niri config starts Noctalia"
else
  bad "the fallback niri config starts Noctalia"
fi

if grep -q 'spawn "kitty"' rootfs/etc/niri/config.kdl 2>/dev/null \
    && grep -q 'spawn "brave-origin"' rootfs/etc/niri/config.kdl \
    && grep -q 'spawn "dolphin"' rootfs/etc/niri/config.kdl \
    && ! grep -q 'wezterm' rootfs/etc/niri/config.kdl; then
  ok "the fallback session opens the image's apps"
else
  bad "the fallback session opens the image's apps"
fi

if grep -q 'install brave-origin' Containerfile \
    && grep -q 'gpgcheck=1' Containerfile \
    && grep -q "sed -i 's/^enabled=1\$/enabled=0/'" Containerfile \
    && grep -qE ' dolphin ImageMagick jq' Containerfile; then
  ok "Brave Origin comes from the vendor repo, disabled after install"
else
  bad "Brave Origin must come from the vendor repo, disabled after install"
fi

if ! grep -qE 'tuned-ppd|playerctl|brightnessctl|grim|slurp|wl-clipboard|gvfs-mtp|iwlwifi-mvm-firmware|rsync|alsa-utils|foot|tuigreet' Containerfile; then
  ok "no package the session never calls"
else
  bad "no package the session never calls"
fi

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
unit=rootfs/usr/lib/systemd/system/tailscale-operator.service
if grep -qx 'Type=oneshot' "$unit" 2>/dev/null \
    && grep -qx 'ExecStart=/usr/bin/tailscale set --operator=smores' "$unit" \
    && grep -qx 'ConditionPathExists=/var/lib/tailscale/tailscaled.state' "$unit" \
    && grep -qx 'After=tailscaled.service' "$unit" \
    && grep -qx 'Wants=tailscaled.service' "$unit" \
    && grep -qx 'WantedBy=multi-user.target' "$unit" \
    && ! grep -qE '^(Restart|PartOf)=' "$unit" \
    && ! grep -rq 'ExecStartPost=.*tailscale set --operator' \
        rootfs/usr/lib/systemd/system/tailscaled.service.d 2>/dev/null \
    && grep -qE '^ +tailscale-operator\.service \\$' Containerfile; then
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

# Chromium and every other PulseAudio client in the session link libpulse. With
# no server they fall back to pipewire-alsa, which still plays but drops stream
# restore, pactl and the PA interface; the fallback is a log line, not a
# failure, so anchor the check to the install line and the preset-enabled
# socket rather than to a comment.
if grep -qE '^ +pipewire .*pipewire-pulseaudio' Containerfile \
    && grep -q 'test -L /etc/systemd/user/sockets.target.wants/pipewire-pulse.socket' Containerfile; then
  ok "the image ships the PulseAudio server the session's clients expect"
else
  bad "the image ships the PulseAudio server the session's clients expect"
fi

# Intel Xe has no VA-API driver in mesa: iHD is a separate package. Without it
# vaInitialize fails and Chromium cannot hardware-decode HEVC at all, which
# shows up as a black video element rather than an error.
if grep -qE '^ +libva-intel-media-driver' Containerfile \
    && grep -q 'test -f /usr/lib64/dri/iHD_drv_video.so' Containerfile \
    && grep -q 'test -f /usr/lib64/libva.so.2' Containerfile; then
  ok "the image ships the iHD VA-API driver Xe needs"
else
  bad "the image ships the iHD VA-API driver Xe needs"
fi

if grep -qE '^u[[:space:]]+greeter[[:space:]]' rootfs/usr/lib/sysusers.d/smorespro-greeter.conf 2>/dev/null; then
  ok "the image creates the greeter user greetd validates"
else
  bad "the image creates the greeter user greetd validates"
fi

if grep -q '^\[initial_session\]' rootfs/etc/greetd/config.toml 2>/dev/null \
    && grep -q '^user = "smores"' rootfs/etc/greetd/config.toml; then
  ok "greetd autologins through initial_session"
else
  bad "greetd autologins through initial_session"
fi
