"""Push-based mail collection: IMAP IDLE in, one committed feed out.

The far side is the provider's own IMAPS server, dialled by name from the
collectors' egress network and verified against the system trust store. It
reports the whole mailbox's metadata over IMAP and pushes ``EXISTS``/``EXPUNGE``
to an IDLE-ing session, but only for the folder that session selected, which is
why the service holds one connection per folder and why every pass still
enumerates all of them.

Three properties matter more than the happy path:

* The UID is the object key and the message's own date and bytes are its
  address: ``<YYYY>/<YYYYMMDDTHHMMSSZ>-<digest>.eml`` under the pages root.
  Within one UIDVALIDITY a UID never changes and never comes back, so a row is
  stable for as long as "this key is gone" means anything, and the address does
  not move when the provider re-files a message between folders. A UIDVALIDITY
  that differs from the one the folder's ledger recorded raises ``EpochError``:
  every UID was renumbered, and publishing that as deletion would record a mass
  tombstone that never happened.
* A body is fetched only when no page of the feed holds its message. The rest are
  left in place -- the page keeps its bytes, so a pass over a steady mailbox costs
  one LIST, one SEARCH and one FLAGS fetch per folder, not a re-download. A flag
  change is a metadata update, and only when the flags actually moved.
* A UID that disappeared from a folder whose UIDVALIDITY did not change is an
  expunge, and the only thing this collector tombstones. A whole folder that
  disappeared is a refusal: nothing on this host can remove one, so the mailbox
  was replaced or is half written. A folder that still exists and lists *nothing*
  is a refusal as well, because an empty reading is what the provider looks like
  while it catches up after a restart, and treating it as an expunge deletes the
  feed's copy of a mailbox; ``--allow-empty-folder`` is how an operator records
  one that really was emptied, and ``--allow-missing-folder`` is the same
  recording for a folder the provider stopped listing: it keeps its pages and its
  ledger, and the absence lands in ``feeds/mail/state.json`` rather than refusing
  every pass until a systemd unit exhausts ``StartLimitBurst``.

``collect_mailbox`` commits one complete pass into the feed: the folder's pages,
its expunges as explicit tombstones and the next watermark land together or not
at all. One folder is one feed -- ``feeds/mail/<folder>/`` -- because a feed's
ledger is loaded and rewritten whole on every pass: the whole mailbox in one
``state.json`` is a document of hundreds of megabytes that a debounced pass
rewrites after every pushed message, and a folder is the largest unit the
provider ever re-reads at once.

What the split does not bound is the write: a pass walks every folder and every
folder's ledger is rewritten whole, so ~119 MB of ledger per pass at 300k pages
is unchanged. What it buys is peak resident memory, a smaller single atomic
write, and a reconcile scoped to the folder whose UIDVALIDITY moved.

What the split lost, ``feeds/mail/state.json`` restores. ``collect_mailbox``
writes it after the folder loop and nowhere else -- one small document naming
every folder's watermark, count and run, whether the pass finished, and which
folders are recorded absent -- so there is a file that speaks for the mailbox
and not only for one folder of it. It is derived from the folder ledgers and
never contradicts them.

``feeds/mail/recent.jsonl`` answers the other question a reader has -- "what
arrived today?" -- without walking a tree of a third of a million pages: the
newest ``RECENT`` messages across every folder, one line each, newest first,
with the header fields a shell needs to decide what to open. It is built from
the ledgers the pass already loaded and from the bytes it already fetched, so a
steady pass reads no page and fetches no body to write it; a page written before
the index existed is read once, header block only, and never again.
"""

from __future__ import annotations

import argparse
import email.parser
import email.policy
import email.utils
import heapq
import imaplib
import itertools
import json
import re
import signal
import socket
import ssl
import sys
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from ...errors import DataPlaneError, EpochError, PublishError, ValidationError
from ..raw.feed import FeedRun, write_feed
from ..state import (
    FEED_STATE_NAME,
    FeedState,
    mailbox_lock,
    reclaim_orphans,
    write_atomic,
    write_ledger,
)

#: The source this feed is: one id for the mailbox document and every folder feed.
SOURCE_ID = "thundermail.mail"

#: Why a folder's absence is recorded rather than read as deletion: the provider
#: stopped listing it, which says nothing about its messages. The folder keeps
#: its pages and its ledger, and the absence is one dated entry in the mailbox
#: document until the provider lists the folder again.
ABSENT_FOLDER_REASON = "provider-lists-no-folder"

#: How many messages ``recent.jsonl`` describes. The feed is not bounded -- it
#: holds every message the provider lists -- and the window is: a shell reads a
#: window, and a window of 5000 lines answers "what arrived today?" in one file
#: instead of a walk over every page of every folder.
RECENT = 5000

#: The mailbox's newest-first index, beside the mailbox document and the folder
#: feeds. Written with every pass, replaced whole, and read by a shell.
RECENT_INDEX = "recent.jsonl"

#: How much of a page a backfill reads. The read stops at the blank line that
#: ends the header block long before this, so the cap only bounds a page whose
#: headers are pathological.
HEADER_BYTES = 64 * 1024

_STAMP = "%Y-%m-%dT%H:%M:%SZ"

#: What a page's metadata keeps: the message's own fields. The folder's
#: constants -- ``folder``, ``source_id``, ``uidvalidity`` -- are one value on
#: every page of a ledger and the ledger and its watermark already state them,
#: and ``size`` is the page entry's.
PAGE_METADATA = ("key", "flags", "message_id", "date", "captured_at")

#: An account exposes a handful of folders. One thread and one socket per folder
#: is the point of IDLE, but it must not scale with a mailbox that somehow grew
#: thousands: past this the collector sweeps instead of idling. The account allows
#: 16 concurrent sessions across IMAP, POP3 and Sieve, so the watchers take half
#: of it and leave the rest to the pass connection, agent-media and a human.
MAX_IDLE_FOLDERS = 8

#: How long a connect, a command and a single unmatched read may wait. The
#: provider ends an IDLE session it has held for 1800 s, so this is the socket's
#: backstop and not the refresh: a socket silent that long is dead even though
#: nothing said so.
IDLE_READ_TIMEOUT = 1800.0

#: How long one IDLE command is held before the collector re-issues it. The
#: provider's idle timeout is 1800 s and it ends such a session with ``* BYE``;
#: re-issuing from this side is one command where a reconnect is a session, and a
#: session is one of the account's 16.
IDLE_REFRESH = 1500.0

#: Publication latency while events keep arriving: a folder that changes every
#: second would otherwise push the debounce deadline out forever.
BURST_SECONDS = 300.0

#: How often the service wakes to look at its clock. Events are counted, not
#: awaited, so a short poll is both simpler than a condition variable and enough
#: for a debounce measured in seconds.
PUBLISH_POLL = 0.5

BACKOFF_BASE = 1.0
BACKOFF_CAP = 60.0

#: How many newly fetched bodies between progress lines. The first pass over a
#: real mailbox is tens of thousands of fetches and commits nothing until the
#: last one lands, so one line per folder leaves an hour-long folder looking
#: exactly like a wedged one.
FETCH_PROGRESS = 500

