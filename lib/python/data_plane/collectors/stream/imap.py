"""The IMAP collector's public names, re-exported from its split modules.

The wire rules live in ``imap_wire``, the mailbox seam and the collection pass in
``imap_collect``, and IDLE, reconnect and the CLI in ``imap_daemon``. This module
keeps every existing import path -- the package, the tests, and
``python -m ...stream.imap`` -- working.
"""

from __future__ import annotations

from . import imap_collect, imap_daemon, imap_wire
from .imap_collect import (
    FolderReport,
    ImapMailbox,
    Mailbox,
    collect_folder,
    collect_mailbox,
    folder_feed,
    mail_page,
    page_for,
)
from .imap_daemon import StreamCollector, _classify, backoff_delay, main
from .imap_wire import (
    COMMIT_BATCH,
    MAX_IDLE_FOLDERS,
    IdleLine,
    _list_name,
    folder_key,
    folder_of,
    idle_once,
    message_headers,
    normalize_flags,
    parse_idle_line,
    tls_context,
    uid_diff,
    validate_folder,
)

__all__ = [
    "COMMIT_BATCH",
    "MAX_IDLE_FOLDERS",
    "_classify",
    "_list_name",
    "FolderReport",
    "IdleLine",
    "ImapMailbox",
    "Mailbox",
    "StreamCollector",
    "backoff_delay",
    "collect_folder",
    "collect_mailbox",
    "folder_feed",
    "folder_key",
    "folder_of",
    "idle_once",
    "mail_page",
    "main",
    "message_headers",
    "normalize_flags",
    "page_for",
    "parse_idle_line",
    "tls_context",
    "uid_diff",
    "validate_folder",
]


_modules = (imap_wire, imap_collect, imap_daemon)


def __getattr__(name: str):
    """Every name the pre-split module exposed, including the private helpers
    the tests drive."""
    for module in _modules:
        try:
            return getattr(module, name)
        except AttributeError:
            continue
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    raise SystemExit(main())
