"""Record which restart the update window took.

``before`` writes the window's start into attempt and labels the previous
window from the boot id and systemd's soft-reboot count; ``after`` marks the
current window finished so a later reboot is not charged to it.
"""

from __future__ import annotations

import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from homelab.control.inventory._common import CliExit, env_default, run

PROG = "update-restart"
STAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T")
BOOT_RE = re.compile(r"^[0-9a-f][0-9a-f-]*$")
NUMBER_RE = re.compile(r"^[0-9]+$")


def _die(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)
    raise CliExit(1)


def _main(argv: list[str]) -> int:
    state = Path(env_default("UPDATE_RESTART_STATE", "/var/lib/homelab/update"))
    boot_id_file = Path(env_default("UPDATE_RESTART_BOOT_ID", "/proc/sys/kernel/random/boot_id"))
    systemctl_bin = env_default("UPDATE_RESTART_SYSTEMCTL", "systemctl")
    mode = argv[0] if argv else "before"

    if mode not in {"before", "after"}:
        _die(f"unknown mode: {mode}")

    try:
        boot_id = "".join(boot_id_file.read_text(encoding="utf-8").split())
    except OSError:
        _die(f"cannot read {boot_id_file}")
    if not BOOT_RE.fullmatch(boot_id):
        _die(f"not a boot id: {boot_id or 'empty'}")

    proc = run(
        [systemctl_bin, "show", "-p", "SoftRebootsCount", "--value"],
        capture=True,
    )
    if proc.returncode != 0:
        _die("cannot read SoftRebootsCount")
    soft = (proc.stdout or "").rstrip("\n")
    if not NUMBER_RE.fullmatch(soft):
        _die(f"SoftRebootsCount is not a number: {soft}")
    stamp = datetime.now(UTC).strftime("%FT%TZ")

    try:
        state.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"{PROG}: {error}", file=sys.stderr)
        return 1
    attempt = state / "attempt"
    log = state / "restarts.tsv"

    if mode == "after":
        attempt.write_text(f"{stamp} {boot_id} {soft} done\n", encoding="utf-8")
        return 0

    if attempt.is_file():
        try:
            first = attempt.read_text(encoding="utf-8").splitlines()[0]
        except (OSError, IndexError):
            first = ""
        fields = first.split(None, 3)
        fields += [""] * (4 - len(fields))
        was_stamp, was_boot, was_soft, was_done = fields
        if (
            STAMP_RE.match(was_stamp)
            and BOOT_RE.fullmatch(was_boot)
            and NUMBER_RE.fullmatch(was_soft)
        ):
            if was_done == "done":
                outcome = "none"
            elif was_boot != boot_id:
                outcome = "full"
            elif int(soft) > int(was_soft):
                outcome = "soft"
            else:
                outcome = "none"
            with log.open("a", encoding="utf-8") as handle:
                handle.write(f"{was_stamp}\t{outcome}\n")

    attempt.write_text(f"{stamp} {boot_id} {soft}\n", encoding="utf-8")
    return 0


def command(argv: list[str]) -> int:
    try:
        return _main(argv)
    except CliExit as exc:
        return exc.code


COMMANDS = {"update-restart": command}
