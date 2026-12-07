"""The IMAP client: list, status, create, rename and delete mail folders.

One connection per tool call: the app password is read from the mounted file, the
operation runs and the session is logged out, so a rotation reaches the next call
and no credential outlives a request. Every provider refusal is a ``MailError``
the MCP layer reports as a tool error; the tool layer owns the policy (system
folders are never renamed or deleted, a delete needs an empty folder), and this
module owns the wire: quoting, mUTF-7-free ASCII names, and the LIST answer.

The emptiness check is two round-trips (STATUS, then LIST for children, then
DELETE). IMAP has no compare-and-delete, so a message that arrives in between is
deleted with the folder; the window is the provider's, not something a client can
close.
"""

from __future__ import annotations

import contextlib
import imaplib
import re

DEFAULT_HOST = "mail.thundermail.com"
DEFAULT_PORT = 993
DEFAULT_USER = "smores@thundermail.com"
DEFAULT_KEY_FILE = "/run/secrets/agent-thundermail-app-password"

# RFC 6154 attributes and the names providers use without advertising them: a
# folder the operator would call special must not be a folder the agent deletes.
SYSTEM_FLAGS = frozenset(
    {r"\all", r"\archive", r"\drafts", r"\flagged", r"\junk", r"\sent", r"\trash"}
)
SYSTEM_NAMES = frozenset(
    {"inbox", "all", "archive", "drafts", "flagged", "junk", "sent", "spam", "templates", "trash"}
)

_LIST_LINE = re.compile(
    r'^(?:\((?P<flags>[^)]*)\)|NIL)\s+(?P<delimiter>NIL|"(?:[^"\\]|\\.)*")\s+'
    r'(?P<name>"(?:[^"\\]|\\.)*"|[^\s"]+)\s*$',
    re.I,
)
# The header of a name the server sent as a literal: the flags and delimiter,
# then the ``{n}`` marker. The literal itself is the name, never a token to
# reparse -- a name containing a quote or CR/LF would match as a shorter folder.
_LIST_HEAD = re.compile(
    r'^(?:\((?P<flags>[^)]*)\)|NIL)\s+(?P<delimiter>NIL|"(?:[^"\\]|\\.)*")\s+\{\d+\}\s*$',
    re.I,
)
_LITERAL = re.compile(r"\{\d+\}$")
_MESSAGES = re.compile(r"MESSAGES\s+(\d+)")


class MailError(Exception):
    """A provider or transport failure, reported to the client as a tool error."""


def _connector(host, port):
    return imaplib.IMAP4_SSL(host, port, timeout=30)


def quote(name):
    """An IMAP astring, so a folder name with a space is one argument."""
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def unquote(name):
    if len(name) < 2 or not (name.startswith('"') and name.endswith('"')):
        return name
    return re.sub(r"\\(.)", r"\1", name[1:-1])


def is_system(name, flags):
    return name.lower() in SYSTEM_NAMES or bool(SYSTEM_FLAGS & {flag.lower() for flag in flags})


def _text(raw, errors="replace"):
    """One LIST/STATUS datum as text, joining a literal to its ``{n}`` marker."""
    if isinstance(raw, tuple):
        header, literal = raw
        header = header if isinstance(header, str) else header.decode("utf-8", errors)
        literal = literal if isinstance(literal, str) else literal.decode("utf-8", errors)
        return _LITERAL.sub("", header) + literal
    return raw.decode("utf-8", errors) if isinstance(raw, bytes) else raw


def _folder(raw):
    """One LIST datum as a folder, or None when this client cannot read it."""
    try:
        if isinstance(raw, tuple):
            if len(raw) != 2:
                return None
            header, literal = raw
            # The wire hands a literal over as bytes; a pair of anything else
            # is not a LIST datum, and the literal is the name whatever the
            # header says.
            if not isinstance(header, bytes) or not isinstance(literal, bytes):
                return None
            match = _LIST_HEAD.match(header.decode("utf-8", "replace"))
            if match is None:
                return None
            name = literal.decode("utf-8")
        else:
            line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            match = _LIST_LINE.match(line)
            if match is None:
                return None
            name = unquote(match["name"])
    except UnicodeDecodeError:
        # A name this client cannot decode is one it will not act on; decoding
        # with replacement would act on a different folder.
        return None
    flags = (match["flags"] or "").split()
    return {
        "name": name,
        "flags": flags,
        "delimiter": unquote(match["delimiter"]),
        "system": is_system(name, flags),
    }


def _ok(kind, data, what):
    if kind != "OK":
        detail = "; ".join(_text(raw, "replace") for raw in data or [])
        raise MailError(f"{what} was refused: {kind} {detail}")
    return kind, data


class Mail:
    def __init__(
        self,
        host=DEFAULT_HOST,
        port=DEFAULT_PORT,
        user=DEFAULT_USER,
        key_file=DEFAULT_KEY_FILE,
        connector=None,
    ):
        self.host = host
        self.port = port
        self.user = user
        self.key_file = key_file
        self._connector = connector or _connector

    def _password(self):
        try:
            with open(self.key_file, encoding="utf-8") as handle:
                password = handle.read().strip()
        except OSError:
            raise MailError(f"the mail credential is missing at {self.key_file}") from None
        if not password:
            raise MailError(f"the mail credential at {self.key_file} is empty")
        return password

    @contextlib.contextmanager
    def session(self):
        password = self._password()
        try:
            imap = self._connector(self.host, self.port)
            imap.login(self.user, password)
        except (imaplib.IMAP4.error, OSError, UnicodeError) as exc:
            raise MailError(f"IMAP login at {self.host}:{self.port} failed: {exc}") from None
        try:
            yield imap
        except (imaplib.IMAP4.error, OSError, UnicodeError) as exc:
            raise MailError(f"the IMAP session failed: {exc}") from None
        finally:
            with contextlib.suppress(imaplib.IMAP4.error, OSError):
                imap.logout()

    def folders(self, imap):
        kind, data = imap.list()
        _ok(kind, data, "LIST")
        folders = []
        for raw in data:
            if not raw:
                continue
            folder = _folder(raw)
            if folder is not None:
                folders.append(folder)
        return folders

    def messages(self, imap, name):
        kind, data = imap.status(quote(name), "(MESSAGES)")
        _ok(kind, data, f"STATUS {name}")
        for raw in data:
            match = _MESSAGES.search(_text(raw))
            if match:
                return int(match[1])
        raise MailError(f"the STATUS answer for {name} names no message count")

    def children(self, imap, name, delimiter="/"):
        kind, data = imap.list('""', quote(name + delimiter + "*"))
        _ok(kind, data, f"LIST {name}{delimiter}*")
        return len([raw for raw in data if raw and _text(raw).strip()])

    def create(self, imap, name):
        _ok(*imap.create(quote(name)), f"CREATE {name}")

    def rename(self, imap, name, new_name):
        _ok(*imap.rename(quote(name), quote(new_name)), f"RENAME {name}")

    def delete(self, imap, name):
        _ok(*imap.delete(quote(name)), f"DELETE {name}")


__all__ = ["Mail", "MailError", "is_system", "quote", "unquote"]
