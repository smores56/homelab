# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# session: what the fallback desktop starts, the packages it calls, and the
# image-owned login contract.

# The Umbriel config is the extension's, behind /etc/umbriel. greetd's config is
# the image's: it is the login contract, and a path the extension owned would
# make login depend on the plane it falls back from. The wrapper is image-owned
# for the same reason.
if [[ -L rootfs/etc/umbriel/config.toml ]] &&
  [[ $(readlink rootfs/etc/umbriel/config.toml) == /usr/share/umbriel/config.toml ]] &&
  [[ -f sysext/usr/share/umbriel/config.toml ]] &&
  [[ -f rootfs/etc/greetd/config.toml ]] &&
  [[ ! -L rootfs/etc/greetd/config.toml ]] &&
  [[ ! -e sysext/usr/share/greetd/config.toml ]] &&
  [[ -x rootfs/usr/bin/start-session ]]; then
  ok "the Umbriel config is the extension's; the login contract is the image's"
else
  bad "the Umbriel config is the extension's; the login contract is the image's"
fi

if grep -q '^autostart = \["noctalia", "/usr/bin/1password --silent"\]' sysext/usr/share/umbriel/config.toml 2>/dev/null; then
  ok "the fallback Umbriel config starts Noctalia and 1Password"
else
  bad "the fallback Umbriel config starts Noctalia and 1Password"
fi

# greetd starts start-session directly, so mise's [env] does not reach the
# compositor. The wrapper must put the dotfiles and Flatpak export directories
# in XDG_DATA_DIRS for the launcher and keybind helpers.
if grep -qF 'data_home=${XDG_DATA_HOME:-' rootfs/usr/bin/start-session &&
  grep -qF 'data_dirs=${XDG_DATA_DIRS:-/usr/local/share:/usr/share}' rootfs/usr/bin/start-session &&
  grep -qF 'export XDG_DATA_DIRS="$data_home:$data_home/flatpak/exports/share:/var/lib/flatpak/exports/share:$data_dirs"' \
    rootfs/usr/bin/start-session; then
  ok "the session wrapper exposes the dotfiles and Flatpak desktop entries"
else
  bad "the session wrapper exposes the dotfiles and Flatpak desktop entries"
fi

if grep -qF 'spawn zellij terminal -c main' sysext/usr/share/umbriel/config.toml 2>/dev/null &&
  grep -qF 'spawn waterfox' sysext/usr/share/umbriel/config.toml &&
  grep -qF 'spawn luciole' sysext/usr/share/umbriel/config.toml &&
  ! grep -q 'wezterm' sysext/usr/share/umbriel/config.toml; then
  ok "the fallback session opens its apps"
else
  bad "the fallback session opens its apps"
fi

if grep -qE ' ImageMagick jq' Containerfile; then
  ok "the image declares the console's image and JSON tools"
else
  bad "the image declares the console's image and JSON tools"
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

# Waterfox rides the runtime extension and speech synthesis still needs the
# host's client library, the espeak-ng module behind the daemon, and a socket
# the user manager starts at login. The package enables only its system unit,
# so the global enable is part of the fix rather than a detail of the scriptlets.
if grep -qE '^ +(.* )?speech-dispatcher speech-dispatcher-espeak-ng' Containerfile &&
  grep -q 'systemctl --global enable .*speech-dispatcher.socket' Containerfile &&
  grep -q 'test -f /usr/lib64/libspeechd.so.2' Containerfile &&
  grep -q 'test -x /usr/lib64/speech-dispatcher-modules/sd_espeak-ng' Containerfile; then
  ok "the image gives the browser a speech-dispatcher to talk to"
else
  bad "the image gives the browser a speech-dispatcher to talk to"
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

# The image resolves the pair's dependency closure and installs no compositor
# or portal file; the pair itself rides the sysext. The names live in the
# package table, never on a Containerfile line, so check-boundary sees no
# collision.
if grep -qxF 'umbriel-nightly' sysext/packages.txt &&
  grep -qxF 'xdg-desktop-portal-umbriel-nightly' sysext/packages.txt &&
  grep -qF 'COPY hosts/laptop/sysext/packages.txt' Containerfile &&
  grep -qF 'download --arch="$(uname -m)" --arch=noarch' Containerfile &&
  ! grep -qE '^ +(.* )?umbriel-nightly[ ;]' Containerfile &&
  ! grep -q 'test -x /usr/bin/umbriel' Containerfile &&
  ! grep -qE '^ +niri[ ;]' Containerfile; then
  ok "the image resolves the pair's closure; the sysext carries the pair"
else
  bad "the image resolves the pair's closure; the sysext carries the pair"
fi

# Ghostty rides the extension with Zellij: the image carries its Fedora
# dependency closure, and the extension carries the Terra RPM. The publish's
# ldd gate is what proves the split holds.
if grep -qxF 'ghostty' sysext/packages.txt &&
  grep -qxF 'ghostty-terminfo' sysext/packages.txt &&
  grep -qE '^ +(.* )?gtk4-layer-shell[ ;]' Containerfile &&
  grep -qE '^ +(.* )?ncurses-term[ ;]' Containerfile &&
  ! grep -q 'test -x /usr/bin/ghostty' Containerfile; then
  ok "the backup terminal rides the extension with its closure in the image"
