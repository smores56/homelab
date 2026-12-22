"""Data LUKS formatting/open commands and the HDD unlock command."""

from __future__ import annotations

import base64
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence

Command = Callable[[list[str]], int]

DEVICE = "/dev/disk/by-partlabel/luks-data"
NAME = "data"
MAPPER_PATH = f"/dev/mapper/{NAME}"
KEYDIR = "/etc/luks"
KEYFILE = f"{KEYDIR}/{NAME}"
CRYPTTAB = "/etc/crypttab"

HDD_DEVICE_FILE = "/etc/homelab/hdd-device"
HDD_KEY_FILE = "/var/lib/homelab/keys/hdd.key"
HDD_MAPPER = "luks-hdd"
HDD_MAPPER_PATH = f"/dev/mapper/{HDD_MAPPER}"


class _CommandFailed(Exception):
    def __init__(self, returncode: int) -> None:
        super().__init__(returncode)
        self.returncode = returncode


def _run(argv: Sequence[str]) -> int:
    try:
        return subprocess.run(list(argv), check=False).returncode
    except OSError:
        return 127


def _run_checked(argv: Sequence[str]) -> None:
    returncode = _run(argv)
    if returncode != 0:
        raise _CommandFailed(returncode)


def _nonempty_file(path: str) -> bool:
    try:
        return os.stat(path).st_size > 0
    except OSError:
        return False


def init_data_luks(
    *,
    device: str = DEVICE,
    mapper: str = MAPPER_PATH,
    keydir: str = KEYDIR,
    crypttab: str = CRYPTTAB,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Create the key, format p5 once, keep crypttab current and open the mapper."""
    keyfile = f"{keydir}/{NAME}"
    try:
        # The partlabel node is udev's, and this unit runs before
        # cryptsetup.target and the pool, not after udev settled. Bounded wait,
        # then fail loudly so nothing creates data on a missing device.
        for _ in range(30):
            if os.path.exists(device):
                break
            sleep(1)
        if not os.path.exists(device):
            print(
                f"init-data-luks: {device} is missing; the installer did not create p5",
                file=sys.stderr,
            )
            return 1

        # 0400 root: only the root filesystem, on this host, can read it.
        _run_checked(["install", "-d", "-m", "0700", "-o", "root", "-g", "root", keydir])
        if not _nonempty_file(keyfile):
            # Written to a sibling and renamed so a crash mid-write cannot leave
            # a truncated key.
            new_key = f"{keyfile}.new"
            fd = os.open(new_key, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as stream:
                # Kernel RNG material, base64 encoded like `head -c 64
                # /dev/urandom | base64`; the derived key file stays root-only.
                stream.write(base64.encodebytes(os.urandom(64)))
            _run_checked(["chmod", "0400", new_key])
            _run_checked(["mv", "-f", new_key, keyfile])
            print(f"init-data-luks: generated {keyfile} from the kernel RNG")
        else:
            _run_checked(["chmod", "0400", keyfile])

        if _run(["cryptsetup", "isLuks", device]) != 0:
            # No --allow-discards here: cryptsetup rejects it on luksFormat, and
            # a first boot that fails here leaves p5 unformatted. It is an
            # open-time option persisted into the header by the open below.
            _run_checked(
                [
                    "cryptsetup",
                    "luksFormat",
                    "--batch-mode",
                    "--type",
                    "luks2",
                    "--label",
                    "luks-data",
                    "--key-file",
                    keyfile,
                    device,
                ]
            )
            print(f"init-data-luks: formatted {device} with {keyfile}")

        has_entry = False
        try:
            with open(crypttab, encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    if re.match(
                        rf"^{re.escape(NAME)}[ \t\v\f\r]",
                        line.removesuffix("\n"),
                    ):
                        has_entry = True
                        break
        except OSError:
            has_entry = False
        if not has_entry:
            # systemd-cryptsetup-generator builds systemd-cryptsetup@data.service
            # from this entry; nofail keeps an unopenable data device off the
            # boot critical path and no initramfs flag is written.
            with open(crypttab, "a", encoding="utf-8") as stream:
                stream.write(f"{NAME} {device} {keyfile} luks,discard,nofail\n")
            print(f"init-data-luks: wrote the {NAME} entry to {crypttab}")

        if not os.path.exists(mapper):
            # --persistent records the discard flag in the LUKS2 header, so
            # every later boot keeps TRIM.
            _run_checked(
                [
                    "cryptsetup",
                    "open",
                    "--allow-discards",
                    "--persistent",
                    "--key-file",
                    keyfile,
                    device,
                    NAME,
                ]
            )
            print(f"init-data-luks: opened {mapper}")
        else:
            print(f"init-data-luks: {mapper} is already open")
        return 0
    except _CommandFailed as exc:
        return exc.returncode or 1


def init_data_luks_command(args: list[str]) -> int:
    if args and args[0] == "--print-plan":
        print(f"{NAME} {DEVICE} {KEYFILE}")
        return 0
    if args:
        print("usage: init-data-luks [--print-plan]", file=sys.stderr)
        return 2
    return init_data_luks()


def open_hdd(
    *,
    device_file: str = HDD_DEVICE_FILE,
    key_file: str = HDD_KEY_FILE,
    mapper: str = HDD_MAPPER,
    mapper_path: str = HDD_MAPPER_PATH,
) -> int:
    """Unlock the existing 5 TB HDD LUKS container with a root-only keyfile."""
    if not _nonempty_file(device_file):
        print(f"open-hdd: {device_file} is absent; HDD not configured yet")
        return 0
    if not _nonempty_file(key_file):
        print(
            f"open-hdd: {key_file} is absent; stage it from the recovery kit",
            file=sys.stderr,
        )
        return 1
    try:
        with open(device_file, encoding="utf-8") as stream:
            line = stream.readline()
    except OSError:
        return 1
    if line == "":
        return 1
    device = line.removesuffix("\n").strip()
    if not os.path.exists(device):
        print(f"open-hdd: {device} is absent; HDD unplugged")
        return 0
    if os.path.exists(mapper_path):
        print(f"open-hdd: {mapper_path} is already open")
        return 0
    returncode = _run(
        [
            "cryptsetup",
            "open",
            "--type",
            "luks",
            "--key-file",
            key_file,
            "--allow-discards",
            device,
            mapper,
        ]
    )
    if returncode != 0:
        return returncode or 1
    print(f"open-hdd: opened {mapper} from {device}")
    return 0


def open_hdd_command(args: list[str]) -> int:
    del args
    return open_hdd()


COMMANDS: dict[str, Command] = {
    "init-data-luks": init_data_luks_command,
    "open-hdd": open_hdd_command,
}
