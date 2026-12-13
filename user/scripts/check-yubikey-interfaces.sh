#!/bin/sh
# The YubiKey's OTP application is a USB keyboard, and the first touch after
# power-up types a one-time password into whatever has focus: a brush with a
# hand is a touch. sudo and sops use FIDO2 and passkeys use WebAuthn, so the
# interface only costs.
#
# The setting lives in the token, not in this checkout, so a dotfile cannot
# deploy it and this check is how drift gets loud. It reads the token's USB
# descriptors instead of asking ykman: the OTP application is the only interface
# on a YubiKey that presents an HID boot keyboard (class 3, subclass 1, protocol
# 1), while FIDO is 3/0/0 and CCID 0b/0/0.
#
# One-shot fix, verified on the 5C Nano (fw 5.8.0). There is no ykman and no
# pcscd here, and the OTP hidraw node is root-only, so the key is driven over
# CCID from a throwaway container:
#
#   podman run --rm --security-opt label=disable -v /dev:/dev \
#     -v /run/udev:/run/udev:ro registry.fedoraproject.org/fedora:45 sh -c '
#       dnf install -y -q yubikey-manager pcsc-lite-ccid >/dev/null 2>&1
#       pcscd --foreground --disable-polkit >/tmp/pcscd.log 2>&1 &
#       while [ ! -S /run/pcscd/pcscd.comm ]; do sleep 0.5; done
#       ykman config usb --force --disable OTP'
#
# --disable-polkit: pcscd rejects clients it cannot authorize through polkit,
# and a container has no bus for it. The token reboots into FIDO+CCID; an OTP
# slot's secret survives, so `ykman config usb --enable OTP` brings it back.
set -eu

log() { printf 'check-yubikey-interfaces: %s\n' "$*" >&2; }

# sysfs is Linux's. A host without it cannot be checked, which is not the same
# as passing.
root=${YUBIKEY_USB_ROOT:-/sys/bus/usb/devices}
if [ ! -d "$root" ]; then
    log "no $root: this check reads Linux USB descriptors"
    exit 2
fi

found=0
drift=0
names=
for vendor in "$root"/*/idVendor; do
    [ -f "$vendor" ] || continue
    [ "$(cat "$vendor")" = 1050 ] || continue
    dev=${vendor%/idVendor}
    name=${dev##*/}
    found=1
    for ifc in "$dev"/*/bInterfaceClass; do
        [ -f "$ifc" ] || continue
        dir=${ifc%/bInterfaceClass}
        [ -f "$dir/bInterfaceSubClass" ] && [ -f "$dir/bInterfaceProtocol" ] || continue
        [ "$(cat "$ifc")" = 03 ] || continue
        [ "$(cat "$dir/bInterfaceSubClass")" = 01 ] || continue
        [ "$(cat "$dir/bInterfaceProtocol")" = 01 ] || continue
        drift=1
        names="$names $name"
    done
done

if [ "$drift" -eq 1 ]; then
    # shellcheck disable=SC2086 # the names are a blank-separated list of bus paths
    for name in $names; do
        log "$name has the OTP keyboard interface: a stray touch types a one-time password"
    done
    log "fix: ykman config usb --disable OTP (the container recipe is in this script's header)"
    exit 1
fi

[ "$found" -eq 0 ] || log "no OTP interface on the attached YubiKey"
exit 0
