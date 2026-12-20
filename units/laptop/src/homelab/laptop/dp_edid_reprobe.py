"""Re-probe DisplayPort connectors whose EDID did not read at boot.

The USB-C dock brings this laptop's DP link up before the monitor answers over
AUX, so xe builds a fallback mode list whose preferred mode is 640x480, and the
session takes that mode at its first enumeration. Re-plugging the hub re-probed
the connector and the real EDID appeared, so the recovery is the probe, not the
re-plug.

Writing ``detect`` to a connector's status refreshes its EDID and mode list in
the kernel only: drm_sysfs' status_store re-fills the modes, and the hotplug
event fires on a status change, not on this write. This has to land before the
compositor enumerates, and greetd is ordered after this unit for that reason.
Only a connected connector without a valid EDID header is probed; a probe that
never works exits non-zero, leaving a failed unit in the journal.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

EDID_HEADER = "00ffffffffffff00"
LOG_PREFIX = "dp-edid-reprobe"
FAST_FOR = 2
WINDOW = 10
FAST_SLEEP = 0.25
SLOW_SLEEP = 1.0
DEFAULT_DRM_ROOT = Path("/sys/class/drm")


def connectors(drm_root: Path) -> list[Path]:
    """Top-level DisplayPort connectors with both status and EDID attributes.

    An MST child (card0-DP-1-1) is not something this laptop's direct alt-mode
    link produces, and probing one mid-topology is at best a no-op.
    """

    try:
        matches = sorted(drm_root.glob("card*-DP-[0-9]"))
    except OSError:
        return []
    return [
        connector
        for connector in matches
        if (connector / "status").exists() and (connector / "edid").exists()
    ]


def edid_reads(edid: Path) -> bool:
    try:
        with edid.open("rb") as handle:
            header = handle.read(8)
    except OSError:
        return False
    return header.hex() == EDID_HEADER


def read_status(connector: Path) -> str:
    try:
        return (connector / "status").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def probe(connector: Path, stream: TextIO) -> None:
    try:
        (connector / "status").write_text("detect\n", encoding="utf-8")
    except OSError:
        print(
            f"{LOG_PREFIX}: cannot write detect to {connector.name}",
            file=stream,
        )


def run(
    *,
    drm_root: Path = DEFAULT_DRM_ROOT,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
    stderr: TextIO | None = None,
    window: int = WINDOW,
    fast_for: int = FAST_FOR,
) -> int:
    """Probe waiting connectors within the boot window and return the unit result."""

    stream = sys.stderr if stderr is None else stderr
    started = clock()
    seen = False
    # Connectors caught without an EDID stay pending until their own EDID reads,
    # so a probe that drops one to disconnected cannot be mistaken for a clean pass.
    waiting: set[Path] = set()

    while clock() - started < window:
        for connector in connectors(drm_root):
            seen = True
            if edid_reads(connector / "edid"):
                waiting.discard(connector)
                continue
            # A connector that never reported connected is simply undocked; one
            # that did stays pending even if a probe drops it.
            if read_status(connector) == "connected" or connector in waiting:
                waiting.add(connector)
                probe(connector, stream)

        # An undocked boot exposes the connectors with nothing waiting; a boot
        # started before xe bound has none at all, and there success would be a lie.
        if seen and not waiting:
            return 0

        if clock() - started < fast_for:
            sleeper(FAST_SLEEP)
        else:
            sleeper(SLOW_SLEEP)

    if not waiting:
        print(
            f"{LOG_PREFIX}: no DisplayPort connector appeared in {window}s",
            file=stream,
        )
        return 0

    for connector in sorted(waiting):
        print(
            f"{LOG_PREFIX}: {connector.name} still has no EDID after {window}s "
            f"(status {read_status(connector)})",
            file=stream,
        )
    print(
        f"{LOG_PREFIX}: the session will take the fallback mode; restart greetd to retry",
        file=stream,
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        print(f"usage: {LOG_PREFIX}", file=sys.stderr)
        return 2
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
