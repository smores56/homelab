"""The IMAP collector's public names, re-exported from its split modules.

The wire rules live in ``imap_wire``, the mailbox seam and the collection pass in
``imap_collect``, and IDLE, reconnect and the CLI in ``imap_daemon``. This module
keeps every existing import path -- the package, the tests, and
``python -m ...stream.imap`` -- working.

Push-based mail collection: IMAP IDLE in, one committed feed out.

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
