"""Raw browsing history: one Brave ``History`` copy becomes the browsing feed.

Chromium takes an exclusive lock on ``History`` and keeps most recent writes in
its WAL, so the database that is collected is always a *copy* taken while no
Brave process holds the profile -- at login before launch, and on idle or
shutdown. This module never opens the live file: it refuses a ``-wal`` or
``-journal`` sibling, because their presence means the copy is incomplete, and it
refuses a symlink for the same reason it refuses one anywhere else.

What lands is the readable history, not a table dump: ``history.jsonl`` holds one
JSON object per visit, newest first, and ``state.json`` names that page, carries
the run and records the rowid high-water mark the pass reached. The feed is the
only copy an agent reads, so nothing is windowed or capped -- a visit the browser
still holds is a visit the feed has -- and the bound that used to make the view
small is gone with the view.

``PRAGMA integrity_check`` must answer ``ok`` before anything is written, and a
database naming no user tables publishes nothing. Retention expiry, a user
deleting history and a profile being recreated all look the same from here, so a
page the pass stops enumerating is carried forward with a reason instead of being
tombstoned.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from ...errors import PublishError
from ...model import FidelityLimit
from ..state import FeedState
from .feed import (
    ABSENCE_RETENTION,
    FeedRun,
    canonical_json,
    file_sha256,
    write_feed,
)

SOURCE_ID = "brave.history"

#: The feed is one page of history rows and the ledger beside it.
HISTORY_PAGE = "history.jsonl"

#: Chromium stores a visit time as microseconds since 1601-01-01 UTC, and the
#: difference to the Unix epoch is a constant no timezone can affect.
CHROMIUM_OFFSET = 11_644_473_600
MICROS = 1_000_000

FIDELITY_LIMITS: tuple[FidelityLimit, ...] = (
    FidelityLimit(
        field="deletion",
        reason="retention expiry, user deletion and profile recreation are indistinguishable",
    ),
    FidelityLimit(
        field="device.smoreswork",
        reason="the work Mac is outside agent collection; its history is a declared gap",
    ),
    FidelityLimit(
        field="sync.state",
        reason="the headless Brave Sync profile and its seed are removed, so no sync history exists",
    ),
    FidelityLimit(
        field="database.raw",
        reason="the feed holds the visits, not the browser's database file",
    ),
)

_LIVE_SUFFIXES = ("-wal", "-journal")


def _refuse_live_or_partial(path: Path) -> None:
    if path.is_symlink():
        raise PublishError(f"{path} is a symlink; refusing to follow it")
    if not path.is_file():
        raise PublishError(f"{path} is not a file")
    for suffix in _LIVE_SUFFIXES:
        sibling = path.with_name(path.name + suffix)
        if sibling.exists():
            raise PublishError(
                f"{sibling.name} exists beside the copy; the database is still being written"
            )


def _count(connection: sqlite3.Connection, table: str) -> int:
    escaped = table.replace('"', '""')
    return int(connection.execute(f'SELECT COUNT(*) FROM "{escaped}"').fetchone()[0])


def _decode_text(value: bytes) -> str | bytes:
    """Hand back TEXT that is not UTF-8 as the bytes it is.

    Chromium stores binary values in TEXT-affinity columns (``meta.value`` for
    several keys), and sqlite3 decodes every TEXT value before the collector can
    look at it, so the default factory aborts the whole pass with ``Could not
    decode to UTF-8``. A value that decodes stays a string; one that does not
    stays bytes, and the row is still read.
    """

    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value


def _tables(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return [str(row[0]) for row in rows]


def iso(moment: datetime) -> str:
    """One timestamp spelling everywhere: UTC, seconds, ``Z`` suffix."""

    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def visit_moment(micros: int) -> datetime:
    """The instant a ``visits.visit_time`` value names."""

    seconds, remainder = divmod(int(micros), MICROS)
    return datetime.fromtimestamp(seconds - CHROMIUM_OFFSET, UTC) + timedelta(
        microseconds=remainder
    )


def host_of(url: str) -> str:
    """The host a reader groups by, or empty for an opaque scheme.

    ``urlsplit`` lowercases the host and drops the port, which is what a grouping
    wants; a ``file:`` or ``about:`` visit has none and gets an empty string
    rather than a token that would collide with a real host.
    """

    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        # A malformed authority (`https://[::1` and friends) is not a reason to
        # lose the visit: the URL stays verbatim and the host stays unknown.
        return ""


def _text(raw: bytes) -> str:
    """Decode a TEXT column without losing the row.

    Chromium writes non-UTF-8 bytes into TEXT-affinity columns, and one such
    title must not abort the whole feed.
    """

    return raw.decode("utf-8", "replace")


def _history_rows(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every visit the copy holds, newest first, as one JSON record each."""

    try:
        rows = connection.execute(
            "SELECT v.visit_time, u.url, u.title, u.visit_count"
            " FROM visits AS v JOIN urls AS u ON u.id = v.url"
            " ORDER BY v.visit_time DESC, v.id DESC"
        ).fetchall()
    except (sqlite3.Error, TypeError, ValueError) as exc:
        # A column of the wrong type is a copy this reader does not understand,
        # which is a refusal rather than a traceback in the journal.
        raise PublishError(f"visits could not be read: {exc}") from exc
    return [
        {
            "ts": iso(visit_moment(row[0])),
            "url": str(row[1] or ""),
            "title": str(row[2] or ""),
            "host": host_of(str(row[1] or "")),
            "visit_count": int(row[3] or 0),
        }
        for row in rows
    ]