else
  bad "the backup terminal rides the extension with its closure in the image"
fi

# The extension package table is the session payload: the compositor pair,
# Ghostty and its terminfo, Luciole and the GTK3 dark base. The moved GUI apps
# are user Flatpaks, so their native packages must not remain.
expected_packages=$(
  printf '%s\n' adw-gtk3-theme ghostty ghostty-terminfo luciole \
    umbriel-nightly xdg-desktop-portal-umbriel-nightly | sort
)
if [[ $(grep -vE '^[[:space:]]*(#|$)' sysext/packages.txt | sort) == "$expected_packages" ]] &&
  grep -qE '^ +(.* )?gvfs udisks2' Containerfile &&
  ! grep -qE '^ +(.* )?(luciole|adw-gtk3-theme)[ ;]' Containerfile; then
  ok "the extension carries Luciole and the GTK3 dark base while the GUI apps are Flatpaks"
else
  bad "the extension carries Luciole and the GTK3 dark base while the GUI apps are Flatpaks"
fi

# The closure keeps a dependency subpackage that shares the app's name prefix:
# a bare `-$pkg-*` delete takes it from the image too, leaving a library
# neither side carries.
if grep -qF 'rm -f /tmp/deps/"$pkg"-[0-9]*.rpm' Containerfile; then
  ok "the image deletes only the named RPMs, not their dependency subpackages"
else
  bad "the image deletes only the named RPMs, not their dependency subpackages"
fi

# The runbook is the human fresh-install verification for the Flatpak desktop:
# the exact remote, app list, update timer, MIME handler, portal picker and
# old-data note commands stay in the page an operator reads.
# shellcheck disable=SC2088 # literal ~ paths in the runbook
if grep -qF '## 10. Fresh-install Flatpak cutover and verification' runbook.md &&
  grep -qF 'flatpak remotes --user' runbook.md &&
  grep -qF 'flatpak list --app --user' runbook.md &&
  grep -qF 'systemctl --user list-timers dev.mise.flatpak-update-timer.timer' runbook.md &&
  grep -qF 'systemctl --user status dev.mise.flatpak-update-timer.timer' runbook.md &&
  grep -qF 'systemctl --user status dev.mise.flatpak-update.service' runbook.md &&
  grep -qF 'flatpak run io.github.kolunmi.Bazaar' runbook.md &&
  grep -qF 'xdg-mime query default inode/directory' runbook.md &&
  grep -qF 'xdg-mime query default x-scheme-handler/mailto' runbook.md &&
  grep -qF 'xdg-mime query default text/calendar' runbook.md &&
  grep -qF 'xdg-mime query default x-scheme-handler/webcal' runbook.md &&
  grep -qF 'org.freedesktop.impl.portal.FileChooser=luciole;gtk' runbook.md &&
  grep -qF 'fastmail-caldav-password' runbook.md &&
  grep -qF '~/Applications/OpenCode-Rune.AppImage' runbook.md &&
  grep -qF 'Manual sign-in or repoint' runbook.md &&
  grep -qF '~/Applications/obsidian.AppImage' runbook.md &&
  grep -qF '~/Applications/gimp.AppImage' runbook.md &&
  grep -qF '| Krita |' runbook.md &&
  grep -qF '| Steam |' runbook.md &&
  grep -qF '| Discord |' runbook.md &&
  grep -qF '~/.var/app/' runbook.md; then
  ok "the runbook carries the fresh-install Flatpak verification and old-data note"
else
  bad "the runbook carries the fresh-install Flatpak verification and old-data note"
fi

# The image and the extension are loop devices, and udisks presents their
# partitions and dm-verity mappers as volumes; the rule marks them ignored so
# Luciole's devices view stays for real drives.
rule=sysext/usr/lib/udev/rules.d/90-hide-loop-volumes.rules
if [ -f "$rule" ] &&
  grep -qF 'KERNEL=="loop*"' "$rule" &&
  grep -qF 'ENV{DM_UUID}=="CRYPT-VERITY-*"' "$rule" &&
  grep -qF 'ENV{UDISKS_IGNORE}="1"' "$rule" &&
  grep -qF '/usr/lib/udev/rules.d/90-hide-loop-volumes.rules' sysext/payload.tsv; then
  ok "the image's loop volumes are hidden from Luciole"
else
  bad "the image's loop volumes are hidden from Luciole"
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

# The disk unlock is the authentication. Both greetd sessions are the autologin
# as smores, so there is no greeter user and no second password.
if [[ ! -e rootfs/usr/lib/sysusers.d/greeter.conf ]] &&
  ! grep -q 'agreety' rootfs/etc/greetd/config.toml; then
  ok "no greeter user: the disk unlock is the only authentication"
else
  bad "no greeter user: the disk unlock is the only authentication"
fi

if grep -q '^\[initial_session\]' rootfs/etc/greetd/config.toml &&
  grep -q '^\[default_session\]' rootfs/etc/greetd/config.toml &&
  [[ $(grep -c '^user = "smores"' rootfs/etc/greetd/config.toml) == 2 ]] &&
  [[ $(grep -c '^command = "start-session"' rootfs/etc/greetd/config.toml) == 2 ]]; then
  ok "both greetd sessions are the autologin; no greeter"
else
  bad "both greetd sessions are the autologin; no greeter"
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
