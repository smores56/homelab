"""What a collector leaves behind: one feed.

A feed is one directory per source -- a page per object, and one ``state.json``
written last -- and :class:`FeedState` is its only writer. The staging, ledger
and read halves live in :mod:`state_io`, :mod:`state_ledger` and
:mod:`state_read`; this module composes them behind the same facade.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ..errors import ValidationError
from .state_io import (
    ABSENCE_NO_TOMBSTONE,
    ABSENCE_PROVIDER_WINDOW,
    ABSENCE_REASON,
    ABSENCE_RETENTION,
    ABSENT_SINCE,
    FEED_STATE_NAME,
    LOCK_NAME,
    StateIO,
    canonical_json,
    mailbox_lock,
    reclaim_orphans,
    write_atomic,
    write_ledger,
)

__all__ = [
    "ABSENCE_NO_TOMBSTONE",
    "ABSENCE_PROVIDER_WINDOW",
    "ABSENCE_REASON",
    "ABSENCE_RETENTION",
    "ABSENT_SINCE",
    "FEED_STATE_NAME",
    "LOCK_NAME",
    "FeedState",
    "FeedStats",
    "canonical_json",
    "mailbox_lock",
    "reclaim_orphans",
    "write_atomic",
    "write_ledger",
]

from .state_ledger import FeedStats, Ledger
from .state_read import Reading


class FeedState(StateIO, Ledger, Reading):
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
