"""The Mozilla Sync history collection as the browsing feed's page.

``ffsclient list history --decoded --format json`` prints one envelope per
record::

    {"id": "--GptG8uX8sG",
     "modified": "2026-10-20T02:19:43.880000114Z",
     "data": "{\"histUri\": \"https://...\", \"title\": \"...\",
               \"visits\": [{\"date\": 1792462439935267, \"type\": 1}]}"}

``data`` is the decoded payload, a JSON string unless ``--pretty-print`` asked
for an object. ``date`` is PRTime -- microseconds since the epoch -- which is the
unit the feed's rows are written in (``.history``).

The provider keeps a moving window (the last thirty days, at most twenty visits
per URL), so a pass is a merge, never a replacement: a visit that fell out of
the window is not a deletion, and the page this module writes keeps every visit
the feed already held. Anything present twice is one visit, keyed on the URL and
the visit's own timestamp -- the pair a repeat of the same visit cannot change.
That timestamp is written to the second, because the feed's rows carry seconds,
so two visits to one URL inside one second are one row.

An entry the account deleted is kept by the provider as ``{"deleted": true}``: a
record with no URL and no visits. It is skipped and counted, never applied --
this feed does not tombstone a page that stops being enumerated.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from ...errors import PublishError
from ..state import FeedState
from .feed import ABSENCE_RETENTION, FeedRun, canonical_json, write_feed
from .history import HISTORY_PAGE, SOURCE_ID, host_of, iso, visit_moment


def _payload(envelope: Mapping[str, Any]) -> Mapping[str, Any]:
    """The record's cleartext, whether the tool printed it as text or an object."""

    data = envelope.get("data")
    if isinstance(data, Mapping):
        return data
    if isinstance(data, str):
        try:
            decoded = json.loads(data)
        except json.JSONDecodeError as exc:
            raise PublishError(f"a history record carries unreadable data: {exc}") from exc
        if isinstance(decoded, Mapping):
            return decoded
    raise PublishError("a history record carries no readable data")


def _instant(stamp: str) -> datetime:
    """The moment an RFC 3339 ``modified`` names, so a watermark orders by time.

    The string form is not orderable: the provider prints nanoseconds and drops
    trailing zeros, so ``":43.9Z"`` sorts above ``":43.900001Z"`` and a string
    comparison would move the watermark backwards.
    """

    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _visit_date(visit: Any) -> int:
    if not isinstance(visit, Mapping):
        raise PublishError("a history visit is not an object")
    micros = visit.get("date")
    if not isinstance(micros, int) or micros <= 0:
        raise PublishError(f"a history visit carries no usable date: {micros!r}")
    return micros


def _rows_of(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One row per visit in one cleartext record, newest first."""

    url = record.get("histUri")
    if not isinstance(url, str) or not url:
        raise PublishError("a history record carries no URL")
    title = record.get("title")
    title = title if isinstance(title, str) else ""
    visits = record.get("visits")
    if not isinstance(visits, list) or not visits:
        raise PublishError("a history record carries no visits")
    moments = sorted((_visit_date(visit) for visit in visits), reverse=True)
    return [
        {
            "ts": iso(visit_moment(micros)),
            "url": url,
            "title": title,
            "host": host_of(url),
            # The provider drops the visit history it no longer keeps, so the
            # count this pass can prove is the one it carries.
            "visit_count": len(moments),
        }
        for micros in moments
    ]


def _held_rows(feed: FeedState) -> list[dict[str, Any]]:
    """Every row the page already holds; a page the feed never had is empty.

    A page the ledger names but cannot verify is damage, not absence, and
    `FeedState.read` refuses it. Swallowing that refusal would rewrite the page
    from the provider's window alone and lose every visit that fell out of it,
    which is the one loss this feed cannot recover from.
    """

    entry = feed.get(HISTORY_PAGE)
    if entry is None or not entry["present"]:
        return []
    body = feed.read(HISTORY_PAGE)
    rows: list[dict[str, Any]] = []
    for line in body.decode("utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PublishError(f"{HISTORY_PAGE} holds a line no reader can parse: {exc}") from exc
        if not isinstance(row, Mapping) or "url" not in row or "ts" not in row:
            raise PublishError(f"{HISTORY_PAGE} holds a line that is not a visit")
        rows.append(dict(row))
    return rows


def _merged(held: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Both sets as one page: one row per (URL, visit time), newest first.

    The held row wins a tie unless it has no title and the fresh one does: a
    title can arrive with a later pass, and losing it would be a regression the
    provider never asked for.
    """

    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for row in held:
        by_key[(str(row["url"]), str(row["ts"]))] = dict(row)
    for row in fresh:
        key = (row["url"], row["ts"])
        previous = by_key.get(key)
        if previous is None or (not previous.get("title") and row["title"]):
            by_key[key] = dict(row)
    return sorted(by_key.values(), key=lambda row: (row["ts"], row["url"]), reverse=True)


def collect_browsing_sync(
    envelopes: Iterable[Mapping[str, Any]],
    feed: FeedState,
    *,
    captured_at: str,
) -> FeedRun:
    """Merge one Sync history pull into ``feed`` and commit the pass."""

    records = list(envelopes)
    fresh: list[dict[str, Any]] = []
    modified: list[str] = []
    deleted = 0
    for envelope in records:
        if not isinstance(envelope, Mapping):
            raise PublishError("a history record is not an object")
        # A deleted entry is the account's tombstone: `{"deleted": true}`, with
        # no URL and no visits. It is skipped rather than applied, because this
        # feed never tombstones -- a visit that stops being enumerated keeps its
        # bytes and is carried forward with a reason instead -- and it is
        # counted, because "the account is deleting entries" is worth seeing.
        record = _payload(envelope)
        # The watermark is "the newest modification this pull saw", and a
        # tombstone is one: a reader watching it should see the account moving
        # even on a pass whose only changes were deletions.
        stamp = envelope.get("modified")
        if isinstance(stamp, str) and stamp:
            modified.append(stamp)
        if record.get("deleted"):
            deleted += 1
            continue
        fresh.extend(_rows_of(record))

    rows = _merged(_held_rows(feed), fresh)
    urls = len({row["url"] for row in rows})
    details = {
        "origin": "mozilla-sync",
        "records": len(records),
        "deleted_records": deleted,
        "visits": len(rows),
        "urls": urls,
        "captured_at": captured_at,
    }

    feed.put(
        HISTORY_PAGE,
        b"".join(canonical_json(row) for row in rows),
        {
            "source_id": SOURCE_ID,
            "kind": "history",
            **details,
        },
    )

    return write_feed(
        feed,
        source_id=SOURCE_ID,
        objects=len(rows),
        absence_reason=ABSENCE_RETENTION,
        captured_at=captured_at,
        details=details,
        # Observed, never filtered on: the pass reads the provider's whole
        # window, so a missed run recovers by itself and a cursor cannot drag
        # the page backwards.
        watermark={"sync_modified": max(modified, key=_instant) if modified else None},
    )
