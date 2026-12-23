"""The newest verified snapshot per service, in the reader's stable namespace.

A snapshot names the services it covers through its own `unit:<name>` tags and
records their stable paths (`/raw/photos`, `/state/immich`). The reader serves
only that namespace: any snapshot path outside `/raw` or `/state` is not a
service path and drops the snapshot rather than exposing a host path or a
second copy of its data.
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


def _in_service_namespace(path: str) -> bool:
    return (
        path == "/raw" or path.startswith("/raw/") or path == "/state" or path.startswith("/state/")
    )


def view_path(path: str) -> str | None:
    """The view path for one snapshot path, or None when it is not stable.

    The friendly view is the `/raw` and `/state` namespace and nothing is
    translated, so a path outside it has no service name and is dropped.
    """
    return path if _in_service_namespace(path) else None


def view_paths(snapshot: Snapshot) -> tuple[tuple[str, str], ...] | None:
    """Every (view path, snapshot path) pair for one snapshot, or None.

    The view path is the stable snapshot path and the snapshot path is what
    restic mounted. A snapshot with one path outside the service namespace is
    dropped whole, so a service never appears with a partial view.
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
