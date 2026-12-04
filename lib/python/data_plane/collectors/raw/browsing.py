"""Raw browsing history: one Waterfox ``places.sqlite`` copy becomes the browsing feed.

Firefox-family browsers keep history in ``places.sqlite``: one row in
``moz_places`` per URL and one row in ``moz_historyvisits`` per visit. Waterfox
6.7.9 writes schema version 86, and its visit time is PRTime -- microseconds
since the Unix epoch, not Chromium's 1601 base -- so the conversion here is the
one constant this module must not inherit from a Chromium-based collector.

What the copy holds is what the feed carries. Firefox Sync uploads at most the
last 20 visits of a page and expires untouched records on the server, so a synced
profile is not a complete local log; that bound is the provider's and is recorded
as a fidelity limit, not silently windowed here. ``history.jsonl`` holds one JSON
object per visit, newest first, and ``state.json`` names that page, carries the
run and records the ``moz_historyvisits`` high-water mark the pass reached.

``PRAGMA integrity_check`` must answer ``ok`` before anything is written, and a
database naming no user tables publishes nothing. Retention expiry, a user
deleting history and a profile being recreated all look the same from here, so a
page the pass stops enumerating is carried forward with a reason instead of being
tombstoned.
"""

from __future__ import annotations

import sqlite3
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

SOURCE_ID = "browsing.history"

#: The feed is one page of history rows and the ledger beside it.
HISTORY_PAGE = "history.jsonl"

#: PRTime: microseconds since 1970-01-01 UTC, which is the Unix epoch.
MICROS = 1_000_000

FIDELITY_LIMITS: tuple[FidelityLimit, ...] = (
    FidelityLimit(
        field="deletion",
        reason="retention expiry, user deletion and profile recreation are indistinguishable",
    ),
    FidelityLimit(
        field="sync.visits",
        reason="Firefox Sync uploads at most the 20 most recent visits of a page",
    ),
    FidelityLimit(
        field="sync.ttl",
        reason="the server expires a history record untouched for about 60 days",
    ),
    FidelityLimit(
        field="device.unlisted",
        reason="a device with history sync off is invisible to the account",
    ),
    FidelityLimit(
        field="database.raw",
        reason="the feed holds the visits, not the browser's database file",
    ),
)

_LIVE_SUFFIXES = ("-wal", "-shm", "-journal")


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

    Places stores binary values in TEXT-affinity columns (``moz_meta`` among
    them), and sqlite3 decodes every TEXT value before the collector can look at
    it, so the default factory aborts the whole pass with ``Could not decode to
    UTF-8``. A value that decodes stays a string; one that does not stays bytes,
    and the row is still read.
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
    """The instant a ``moz_historyvisits.visit_date`` value names."""

    seconds, remainder = divmod(int(micros), MICROS)
    return datetime.fromtimestamp(seconds, UTC) + timedelta(microseconds=remainder)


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

    Places writes non-UTF-8 bytes into TEXT-affinity columns, and one such title
    must not abort the whole feed.
    """

    return raw.decode("utf-8", "replace")


def _history_rows(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every visit the copy holds, newest first, as one JSON record each."""

    try:
        rows = connection.execute(
            "SELECT v.visit_date, p.url, p.title, p.visit_count"
            " FROM moz_historyvisits AS v JOIN moz_places AS p ON p.id = v.place_id"
            " ORDER BY v.visit_date DESC, v.id DESC"
        ).fetchall()
    except (sqlite3.Error, TypeError, ValueError) as exc:
        # A missing table or a column of the wrong type is a copy this reader does
        # not understand, which is a refusal rather than a traceback in the journal.
        raise PublishError(f"history could not be read: {exc}") from exc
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


def collect_browsing_db(
    database: str | Path,
    feed: FeedState,
    *,
    captured_at: str,
) -> FeedRun:
    """Enumerate one ``places.sqlite`` copy into ``feed`` and commit the pass."""

    path = Path(database)
    _refuse_live_or_partial(path)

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
        high_water = connection.execute("SELECT MAX(id) FROM moz_historyvisits").fetchone()
        counts = {table: _count(connection, table) for table in tables}
    finally:
        connection.close()

    feed.put(
        HISTORY_PAGE,
        b"".join(canonical_json(row) for row in rows),
        {
            "source_id": SOURCE_ID,
            "kind": "history",
            # The provider is a browser signed into one Mozilla account, so the
            # pass sees every synced device, not one host's profile.
            "browser": "waterfox",
            "origin": "mozilla-sync",
            "visits": len(rows),
            "urls": counts.get("moz_places", 0),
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
            "browser": "waterfox",
            "origin": "mozilla-sync",
            "visits": len(rows),
            "urls": counts.get("moz_places", 0),
            "tables": counts,
            "db_sha256": digest,
        },
        # The provider's position: the highest ``moz_historyvisits`` rowid this
        # pass read, stored verbatim. Places renumbers nothing, so a reader can
        # tell which visits are new since the pass that recorded it.
        watermark={"visits_rowid": None if high_water is None else int(high_water[0] or 0)},
    )
