"""The newest verified snapshot per restore unit.

A snapshot names the units it covers through its own `unit:<name>` tags and
records every dataset at its stage path (`/photos`, `/lib/immich/postgres`), so
the snapshots selected here already share one flat namespace with the view.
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
    # A stage path is what the view symlinks verbatim, so only absolute paths
    # with no traversal and no empty component may reach _build_view.
    for path in paths:
        components = path.split("/")
        if not path.startswith("/") or ".." in components or "" in components[1:]:
            return None
    return Snapshot(snapshot_id, short_id, time, tuple(paths))


def select_latest(raw_snapshots: Iterable[Any]) -> dict[str, Snapshot]:
    """The newest verified snapshot for each unit its tags name.

    The tags are the whole unit list, so a snapshot may name several units. A
    unit with no verified snapshot is absent, not represented by an empty or
    unverified snapshot. Ties on time are broken by id so the choice is stable.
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
