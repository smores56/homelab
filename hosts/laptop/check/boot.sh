# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# boot: the boot menu never draws.

# bootupd generates /boot/grub2/grub.cfg with timeout_style=menu and timeout=1,
# and its 41_custom drop-in sources /boot/grub2/custom.cfg, so that file is the
# only override that survives a bootupd rewrite. The tmpfiles entry copies the
# image's seed only when the host has none: the menu never draws (Shift still
# window), and an operator's custom.cfg, such as a Windows chainload, is never
# overwritten.
seed=rootfs/usr/share/smorespro/grub/custom.cfg
if grep -qxF 'C /boot/grub2/custom.cfg 0644 - - - /usr/share/smorespro/grub/custom.cfg' \
  rootfs/usr/lib/tmpfiles.d/smorespro.conf &&
  grep -qxF 'set timeout_style=hidden' "$seed" &&
  grep -qxF 'set timeout=0' "$seed" &&
  grep -qF 'usr/lib/bootupd/grub2-static/configs.d/41_custom.cfg' Containerfile; then
  ok "the hidden boot menu rides on bootupd's 41_custom and is seeded only when absent"
else
  bad "the hidden boot menu rides on bootupd's 41_custom and is seeded only when absent"
fi
