"""Bind tailscale0 to the tailscale firewalld zone once the interface exists.

The systemd unit drops a thin POSIX shim at /usr/libexec/firewall-bind that
executes this module from the image's installed workspace venv. The argument
names the zone, the same word the edge's helper takes for its two, so the shared
bind unit reads the same on both hosts. The Pi accepts only ``tailscale``.
"""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Sequence

PROGRAM = "firewall-bind"
USAGE = "usage: firewall-bind tailscale"
INTERFACE = "tailscale0"
ZONE = "tailscale"
MAX_ATTEMPTS = 60
POLL_INTERVAL_SECONDS = 2.0

CommandRunner = Callable[[Sequence[str]], int]


def _quiet_run(command: Sequence[str]) -> int:
    try:
        return subprocess.run(
            list(command),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode
    except OSError:
        return 127


def _visible_run(command: Sequence[str]) -> int:
    try:
        return subprocess.run(list(command), check=False).returncode
    except OSError as error:
        print(f"{PROGRAM}: {error}", file=sys.stderr)
        return 127


def wait_for_interface(
    interface: str,
    *,
    run: CommandRunner = _quiet_run,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = MAX_ATTEMPTS,
    interval: float = POLL_INTERVAL_SECONDS,
) -> bool:
    """Wait for the interface to appear, matching the old 60x2s bounded wait."""
    for attempt in range(attempts):
        if run(["ip", "link", "show", interface]) == 0:
            return True
        if attempt + 1 < attempts:
            sleep(interval)
    return False


def bind_zone(
    interface: str,
    zone: str,
    *,
    run: Callable[[Sequence[str]], int] = _visible_run,
) -> int:
    commands = (
        ["firewall-cmd", f"--zone={zone}", f"--add-interface={interface}"],
        ["firewall-cmd", "--permanent", f"--zone={zone}", f"--add-interface={interface}"],
    )
    for command in commands:
        status = run(command)
        if status != 0:
            return status
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args != [ZONE]:
        print(USAGE, file=sys.stderr)
        return 2
    if not wait_for_interface(INTERFACE):
        print(f"{PROGRAM}: {INTERFACE} did not appear", file=sys.stderr)
        return 1
    return bind_zone(INTERFACE, ZONE)


if __name__ == "__main__":
    raise SystemExit(main())
