"""Install greenboot's GRUB snippet where grub.cfg reads it.

Both images ship this one program: grub.cfg is generated once by bootupd and
never regenerated, so the snippet greenboot ships in bootupd's configs.d never
reaches it. grub.cfg ends with 41_custom.cfg, which sources
/boot/grub2/custom.cfg when that file exists; this program writes it there.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from homelab.control.inventory._common import env_default, run

PROG = "boot-counter-install"


def _say(message: str) -> None:
    print(f"{PROG}: {message}")


def _warn(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def command(argv: list[str]) -> int:
    del argv
    snippet = Path(env_default("BOOT_COUNTER_SNIPPET", "/usr/share/homelab/boot-counter.cfg"))
    boot_dir = Path(env_default("BOOT_COUNTER_BOOT_DIR", "/boot"))
    target = boot_dir / "grub2" / "custom.cfg"
    mount_bin = env_default("MOUNT_BIN", "mount")

    if not snippet.is_file() or not os.access(snippet, os.R_OK):
        _warn(
            f"{snippet} is missing: the image's boot counter snippet was not installed "
            "and this host has no counter"
        )
        return 1

    if target.is_file():
        try:
            if snippet.read_bytes() == target.read_bytes():
                _say(f"the boot counter is already installed at {target}")
                return 0
        except OSError:
            pass

    probe = boot_dir / ".counter-write-probe"
    try:
        with probe.open("wb"):
            pass
    except OSError:
        mounted = run([mount_bin, "-o", "remount,rw", str(boot_dir)], capture=False)
        if mounted.returncode != 0:
            _warn(f"cannot make {boot_dir} writable: the boot counter was not installed")
            return 1
    try:
        probe.unlink()
    except FileNotFoundError:
        pass

    try:
        shutil.copyfile(snippet, target)
        os.chmod(target, 0o644)
    except OSError as error:
        print(f"{PROG}: {error}", file=sys.stderr)
        return 1
    os.sync()

    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        content = ""
    if "boot_counter" not in content:
        _warn(f"{target} does not read boot_counter after installation")
        return 1
    _say(f"installed the boot counter at {target}")
    return 0


COMMANDS = {"boot-counter-install": command}
