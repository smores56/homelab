"""What a collector leaves behind: one feed.

A feed is one directory per source -- a page per object, and one ``state.json``
written last -- and :class:`FeedState` is its only writer. It carries the absence
policy the design keeps: an object the provider stops enumerating is dropped only
on evidence, and is otherwise kept and marked absent with a reason.

Deletion is never inferred. A complete pass must name every live page it did not
see, either with an explicit ``tombstone`` when the provider supplied evidence or
with an absence reason when it did not. A delta pass may not infer absence at all.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..errors import ManifestError, PublishError, ValidationError

#: One pass at a time per source; the writer holds it for its whole life.
LOCK_NAME = ".pass.lock"
#: The feed's ledger: the one file a reader trusts to name the pages beside it.
FEED_STATE_NAME = "state.json"

#: The three reasons a pass may keep an object it did not enumerate. A provider's
#: silence is not a deletion, so each name is the evidence that was missing: a
#: bounded request window, a provider that supplies no tombstone, and expiry from
#: the provider's own retention.
ABSENCE_PROVIDER_WINDOW = "provider-window"
ABSENCE_NO_TOMBSTONE = "provider-supplies-no-tombstone"
ABSENCE_RETENTION = "provider-retention-expiry"
#: Set on a page the current enumeration did not see. It is the first time any
#: pass saw the page missing, so the marker does not move on later runs.
#: pass saw the object missing, so the marker does not move on later runs.
ABSENT_SINCE = "absent_since"
#: Why the object is absent. Never a synonym for "deleted": the only deletion
#: evidence this layer accepts is an explicit provider tombstone.
ABSENCE_REASON = "absence_reason"

#: Bookkeeping that changes on every pass and is therefore not row identity.
_VOLATILE_META = ("captured_at",)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def canonical_json(value: Any) -> bytes:
    """One byte representation per value, so a re-collection is reproducible."""

    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _serialize(metadata: dict) -> str:
    if not isinstance(metadata, dict):
        raise ValidationError("object metadata must be a dict")
    try:
        return json.dumps(metadata, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("object metadata is not JSON serializable") from exc


def _without_volatile(metadata: Mapping[str, Any]) -> dict:
    """A row's metadata without the fields that change on every pass."""

    return {key: value for key, value in metadata.items() if key not in _VOLATILE_META}


def _sync_directory(path: Path) -> None:
    """Make a rename in ``path`` durable; a filesystem that refuses is not fatal."""

    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _stage_bytes(path: Path, data: bytes) -> Path:
    """Write ``data`` durably to a temp file beside ``path``, not yet visible there."""

    temporary = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise PublishError(f"{temporary} cannot be written") from exc
    return temporary


def write_atomic(path: str | Path, data: bytes) -> None:
    """Put ``data`` at ``path`` in one step: a temp file beside it, then a rename.

    The one write a reader polls needs, offered to every derived file and not only
    a ledger: a reader sees the previous whole file or the new whole file, never
    half of either.
    """

    path = Path(path)
    temporary = _stage_bytes(path, data)
    try:
        os.replace(temporary, path)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise PublishError(f"{path} cannot be written") from exc
    _sync_directory(path.parent)


def write_ledger(path: str | Path, document: Mapping[str, Any]) -> None:
    """Put one whole document at ``path`` in a single step.

    This is the write ``FeedState.commit`` uses for a feed's own ledger, offered
    to the one document that describes several feeds at once: a reader polls it,
    so it must see the previous whole document or the new whole document, never
    half of either.
    """

    write_atomic(path, canonical_json(document))


#: How long a pass waits for the mailbox a previous pass still holds. A restart
#: that overlaps a running pass is the ordinary case, so the wait is generous;
#: a pass that never ends is a wedged process, and one that reports it is better
#: than one that starts a second writer over the same store.
MAILBOX_LOCK_WAIT = 300.0


