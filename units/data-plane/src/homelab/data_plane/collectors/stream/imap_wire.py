"""IMAP wire rules: object keys, UIDs, flags, headers, IDLE lines and LIST answers.

Pure functions and the protocol vocabulary, with no connection state. The
collector and the daemon import these; the module holds the collector's
constants so one table describes what the feed is.
"""

from __future__ import annotations

import email.parser
import email.policy
import email.utils
import imaplib
import itertools
import re
import ssl
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, unquote

from ...errors import PublishError, ValidationError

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
#: The head ``imaplib`` pairs with a literal name. The literal is the name, but
#: the head must still be a LIST prefix: a tuple-shaped answer that is not one
#: names no folder this collector can trust.
_LIST_LITERAL_HEAD = re.compile(
    rb'^(?:\([^)]*\)|NIL)\s+(?:"(?:[^"\\]|\\.)*"|NIL)\s+\{\d+\}\s*$',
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
    except (LookupError, TypeError, UnicodeError, ValueError):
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
    summary = (
        _header_text(header, "From"),
        _header_text(header, "To"),
        _header_text(header, "Subject"),
    )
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
        except (TypeError, ValueError):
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
        if (
            len(line) != 2
            or not isinstance(line[0], bytes)
            or not isinstance(line[1], bytes)
            or _LIST_LITERAL_HEAD.match(line[0]) is None
        ):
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