#: How many messages one pass accumulates before it commits them. Each commit
#: rewrites the folder's whole ledger, so a 70,000-message folder at 500 is 140
#: full rewrites; and what a provider limit throws away is one batch, not the
#: pass that fetched it.
COMMIT_BATCH = 2000

#: A LIST line as ``imaplib`` hands it over: the flags, the delimiter, and the
#: name -- which the server may send quoted (with ``\\"`` and ``\\\\`` escaped) or
#: as the bare atom after the delimiter.
_LIST_NAME = re.compile(
    rb'^(?:\([^)]*\)|NIL)\s+(?:"(?:[^"\\]|\\.)*"|NIL)\s+(?:"((?:[^"\\]|\\.)*)"|([^\s"]+))\s*$',
    re.I,
)
_LIST_ESCAPE = re.compile(rb"\\(.)")
_LINE_UID = re.compile(rb"\bUID (\d+)\b")
_LINE_FLAGS = re.compile(rb"FLAGS \(([^)]*)\)")
#: The three responses that say the selected folder moved. A ``FETCH`` is a flag
#: or a new message; ``EXISTS`` and ``EXPUNGE`` are the message count.
_IDLE_CHANGE = re.compile(rb"^\* \d+ (?:EXISTS|EXPUNGE|FETCH)\b", re.I)
_IDLE_TAGS = itertools.count(1)


# --------------------------------------------------------------------------- #
# Pure rules: object keys, UIDs, flags, headers
# --------------------------------------------------------------------------- #


def validate_folder(folder: str) -> str:
    """A folder name this feed can carry, as itself, in metadata.

    The name is recorded verbatim: it is what a reader searches and what its
    ledger is keyed by. Only the *directory* has constraints, and those are
    ``folder_key``'s.
    """

    if not isinstance(folder, str) or not folder.strip():
        raise ValidationError("an IMAP folder name is empty")
    if folder in {".", ".."}:
        raise ValidationError(f"folder name {folder!r} is a path segment")
    if "\x00" in folder:
        raise ValidationError(f"folder {folder!r} contains NUL")
    return folder


def folder_key(folder: str) -> str:
    """The folder as it names one feed's directory.

    A provider nests folders, so the name may contain ``/`` or ``:``, and neither
    can be a path component here: a ``/`` would nest one feed inside another's
    tree, and a ``::`` inside a folder makes one name match two folders'
    prefixes, which is how a folder gets silently emptied. Such a name is
    percent-encoded behind a leading ``%``, which no plain name can start with,
    so the encoded and the plain forms cannot collide and every flat folder keeps
    the directory it had before.
    """

    if not any(character in folder for character in ("/", ":", "%")):
        return folder
    return "%" + quote(folder, safe="")


def folder_of(key: str) -> str:
    """The folder a feed directory holds: ``folder_key``'s inverse.

    Only an encoded key is decoded: ``folder_key`` puts a ``%`` in front of every
    name it rewrites, and no plain folder name starts with one.
    """

    return unquote(key[1:]) if key.startswith("%") else key


def _uids(values: Iterable[str]) -> set[str]:
    result: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.isdigit() or int(value) < 1:
            raise ValidationError(f"IMAP UID {value!r} is not a positive integer")
        result.add(value)
    return result


def _uid_order(uid: str) -> int:
    return int(uid)


def uid_diff(previous: Iterable[str], current: Iterable[str]) -> tuple[list[str], list[str]]:
    """``(added, removed)`` UIDs, each in numeric order.

    Numeric, not lexicographic: UID 10 follows UID 9, and a string sort would put
    it between 1 and 2 in every report and every tombstone list.
    """

    earlier = _uids(previous)
    now = _uids(current)
    return (
        sorted(now - earlier, key=_uid_order),
        sorted(earlier - now, key=_uid_order),
    )


def normalize_flags(values: Iterable[str]) -> tuple[str, ...]:
    """Sorted and deduplicated, with the padding IMAP's list syntax leaves."""

    return tuple(sorted({flag for flag in (value.strip() for value in values) if flag}))


def _header_text(header: Any, field: str) -> str:
    """One decoded header field, folded to a single line.

    ``policy.default`` is what decodes RFC 2047 and a charset the message names
    but nobody knows. A field that still refuses to decode is empty rather than a
    failed pass: one broken header must not cost the other 4999 their entry.
    """

    try:
        return " ".join(str(header.get(field, "")).split())
    except LookupError, TypeError, UnicodeError, ValueError:
        return ""


def message_header(raw: bytes) -> tuple[str, str, tuple[str, str, str]]:
    """``(Message-ID, Date, (From, To, Subject))`` from one parse of the header block.

    The first two are the ledger's, the last three are the index's, and one parse
    serves both: a pass pays this once per fetched body, and a page that is
    fetched is exactly a page that enters the index.
    """

    header = email.parser.BytesHeaderParser(policy=email.policy.default).parsebytes(raw)
    message_id = str(header.get("Message-ID") or header.get("Message-Id") or "").strip()
    date = str(header.get("Date") or "").strip()
    summary = tuple(_header_text(header, field) for field in ("From", "To", "Subject"))
    return message_id, date, summary


def message_headers(raw: bytes) -> tuple[str, str]:
    """``(Message-ID, Date)`` from the stored bytes, as the Maildir collector reads them."""

    message_id, date, _ = message_header(raw)
    return message_id, date


def _instant(date: str, captured_at: str) -> float:
    """When a message dates itself, as an instant; 0 when it dates itself nowhere.

    ``date`` is whatever the sender wrote, in RFC 5322's syntax, and the index is
    newest-first by it. A message with no usable one is stamped with the capture
    time, which is when the feed first held it: later than the message before it
    and earlier than everything that came after.
    """

    for value in (date, captured_at):
        if not isinstance(value, str) or not value.strip():
            continue
        stamp = None
        try:
            stamp = email.utils.parsedate_to_datetime(value)
        except TypeError, ValueError:
            stamp = None
        if stamp is None:
            try:
                stamp = datetime.fromisoformat(value)
            except ValueError:
                continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return stamp.astimezone(UTC).timestamp()
    return 0.0


def _iso(instant: float) -> str:
    """An instant as ``recent.jsonl`` writes it, and ``""`` where there is none.

    Sorted text, not the sender's own Date line: a shell compares the index's
    dates to its own clock, and RFC 5322's ``Date`` is in no sortable order.
    """

    if instant <= 0:
        return ""
    return datetime.fromtimestamp(instant, UTC).strftime(_STAMP)


# --------------------------------------------------------------------------- #
# The collector
# --------------------------------------------------------------------------- #


