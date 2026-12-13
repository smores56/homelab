#!/usr/bin/env bats
# The YubiKey's OTP application is a USB keyboard: the first touch after
# power-up types a one-time password into whatever has focus, and a brush with a
# hand is a touch. sudo, sops and passkeys are all FIDO2, so the interface only
# costs. The check reads the token's USB descriptors, because the host has no
# ykman and the OTP hidraw node is root-only anyway.
load helpers

setup() {
    checker=$dotfiles_root/scripts/check-yubikey-interfaces.sh
    usb=$BATS_TEST_TMPDIR/usb
    mkdir -p "$usb"
}

# usb_device <name> <vendor> <class/subclass/protocol>...: one USB device and
# its interfaces in the sysfs shape the check reads.
usb_device() {
    name=$1
    vendor=$2
    shift 2
    dev=$usb/$name
    mkdir -p "$dev"
    printf '%s\n' "$vendor" >"$dev/idVendor"
    printf 'YubiKey test device\n' >"$dev/product"
    n=0
    for ifc in "$@"; do
        class=${ifc%%/*}
        rest=${ifc#*/}
        subclass=${rest%%/*}
        protocol=${rest#*/}
        mkdir -p "$dev/$name:1.$n"
        printf '%s\n' "$class" >"$dev/$name:1.$n/bInterfaceClass"
        printf '%s\n' "$subclass" >"$dev/$name:1.$n/bInterfaceSubClass"
        printf '%s\n' "$protocol" >"$dev/$name:1.$n/bInterfaceProtocol"
        n=$((n + 1))
    done
}

@test "no YubiKey is not drift" {
    # Any vendor's boot keyboard: the vendor is what makes an interface the
    # token's, not the HID usage.
    usb_device 1-1 046d 03/01/01
    run env YUBIKEY_USB_ROOT="$usb" "$checker"
    assert_success
}

@test "a key with FIDO and CCID passes" {
    usb_device 3-4 1050 03/00/00 0b/00/00
    run env YUBIKEY_USB_ROOT="$usb" "$checker"
    assert_success
}

@test "an OTP boot-keyboard interface is drift, named with its device" {
    usb_device 3-4 1050 03/01/01 03/00/00 0b/00/00
    run env YUBIKEY_USB_ROOT="$usb" "$checker"
    assert_failure 1
    assert_output --partial "3-4"
    assert_output --partial "OTP"
}

@test "an OTP-only key is drift too" {
    usb_device 3-4 1050 03/01/01
    run env YUBIKEY_USB_ROOT="$usb" "$checker"
    assert_failure 1
    assert_output --partial "3-4"
}

@test "only the key with the OTP interface is named" {
    usb_device 3-4 1050 03/00/00 0b/00/00
    usb_device 5-1 1050 03/01/01 0b/00/00
    run env YUBIKEY_USB_ROOT="$usb" "$checker"
    assert_failure 1
    assert_output --partial "5-1"
    refute_output --partial "3-4"
}

@test "a missing USB tree cannot be checked" {
    run env YUBIKEY_USB_ROOT="$BATS_TEST_TMPDIR/missing" "$checker"
    assert_failure 2
}
