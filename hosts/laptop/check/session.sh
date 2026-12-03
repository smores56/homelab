# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# session: what the fallback desktop starts, the packages it calls, and the
# greeter that opens it.

# The reader's path is /etc/niri/config.kdl and /etc/greetd/config.toml, and the
# files behind them are the extension's: an edit to either is a sysext release,
# not an image change. A regular file here would put the config back in the image
# and the payload row would ship a second copy of it.
if [[ -L rootfs/etc/niri/config.kdl ]] &&
  [[ $(readlink rootfs/etc/niri/config.kdl) == /usr/share/niri/config.kdl ]] &&
  [[ -L rootfs/etc/greetd/config.toml ]] &&
  [[ $(readlink rootfs/etc/greetd/config.toml) == /usr/share/greetd/config.toml ]] &&
  [[ -f sysext/usr/share/niri/config.kdl ]] &&
  [[ -f sysext/usr/share/greetd/config.toml ]]; then
  ok "the session config is the extension's, behind the paths the readers use"
else
  bad "the session config is the extension's, behind the paths the readers use"
fi

if grep -q 'spawn-at-startup "noctalia"' sysext/usr/share/niri/config.kdl 2>/dev/null; then
  ok "the fallback niri config starts Noctalia"
else
  bad "the fallback niri config starts Noctalia"
fi

if grep -q 'spawn "zellij" "terminal" "-c" "main"' sysext/usr/share/niri/config.kdl 2>/dev/null &&
  grep -q 'spawn "flatpak" "run" "net.waterfox.waterfox"' sysext/usr/share/niri/config.kdl &&
  grep -q 'spawn "dolphin"' sysext/usr/share/niri/config.kdl &&
  ! grep -q 'wezterm' sysext/usr/share/niri/config.kdl; then
  ok "the fallback session opens the image's apps"
else
  bad "the fallback session opens the image's apps"
fi

if ! grep -qE 'brave|yum.repos.d/brave' Containerfile &&
  grep -qE ' dolphin ImageMagick jq' Containerfile; then
  ok "no browser repo enters the image"
else
  bad "the image must carry no browser vendor repo"
fi

if ! grep -qE 'tuned-ppd|playerctl|brightnessctl|grim|slurp|gvfs-mtp|iwlwifi-mvm-firmware|rsync|alsa-utils|foot|tuigreet' Containerfile; then
  ok "no package the session never calls"
else
  bad "no package the session never calls"
fi
# Chromium and every other PulseAudio client in the session link libpulse. With
# no server they fall back to pipewire-alsa, which still plays but drops stream
# restore, pactl and the PA interface; the fallback is a log line, not a
# failure, so anchor the check to the install line and the preset-enabled
# socket rather than to a comment.
if grep -qE '^ +pipewire .*pipewire-pulseaudio' Containerfile &&
  grep -q 'test -L /etc/systemd/user/sockets.target.wants/pipewire-pulse.socket' Containerfile; then
  ok "the image ships the PulseAudio server the session's clients expect"
else
  bad "the image ships the PulseAudio server the session's clients expect"
fi

# Intel Xe has no VA-API driver in mesa: iHD is a separate package. Without it
# vaInitialize fails and Chromium cannot hardware-decode HEVC at all, which
# shows up as a black video element rather than an error.
if grep -qE '^ +libva-intel-media-driver' Containerfile &&
  grep -q 'test -f /usr/lib64/dri/iHD_drv_video.so' Containerfile &&
  grep -q 'test -f /usr/lib64/libva.so.2' Containerfile; then
  ok "the image ships the iHD VA-API driver Xe needs"
else
  bad "the image ships the iHD VA-API driver Xe needs"
fi

# fish's clipboard functions exec wl-copy and wl-paste on Wayland; without the
# package Ctrl+V returns no data and Ctrl+X falls back to OSC 52, which the
# terminal caps.
if grep -qE '^ +(.* )?wl-clipboard[ ;]' Containerfile &&
  grep -q 'test -x /usr/bin/wl-copy' Containerfile &&
  grep -q 'test -x /usr/bin/wl-paste' Containerfile; then
  ok "the image ships the Wayland clipboard tools fish calls"
else
  bad "the image ships the Wayland clipboard tools fish calls"
fi

# niri copies the session variables into the D-Bus activation environment by
# running dbus-update-activation-environment at startup. The base ships
# dbus-broker alone, so a missing dbus-tools leaves the bus on its launch-time
# environment and niri logs "import environment shell exited with exit status:
# 1" -- a warning, not a failure, which is why the package and the binary it
# must supply are asserted here rather than left to the boot.
if grep -qE '^ +(.* )?dbus-tools[ ;]' Containerfile &&
  grep -q 'test -x /usr/bin/dbus-update-activation-environment' Containerfile; then
  ok "the image ships the D-Bus tool niri's environment import runs"
else
  bad "the image ships the D-Bus tool niri's environment import runs"
fi

if grep -qE '^u[[:space:]]+greeter[[:space:]]' rootfs/usr/lib/sysusers.d/smorespro-greeter.conf 2>/dev/null; then
  ok "the image creates the greeter user greetd validates"
else
  bad "the image creates the greeter user greetd validates"
fi

if grep -q '^\[initial_session\]' sysext/usr/share/greetd/config.toml 2>/dev/null &&
  grep -q '^user = "smores"' sysext/usr/share/greetd/config.toml; then
  ok "greetd autologins through initial_session"
else
  bad "greetd autologins through initial_session"
fi

# plymouth-quit decides whether the console shows between the splash and niri:
# the vendor unit restores the VT to text for the second greetd spends spawning
# niri. The override resets the inherited ExecStart first, or systemd keeps both
# and the daemon is told to quit twice.
splash=rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf
if [[ $(directives "$splash" 2>/dev/null) == $'[Service]\nExecStart=\nExecStart=-/usr/bin/plymouth quit --retain-splash' ]]; then
  ok "plymouth-quit keeps the splash frame until niri paints"
else
  bad "plymouth-quit keeps the splash frame until niri paints"
fi