class Mailbox(ABC):
    """The IMAP operations one collection pass needs.

    The seam is deliberately this small. The tests script a mailbox instead of
    mocking ``imaplib``, so every branch of the collector runs against a
    provider-shaped object, and the real implementation is the thin wrapper below.
    """

    @abstractmethod
    def folders(self) -> list[str]:
        """Every selectable folder, in LIST order."""

    @abstractmethod
    def select(self, folder: str) -> int:
        """Select ``folder`` read-only and return its UIDVALIDITY."""

    @abstractmethod
    def uid_search_all(self) -> list[str]:
        """Every UID in the selected folder, as decimal strings."""

    @abstractmethod
    def uid_fetch(self, uid: str) -> bytes:
        """The selected folder's message body for ``uid``, as the provider sent it."""

    @abstractmethod
    def uid_flags(self) -> dict[str, tuple[str, ...]]:
        """Every UID in the selected folder mapped to its flags."""


def _announce(progress: Callable[[str], None], heading: str, text: str) -> None:
    """Hand ``progress`` a line that keeps the folder it belongs to."""

    progress(f"{heading}: {text}")


@dataclass(frozen=True)
class Recent:
    """One message as ``recent.jsonl`` describes it, and the address holding its bytes.

    ``headers`` is what this pass fetched: a page already in the feed states its
    summary in the last index or, failing that, in its own header block, and the
    pass never re-reads a body to fill this in.
    """

    mailbox: str
    page: str
    key: str
    size: int
    instant: float
    headers: tuple[str, str, str] | None = None


@dataclass(frozen=True)
class FolderReport:
    """What one folder contributed to a pass."""

    folder: str
    uidvalidity: int
    uid: int
    objects: int
    carried: int
    written: int
    deleted: int
    #: This folder's newest ``RECENT`` messages, newest first: what it offers the
    #: mailbox index. Bounded here rather than there, because a folder is the
    #: largest unit a pass holds at once.
    recent: tuple[Recent, ...] = ()


def folder_feed(root: str | Path, folder: str) -> Path:
    """The directory one folder's ledger owns."""

    return Path(root) / folder_key(folder)


#: How much of the digest a page's name carries. Sixteen hex characters is 64
#: bits of a sha256, and the writer verifies the bytes at that address before it
#: reuses them, so a collision is refused rather than served.
PAGE_DIGEST = 16


def page_for(uid: str) -> str:
    """One message's object id: the folder's own name for it."""

    return uid


def mail_page(key: str, metadata: Mapping[str, Any], digest: str) -> str:
    """Where one message's bytes live: its own UTC date, then its digest.

    A shell reads the tree in time order by name, and neither half of the name
    moves when the provider re-files the message: the date is the sender's own.
    A message that dates itself nowhere has no time order to give, so it is
    bucketed before everything -- the capture time would be this pass's, and a
    message re-filed into another folder would land at a new address. The digest
    is what makes two deliveries of one message a single file, and what breaks a
    tie between the many messages that share a second.
    """

    instant = _instant(str(metadata.get("date") or ""), "")
    stamp = (
        datetime.fromtimestamp(instant, UTC).strftime("%Y%m%dT%H%M%SZ")
        if instant > 0
        else "00000000T000000Z"
    )
    return f"{stamp[:4]}/{stamp}-{digest[:PAGE_DIGEST]}.eml"


def _consider(window: list[tuple[float, int, Recent]], entry: Recent) -> None:
    """Offer one message to a folder's bounded window, keeping the newest ``RECENT``.

    A list of the folder's pages would be the folder in memory; this is a heap
    whose root is the oldest candidate, so a message that cannot be in the window
    costs one comparison and no memory at all.
    """

    item = (entry.instant, _uid_order(entry.key), entry)
    if len(window) < RECENT:
        heapq.heappush(window, item)
    elif item[:2] > window[0][:2]:
        heapq.heapreplace(window, item)


def _newest(window: list[tuple[float, int, Recent]]) -> tuple[Recent, ...]:
    """The window as the index writes it: newest first, ties broken by UID."""

    return tuple(entry for _, _, entry in sorted(window, key=lambda item: item[:2], reverse=True))


def collect_folder(
    mailbox: Mailbox,
    folder: str,
    state: FeedState,
    captured_at: str,
    progress: Callable[[str], None] | None = None,
    *,
    allow_empty: bool = False,
) -> FolderReport:
    """Write one folder's changes into its feed and commit them.

    ``progress`` is told how far a fetch sweep has got, every ``FETCH_PROGRESS``
    new bodies. The sweep commits every ``COMMIT_BATCH`` messages, so a provider
    limit that ends it keeps the batch before the limit and the retry fetches
    only what the limit cut off.
    """

    validate_folder(folder)
    epoch = mailbox.select(folder)
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 1:
        raise PublishError(f"folder {folder}: SELECT returned no positive UIDVALIDITY")

    held = {str(row["metadata"].get("key")): row for row in state.live_rows()}
    watermark = state.watermark
    known = watermark.get("uidvalidity") if isinstance(watermark, Mapping) else None
    if isinstance(known, int) and known != epoch:
        raise EpochError(
            f"folder {folder} uidvalidity changed {known} -> {epoch}; "
            "every UID was renumbered, so reconcile the source as a new epoch"
        )
    # The epoch is the folder watermark's and no longer repeated on every page,
    # so a ledger that lost its watermark cannot say which epoch a missing UID
    # belonged to: nothing is tombstoned, and the commit refuses for want of one
    # rather than mass-deleting what it cannot date.
    stable = isinstance(known, int)

    previous_uids = sorted(held, key=_uid_order)
    current = _uids(mailbox.uid_search_all())

    if previous_uids and not current and not allow_empty:
        # A folder that still exists and lists nothing is what the provider
        # looks like while it catches up after a restart, and it is
        # indistinguishable from a provider-side expunge of every message in it.
        # Taking the second reading would delete the feed's copy of the mailbox,
        # so the pass refuses and the stream retries: a real expunge keeps
        # looking empty and is recorded only by an operator who says so.
        raise PublishError(
            f"folder {folder}: the feed holds {len(previous_uids)} messages "
            "and the provider listed none. An empty listing is not an expunge "
            "of everything; rerun with --allow-empty-folder "
            f"{folder} to record it"
        )
    added, removed = uid_diff(previous_uids, current)
    added_set = set(added)

    # One FLAGS fetch for the whole folder, before any body: a per-UID call is N
    # round trips for the same information, and flags change without the bytes.
    flags = {uid: normalize_flags(values) for uid, values in mailbox.uid_flags().items()}

    carried = 0
    fetched = 0
    written = 0
    handled = 0
    sweep_started = time.monotonic()
    # What this folder offers the mailbox index, bounded as it grows.
    window: list[tuple[float, int, Recent]] = []
    for uid in sorted(current, key=_uid_order):
        if handled and handled % COMMIT_BATCH == 0:
            # A batch, not a pass: absence is the commit at the end's to record,
            # and the watermark is the floor this folder already had -- a mid-pass
            # commit that wrote None would erase the epoch the next pass refuses a
            # renumbering against.
            written += state.commit(
                absent=False, captured_at=captured_at, watermark=watermark
            ).written
        handled += 1
        key = page_for(uid)
        wanted = list(flags.get(uid, ()))
        if uid not in added_set:
            # The body is the provider's bytes and the capture time is when this
            # UID first arrived, so neither moves. Flags are the one field an
            # existing message updates: reading a message has to be visible
            # without a re-fetch -- and a UID the FLAGS response did not mention
            # keeps the flags it had rather than being read as flagless.
            # Only the fields a page keeps. A row written by an older ledger
            # still carries the per-folder constants and the duplicate size; this
            # pass rewrites the ledger anyway, so they go here without a re-fetch.
            metadata = {
                name: held[uid]["metadata"][name]
                for name in PAGE_METADATA
                if name in held[uid]["metadata"]
            }
            if uid in flags:
                metadata["flags"] = wanted
            # Every page the feed still holds is recorded as seen, so a complete
            # commit can tell "unchanged" from "gone"; an unchanged page writes
            # nothing, because the ledger compares it before it updates.
            state.seen(held[uid], metadata)
            size = held[uid]["size"]
            _consider(
                window,
                Recent(
                    mailbox=folder,
                    page=held[uid]["address"],
                    key=uid,
                    size=size if isinstance(size, int) else -1,
                    instant=_instant(str(metadata.get("date") or ""), captured_at),
                ),
            )
            carried += 1
            continue
        raw = mailbox.uid_fetch(uid)
        message_id, date, summary = message_header(raw)
        address = state.put(
            key,
            raw,
            {
                "key": uid,
                "flags": wanted,
                "message_id": message_id,
                "date": date,
                "captured_at": captured_at,
            },
        )
        _consider(
            window,
            Recent(
                mailbox=folder,
                page=address,
                key=uid,
                size=len(raw),
                instant=_instant(date, captured_at),
                headers=summary,
            ),
        )
        fetched += 1
        if progress is not None and fetched % FETCH_PROGRESS == 0:
            progress(f"{fetched}/{len(current)} fetched, {time.monotonic() - sweep_started:.1f}s")

    deleted = 0
    if stable:
        # The epoch did not move, so a key that is gone was expunged by the
        # provider. This is the only tombstone this collector writes.
        for uid in removed:
            state.tombstone(page_for(uid), "provider expunge")
            deleted += 1

    highest = max((int(uid) for uid in current), default=0)
    if not highest and isinstance(watermark, Mapping) and isinstance(watermark.get("uid"), int):
        # A folder that listed nothing this pass has not seen a lower UID: the
        # watermark is where the provider was, and it must not walk backwards.
        highest = watermark["uid"]
    # The provider's own notion of where this folder is: the epoch every UID is
    # numbered within, and the highest UID it has shown. Stored verbatim.
    run = write_feed(
        state,
        source_id=SOURCE_ID,
        objects=len(current),
        details={"folder": folder, "uidvalidity": epoch},
        captured_at=captured_at,
        watermark={"uidvalidity": epoch, "uid": highest},
    )
    written += run.written

    return FolderReport(
        folder=folder,
        uidvalidity=epoch,
        uid=highest,
        objects=len(current),
        carried=carried,
        written=written,
        deleted=deleted,
        recent=_newest(window),
    )