@contextmanager
def mailbox_lock(state_root: str | Path, *, wait: float = MAILBOX_LOCK_WAIT) -> Iterator[Path]:
    """Hold a mailbox's shared store for one pass.

    A folder ledger's own lock serializes the passes over that folder; this one
    covers what no single folder can. Reclaiming a blob is safe only when every
    ledger has stopped naming it, and that reading is only true while no pass is
    writing: one pass at a time over the store, or the store's owner is guessing.
    """

    path = Path(state_root) / LOCK_NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open("a+")
    except OSError as exc:
        raise PublishError(f"{path} cannot be opened") from exc
    deadline = time.monotonic() + max(wait, 0.0)
    try:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise PublishError(f"another pass holds {path}") from exc
                time.sleep(0.2)
        yield path
    finally:
        handle.close()


def reclaim_orphans(root: str | Path, ledgers: Iterable[str | Path], *, older_than: float) -> int:
    """Remove page files no ledger names any more, and the directories they empty.

    ``ledgers`` are every ledger over one page root, read here rather than handed
    in as a set: a ledger that cannot be read is a store whose contents are
    unknown, and reclaiming on half the picture deletes the other half. A file no
    ledger names is either garbage a refused pass left or a blob an earlier pass
    wrote before this one began, which is what ``older_than`` (the pass's start)
    is for. Runs only under :func:`mailbox_lock`.
    """

    root = Path(root)
    paths = [Path(ledger) for ledger in ledgers]
    if not paths:
        raise ValidationError("reclaiming a store needs at least one ledger")
    named: set[str] = set()
    for path in paths:
        if path.is_symlink():
            raise PublishError(f"{path} is a symlink; refusing to reclaim")
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PublishError(f"{path} cannot be read; refusing to reclaim") from exc
        pages = document.get("pages") if isinstance(document, dict) else None
        if not isinstance(pages, dict):
            raise PublishError(f"{path} is damaged; refusing to reclaim")
        for key, entry in pages.items():
            if isinstance(entry, Mapping) and entry.get("present"):
                address = entry.get("address")
                if not isinstance(address, str) or not address:
                    # A key is not a path in a shared store: an old ledger's keys
                    # were relative to its own folder, so reading one as an address
                    # here would leave every page it names unprotected.
                    raise PublishError(
                        f"{path} names {key!r} without an address; refusing to reclaim"
                    )
                named.add(address)
    if not root.is_dir():
        return 0
    # A deployment splits the pages from the ledgers, but nothing stops one that
    # does not: the ledger directories then sit inside the tree this walks, and
    # their files are the feed's, not the store's.
    ledger_dirs = {path.parent for path in paths}
    removed = 0
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if path.is_dir() or path.is_symlink():
            continue
        if path.parent in ledger_dirs:
            continue
        # The store holds pages and the temporaries a pass stages beside them.
        # Anything else in the tree -- a ledger, an index, the operator's notes
        # -- is not this function's to reclaim.
        if not (path.name.endswith(".eml") or path.name.endswith(".tmp")):
            continue
        # A dot directory is the operator's: the staged swap sets the previous
        # tree aside inside the pages root, and it is the only local way back.
        if any(part.startswith(".") for part in relative.parts[:-1]):
            continue
        if path.name.startswith(".") and not path.name.endswith(".tmp"):
            continue
        if relative.as_posix() in named:
            continue
        try:
            if path.stat().st_mtime >= older_than:
                continue
            path.unlink()
            removed += 1
        except OSError:
            continue
    for path in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if not path.is_dir() or path.is_symlink():
            continue
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        try:
            path.rmdir()
        except OSError:
            continue
    return removed


def _check_page(page: str) -> None:
    """A page path is the object id: relative, inside the feed, and nothing else."""

    if not isinstance(page, str) or not page.strip() or "\x00" in page:
        raise ValidationError(f"invalid page {page!r}")
    if page.startswith("/") or any(part in ("", ".", "..") for part in page.split("/")):
        raise ValidationError(f"page {page!r} is not a path inside the feed")
    if page == FEED_STATE_NAME:
        raise ValidationError(f"page {page!r} would overwrite the feed's ledger")


