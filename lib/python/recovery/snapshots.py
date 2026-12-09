"""The newest verified snapshot per service, in the reader's stable namespace.

A snapshot names the services it covers through its own `unit:<name>` tags and
records their stable paths (`/raw/photos`, `/state/immich`). A snapshot taken
before SDLC #1380 moved the trees onto those roots records the old stage paths
(`/photos`, `/lib/immich/postgres`); `view_paths` maps them to the same stable
paths, so the view does not change with the snapshot's age.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Snapshot:
    id: str
    short_id: str
    time: str
    paths: tuple[str, ...]


#: The live tree each pre-migration snapshot path names, and the stable path the
#: view serves it at. The keys are the real host paths, because every old family
#: reduces to one: an old stage path drops `/var/srv` or `/var`, and a
#: `<mountpoint>/.zfs/snapshot/<backend>` path carries the mountpoint. A
#: snapshot taken between the state move and the service plane adds `/state`
#: under `/lib`, so both its live trees are keys. The values are the service
#: paths `hosts/server/scripts/storage-layout.sh` declares; a tree the table
#: does not back up has no entry and is never mapped.
#:
#: Keep the map until retention (`--keep-daily 14 --keep-weekly 8
#: --keep-monthly 12`, restic-plane-common.sh) has cycled past 2026-12-09:
#: dropping it earlier would make `view_paths` return None for a snapshot still
#: inside the repositories.
LEGACY_LIVE_PATHS = {
    "/var/srv/files": "/raw/files",
    "/var/srv/photos": "/raw/photos",
    "/var/srv/books": "/raw/books",
    "/var/srv/music": "/raw/music",
    "/var/srv/wallpapers": "/raw/wallpapers",
    "/var/srv/git": "/raw/git",
    "/var/srv/email": "/raw/email",
    "/var/srv/calendar": "/raw/calendar",
    "/var/srv/repo-archive": "/raw/repo-archive",
    "/var/lib/immich/postgres": "/state/immich/postgres",
    "/var/lib/immich/dumps": "/state/immich/dumps",
    "/var/lib/syncthing/config": "/state/syncthing/config",
    "/var/lib/opdshelf": "/state/opdshelf",
    "/var/lib/navidrome": "/state/navidrome",
    "/var/lib/agent/local": "/state/agent/local",
    "/var/lib/agent/general": "/state/agent/general",
    "/var/lib/agent/feeds": "/state/agent/feeds",
    "/var/lib/agent/media": "/state/agent/media",
    "/var/lib/state/immich/postgres": "/state/immich/postgres",
    "/var/lib/state/immich/dumps": "/state/immich/dumps",
    "/var/lib/state/syncthing/config": "/state/syncthing/config",
    "/var/lib/state/opdshelf": "/state/opdshelf",
    "/var/lib/state/navidrome": "/state/navidrome",
    "/var/lib/state/agent/local": "/state/agent/local",
    "/var/lib/state/agent/general": "/state/agent/general",
    "/var/lib/state/agent/feeds": "/state/agent/feeds",
    "/var/lib/state/agent/media": "/state/agent/media",
}


def _in_service_namespace(path: str) -> bool:
    return (
        path == "/raw" or path.startswith("/raw/") or path == "/state" or path.startswith("/state/")
    )


def _legacy_live_path(path: str) -> str | None:
    """The host path an old stage path names, or None for anything else."""
    if path.startswith("/lib/"):
        return "/var/lib/" + path.removeprefix("/lib/")
    if path.count("/") == 1 and path != "/":
        return "/var/srv/" + path.removeprefix("/")
    return None


def view_path(path: str) -> str | None:
    """The view path for one snapshot path, or None when it has no stable name.

    A service-namespace path is already stable. An old stage path maps through
    LEGACY_LIVE_PATHS. A pre-2026-11-30 host path maps by its mountpoint, and
    one the table does not name is None: linking it would expose a host path.
    """
    if _in_service_namespace(path):
        return path
    marker = "/.zfs/snapshot/"
    if marker in path:
        return LEGACY_LIVE_PATHS.get(path.split(marker, 1)[0])
    live = _legacy_live_path(path)
    if live is None:
        return path
    return LEGACY_LIVE_PATHS.get(live, path)


def view_paths(snapshot: Snapshot) -> tuple[tuple[str, str], ...] | None:
    """Every (view path, snapshot path) pair for one snapshot, or None.

    The view path is stable and the snapshot path is what restic mounted, so a
    pre-migration snapshot is served under the service namespace it now has. A
    snapshot with one unmappable host path is dropped whole, so a service never
    appears with a partial view.
    """
    pairs: list[tuple[str, str]] = []
    for path in snapshot.paths:
        view = view_path(path)
        if view is None:
            return None
        pairs.append((view, path))
    return tuple(pairs)


def _snapshot(raw: Any) -> Snapshot | None:
    if not isinstance(raw, dict):
        return None
    tags = raw.get("tags")
    if not isinstance(tags, list) or "verified" not in tags:
        return None
    snapshot_id = raw.get("id")
    short_id = raw.get("short_id")
    time = raw.get("time")
    paths = raw.get("paths")
    if not all(isinstance(value, str) and value for value in (snapshot_id, short_id, time)):
        return None
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        return None
    # A snapshot path is joined below the view root, so only absolute paths
    # with no traversal and no empty component may reach _build_view.
    for path in paths:
        components = path.split("/")
        if not path.startswith("/") or ".." in components or "" in components[1:]:
            return None
    return Snapshot(snapshot_id, short_id, time, tuple(paths))


def select_latest(raw_snapshots: Iterable[Any]) -> dict[str, Snapshot]:
    """The newest verified snapshot for each service its tags name.

    The tags are the whole service list, so a snapshot may name several
    services. A service with no verified snapshot is absent, not represented by
    an empty or unverified snapshot. Ties on time are broken by id so the choice
    is stable.
    """
    latest: dict[str, Snapshot] = {}
    for raw in raw_snapshots:
        snapshot = _snapshot(raw)
        if snapshot is None:
            continue
        tags = raw.get("tags")
        assert isinstance(tags, list)
        for tag in tags:
            if not isinstance(tag, str) or not tag.startswith("unit:"):
                continue
            name = tag.removeprefix("unit:")
            if not name:
                continue
            current = latest.get(name)
            if current is None or (snapshot.time, snapshot.id) > (current.time, current.id):
                latest[name] = snapshot
    return latest