def _committed_feeds(root: str | Path) -> set[str]:
    """The folders this root already holds a committed feed for.

    A directory without a ledger is a pass that never committed, so it states
    nothing about which folders the mailbox had.
    """

    path = Path(root)
    if not path.is_dir():
        return set()
    return {
        entry.name
        for entry in path.iterdir()
        if entry.is_dir() and (entry / FEED_STATE_NAME).is_file()
    }


def _read_mailbox_ledger(root: str | Path) -> Mapping[str, Any]:
    """The last mailbox document, or nothing where there is none to read.

    It is derived -- every field restates a folder ledger or this pass -- so an
    unreadable one costs the day an absence was first recorded, not history, and
    is rewritten rather than refused.
    """

    path = Path(root) / FEED_STATE_NAME
    if path.is_symlink():
        raise PublishError(f"{path} is a symlink; refusing to follow it")
    if not path.is_file():
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return document if isinstance(document, Mapping) else {}


def _absent_since(previous: Mapping[str, Any], name: str, captured_at: str) -> str:
    """When the pass that first recorded ``name`` absent ran, if that is known."""

    recorded = previous.get("absent_folders")
    entry = recorded.get(name) if isinstance(recorded, Mapping) else None
    if isinstance(entry, Mapping) and isinstance(entry.get("absent_since"), str):
        return entry["absent_since"]
    return captured_at


def mailbox_ledger(
    captured_at: str,
    reports: Mapping[str, FolderReport],
    absent: Mapping[str, str],
    previous: Mapping[str, Any],
) -> dict[str, Any]:
    """The one document that speaks for the whole mailbox.

    A folder's ``state.json`` describes its own pages and says nothing about the
    mailbox: whether the last pass reached every folder, which folders the
    provider still lists, where each folder's watermark stands. This is that
    answer, and it is separate so a reader polls one small file instead of
    walking the tree.

    ``run_at`` beside ``folders[name].run_at`` is the partial-pass signal, and it
    is the only one: this document is written after the folder loop and nowhere
    else, so a pass that died mid-loop leaves the older top-level ``run_at``
    standing beside folders it had already committed. A field that said
    "partial" could not do better -- the pass that would have written it is the
    one that died -- and a second field for one fact is how two fields come to
    disagree.

    ``ok`` is false while any folder is recorded absent: the pass finished, but
    the mailbox it describes is not whole.
    """

    absent_folders = {
        name: {
            "absent_since": _absent_since(previous, name, captured_at),
            "reason": reason,
        }
        for name, reason in sorted(absent.items())
    }
    return {
        "run_at": captured_at,
        "ok": not absent_folders,
        "folders": {
            name: {
                "uidvalidity": report.uidvalidity,
                "uid": report.uid,
                "objects": report.objects,
                "run_at": captured_at,
            }
            for name, report in sorted(reports.items())
        },
        "absent_folders": absent_folders,
    }


def _page_headers(path: Path) -> tuple[str, str, str]:
    """``(From, To, Subject)`` from one page's header block, never its body.

    A page written before the index existed carries its summary nowhere but its
    own bytes. The read stops at the blank line that ends the header block, so a
    message with a large attachment costs its headers and no more, and it happens
    once per page in the feed's lifetime: a page that enters the window later was
    fetched by the pass that put it there, its headers already in hand.
    """

    try:
        with path.open("rb") as handle:
            block = handle.read(HEADER_BYTES)
    except OSError:
        return ("", "", "")
    for separator in (b"\r\n\r\n", b"\n\n"):
        if separator in block:
            block = block.split(separator, 1)[0]
            break
    _, _, summary = message_header(block)
    return summary


def _prior_headers(root: str | Path) -> dict[str, tuple[str, str, str]]:
    """The header fields the last index already carried, keyed by page path.

    A page's bytes never change, so a summary this file once wrote is still true,
    and carrying it is what keeps a steady pass from reading the window. A line
    that does not parse is skipped rather than the pass refused: the page behind
    it is read again, which is the cost this file exists to avoid and not a
    reason to lose a pass.
    """

    path = Path(root) / RECENT_INDEX
    if path.is_symlink():
        raise PublishError(f"{path} is a symlink; refusing to follow it")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    known: dict[str, tuple[str, str, str]] = {}
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, Mapping) or not isinstance(record.get("path"), str):
            continue
        known[record["path"]] = tuple(
            str(record.get(field) or "") for field in ("from", "to", "subject")
        )
    return known


