"""Atomic page staging, the ledger write and the pass lock.

These are the filesystem rules the feed writer stands on: a page is staged
beside its destination and renamed whole, the ledger is written last and
atomically, and one pass at a time holds the source's lock.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..errors import PublishError, ValidationError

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
#: pass saw the object missing, so the marker does not move on later runs.
ABSENT_SINCE = "absent_since"
#: Why the object is absent. Never a synonym for "deleted": the only deletion
#: evidence this layer accepts is an explicit provider tombstone.
ABSENCE_REASON = "absence_reason"

#: Bookkeeping that changes on every pass and is therefore not row identity.
_VOLATILE_META = ("captured_at",)

#: How long a reader waits for the feed's pass lock before giving up.
MAILBOX_LOCK_WAIT = 300.0


class _FeedBase:
    """What each half of :class:`FeedState` knows its ``self`` supplies.

    The halves are mixed into one facade, so a method in one half reads the
    attributes another half sets. Declaring the shared surface here is what
    lets a checker see those accesses; the concrete methods still come from the
    half that implements them, and ``FeedState`` supplies the rest.
    """

    _root: Path
    _state_root: Path
    _source_id: str
    _read_only: bool
    _dry_run: bool
    _address: Callable[[str, Mapping[str, Any], str], str] | None
    _staged: dict[str, tuple[Path, str]]
    _puts: dict[str, dict[str, Any]]
    _seen: set[str]
    _tombstones: dict[str, str]
    _ledger: dict[str, Any] | None
    _lock: Any | None
    _closed: bool

    @property
    def content_addressed(self) -> bool:
        raise NotImplementedError

    @property
    def path(self) -> Path:
        raise NotImplementedError

    def _pages(self) -> dict[str, Any]:
        raise NotImplementedError

    def _stage(self, page: str, data: bytes) -> Path:
        raise NotImplementedError

    def _land(self, temporary: Path, address: str, entry: Mapping[str, Any]) -> None:
        raise NotImplementedError

    def _discard(self, page: str) -> None:
        raise NotImplementedError

    def _sweep(self, pages: Mapping[str, Any]) -> None:
        raise NotImplementedError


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


@contextmanager
def mailbox_lock(state_root: str | Path, *, wait: float = MAILBOX_LOCK_WAIT) -> Generator[Path]:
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


class StateIO(_FeedBase):
    """The writer's staging and lock half, with ``self`` set by ``FeedState``."""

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
