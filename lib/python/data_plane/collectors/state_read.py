"""Reading a committed feed: one page, its bytes, or every live row.

A reader trusts the ledger written last; ``read`` verifies each page against
the recorded sha256, so a pass that died mid-rename is damage, not current.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from ..errors import ManifestError, ValidationError
from .state_io import _FeedBase


class Reading(_FeedBase):
    """The read half of :class:`FeedState`."""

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