def collect_brave_db(
    database: str | Path,
    feed: FeedState,
    *,
    device: str,
    profile: str,
    captured_at: str,
) -> FeedRun:
    """Enumerate one Brave history copy into ``feed`` and commit the pass."""

    path = Path(database)
    _refuse_live_or_partial(path)
    if not device.strip() or not profile.strip():
        raise PublishError("a history pass needs a device and a profile")

    digest = file_sha256(path)
    try:
        connection = sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True)
        connection.text_factory = _decode_text
    except sqlite3.Error as exc:
        raise PublishError(f"{path.name} is not a readable SQLite database") from exc
    try:
        try:
            check = connection.execute("PRAGMA integrity_check").fetchall()
        except sqlite3.Error as exc:
            raise PublishError(f"{path.name} is not a readable SQLite database") from exc
        if [tuple(row) for row in check] != [("ok",)]:
            raise PublishError(f"{path.name} fails integrity_check: {check!r}")
        tables = _tables(connection)
        if not tables:
            raise PublishError(f"{path.name} has no user tables")
        rows = _history_rows(connection)
        high_water = connection.execute("SELECT MAX(id) FROM visits").fetchone()
        counts = {table: _count(connection, table) for table in tables}
    finally:
        connection.close()

    feed.put(
        HISTORY_PAGE,
        b"".join(canonical_json(row) for row in rows),
        {
            "source_id": SOURCE_ID,
            "kind": "history",
            "device": device,
            "profile": profile,
            "visits": len(rows),
            "urls": counts.get("urls", 0),
            "tables": counts,
            "db_sha256": digest,
            "captured_at": captured_at,
        },
    )

    return write_feed(
        feed,
        source_id=SOURCE_ID,
        objects=len(rows),
        absence_reason=ABSENCE_RETENTION,
        captured_at=captured_at,
        details={
            "device": device,
            "profile": profile,
            "visits": len(rows),
            "urls": counts.get("urls", 0),
            "tables": counts,
            "db_sha256": digest,
        },
        # The provider's position: the highest ``visits`` rowid this pass read,
        # stored verbatim. Chromium renumbers nothing, so a reader can tell which
        # rows are new since the pass that recorded it.
        watermark={"visits_rowid": None if high_water is None else int(high_water[0] or 0)},
    )


def fidelity_fields() -> Iterable[str]:
    return (
        "urls",
        "visits",
        "visit_source",
        "downloads",
        "keyword_search_terms",
    )


def declared_columns(report_details: Mapping[str, Any]) -> Iterable[str]:
    """The tables a pass actually carried, for a fidelity declaration."""

    tables = report_details.get("tables")
    if not isinstance(tables, Mapping):
        return ()
    return (f"table.{name}" for name in sorted(tables))
