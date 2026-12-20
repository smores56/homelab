"""Install the laptop's firewalld zone where firewalld reads it.

The image ships the zone under /usr/share because /etc is never overlaid, so
this copy is the only way the running host gets it, and a unit ordered before
firewalld is what makes the first packet after boot meet the zone rather than a
reload nobody thinks to run.
"""

from __future__ import annotations

import sys
from pathlib import Path

SOURCE = Path("/usr/share/homelab/firewalld/zones/public.xml")
DESTINATION = Path("/etc/firewalld/zones/public.xml")
MODE = 0o644


def install(source: Path = SOURCE, destination: Path = DESTINATION) -> None:
    """Copy the shipped zone to firewalld's directory with its fixed mode."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(source.read_bytes())
    destination.chmod(MODE)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        print("usage: firewall-zones", file=sys.stderr)
        return 2
    try:
        install()
    except OSError as error:
        print(f"firewall-zones: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
