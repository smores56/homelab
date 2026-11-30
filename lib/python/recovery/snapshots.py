"""Latest verified snapshot per unit and the view-to-snapshot path mapping.

The view a family member sees is friendly (`photos/2016/...`), while a restic
snapshot path is the raw backup root (`/var/srv/photos/.zfs/snapshot/r2/...`).
These functions are the only place that translation lives, and they are pure so
the mount and HTTP layers never have to re-derive it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from recovery.units import UNIT_BY_NAME, Unit, snapshot_mountpoint, state_label


class SnapshotError(Exception):
    """A snapshot or view path the reader must refuse."""


@dataclass(frozen=True)
class Snapshot:
    id: str
    short_id: str
    time: str
    paths: tuple[str, ...]

    def primary_path(self, unit: Unit) -> str:
        """The unit's own dataset, or the first backed-up path as a fallback."""
        for path in self.paths:
            if snapshot_mountpoint(path) == unit.primary_mount:
                return path
        return self.paths[0] if self.paths else ""

    def state_paths(self, unit: Unit) -> tuple[tuple[str, str], ...]:
        """The unit's other datasets, labelled and de-duplicated."""
        primary = self.primary_path(unit)
        labels: set[str] = set()
        result: list[tuple[str, str]] = []
        for path in self.paths:
            if path == primary:
                continue
            label = state_label(snapshot_mountpoint(path))
            candidate = label
            suffix = 2
            while candidate in labels:
                candidate = f"{label}-{suffix}"
                suffix += 1
            labels.add(candidate)
            result.append((candidate, path))
        return tuple(result)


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
    return Snapshot(snapshot_id, short_id, time, tuple(paths))


def select_latest(raw_snapshots: Iterable[Any]) -> dict[str, Snapshot]:
    """The newest verified snapshot for each known unit.

    A unit with no verified snapshot is absent, not represented by an empty or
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
            if name not in UNIT_BY_NAME:
                continue
            current = latest.get(name)
            if current is None or (snapshot.time, snapshot.id) > (current.time, current.id):
                latest[name] = snapshot
    return latest


def view_path(snapshot: Snapshot, unit: Unit, relative: str) -> str:
    """Map a path inside a unit view to the snapshot path `restic dump` needs.

    `relative` is everything after the unit name. A leading `_state/<label>/`
    selects that state dataset; everything else is the primary dataset. Empty,
    `.` and `..` components are normalised away or refused, never resolved.
    """
    parts = [part for part in relative.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise SnapshotError("unsafe path")
    if parts and parts[0] == "_state":
        if len(parts) < 2:
            raise SnapshotError("missing state dataset")
        label, rest = parts[1], parts[2:]
        states = dict(snapshot.state_paths(unit))
        if label not in states:
            raise SnapshotError("unknown state dataset")
        base = states[label]
    else:
        base = snapshot.primary_path(unit)
        rest = parts
    if not base:
        raise SnapshotError("snapshot has no paths")
    return "/".join([base.rstrip("/"), *rest]) if rest else base
