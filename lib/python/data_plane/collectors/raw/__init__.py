"""Raw collectors: provider bytes, kept verbatim.

A collector enumerates one provider and commits its own complete pass -- into the
feed it is cutting over to (``FeedState``: a page per object and one
``state.json``), or into the replica store it still writes (``ReplicaState``)
until it does.

Nothing here normalizes a record: a derived index can always be rebuilt from
these objects, and cannot be rebuilt from a projection that dropped what it did
not understand.
"""

from ..state import ABSENCE_REASON, ABSENT_SINCE
from .brave import collect_brave_db
from .calendar import collect_calendar
from .feed import (
    ABSENCE_NO_TOMBSTONE,
    ABSENCE_PROVIDER_WINDOW,
    ABSENCE_RETENTION,
    CollectReport,
    FeedRun,
    canonical_json,
    commit_pass,
    write_feed,
)
from .finance import collect_simplefin
from .mail import collect_maildir
from .media import MAX_MEDIA_OBJECTS
from .music import collect_music
from .notes import collect_notes
from .photos import collect_photos
from .tasks import collect_tasks

__all__ = [
    "ABSENCE_NO_TOMBSTONE",
    "ABSENCE_PROVIDER_WINDOW",
    "ABSENCE_REASON",
    "ABSENCE_RETENTION",
    "ABSENT_SINCE",
    "MAX_MEDIA_OBJECTS",
    "CollectReport",
    "FeedRun",
    "commit_pass",
    "canonical_json",
    "write_feed",
    "collect_brave_db",
    "collect_calendar",
    "collect_maildir",
    "collect_music",
    "collect_notes",
    "collect_photos",
    "collect_simplefin",
    "collect_tasks",
]
