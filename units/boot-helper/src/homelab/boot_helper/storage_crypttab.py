"""Keep the data LUKS entry out of the initramfs (crypttab-fix)."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Sequence

Command = Callable[[list[str]], int]

CRYPTTAB = "/etc/crypttab"
_SED = r"/^data[[:space:]]/s/,x-initrd\.attach//"


def _run(argv: Sequence[str]) -> int:
    try:
        return subprocess.run(list(argv), check=False).returncode
    except OSError:
        return 127


def fix_crypttab(*, crypttab: str = CRYPTTAB) -> int:
    """Remove the data entry's initramfs attach flag once."""
    if not os.path.isfile(crypttab):
        return 0
    try:
        with open(crypttab, encoding="utf-8", errors="replace") as stream:
            text = stream.read()
    except OSError:
        return 0
    if re.search(r"^data[ \t\v\f\r][^\n]*x-initrd\.attach", text, re.MULTILINE):
        returncode = _run(["sed", "-i", _SED, crypttab])
        if returncode != 0:
            return returncode or 1
        print("fix-crypttab: removed x-initrd.attach from the data entry")
    else:
        print("fix-crypttab: data entry already excluded from the initramfs")
    return 0


def fix_crypttab_command(args: list[str]) -> int:
    del args
    return fix_crypttab()


COMMANDS: dict[str, Command] = {"fix-crypttab": fix_crypttab_command}