def recent_index(
    root: str | Path,
    window: Iterable[Recent],
    prior: Mapping[str, tuple[str, str, str]],
) -> bytes:
    """``recent.jsonl``: the window, one line per message, newest first.

    ``path`` is relative to the page root, the way a ledger names its pages, and
    not the writer's own mount: a reader joins it to the tree it has -- the
    gateway's ``/opt/data/email`` or a host's ``/srv/email`` -- and a host path
    baked in here would name a tree the agent cannot open.
    """

    lines = []
    for entry in window:
        page = entry.page
        headers = entry.headers if entry.headers is not None else prior.get(page)
        if headers is None:
            headers = _page_headers(Path(root) / page)
        lines.append(
            json.dumps(
                {
                    "mailbox": entry.mailbox,
                    "path": page,
                    "date": _iso(entry.instant),
                    "from": headers[0],
                    "to": headers[1],
                    "subject": headers[2],
                    "size": entry.size,
                },
                sort_keys=True,
                # A shell greps this file: a subject written as ``\u00e9`` would
                # never match the word somebody typed.
                ensure_ascii=False,
            )
        )
    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def _mailbox_recent(reports: Mapping[str, FolderReport]) -> tuple[Recent, ...]:
    """The newest messages across every folder, bounded to ``RECENT``.

    Each folder offers at most ``RECENT`` of its own, so this merges a window per
    folder rather than the mailbox's pages, and the mailbox's own newest survive
    a folder that holds ten times another's mail.
    """

    pooled = [entry for report in reports.values() for entry in report.recent]
    return tuple(
        sorted(
            pooled,
            key=lambda entry: (entry.instant, folder_key(entry.mailbox), _uid_order(entry.key)),
            reverse=True,
        )[:RECENT]
    )


def collect_mailbox(
    mailbox: Mailbox,
    root: str | Path,
    captured_at: str,
    progress: Callable[[str], None] | None = None,
    *,
    state_root: str | Path | None = None,
    allow_empty_folders: frozenset[str] = frozenset(),
    allow_missing_folders: frozenset[str] = frozenset(),
) -> FeedRun:
    """Enumerate every folder, committing each folder's feed as it goes.

    ``objects`` counts the messages the mailbox currently holds and ``written``
    the ones this pass had to fetch, so a steady mailbox is a pass that writes
    nothing. ``progress`` is told what each folder produced: the first pass over
    a real mailbox is tens of thousands of bodies and commits nothing until the
    last one lands, so without a line per folder a working pass and a wedged one
    look alike.

    Each folder is its own feed, so one folder's refusal leaves the others as
    the last pass left them, and a pass loads one folder's ledger at a time. The
    mailbox's two files are written once, after the last folder: ``recent.jsonl``
    first, then ``state.json``, so a document naming this pass is a pass whose
    index is beside it -- a run it names is a pass that reached the end of the
    loop.
    """

    folders = [validate_folder(name) for name in mailbox.folders()]
    pages_root = Path(root)
    state_root = pages_root if state_root is None else Path(state_root)
    if not folders:
        raise PublishError("the mailbox has no folder to collect")
    if len(folders) != len(set(folders)):
        raise PublishError("the mailbox lists a folder twice")
    folders.sort(key=lambda name: (name != "INBOX", name))
    # The mailbox's files sit beside the folder feeds, so a folder whose
    # directory would take one of their names has nowhere to go.
    clash = [name for name in folders if folder_key(name) in (FEED_STATE_NAME, RECENT_INDEX)]
    if clash:
        raise PublishError(
            f"the mailbox lists a folder named {clash[0]!r}, and {FEED_STATE_NAME} "
            f"and {RECENT_INDEX} beside the folder feeds are the mailbox "
            "document and its index"
        )
    # A leading dot is how the feed marks a directory the sweep leaves alone
    # (the staged-swap runbook sets the old tree aside as `.tuta`), so a folder
    # key that starts with one has no directory the collector could own.
    hidden = [name for name in folders if folder_key(name).startswith(".")]
    if hidden:
        raise PublishError(
            f"the mailbox lists a folder named {hidden[0]!r}; a leading '.' is "
            "reserved for the feed's staging directories and cannot name a folder"
        )

    if state_root == pages_root:
        # Nothing splits pages from ledgers here, so a folder's ledger directory
        # sits among the year directories the pages are named by, and a folder
        # named like a year would share one with that year's messages.
        yearly = [name for name in folders if re.fullmatch(r"\\d{4}", folder_key(name))]
        if yearly:
            raise PublishError(
                f"the mailbox lists a folder named {yearly[0]!r}, which would share a "
                "directory with that year's pages; pass --pages-root to split them"
            )

    vanished = sorted(_committed_feeds(state_root) - {folder_key(name) for name in folders})
    permitted = {folder_key(validate_folder(name)) for name in allow_missing_folders}
    refused = [key for key in vanished if key not in permitted]
    if refused:
        # Nothing this host does can remove a folder, so its absence means the
        # mailbox was replaced or is half written. Tombstoning every message in
        # it would record that as a mass deletion.
        raise PublishError(
            "folders disappeared from the mailbox: "
            + ", ".join(folder_of(key) for key in refused)
            + "; a folder cannot be removed by this host, so the mailbox was "
            "replaced or is half written. Rerun with --allow-missing-folder "
            "<folder> to record the absence and keep the folder's pages"
        )
    # Recorded, not tombstoned: a folder the provider stopped listing keeps its
    # pages and its ledger, and the mailbox document carries the fact.
    absent = {folder_of(key): ABSENT_FOLDER_REASON for key in vanished}

    pass_started = time.time()
    with mailbox_lock(state_root):
        counts: dict[str, int] = {}
        reports: dict[str, FolderReport] = {}
        carried = 0
        written = 0
        deleted = 0
        total = len(folders)
        for index, folder in enumerate(folders, start=1):
            started = time.monotonic()
            heading = f"folder {index}/{total} {folder}"
            folder_progress = None
            if progress is not None:
                progress(f"{heading}: collecting")
                folder_progress = partial(_announce, progress, heading)
            state = FeedState(
                pages_root,
                state_root=folder_feed(state_root, folder),
                source_id=SOURCE_ID,
                address=mail_page,
            )
            try:
                report = collect_folder(
                    mailbox,
                    folder,
                    state,
                    captured_at,
                    folder_progress,
                    allow_empty=folder in allow_empty_folders,
                )
            finally:
                state.close()
            counts[folder] = report.objects
            reports[folder] = report
            carried += report.carried
            written += report.written
            deleted += report.deleted
            if progress is not None:
                progress(
                    f"{heading}: {report.objects} messages, "
                    f"{report.written} fetched, {time.monotonic() - started:.1f}s"
                )

        # Every blob one of these ledgers names is the store's, and a folder the
        # provider stopped listing still owns its row. Everything else is what a
        # pass that refused, or died, left behind.
        owned = {folder_key(name) for name in folders} | _committed_feeds(state_root)
        reclaim_orphans(
            pages_root,
            [state_root / key / FEED_STATE_NAME for key in sorted(owned)],
            older_than=pass_started,
        )

        # The mailbox's index, then its document: the index is derived from ledgers
        # that are already committed, and the document is written last so that the
        # run it names is a pass whose index landed first.
        recent = _mailbox_recent(reports)
        write_atomic(
            state_root / RECENT_INDEX,
            recent_index(pages_root, recent, _prior_headers(state_root)),
        )
        write_ledger(
            state_root / FEED_STATE_NAME,
            mailbox_ledger(captured_at, reports, absent, _read_mailbox_ledger(state_root)),
        )

        return FeedRun(
            source_id=SOURCE_ID,
            objects=sum(counts.values()),
            written=written,
            carried=carried,
            deleted=deleted,
            run_at=captured_at,
            watermark={
                name: {"uidvalidity": report.uidvalidity, "uid": report.uid}
                for name, report in reports.items()
            },
            details={"folders": counts, "absent_folders": sorted(absent), "recent": len(recent)},
        )


