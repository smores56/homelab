"""What one collector pass is: its report, and the writer that commits it.

A feed is the provider's own bytes, one page per object, and ``state.json``
naming them. Nothing here normalizes: the page names and payloads are the
collector's, and a reader only verifies that what it returns is what the ledger
recorded.

The one policy here is the answer to "where did it go?", and it is the ledger's
(``data_plane.collectors.state``) to enforce:

* An object the pass no longer enumerates is dropped only with a *tombstone*,
  and a tombstone is evidence of deletion the provider supplied. Maildir
  expunges and explicit ``deleted`` flags are that evidence.
* Retention expiry, a bounded 90-day finance window, a user deleting history in
  Brave, and an SDK that simply stops listing an event are *not* evidence. Those
  pages keep their bytes and are marked absent with one of the three reasons, so
  a Restic retention window can never quietly erase the last copy of something
  the provider stopped mentioning.

``write_feed`` is the feed's commit; ``commit_pass`` is the same pass against the
replica store a collector still writes until it cuts over (SDLC #1207-#1209).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...errors import PublishError, ValidationError
from ..state import (
    ABSENCE_NO_TOMBSTONE,
    ABSENCE_PROVIDER_WINDOW,
    ABSENCE_RETENTION,
    FeedState,
    canonical_json,
)

__all__ = [
    "ABSENCE_NO_TOMBSTONE",
    "ABSENCE_PROVIDER_WINDOW",
    "ABSENCE_RETENTION",
    "CollectReport",
    "FeedRun",
    "canonical_json",
    "commit_pass",
    "file_sha256",
    "refuse_nonempty_dir_entries",
    "resolve_source_dir",
    "write_feed",
]


@dataclass(frozen=True)
class CollectReport:
    """What one enumeration produced."""

    source_id: str
    objects: int
    carried: int
    deleted: int
    details: Mapping[str, Any] = field(default_factory=dict)
    #: The committed replica version, or None when this pass committed nothing.
    version: int | None = None
    #: Whether this pass moved a row, and so moved ``version`` and ``snapshot``.
    #: None when nothing was committed: a dry run has no answer to give.
    changed: bool | None = None


def commit_pass(
    state,
    *,
    source_id: str,
    objects: int,
    details: Mapping[str, Any],
    captured_at: str,
    absence_reason: str | None = None,
    deleted: int | None = None,
) -> CollectReport:
    """Commit one complete pass and report it, or report a dry run and commit none.

    Every raw collector enumerates its whole provider, so every one of them is a
    complete pass: what it did not see must be tombstoned by the collector or
    carried by ``absence_reason``. ``deleted`` lets a collector report deletions
    in its own unit (entities, not objects) when that differs from the number of
    tombstoned rows.
    """

    if state.dry_run:
        return CollectReport(
            source_id=source_id,
            objects=objects,
            carried=0,
            deleted=deleted or 0,
            details=details,
        )
    stats = state.commit(complete=True, absence_reason=absence_reason, captured_at=captured_at)
    return CollectReport(
        source_id=source_id,
        objects=objects,
        carried=stats.absent,
        deleted=stats.tombstoned if deleted is None else deleted,
        details=details,
        version=stats.version,
        changed=stats.changed,
    )


@dataclass(frozen=True)
class FeedRun:
    """What one committed pass left in a feed."""

    source_id: str
    objects: int
    written: int
    carried: int
    deleted: int
    run_at: str
    watermark: Any
    details: Mapping[str, Any] = field(default_factory=dict)


def write_feed(
    state: FeedState,
    *,
    source_id: str,
    objects: int,
    details: Mapping[str, Any],
    captured_at: str,
    absence_reason: str | None = None,
    deleted: int | None = None,
    watermark: Any = None,
) -> FeedRun:
    """Commit one complete pass into the feed and report it, or report a dry run.

    ``watermark`` is the caller's own notion of where the provider was -- a
    UIDVALIDITY and highest UID, a sync cursor, a bounded window, a rowid -- and
    this writer only stores it. ``deleted`` lets a collector report deletions in
    its own unit (entities, not pages) when that differs from the tombstones.
    """

    if state.dry_run:
        return FeedRun(
            source_id=source_id,
            objects=objects,
            written=0,
            carried=0,
            deleted=deleted or 0,
            run_at=captured_at,
            watermark=watermark,
            details=details,
        )
    stats = state.commit(
        complete=True,
        absence_reason=absence_reason,
        captured_at=captured_at,
        watermark=watermark,
    )
    return FeedRun(
        source_id=source_id,
        objects=objects,
        written=stats.written,
        carried=stats.carried,
        deleted=stats.deleted if deleted is None else deleted,
        run_at=captured_at,
        watermark=watermark,
        details=details,
    )


def resolve_source_dir(root: str | Path, label: str) -> Path:
    """A collector's input directory, or a refusal naming what was missing."""

    path = Path(root)
    if path.is_symlink():
        raise PublishError(f"{label} {path} is a symlink; refusing to follow it")
    if not path.is_dir():
        raise PublishError(f"{label} {path} is not a directory")
    return path


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def refuse_nonempty_dir_entries(entries: Iterable[os.DirEntry[str]], label: str) -> None:
    """A directory the collector should have consumed and did not."""

    leftovers = [entry.name for entry in entries]
    if leftovers:
        raise ValidationError(f"{label} has unconsumed entries: {', '.join(sorted(leftovers))}")
