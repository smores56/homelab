#!/bin/sh
# Install greenboot's GRUB snippet at /boot/grub2/custom.cfg, the file the
# generated grub.cfg sources last. Both bootc hosts run this helper.
set -u

PROG=boot-counter-install
snippet=${BOOT_COUNTER_SNIPPET:-/usr/share/homelab/boot-counter.cfg}
boot_dir=${BOOT_COUNTER_BOOT_DIR:-/boot}
mount_bin=${MOUNT_BIN:-mount}
target="$boot_dir/grub2/custom.cfg"

say() { printf '%s: %s\n' "$PROG" "$*"; }
warn() { printf '%s: %s\n' "$PROG" "$*" >&2; }

if [ ! -f "$snippet" ] || [ ! -r "$snippet" ]; then
  warn "$snippet is missing: the image's boot counter snippet was not installed and this host has no counter"
  exit 1
fi

if [ -f "$target" ] && cmp -s "$snippet" "$target"; then
  say "the boot counter is already installed at $target"
  exit 0
fi

probe="$boot_dir/.counter-write-probe"
if ! : >"$probe" 2>/dev/null; then
  if ! "$mount_bin" -o remount,rw "$boot_dir"; then
    warn "cannot make $boot_dir writable: the boot counter was not installed"
    exit 1
  fi
fi
rm -f "$probe"

if ! cp "$snippet" "$target" 2>/dev/null || ! chmod 0644 "$target" 2>/dev/null; then
  warn "cannot write $target: the boot counter was not installed"
  exit 1
fi
sync

if ! grep -q boot_counter "$target" 2>/dev/null; then
  warn "$target does not read boot_counter after installation"
  exit 1
fi
say "installed the boot counter at $target"
