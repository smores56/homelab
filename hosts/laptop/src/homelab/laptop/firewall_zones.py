"""Install the laptop's firewalld zones where firewalld reads them.

The image ships the zones under /usr/share because /etc is never overlaid, so
this copy is the only way the running host gets them, and a unit ordered before
firewalld is what makes the first packet after boot meet the zones rather than a
reload nobody would think to run.
"""

from __future__ import annotations

import sys
from pathlib import Path

ZONES = (
    (
        Path("/usr/share/homelab/firewalld/zones/public.xml"),
        Path("/etc/firewalld/zones/public.xml"),
    ),
    (
        Path("/usr/share/homelab/firewalld/zones/tailnet.xml"),
        Path("/etc/firewalld/zones/tailnet.xml"),
    ),
)
MODE = 0o644


def install(source: Path, destination: Path) -> None:
    """Copy one shipped zone to firewalld's directory with its fixed mode."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(source.read_bytes())
    destination.chmod(MODE)


def install_zones() -> None:
    for source, destination in ZONES:
        install(source, destination)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        print("usage: firewall-zones", file=sys.stderr)
        return 2
    try:
        install_zones()
    except OSError as error:
        print(f"firewall-zones: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
