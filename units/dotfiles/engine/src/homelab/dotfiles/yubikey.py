"""Check a YubiKey's USB descriptors for the retired OTP keyboard interface."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .common import log

PREFIX = "check-yubikey-interfaces"


def main(argv: list[str] | None = None) -> int:
    del argv
    root = Path(os.environ.get("YUBIKEY_USB_ROOT", "/sys/bus/usb/devices"))
    if not root.is_dir():
        log(PREFIX, f"no {root}: this check reads Linux USB descriptors")
        return 2
    found = False
    offending: list[str] = []
    for vendor in sorted(root.glob("*/idVendor")):
        if not vendor.is_file():
            continue
        try:
            vendor_id = vendor.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if vendor_id != "1050":
            continue
        device = vendor.parent
        found = True
        for interface in sorted(device.glob("*/bInterfaceClass")):
            if not interface.is_file():
                continue
            parent = interface.parent
            subclass = parent / "bInterfaceSubClass"
            protocol = parent / "bInterfaceProtocol"
            if not (subclass.is_file() and protocol.is_file()):
                continue
            try:
                values = (
                    interface.read_text(encoding="utf-8").strip(),
                    subclass.read_text(encoding="utf-8").strip(),
                    protocol.read_text(encoding="utf-8").strip(),
                )
            except OSError:
                continue
            if values == ("03", "01", "01"):
                offending.append(device.name)
    if offending:
        for name in offending:
            log(
                PREFIX,
                f"{name} has the OTP keyboard interface: a stray touch types a one-time password",
            )
        log(
            PREFIX,
            "fix: ykman config usb --disable OTP (the container recipe is in this script's header)",
        )
        return 1
    if found:
        log(PREFIX, "no OTP interface on the attached YubiKey")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
