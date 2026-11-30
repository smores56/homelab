"""The ten restore units and the primary dataset each one presents.

The storage layout is the source of truth: `hosts/server/scripts/storage-layout.sh`
owns `units` and `unit_datasets`. This file is the reader's small copy of the
primary dataset per unit; the tests hold it to that script.
"""

from __future__ import annotations

from dataclasses import dataclass

SNAPSHOT_SUFFIX = "/.zfs/snapshot/r2"


@dataclass(frozen=True)
class Unit:
    name: str
    label: str
    primary_mount: str


UNITS = (
    Unit("files", "Files", "/var/srv/files"),
    Unit("photos", "Photos", "/var/srv/photos"),
    Unit("books", "Books", "/var/srv/books"),
    Unit("music", "Music", "/var/srv/music"),
    Unit("wallpapers", "Wallpapers", "/var/srv/wallpapers"),
    Unit("git", "Git", "/var/srv/git"),
    Unit("apps", "Apps", "/var/srv/apps"),
    Unit("repo-archive", "Repo archive", "/var/srv/repo-archive"),
    Unit("agent-local", "Agent local", "/var/lib/agent/local"),
    Unit("agent-general", "Agent general", "/var/lib/agent/general"),
)
UNIT_BY_NAME = {unit.name: unit for unit in UNITS}


def snapshot_mountpoint(path: str) -> str:
    """The dataset mountpoint a restic backup path came from, when it has the suffix."""
    if path.endswith(SNAPSHOT_SUFFIX):
        return path[: -len(SNAPSHOT_SUFFIX)]
    return path


def state_label(mountpoint: str) -> str:
    """A stable, readable label for a unit's non-primary dataset."""
    parts = tuple(part for part in mountpoint.split("/") if part)
    if len(parts) >= 4 and parts[:3] == ("var", "lib", "immich"):
        return f"immich-{parts[3]}"
    if len(parts) >= 4 and parts[:3] == ("var", "lib", "syncthing"):
        return "syncthing-" + "-".join(parts[3:])
    if len(parts) >= 4 and parts[:3] == ("var", "lib", "agent"):
        return f"agent-{parts[3]}"
    return parts[-1] if parts else "state"
