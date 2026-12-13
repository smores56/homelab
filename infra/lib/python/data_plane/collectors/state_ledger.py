"""The feed ledger: put, see, tombstone and commit one document.

A pass enumerates pages; the commit names every one of them, drops only what a
tombstone or an absence reason allows, and writes the document last.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..errors import ManifestError, PublishError, ValidationError
from .state_io import (
    ABSENCE_REASON,
    ABSENT_SINCE,
    FEED_STATE_NAME,
    _FeedBase,
    _now,
    _serialize,
    _without_volatile,
    canonical_json,
    write_atomic,
)


@dataclass(frozen=True)
class FeedStats:
    """What one committed pass left: ``objects`` counts every live page, carried ones included."""

    objects: int
    written: int
    carried: int
    deleted: int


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


class Ledger(_FeedBase):
    """The ledger half of :class:`FeedState`."""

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

        policy = self._address
        if policy is None:
            raise ValidationError("the address policy must be callable")
        address = policy(key, metadata, digest)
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
        assert isinstance(address, str)
        path = self._root / address
        try:
            if path.is_symlink() or not path.is_file():
                return False
            if path.stat().st_size != entry["size"]:
                return False
            return hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
        except OSError:
            return False
