# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# session: what the fallback desktop starts, the packages it calls, and the
# greeter that opens it.

# The reader's path is /etc/umbriel/config.toml and /etc/greetd/config.toml, and
# the files behind them are the extension's: an edit to either is a sysext
# release, not an image change. A regular file here would put the config back in
# the image and the payload row would ship a second copy of it.
if [[ -L rootfs/etc/umbriel/config.toml ]] &&
  [[ $(readlink rootfs/etc/umbriel/config.toml) == /usr/share/umbriel/config.toml ]] &&
  [[ -L rootfs/etc/greetd/config.toml ]] &&
  [[ $(readlink rootfs/etc/greetd/config.toml) == /usr/share/greetd/config.toml ]] &&
  [[ -f sysext/usr/share/umbriel/config.toml ]] &&
  [[ -f sysext/usr/share/greetd/config.toml ]]; then
  ok "the session config is the extension's, behind the paths the readers use"
else
  bad "the session config is the extension's, behind the paths the readers use"
fi

if grep -q '^autostart = \["noctalia"\]' sysext/usr/share/umbriel/config.toml 2>/dev/null; then
  ok "the fallback Umbriel config starts Noctalia"
else
  bad "the fallback Umbriel config starts Noctalia"
fi

if grep -qF 'spawn zellij terminal -c main' sysext/usr/share/umbriel/config.toml 2>/dev/null &&
  grep -qF 'spawn flatpak run net.waterfox.waterfox' sysext/usr/share/umbriel/config.toml &&
  grep -qF 'spawn dolphin' sysext/usr/share/umbriel/config.toml &&
  ! grep -q 'wezterm' sysext/usr/share/umbriel/config.toml; then
  ok "the fallback session opens the image's apps"
else
  bad "the fallback session opens the image's apps"
fi

if ! grep -qE 'yum.repos.d/brave' Containerfile &&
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

# Waterfox is a Flatpak, and the sandbox needs three things from the host for
# speech synthesis: the client library the freedesktop runtime does not ship,
# the espeak-ng module behind the daemon, and a socket the user manager starts
# at login. The package enables only its system unit, so the global enable is
# part of the fix rather than a detail of the package's scriptlets.
if grep -qE '^ +(.* )?speech-dispatcher speech-dispatcher-espeak-ng' Containerfile &&
  grep -q 'systemctl --global enable .*speech-dispatcher.socket' Containerfile &&
  grep -q 'test -f /usr/lib64/libspeechd.so.2' Containerfile &&
  grep -q 'test -x /usr/lib64/speech-dispatcher-modules/sd_espeak-ng' Containerfile; then
  ok "the image gives the Flatpak browser a speech-dispatcher to talk to"
else
  bad "the image gives the Flatpak browser a speech-dispatcher to talk to"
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

# The compositor and its portal are Terra packages, not Fedora ones, and niri
# must be gone so the removed session cannot come back through an install line.
if grep -qE '^ +(.* )?umbriel-nightly[ ;]' Containerfile &&
  ! grep -qE '^ +niri[ ;]' Containerfile &&
  grep -q 'test -x /usr/bin/umbriel' Containerfile &&
  grep -q 'test -f /usr/share/xdg-desktop-portal/umbriel-portals.conf' Containerfile; then
  ok "the image installs the compositor and its portal, and no niri"
else
  bad "the image installs the compositor and its portal, and no niri"
fi

# start-umbriel copies the session variables into the D-Bus activation
# environment with dbus-update-activation-environment. The base ships
# dbus-broker alone, so a missing dbus-tools leaves the bus on its launch-time
# environment -- a warning, not a failure, which is why the package and the
# binary it must supply are asserted here rather than left to the boot.
if grep -qE '^ +(.* )?dbus-tools[ ;]' Containerfile &&
  grep -q 'test -x /usr/bin/dbus-update-activation-environment' Containerfile; then
  ok "the image ships the D-Bus tool start-umbriel's environment import runs"
else
  bad "the image ships the D-Bus tool start-umbriel's environment import runs"
fi

if grep -qE '^u[[:space:]]+greeter[[:space:]]' rootfs/usr/lib/sysusers.d/smorespro-greeter.conf 2>/dev/null; then
  ok "the image creates the greeter user greetd validates"
else
  bad "the image creates the greeter user greetd validates"
fi

if grep -q '^\[initial_session\]' sysext/usr/share/greetd/config.toml 2>/dev/null &&
  grep -q '^user = "smores"' sysext/usr/share/greetd/config.toml &&
  grep -q '^command = "start-umbriel"' sysext/usr/share/greetd/config.toml; then
  ok "greetd autologins through initial_session"
else
  bad "greetd autologins through initial_session"
fi

# plymouth-quit decides whether the console shows between the splash and
# Umbriel: the vendor unit restores the VT to text for the second greetd spends
# spawning the session. The override resets the inherited ExecStart first, or
# systemd keeps both and the daemon is told to quit twice.
splash=rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf
if [[ $(directives "$splash" 2>/dev/null) == $'[Service]\nExecStart=\nExecStart=-/usr/bin/plymouth quit --retain-splash' ]]; then
  ok "plymouth-quit keeps the splash frame until Umbriel paints"
else
  bad "plymouth-quit keeps the splash frame until Umbriel paints"
fi
