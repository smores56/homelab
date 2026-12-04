"""A Waterfox ``places.sqlite`` small enough to read in a test.

The schema is the shape the pinned browser writes (Places schema 86): the tables
the collector reads, with the columns a real profile has. Two visits over two
places are enough to tell a copy from an empty file, and one ``moz_meta`` row is
enough to prove a second table survives a snapshot.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = (
    "CREATE TABLE moz_places (id INTEGER PRIMARY KEY, url LONGVARCHAR,"
    " title LONGVARCHAR, rev_host LONGVARCHAR, visit_count INTEGER DEFAULT 0,"
    " hidden INTEGER DEFAULT 0 NOT NULL, typed INTEGER DEFAULT 0 NOT NULL,"
    " frecency INTEGER DEFAULT -1 NOT NULL, last_visit_date INTEGER, guid TEXT,"
    " foreign_count INTEGER DEFAULT 0 NOT NULL, url_hash INTEGER DEFAULT 0 NOT NULL,"
    " description TEXT, preview_image_url TEXT, site_name TEXT, origin_id INTEGER,"
    " recalc_frecency INTEGER NOT NULL DEFAULT 0, alt_frecency INTEGER,"
    " recalc_alt_frecency INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE moz_historyvisits (id INTEGER PRIMARY KEY, from_visit INTEGER,"
    " place_id INTEGER, visit_date INTEGER, visit_type INTEGER, session INTEGER,"
    " source INTEGER, triggeringPlaceId INTEGER)",
    "CREATE TABLE moz_origins (id INTEGER PRIMARY KEY, prefix TEXT NOT NULL,"
    " host TEXT NOT NULL, frecency INTEGER NOT NULL, recalc_frecency INTEGER NOT NULL,"
    " alt_frecency INTEGER, recalc_alt_frecency INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE moz_meta (key TEXT PRIMARY KEY, value NOT NULL)",
    "CREATE INDEX moz_places_url_hashindex ON moz_places (url_hash)",
    "CREATE INDEX moz_historyvisits_placedateindex ON moz_historyvisits (place_id, visit_date)",
)

#: 2026-12-04T00:00:00Z in PRTime: microseconds since the Unix epoch.
VISIT_TIME = 1796342400 * 1_000_000


def create_history(path: Path, *, visits: int = 2) -> Path:
    """Write a Places database at ``path`` and return it."""

    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        for statement in SCHEMA:
            connection.execute(statement)
        for index in range(visits):
            connection.execute(
                "INSERT INTO moz_places (id, url, title, visit_count, last_visit_date)"
                " VALUES (?, ?, ?, 1, ?)",
                (index + 1, f"https://example.com/{index}", f"Example {index}", VISIT_TIME),
            )
            connection.execute(
                "INSERT INTO moz_historyvisits (id, place_id, visit_date, visit_type)"
                " VALUES (?, ?, ?, 1)",
                (index + 1, index + 1, VISIT_TIME + index),
            )
        connection.execute(
            "INSERT INTO moz_origins (id, prefix, host, frecency, recalc_frecency)"
            " VALUES (1, 'https://', 'example.com', 100, 0)"
        )
        connection.execute(
            "INSERT INTO moz_meta (key, value) VALUES ('places.database.lastMaintenance', 1)"
        )
        connection.execute("PRAGMA user_version = 86")
        connection.commit()
    finally:
        connection.close()
    return path


def live_history(path: Path, *, rows: int = 1) -> tuple[sqlite3.Connection, Path]:
    """Write a WAL-mode Places database and keep the writer open, as the browser does.

    The returned connection is the live writer: closing it checkpoints the log, so
    a test that wants a database *with* a log must hold it until it has copied.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    connection.execute("PRAGMA journal_mode = WAL")
    for statement in SCHEMA:
        connection.execute(statement)
    for index in range(rows):
        connection.execute(
            "INSERT INTO moz_places (id, url, title, last_visit_date) VALUES (?, ?, ?, ?)",
            (index + 1, f"https://example.com/{index}", f"Example {index}", VISIT_TIME),
        )
        connection.execute(
            "INSERT INTO moz_historyvisits (id, place_id, visit_date) VALUES (?, ?, ?)",
            (index + 1, index + 1, VISIT_TIME + index),
        )
    connection.commit()
    return connection, path


def place_count(path: Path) -> int:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = connection.execute("SELECT COUNT(*) FROM moz_places").fetchone()
    finally:
        connection.close()
    return int(row[0]) if row else 0