# --------------------------------------------------------------------------- #
# IDLE
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class IdleLine:
    """What one response line of an IDLE conversation means."""

    changed: bool = False
    terminated: bool = False
    #: The provider ended the session itself (``* BYE``): its idle timeout, a
    #: shutdown, or a refusal to let this connection idle at all.
    bye: bool = False


def parse_idle_line(line: bytes, tag: bytes) -> IdleLine:
    """Classify one line read while an IDLE command is outstanding.

    The provider pushes ``* 3 EXISTS``, ``* 4 EXPUNGE`` and ``* 5 FETCH`` for the
    selected folder. A line tagged with the command's own tag ends the command:
    that is an ``OK`` after a refusal or the answer to a ``DONE``. ``* BYE`` ends
    the session, which is not the collector's stop -- the provider's idle timeout
    is one reason it sends it. Anything else (``* OK Still here``) is keepalive
    noise.
    """

    stripped = line.strip()
    if not stripped:
        return IdleLine()
    if stripped.startswith(tag + b" "):
        return IdleLine(terminated=True)
    if stripped.upper().startswith(b"* BYE"):
        return IdleLine(bye=True)
    if _IDLE_CHANGE.match(stripped):
        return IdleLine(changed=True)
    return IdleLine()


def idle_once(
    conn: Any,
    refresh: Callable[[], None],
    *,
    stop: threading.Event | None = None,
    refresh_after: float = IDLE_REFRESH,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Hold one IDLE command, then end it with ``DONE`` or let the provider end it.

    ``conn`` is the half of an ``imaplib`` client that IDLE needs -- ``send`` and
    ``readline`` -- because that is the whole of the protocol here. The wire,
    byte for byte::

        >>> A1 IDLE\\r\\n
        <<< + idling\\r\\n
        <<< * 3 EXISTS\\r\\n
        <<< * 4 EXPUNGE\\r\\n

    The command ends four ways. The refresh deadline passes, or the caller sets
    ``stop``: this side sends ``DONE`` and reads the tagged completion, so the
    connection is left usable. The provider tags the command itself: the caller
    reconnects. Or the provider sends ``* BYE`` -- its idle timeout is the reason
    a session that is held too long gets it -- which aborts the connection the
    retry loop already handles. A read timeout is the deadline's own signal and
    ends the command the same way a passed deadline does.
    """

    tag = b"IDLE" + str(next(_IDLE_TAGS)).encode("ascii")
    conn.send(tag + b" IDLE\r\n")
    while True:
        line = conn.readline()
        if not line:
            raise OSError("the connection closed before IDLE was accepted")
        if line.startswith(b"+"):
            break
        if line.startswith(tag + b" "):
            raise OSError("the server refused IDLE: " + line.decode("ascii", "replace").strip())
    deadline = clock() + refresh_after
    while True:
        if stop is not None and stop.is_set():
            break
        if clock() >= deadline:
            break
        try:
            line = conn.readline()
        except TimeoutError:
            break
        if not line:
            raise OSError("the connection closed while idling")
        parsed = parse_idle_line(line, tag)
        if parsed.bye:
            raise imaplib.IMAP4.abort(
                "the server ended the IDLE session: " + line.decode("ascii", "replace").strip()
            )
        if parsed.changed:
            refresh()
        if parsed.terminated:
            return
    conn.send(b"DONE\r\n")
    while True:
        line = conn.readline()
        if not line:
            raise OSError("the connection closed before DONE was answered")
        parsed = parse_idle_line(line, tag)
        if parsed.changed:
            refresh()
        if parsed.terminated:
            return


# --------------------------------------------------------------------------- #
# The real mailbox
# --------------------------------------------------------------------------- #


def _list_name(line: bytes | tuple[bytes, bytes]) -> str:
    """The mailbox name from one LIST response line.

    A LIST line is ``(\\HasNoChildren) "/" "INBOX"``; the name is the final
    quoted string, with ``\\"`` and ``\\\\`` unescaped. A server may send it as an
    atom instead, and then it is the token after the delimiter. A name sent as a
    literal arrives from ``imaplib`` as ``(head, name)``, and the literal is the
    name: refusing that form dropped the folder, which reads from the feed as a
    folder the provider deleted.
    """

    if isinstance(line, tuple):
        if len(line) != 2 or not isinstance(line[1], bytes):
            raise PublishError(f"IMAP LIST returned a literal this collector cannot read: {line!r}")
        return _list_text(line[1])
    if not isinstance(line, bytes):
        raise PublishError(f"IMAP LIST returned a line this collector cannot read: {line!r}")
    match = _LIST_NAME.match(line.rstrip())
    if match is None:
        raise PublishError(f"IMAP LIST returned a line without a folder name: {line!r}")
    quoted, atom = match.group(1), match.group(2)
    if quoted is None:
        return _list_text(atom)
    return _list_text(_LIST_ESCAPE.sub(rb"\1", quoted))


def _list_text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PublishError(
            f"IMAP LIST returned a folder name this collector cannot encode: {raw!r}"
        ) from exc


def tls_context() -> ssl.SSLContext:
    """The context a stream connection verifies its peer with.

    The host is the provider's own mail server, so the peer is checked the way
    any other client checks it: the system trust store, ``CERT_REQUIRED`` and
    the name the connection was dialled at. ``imaplib`` on its own builds a
    context that trusts nothing and checks no name, which is why every connect
    goes through this function rather than the default constructor.
    """

    return ssl.create_default_context()


class ImapMailbox(Mailbox):
    """``imaplib`` behind the collector's seam, its peer verified by name.

    The connection's certificate chain must verify against the system trust
    store and must name the host it was reached at; authentication is plain
    ``LOGIN`` over that connection.
    """

    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
    ) -> None:
        self._client = imaplib.IMAP4_SSL(
            host, port, ssl_context=tls_context(), timeout=IDLE_READ_TIMEOUT
        )
        try:
            status, data = self._client.login(user, password)
        except BaseException:
            self.close()
            raise
        if status != "OK":
            self.close()
            raise PublishError(f"IMAP LOGIN was refused: {data!r}")

    def folders(self) -> list[str]:
        status, data = self._client.list()
        if status != "OK":
            raise PublishError(f"IMAP LIST failed: {data!r}")
        names: list[str] = []
        for line in data:
            # A name the server sent as a literal is still a LIST line; skipping
            # it dropped the folder it named without saying so.
            head = line[0] if isinstance(line, tuple) else line
            if not isinstance(head, bytes):
                continue
            if b"\\noselect" in head.lower():
                # A hierarchy node for nested folders: LIST names it, SELECT
                # cannot open it.
                continue
            names.append(_list_name(line))
        return names

    def select(self, folder: str) -> int:
        status, data = self._client.select(folder, readonly=True)
        if status != "OK":
            raise PublishError(f"cannot select folder {folder}: {data!r}")
        _, values = self._client.response("UIDVALIDITY")
        if not values or not isinstance(values[0], bytes):
            raise PublishError(f"folder {folder} reported no UIDVALIDITY")
        try:
            epoch = int(values[0])
        except ValueError as exc:
            raise PublishError(
                f"folder {folder} reported a non-integer UIDVALIDITY {values[0]!r}"
            ) from exc
        if epoch < 1:
            raise PublishError(f"folder {folder} reported UIDVALIDITY {epoch}")
        return epoch

    def uid_search_all(self) -> list[str]:
        status, data = self._client.uid("SEARCH", "ALL")
        if status != "OK":
            raise PublishError(f"IMAP SEARCH failed: {data!r}")
        found: list[str] = []
        for item in data:
            if isinstance(item, bytes):
                found.extend(token.decode("ascii") for token in item.split())
        return found

    def uid_fetch(self, uid: str) -> bytes:
        if not isinstance(uid, str) or not uid.isdigit():
            raise ValidationError(f"IMAP UID {uid!r} is not a positive integer")
        # BODY.PEEK[], never BODY[]: reading the feed must not set \Seen on the
        # provider's copy, or every collection would change the mailbox it reads.
        status, data = self._client.uid("FETCH", uid, "(BODY.PEEK[])")
        if status != "OK":
            raise PublishError(f"IMAP FETCH of UID {uid} failed: {data!r}")
        for item in data:
            if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], bytes):
                return item[1]
        raise PublishError(f"IMAP returned no body for UID {uid}")

    def uid_flags(self) -> dict[str, tuple[str, ...]]:
        status, data = self._client.uid("FETCH", "1:*", "(UID FLAGS)")
        if status != "OK":
            raise PublishError(f"IMAP FLAGS fetch failed: {data!r}")
        flags: dict[str, tuple[str, ...]] = {}
        for item in data:
            line = item[0] if isinstance(item, tuple) else item
            if not isinstance(line, bytes):
                continue
            uid_match = _LINE_UID.search(line)
            flags_match = _LINE_FLAGS.search(line)
            if uid_match is None or flags_match is None:
                continue
            flags[uid_match.group(1).decode("ascii")] = normalize_flags(
                token.decode("ascii", "replace") for token in flags_match.group(1).split()
            )
        return flags

    def idle(self, on_change: Callable[[], None], stop: threading.Event) -> None:
        """Watch one selected folder until the caller stops it or the socket dies.

        Each command is held for at most ``IDLE_REFRESH`` and then re-issued: the
        provider ends a session it has held for 1800 s with ``* BYE``, and a
        command from this side costs nothing where a reconnect costs a whole
        session on an account that allows 16.
        """

        sock = self._client.sock
        if sock is not None:
            sock.settimeout(IDLE_REFRESH)
        while not stop.is_set():
            idle_once(self._client, on_change, stop=stop)

    def close(self) -> None:
        try:
            self._client.logout()
        except OSError, imaplib.IMAP4.error:
            pass

    def shutdown(self) -> None:
        """Break a blocked ``readline`` so a stop does not wait for the timeout."""

        sock = self._client.sock
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# The service
# --------------------------------------------------------------------------- #


def _captured_at() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def backoff_delay(attempt: int) -> float:
    """Reconnect delay: 1, 2, 4, ... capped, because the provider restarts."""

    return min(BACKOFF_CAP, BACKOFF_BASE * (2**attempt))


def _classify(error: Exception) -> str:
    """``transient``, ``fatal`` or ``unexpected``.

    A socket error is a server that will come back, and so is one that says it
    has had enough of this connection for now: ``NO [LIMIT] Too many requests``
    arrives as an ``imaplib`` error, which is otherwise fatal, so the text is
    read before the type. A data-plane refusal is a mailbox that will not: the
    epoch moved, a folder vanished, a feed refused the pass. Retrying that merely
    hides the human's task.
    """

    text = str(error).lower()
    if "authenticationfailed" in text:
        return "fatal"
    if "[limit]" in text or "too many requests" in text:
        return "transient"
    if isinstance(error, imaplib.IMAP4.abort):
        return "transient"
    if isinstance(error, (DataPlaneError, imaplib.IMAP4.error)):
        return "fatal"
    if isinstance(error, (OSError, EOFError)):
        return "transient"
    return "unexpected"


class StreamCollector:
    """One long-running process: initial pass, IDLE watchers, debounced passes."""

    def __init__(
        self,
        *,
        root: str | Path,
        state_root: str | Path | None = None,
        host: str,
        port: int,
        user: str,
        password: str,
        debounce: float,
        reconcile: float,
        allow_empty_folders: frozenset[str] = frozenset(),
        allow_missing_folders: frozenset[str] = frozenset(),
    ) -> None:
        self._root = Path(root)
        self._state_root = self._root if state_root is None else Path(state_root)
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._debounce = debounce
        self._reconcile = reconcile
        self._allow_empty_folders = allow_empty_folders
        self._allow_missing_folders = allow_missing_folders
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._first_event: float | None = None
        self._last_event: float | None = None
        self._failure: Exception | None = None
        self._watchers: dict[str, threading.Thread] = {}
        self._idle_lock = threading.Lock()
        self._idle_boxes: set[ImapMailbox] = set()
        self._idle_cap_logged = False

    # -- the wire ---------------------------------------------------------- #

    def connect(self) -> ImapMailbox:
        return ImapMailbox(self._host, self._port, self._user, self._password)

    def run(self) -> int:
        self._install_signal_handlers()
        try:
            folders = self._retrying(self._pass, "initial pass")
            if folders is not None:
                self._ensure_watchers(folders)
                self._publish_loop()
        finally:
            self._stop.set()
            self._shutdown_idle_boxes()
            for thread in list(self._watchers.values()):
                thread.join(timeout=10)
        if self._failure is not None:
            print(f"mail-stream: {self._failure}", file=sys.stderr, flush=True)
            return 1
        return 0

    def _install_signal_handlers(self) -> None:
        # The handler only raises the flag; sockets are shut down by run()'s
        # finally, where it is safe to take the locks the watchers also use.
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, lambda *_: self._stop.set())

    # -- passes ------------------------------------------------------------ #

    def _pass(self) -> list[str]:
        mailbox = self.connect()
        try:
            # collect_mailbox commits one folder's feed at a time; a refusal
            # leaves that folder as the last ledger described it, because the
            # ledger is written last and the pages it names are staged first.
            run = collect_mailbox(
                mailbox,
                self._root,
                _captured_at(),
                self._progress,
                state_root=self._state_root,
                allow_empty_folders=self._allow_empty_folders,
                allow_missing_folders=self._allow_missing_folders,
            )
        finally:
            mailbox.close()

        payload = {
            "source_id": run.source_id,
            "objects": run.objects,
            "written": run.written,
            "deleted": run.deleted,
            "detail": dict(run.details),
            "feed": str(self._state_root),
            "pages": str(self._root),
        }
        print(json.dumps(payload, sort_keys=True), flush=True)
        return list(run.details.get("folders", {}))

    @staticmethod
    def _progress(line: str) -> None:
        print(f"mail-stream: {line}", file=sys.stderr, flush=True)

    def _retrying(self, action: Callable[[], list[str]], label: str) -> list[str] | None:
        attempt = 0
        while not self._stop.is_set():
            try:
                return action()
            except Exception as error:
                kind = _classify(error)
                if kind == "unexpected":
                    raise
                if kind == "fatal":
                    self._failure = error
                    self._stop.set()
                    return None
                delay = backoff_delay(attempt)
                print(
                    f"mail-stream: {label} failed: {error}; retrying in {delay:.0f}s",
                    file=sys.stderr,
                    flush=True,
                )
                self._stop.wait(delay)
                attempt += 1
        return None

    # -- cadence ----------------------------------------------------------- #

    def notify(self) -> None:
        """Record a pushed EXISTS/EXPUNGE; the publisher decides when to act."""

        now = time.monotonic()
        with self._lock:
            if self._first_event is None:
                self._first_event = now
            self._last_event = now

    def _due(self, last_pass: float) -> bool:
        with self._lock:
            first, last = self._first_event, self._last_event
        now = time.monotonic()
        if first is None or last is None:
            return now - last_pass >= self._reconcile
        return now >= min(last + self._debounce, first + BURST_SECONDS)

    def _consume_events(self) -> None:
        with self._lock:
            self._first_event = None
            self._last_event = None

    def _publish_loop(self) -> None:
        last_pass = time.monotonic()
        while not self._stop.is_set():
            self._stop.wait(PUBLISH_POLL)
            if self._stop.is_set() or not self._due(last_pass):
                continue
            self._consume_events()
            folders = self._retrying(self._pass, "incremental pass")
            if folders is None:
                return
            last_pass = time.monotonic()
            self._ensure_watchers(folders)

    # -- watchers ---------------------------------------------------------- #

    def _ensure_watchers(self, folders: Iterable[str]) -> None:
        for folder in folders:
            with self._lock:
                if folder in self._watchers:
                    continue
                if len(self._watchers) >= MAX_IDLE_FOLDERS:
                    if not self._idle_cap_logged:
                        self._idle_cap_logged = True
                        print(
                            f"mail-stream: more than {MAX_IDLE_FOLDERS} folders; "
                            "idling the first ones and sweeping the rest",
                            file=sys.stderr,
                            flush=True,
                        )
                    continue
                thread = threading.Thread(
                    target=self._watch, args=(folder,), name=f"idle {folder}", daemon=True
                )
                self._watchers[folder] = thread
                thread.start()

    def _watch(self, folder: str) -> None:
        attempt = 0
        while not self._stop.is_set():
            mailbox: ImapMailbox | None = None
            try:
                mailbox = self.connect()
                with self._idle_lock:
                    self._idle_boxes.add(mailbox)
                mailbox.select(folder)
                attempt = 0
                mailbox.idle(self.notify, self._stop)
            except Exception as error:
                kind = _classify(error)
                if kind == "unexpected":
                    self._failure = error
                    self._stop.set()
                    return
                if self._stop.is_set():
                    return
                if kind == "fatal":
                    self._failure = error
                    self._stop.set()
                    return
                delay = backoff_delay(attempt)
                print(
                    f"mail-stream: idle {folder} lost: {error}; reconnecting in {delay:.0f}s",
                    file=sys.stderr,
                    flush=True,
                )
                self._stop.wait(delay)
                attempt += 1
            finally:
                if mailbox is not None:
                    with self._idle_lock:
                        self._idle_boxes.discard(mailbox)
                    mailbox.close()

    def _shutdown_idle_boxes(self) -> None:
        with self._idle_lock:
            boxes = list(self._idle_boxes)
        for mailbox in boxes:
            mailbox.shutdown()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="data_plane.collectors.stream",
        description=(
            "Collect mail from the provider's IMAPS server, committing one "
            "folder's feed at a time, woken by IDLE."
        ),
    )
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=993)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password-file", required=True)
    parser.add_argument(
        "--root",
        required=True,
        metavar="DIR",
        help=(
            "the feed tree that holds state.json and the per-folder ledgers "
            "(feeds/mail); pages go here unless --pages-root is set"
        ),
    )
    parser.add_argument(
        "--pages-root",
        default=None,
        metavar="DIR",
        help="the page tree of raw messages; defaults to --root",
    )
    parser.add_argument(
        "--events-debounce",
        type=float,
        default=30.0,
        metavar="SECONDS",
        help="quiet time after a pushed event before the next pass (default: 30)",
    )
    parser.add_argument(
        "--allow-empty-folder",
        action="append",
        default=[],
        metavar="FOLDER",
        help=(
            "record a folder that still exists as emptied, instead of refusing "
            "the pass; repeat for more than one folder"
        ),
    )
    parser.add_argument(
        "--allow-missing-folder",
        action="append",
        default=[],
        metavar="FOLDER",
        help=(
            "record a folder the provider no longer lists as absent, keeping its "
            "pages, instead of refusing the pass; repeat for more than one folder"
        ),
    )
    parser.add_argument(
        "--reconcile-interval",
        type=float,
        default=3600.0,
        metavar="SECONDS",
        help="safety pass with no events at all (default: 3600)",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.port < 1 or args.port > 65535:
        parser.error("--port is not a TCP port")
    if args.events_debounce <= 0:
        parser.error("--events-debounce must be positive")
    if args.reconcile_interval <= 0:
        parser.error("--reconcile-interval must be positive")

    try:
        password = Path(args.password_file).read_text(encoding="utf-8").strip()
    except OSError as error:
        print(
            f"mail-stream: cannot read {args.password_file}: {error}",
            file=sys.stderr,
        )
        return 2
    if not password:
        print(f"mail-stream: {args.password_file} is empty", file=sys.stderr)
        return 2

    collector = StreamCollector(
        root=args.pages_root or args.root,
        state_root=args.root,
        host=args.host,
        port=args.port,
        user=args.user,
        password=password,
        debounce=args.events_debounce,
        reconcile=args.reconcile_interval,
        allow_empty_folders=frozenset(args.allow_empty_folder),
        allow_missing_folders=frozenset(args.allow_missing_folder),
    )
    return collector.run()


if __name__ == "__main__":
    raise SystemExit(main())
