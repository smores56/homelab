"""The browsing feed's identity, and the row shape its visits are written in.

One page and one source id: ``history.jsonl`` and ``browsing.history``. The id is
what a reader joins on, so it belongs to the feed rather than to the producer that
happened to write a pass, and a visit is one row --
``{ts, url, title, host, visit_count}`` -- written in PRTime's seconds.

Nothing here reads a provider or touches a feed: it is the vocabulary the reader
and the command line share, kept out of the producer so a second producer would
not have to import one.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

SOURCE_ID = "browsing.history"

#: The feed is one page of history rows and the ledger beside it.
HISTORY_PAGE = "history.jsonl"

#: PRTime: microseconds since 1970-01-01 UTC, which is the Unix epoch.
MICROS = 1_000_000


def iso(moment: datetime) -> str:
    """One timestamp spelling everywhere: UTC, seconds, ``Z`` suffix."""

    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def visit_moment(micros: int) -> datetime:
    """The instant a PRTime value names."""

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
