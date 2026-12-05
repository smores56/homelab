"""Raw Thundermail calendar: the provider's own ``.ics`` octets, one page per object.

The transport (``raw/caldav.py``) says what the server answered; this pass decides
what the feed holds. Three rules decide its shape:

* A page is byte-for-byte what the server sent. Nothing is re-derived, so a
  reader sees exactly the object the provider stores, recurrence and all.
* The etag in the listing is the diff key. An unchanged object is accounted for
  without reading its body, so a steady-state pass costs one REPORT per
  collection and no GETs at all.
* A truncated listing is indistinguishable from mass deletion, so the pass
  refuses rather than infer: a recorded collection missing from the home, a
  collection that lists nothing while the ledger holds pages for it, and a
  server that answers ``507`` all stop the pass with nothing committed. An
  object that a complete listing simply stops mentioning keeps its bytes and is
  marked absent with a reason -- never tombstoned, because nothing here supplies
  deletion evidence.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...errors import PublishError, ValidationError
from ..state import FeedState
from .caldav import CalendarClient
from .feed import ABSENCE_NO_TOMBSTONE, FeedRun, write_feed

SOURCE_ID = "thundermail.calendar"
ICS_SUFFIX = ".ics"

#: What a reader wants beside the bytes, read off the object's own content lines.
#: A field the object does not carry is empty; the page bytes stay authoritative.
_FIELDS = ("DTSTART", "DTEND", "SUMMARY")

#: Names the filesystem would read as something other than a page name.
_UNSAFE = frozenset({".", ".."})


def _intact(part: str) -> bool:
    return (
        bool(part)
        and part not in _UNSAFE
        and not part.startswith(".")
        and not any(character in part for character in ("/", "\\", "\r", "\n", "\x00"))
    )


def _page(slug: str, uid: str) -> str:
    """The object's page: the collection's segment, then the uid.

    UID uniqueness is per collection, so the collection is part of the path or an
    invite copy in two calendars collides. The segment comes off the collection
    href, never the display name, which a rename would change into mass absence.
    """

    if not _intact(slug):
        raise ValidationError(f"a collection segment {slug!r} is not a page name")
    if not _intact(uid):
        raise ValidationError(f"an object uid {uid!r} is not a page name")
    return f"{slug}/{uid}{ICS_SUFFIX}"


def _unfolded(payload: bytes) -> list[str]:
    """The object's content lines, a folded continuation rejoined to its line."""

    lines: list[str] = []
    for line in payload.decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _parsed(payload: bytes) -> dict[str, str]:
    """DTSTART, DTEND and SUMMARY as the object writes them, when it writes them.

    The value is the content line's own, parameters dropped and escapes left as
    written: this is the reader's index into the bytes, not a second copy of them.
    """

    found: dict[str, str] = {}
    for line in _unfolded(payload):
        name, separator, value = line.partition(":")
        if not separator:
            continue
        field = name.split(";", 1)[0].strip().upper()
        if field in _FIELDS and field not in found:
            found[field] = value.strip()
    return {
        "dtstart": found.get("DTSTART", ""),
        "dtend": found.get("DTEND", ""),
        "summary": found.get("SUMMARY", ""),
    }


def _metadata(calendar: Mapping[str, str], resource: Mapping[str, str], data: bytes) -> dict:
    return {
        "collection": calendar["href"],
        "href": resource["href"],
        "etag": resource["etag"],
        "uid": resource["uid"],
        **_parsed(data),
    }


def _recorded(feed: FeedState) -> tuple[dict[str, list[Mapping[str, Any]]], dict[str, Any]]:
    """The ledger as the pass needs it: the pages held per collection, and by page."""

    rows = feed.live_rows()
    held: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        held.setdefault(str(row["metadata"].get("collection") or ""), []).append(row)
    return held, {row["object_id"]: row for row in rows}


def collect_thundermail(
    client: CalendarClient,
    feed: FeedState,
    *,
    captured_at: str,
    allow_empty_collection: bool = False,
    allow_missing_collection: bool = False,
) -> FeedRun:
    """One complete pass: diff every collection's listing against ``feed`` and commit.

    ``allow_missing_collection`` and ``allow_empty_collection`` are the operator's
    acknowledgement that a collection really did disappear or really was emptied.
    Without them both are refusals, because a rejected pass costs one run and a
    wrong one costs the feed.
    """

    calendars = client.calendars()
    held, index = _recorded(feed)

    vanished = sorted(href for href in held if href not in {c["href"] for c in calendars})
    if vanished and not allow_missing_collection:
        raise PublishError(
            "the calendar home no longer lists "
            + ", ".join(vanished)
            + "; acknowledge a rename or a deletion with --allow-missing-collection"
        )

    listings = [(calendar, client.listing(calendar["href"])) for calendar in calendars]
    for calendar, resources in listings:
        if resources or allow_empty_collection:
            continue
        if held.get(calendar["href"]):
            raise PublishError(
                f"{calendar['href']} lists no objects while the feed holds "
                f"{len(held[calendar['href']])} pages for it; a truncated listing is "
                "not a deletion, so acknowledge an emptied collection with "
                "--allow-empty-collection"
            )

    listed = 0
    claimed: dict[str, str] = {}
    for calendar, resources in listings:
        for resource in resources:
            page = _page(calendar["slug"], resource["uid"])
            if claimed.setdefault(page, resource["href"]) != resource["href"]:
                raise ValidationError(
                    f"{resource['href']} and {claimed[page]} decode to the one page {page}"
                )
            listed += 1
            row = index.get(page)
            # An object the server gives no etag has no diff key, so it is read
            # every pass rather than trusted to be unchanged.
            if (
                row is not None
                and resource["etag"]
                and row["metadata"].get("etag") == resource["etag"]
            ):
                feed.seen(row)
                continue
            _etag, data = client.get(resource["href"])
            feed.put(page, data, _metadata(calendar, resource, data))

    return write_feed(
        feed,
        source_id=SOURCE_ID,
        objects=listed,
        details={"collections": len(calendars)},
        captured_at=captured_at,
        absence_reason=ABSENCE_NO_TOMBSTONE,
        watermark={"pass": "full", "collections": len(calendars)},
    )