def _check_key(key: str) -> None:
    """An object id in a content-addressed feed: a name, never a path."""

    if not isinstance(key, str) or not key.strip() or "\x00" in key:
        raise ValidationError(f"invalid object id {key!r}")
    if "/" in key or key in (".", "..") or key == FEED_STATE_NAME:
        raise ValidationError(f"object id {key!r} is not a name inside the feed")


@dataclass(frozen=True)
class FeedStats:
    """What one committed pass left: ``objects`` counts every live page, carried ones included."""

    objects: int
    written: int
    carried: int
    deleted: int


class FeedState:
    """One feed: a page per object under its page root, and one ledger written last.

    The page tree and the ledger normally share a root. A host that keeps the
    provider's bytes in a raw dataset and the bookkeeping in a state dataset
    passes ``state_root`` to split them: pages are staged, read and swept under
    ``root``, while ``state.json`` and the pass lock stay under ``state_root``.

    A pass puts the objects it enumerated. A page whose bytes the feed already
    holds is left alone; a changed one is staged beside its destination, so a
    page is either the previous whole page or the new whole page, never half of
    either, and a pass that refuses or dies before committing leaves the feed as
    the last ledger described it. The commit renames the pages and then writes
    ``state.json`` last: it names every page the feed holds, when the pass ran,
    what it counted, and the provider watermark the caller supplied. Being last,
    its presence is the promise that the pages it names are all there, and
    ``read`` verifies each page against the recorded sha256, so a pass that died
    between the renames and the ledger is reported as damage rather than passed
    off as current.

    Absence is never inferred, and a provider's silence is not a deletion:

    * a page the pass no longer enumerates is dropped only with a tombstone,
      which is deletion evidence the provider supplied -- a Maildir expunge, an
      explicit ``deleted`` flag;
    * retention expiry, a bounded provider window, a user deleting history in
      the browser, or an SDK that stops listing an event are not evidence. Those pages
      keep their bytes and are marked absent with one of the three reasons, so a
      retention window can never erase the last copy of something the provider
      stopped mentioning, and a reader can tell "gone" from "unmentioned".

    The watermark is the caller's, and this writer never reads it: UIDVALIDITY for
    mail, a sync cursor for calendar, a window or a rowid for finance or browsing.

    ``address`` turns the feed into a content-addressed store: an object is keyed
    by the caller's own id and stored at the path a naming policy derives from its
    bytes. Several ledgers may then share one page root, because a blob is named
    by its content rather than by the feed that first wrote it -- a message that
    moves from one folder to another is a row in both ledgers and one file, and a
    ledger never deletes a blob another may still name: sweeping the shared root
    belongs to the pass that holds every ledger, not to one of them.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        state_root: str | Path | None = None,
        source_id: str = "",
        read_only: bool = False,
        dry_run: bool = False,
        address: Callable[[str, Mapping[str, Any], str], str] | None = None,
    ) -> None:
        if read_only and dry_run:
            raise ValidationError("a feed cannot be read-only and a dry run")
        if not isinstance(source_id, str):
            raise ValidationError("source id must be a string")
        if address is not None and not callable(address):
            raise ValidationError("the address policy must be callable")
        self._root = Path(root)
        self._state_root = self._root if state_root is None else Path(state_root)
        self._source_id = source_id
        self._read_only = read_only
        self._dry_run = dry_run
        self._address = address
        self._staged: dict[str, tuple[Path, str]] = {}
        self._puts: dict[str, dict[str, Any]] = {}
        self._seen: set[str] = set()
        self._tombstones: dict[str, str] = {}
        self._ledger: dict[str, Any] | None = None
        self._lock: Any | None = None
        self._closed = False
        if dry_run or read_only:
            return
        self._acquire_lock()
        try:
            self._ledger = self._read_ledger()
        except BaseException:
            self.close()
            raise

    # -- identity ---------------------------------------------------------

    @property
    def root(self) -> Path:
        return self._root

    @property
    def path(self) -> Path:
        return self._state_root / FEED_STATE_NAME

    @property
    def state_root(self) -> Path:
        """The tree that holds ``state.json`` and the pass lock."""

        return self._state_root

    @property
    def source_id(self) -> str:
        return self._source_id

    @property
    def run_at(self) -> str:
        """The clock of the last committed pass, or empty when no ledger is there.

        A feed has no version: what names one committed state is the run that
        wrote its ledger, so that is what a projection records beside its output.
        """

        self._pages()
        return "" if self._ledger is None else str(self._ledger.get("run_at") or "")

    @property
    def content_addressed(self) -> bool:
        """Whether objects are named by their bytes rather than by their id."""

        return self._address is not None

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    @property
    def watermark(self) -> Any:
        """The provider watermark the last committed pass stored, or None."""

        self._pages()
        return None if self._ledger is None else self._ledger.get("watermark")

    # -- writing ----------------------------------------------------------

    def put(self, key: str, data: bytes, metadata: dict) -> str:
        """Stage one object: its bytes are made durable now, its name lands at commit.

        Returns the path the object has under the page root: the address a
        content-addressed feed derives from the bytes, or the id itself.
        """

        self._require_writable()
        if self.content_addressed:
            _check_key(key)
        else:
            _check_page(key)
        if not isinstance(data, bytes):
            raise ValidationError("page data must be bytes")
        _serialize(metadata)
        entry: dict[str, Any] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "metadata": metadata,
        }
        if self.content_addressed:
            entry["address"] = self._address_for(key, metadata, entry["sha256"])
        staged = None
        if not self._dry_run and not self._already_stored(key, entry):
            staged = self._stage(entry.get("address", key), data)
            if self.content_addressed:
                self._staged[entry["address"]] = (staged, entry["sha256"])
        self._puts[key] = {**entry, "staged": staged}
        self._seen.add(key)
        self._tombstones.pop(key, None)
        return entry.get("address", key)

    def seen(self, row: Mapping[str, Any], metadata: dict | None = None) -> None:
        """Record that this pass still holds ``row``, whose bytes it did not touch.

        A complete pass has to account for every page, and a collector over a
        mailbox accounts for all of them at once: taking the row from
        :meth:`live_rows` costs nothing per page, where re-putting it would mean
        reading every body back out of the feed. The page is only queued for a
        ledger write when its metadata actually moved, so a flag change is one
        entry and an unchanged message none. Bytes the feed does not hold are
        refused rather than described, which is the same promise ``read`` makes.
        """

        self._require_writable()
        if not isinstance(row, Mapping) or "object_id" not in row:
            raise ValidationError("seen needs a row from live_rows or get")
        page = row["object_id"]
        if self.content_addressed:
            _check_key(page)
        else:
            _check_page(page)
        if not row["present"]:
            raise ManifestError(f"{page!r} is not a live page")
        if page in self._puts:
            raise ManifestError(f"{page!r} was written in this pass; seen() would revert its bytes")
        stored = self._pages().get(page)
        if not isinstance(stored, Mapping):
            raise ManifestError(f"feed {self._root} has no page {page!r}")
        path = self._root / (stored.get("address") or page)
        try:
            if path.is_symlink() or path.stat().st_size != stored.get("size"):
                raise OSError
        except OSError:
            raise ManifestError(f"{page!r} has no page file") from None
        clean = {
            key: value
            for key, value in (metadata if metadata is not None else row["metadata"]).items()
            if key not in (ABSENT_SINCE, ABSENCE_REASON)
        }
        _serialize(clean)
        self._seen.add(page)
        self._tombstones.pop(page, None)
        if stored.get(ABSENT_SINCE) is not None or _without_volatile(clean) != _without_volatile(
            row["metadata"]
        ):
            changed = {
                "sha256": stored.get("sha256"),
                "size": stored.get("size"),
                "metadata": clean,
                "staged": None,
            }
            if stored.get("address") is not None:
                changed["address"] = stored["address"]
            self._puts[page] = changed

    def tombstone(self, page: str, reason: str) -> None:
        """Name a page as deleted, on evidence the provider supplied."""

        self._require_writable()
        if self.content_addressed:
            _check_key(page)
        else:
            _check_page(page)
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError("a tombstone needs a reason")
        self._tombstones[page] = reason
        self._puts.pop(page, None)

    def commit(
        self,
        *,
        complete: bool = False,
        absence_reason: str | None = None,
        captured_at: str | None = None,
        watermark: Any = None,
        absent: bool = True,
    ) -> FeedStats:
        """Publish this pass: the pages, then the ledger that names them.

        ``complete`` means the pass enumerated the whole source, so every live
        page it did not see is accounted for: by a tombstone, or by
        ``absence_reason``. ``watermark`` is stored verbatim.

        ``absent=False`` is a commit inside a pass that has not enumerated the
        whole source: it publishes the batch the pass has written so far, never
        infers absence, and keeps the pass's seen set, because the commit that
        ends the pass is a complete one and must still account for what the
        batches saw.
        """

        self._require_writable()
        if self._dry_run:
            raise PublishError("a dry run has nothing to commit")
        if not isinstance(complete, bool):
            raise ValidationError("complete must be a boolean")
        if not isinstance(absent, bool):
            raise ValidationError("absent must be a boolean")
        if not absent and complete:
            raise ValidationError("a complete pass infers absence; absent=False is a batch")
        if absence_reason is not None:
            if not absent:
                raise ValidationError("a partial commit may not infer absence")
            if not complete:
                raise ValidationError("a delta pass may not infer absence")
            if not isinstance(absence_reason, str) or not absence_reason.strip():
                raise ValidationError("an absence reason must be a non-empty string")
        run_at = _now() if captured_at is None else captured_at
        if not isinstance(run_at, str) or not run_at.strip():
            raise ValidationError("captured_at must be a non-empty string")
        try:
            stored_watermark = json.loads(json.dumps(watermark))
        except (TypeError, ValueError) as exc:
            raise ValidationError("the watermark must be JSON") from exc

        pages = self._pages()
        # A batch saw only what it was handed, so it says nothing about the pages
        # it did not enumerate: absence is the complete pass's to record.
        unseen = (
            sorted(
                page
                for page, entry in pages.items()
                if entry.get("present")
                and entry.get("absent_since") is None
                and page not in self._seen
                and page not in self._tombstones
            )
            if absent
            else []
        )
        if complete and unseen and absence_reason is None:
            raise PublishError("missing tombstones or an absence reason for: " + ", ".join(unseen))

        written = 0
        for page, put in self._puts.items():
            if put["staged"] is not None:
                self._land(put["staged"], put.get("address", page), put)
                written += 1
            entry = {
                "sha256": put["sha256"],
                "size": put["size"],
                "present": True,
                "absent_since": None,
                "absence_reason": None,
                "metadata": put["metadata"],
            }
            if put.get("address") is not None:
                entry["address"] = put["address"]
            pages[page] = entry
        for page in unseen:
            pages[page]["absent_since"] = run_at
            pages[page]["absence_reason"] = absence_reason
        for page, reason in self._tombstones.items():
            if not self.content_addressed:
                # A blob in the shared store may still be another ledger's object;
                # the pass that holds every ledger reclaims it, not this one.
                self._discard(page)
            entry = {
                "sha256": None,
                "size": None,
                "present": False,
                "absent_since": None,
                "absence_reason": reason,
                "metadata": {},
            }
            if self.content_addressed:
                entry["address"] = None
            pages[page] = entry
        if complete and absent and not self.content_addressed:
            self._sweep(pages)

        counts = {
            "objects": sum(1 for entry in pages.values() if entry.get("present")),
            "written": written,
            "carried": sum(
                1 for entry in pages.values() if entry.get("present") and entry.get("absent_since")
            ),
            "deleted": len(self._tombstones),
        }
        self._ledger = {
            "source_id": self._source_id,
            "run_at": run_at,
            "watermark": stored_watermark,
            "counts": counts,
            "pages": pages,
        }
        write_atomic(self.path, canonical_json(self._ledger))
        self._puts.clear()
        self._staged.clear()
        if absent:
            # A batch keeps what the pass has seen: the commit that ends the pass
            # is a complete one and must still account for these pages.
            self._seen.clear()
        self._tombstones.clear()
        return FeedStats(**counts)

    # -- reading ----------------------------------------------------------

    def get(self, page: str) -> Mapping[str, Any] | None:
        if not isinstance(page, str):
            raise ValidationError("a page must be a string")
        entry = self._pages().get(page)
        return None if entry is None else self._row(page, entry)

    def read(self, page: str) -> bytes:
        """A page's bytes, verified against the size and sha256 the ledger records."""

        row = self.get(page)
        if row is None or not row["present"]:
            raise ManifestError(f"feed {self._root} has no page {page!r}")
        path = self._root / (row.get("address") or page)
        if path.is_symlink() or not path.is_file():
            raise ManifestError(f"{page!r} has no page file")
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise ManifestError(f"{page!r} is unreadable") from exc
        if len(data) != row["size"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ManifestError(f"{page!r} does not match the ledger")
        return data

    def live_rows(self, prefix: str = "") -> tuple[Mapping[str, Any], ...]:
        """Every page the ledger holds present, in id order, whose id starts with ``prefix``."""

        if not isinstance(prefix, str):
            raise ValidationError("prefix must be a string")
        return tuple(
            self._row(page, entry)
            for page, entry in sorted(self._pages().items())
            if entry.get("present") and page.startswith(prefix)
        )

    def close(self) -> None:
        for put in self._puts.values():
            if put["staged"] is not None:
                put["staged"].unlink(missing_ok=True)
        self._puts.clear()
        self._seen.clear()
        self._tombstones.clear()
        self._staged.clear()
        if self._lock is not None:
            self._lock.close()
            self._lock = None
        self._closed = True

    def __enter__(self) -> FeedState:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    # -- internals --------------------------------------------------------

    def _require_writable(self) -> None:
        if self._closed:
            raise PublishError("feed state is closed")
        if self._read_only:
            raise PublishError("feed state is read-only")

    def _pages(self) -> dict[str, Any]:
        if self._ledger is None:
            self._ledger = self._read_ledger()
        return self._ledger["pages"]

    def _read_ledger(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"source_id": self._source_id, "pages": {}}
        if self.path.is_symlink():
            raise PublishError(f"{self.path} is a symlink; refusing to follow it")
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PublishError(f"feed state {self.path} is unreadable") from exc
        if not isinstance(document, dict) or not isinstance(document.get("pages"), dict):
            raise PublishError(f"feed state {self.path} is damaged")
        stored = document.get("source_id") or ""
        if stored and self._source_id and stored != self._source_id:
            raise PublishError(f"{self.path} holds source {stored!r}, not {self._source_id!r}")
        self._source_id = self._source_id or stored
        if self._address is not None:
            stale = [
                page
                for page, entry in document["pages"].items()
                if isinstance(entry, Mapping) and entry.get("present") and not entry.get("address")
            ]
            if stale:
                raise PublishError(
                    f"{self.path} names {stale[0]!r} without an address: this ledger was "
                    "written before pages were stored by content, and the feed has to be "
                    "re-staged by hosts/server/runbook.md §5.20"
                )
        return document

    def _address_for(self, key: str, metadata: Mapping[str, Any], digest: str) -> str:
        """The path this object's bytes take: the caller's policy, held to the root."""

        address = self._address(key, metadata, digest)
        if not isinstance(address, str):
            raise ValidationError("the address policy must return a string")
        _check_page(address)
        return address

    def _already_stored(self, page: str, entry: Mapping[str, Any]) -> bool:
        if self.content_addressed:
            return self._blob_stored(entry)
        stored = self._pages().get(page)
        if not isinstance(stored, Mapping) or not stored.get("present"):
            return False
        if stored.get("sha256") != entry["sha256"] or stored.get("size") != entry["size"]:
            return False
        path = self._root / page
        try:
            return not path.is_symlink() and path.stat().st_size == entry["size"]
        except OSError:
            return False

    def _blob_stored(self, entry: Mapping[str, Any]) -> bool:
        """Whether the address already holds these bytes, staged now or on disk.

        A message that moves between folders lands on an address another ledger
        wrote, and the same body put twice in one pass must not be staged twice:
        both are bytes already at their address, and neither is a write.
        """

        staged = self._staged.get(entry.get("address"))
        if staged is not None:
            # Two objects may share an address only when they are the same bytes;
            # a truncated digest that collides is a message the store cannot tell
            # apart, and writing one over the other would be a silent loss.
            if staged[1] != entry["sha256"]:
                raise PublishError(f"{entry['address']} is already staged with different bytes")
            return True
        address = entry.get("address")
        path = self._root / address
        try:
            if path.is_symlink() or not path.is_file():
                return False
            if path.stat().st_size != entry["size"]:
                return False
            return hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
        except OSError:
            return False

    def _stage(self, page: str, data: bytes) -> Path:
        destination = self._root / page
        current = self._root
        for part in destination.parent.relative_to(self._root).parts:
            current = current / part
            if current.is_symlink():
                raise PublishError(f"{current} is a symlink; refusing to follow it")
            if not current.is_dir():
                try:
                    current.mkdir()
                except OSError as exc:
                    raise PublishError(f"{current} cannot be created") from exc
        if destination.is_symlink():
            raise PublishError(f"{destination} is a symlink; refusing to follow it")
        return _stage_bytes(destination, data)

    def _land(self, temporary: Path, address: str, entry: Mapping[str, Any]) -> None:
        """Rename a staged page into place, refusing an address holding other bytes."""

        destination = self._root / address
        if self.content_addressed:
            # A named page replaces its own bytes; an address is its bytes, so a
            # different blob at the same address is two messages the store cannot
            # tell apart, and one of them would be silently lost.
            try:
                if (
                    destination.is_file()
                    and hashlib.sha256(destination.read_bytes()).hexdigest() != entry["sha256"]
                ):
                    raise PublishError(f"{address} already holds different bytes")
            except OSError:
                pass
        self._rename(temporary, destination)

    @staticmethod
    def _rename(temporary: Path, destination: Path) -> None:
        try:
            os.replace(temporary, destination)
        except OSError as exc:
            raise PublishError(f"{destination} cannot be written") from exc

    def _discard(self, page: str) -> None:
        try:
            (self._root / page).unlink(missing_ok=True)
        except OSError as exc:
            raise PublishError(f"{self._root / page} cannot be removed") from exc

    def _sweep(self, pages: Mapping[str, Any]) -> None:
        """Remove what no ledger entry names: a pass that never committed left it.

        A complete pass enumerates the whole source, so a file the new ledger does
        not name cannot be the provider's; it is a page from a refused or killed
        pass, or a temp file one left behind.
        """

        for path in self._root.rglob("*"):
            if path.is_dir() or path.is_symlink() or path == self.path:
                continue
            relative = path.relative_to(self._root)
            # A dot directory is the operator's: the staged swap sets the
            # previous tree aside inside the pages root, and a sweep must not
            # descend into the only local way back.
            if any(part.startswith(".") for part in relative.parts[:-1]):
                continue
            if relative.as_posix() in pages:
                continue
            if path.name.startswith(".") and not path.name.endswith(".tmp"):
                continue
            try:
                path.unlink()
            except OSError:
                continue

    def _acquire_lock(self) -> None:
        """Refuse a second pass on one feed instead of interleaving two page sets."""

        self._root.mkdir(parents=True, exist_ok=True)
        self._state_root.mkdir(parents=True, exist_ok=True)
        path = self._state_root / LOCK_NAME
        if path.is_symlink():
            raise PublishError(f"{path} is a symlink; refusing to follow it")
        try:
            handle = path.open("a+")
        except OSError as exc:
            raise PublishError(f"{path} cannot be opened") from exc
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise PublishError(f"another pass holds {path}") from exc
        self._lock = handle

    @staticmethod
    def _row(page: str, entry: Mapping[str, Any]) -> Mapping[str, Any]:
        row = {
            "object_id": page,
            "sha256": entry.get("sha256"),
            "size": entry.get("size"),
            "metadata": dict(entry.get("metadata") or {}),
            "present": bool(entry.get("present")),
            "absent_since": entry.get("absent_since"),
            "absence_reason": entry.get("absence_reason"),
        }
        if entry.get("address") is not None:
            row["address"] = entry["address"]
        return row
