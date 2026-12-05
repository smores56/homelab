"""Raw collectors: provider bytes, kept verbatim.

A collector enumerates one provider and commits its own complete pass into the
feed it writes (``FeedState``: a page per object and one ``state.json``).

Nothing here normalizes a record: a derived index can always be rebuilt from
these objects, and cannot be rebuilt from a projection that dropped what it did
not understand.
"""

from ..state import ABSENCE_REASON, ABSENT_SINCE
from .browsing import collect_browsing_db
from .browsing_sync import collect_browsing_sync
from .calendar import collect_calendar
from .feed import (
    ABSENCE_NO_TOMBSTONE,
    ABSENCE_PROVIDER_WINDOW,
    ABSENCE_RETENTION,
    FeedRun,
    canonical_json,
    write_feed,
)
from .finance import collect_simplefin

__all__ = [
    "ABSENCE_NO_TOMBSTONE",
    "ABSENCE_PROVIDER_WINDOW",
    "ABSENCE_REASON",
    "ABSENCE_RETENTION",
    "ABSENT_SINCE",
    "FeedRun",
    "canonical_json",
    "write_feed",
    "collect_browsing_db",
    "collect_browsing_sync",
    "collect_calendar",
    "collect_simplefin",
]
