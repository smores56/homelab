"""The IMAP collection pass: the mailbox seam and the folder state it writes."""

from __future__ import annotations

import heapq
import imaplib
import json
import re
import socket
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from ...errors import EpochError, PublishError, ValidationError
from ..raw.feed import FeedRun, write_feed
from ..state import (
    FEED_STATE_NAME,
    FeedState,
    mailbox_lock,
    reclaim_orphans,
    write_atomic,
    write_ledger,
)
from .imap_wire import (
    _LINE_FLAGS,
    _LINE_UID,
    ABSENT_FOLDER_REASON,
    COMMIT_BATCH,
    FETCH_PROGRESS,
    HEADER_BYTES,
    IDLE_READ_TIMEOUT,
    IDLE_REFRESH,
    PAGE_METADATA,
    RECENT,
    RECENT_INDEX,
    SOURCE_ID,
    _instant,
    _iso,
    _list_name,
    _uid_order,
    _uids,
    folder_key,
    folder_of,
    idle_once,
    message_header,
    normalize_flags,
    tls_context,
    uid_diff,
    validate_folder,
)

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
    except (OSError, ValueError):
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
        known[record["path"]] = (
            str(record.get("from") or ""),
            str(record.get("to") or ""),
            str(record.get("subject") or ""),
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
    # (a staged swap sets the previous tree aside in one), so a folder key that
    # starts with one has no directory the collector could own.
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
            if isinstance(line, tuple):
                head = line[0]
            elif isinstance(line, bytes):
                head = line
            else:
                continue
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
        except (OSError, imaplib.IMAP4.error):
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
