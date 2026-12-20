"""One IDLE command, end to end: what it reads, what it re-issues, how it ends.

The provider ends an IDLE session it has held for 30 minutes with ``* BYE``, and
RFC 2177 asks the client to re-issue IDLE before that. The exchange is hand
written on top of ``imaplib``'s socket, so ``idle_once`` is a seam a scripted
connection drives: no mailbox, no network, one command.
"""

from __future__ import annotations

import threading

import pytest
from homelab.data_plane.collectors.stream import imap

#: What the provider answers a ``DONE`` with: the command's own tag, which the
#: test cannot know before the command is sent, so the wire fills it in.
TAGGED = object()


class Wire:
    """A connection that says what it is told to and remembers what it was sent."""

    def __init__(self, *script: object) -> None:
        self._script = list(script)
        self.sent: list[bytes] = []

    @property
    def tag(self) -> bytes:
        return self.sent[0].split(b" ", 1)[0]

    def send(self, data: bytes) -> None:
        self.sent.append(data)

    def readline(self) -> bytes:
        if not self._script:
            raise OSError("the scripted conversation is exhausted")
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if item is TAGGED:
            return self.tag + b" OK IDLE terminated\r\n"
        assert isinstance(item, bytes)
        return item


def test_an_exists_is_a_change() -> None:
    wire = Wire(b"+ idling\r\n", b"* 3 EXISTS\r\n", TAGGED)
    changes: list[int] = []

    imap.idle_once(wire, lambda: changes.append(1))

    assert changes == [1]


def test_a_flag_update_is_a_change() -> None:
    wire = Wire(b"+ idling\r\n", b"* 1 FETCH (FLAGS (\\Seen))\r\n", TAGGED)
    changes: list[int] = []

    imap.idle_once(wire, lambda: changes.append(1))

    assert changes == [1]


def test_a_keepalive_is_not_a_change() -> None:
    wire = Wire(b"+ idling\r\n", b"* OK Still here\r\n", b"\r\n", TAGGED)
    changes: list[int] = []

    imap.idle_once(wire, lambda: changes.append(1))

    assert changes == []


def test_the_refresh_deadline_ends_the_command_with_done() -> None:
    # ``refresh_after=0`` puts the deadline before the first read, so the wait
    # loop gives up at once and the change it left unread is read by the drain.
    wire = Wire(b"+ idling\r\n", b"* 2 EXISTS\r\n", TAGGED)
    changes: list[int] = []

    imap.idle_once(wire, lambda: changes.append(1), refresh_after=0.0)

    assert wire.sent == [wire.tag + b" IDLE\r\n", b"DONE\r\n"]
    assert changes == [1]


def test_a_read_timeout_ends_the_command_with_done() -> None:
    wire = Wire(b"+ idling\r\n", TimeoutError("timed out"), TAGGED)

    imap.idle_once(wire, lambda: None)

    assert wire.sent[-1] == b"DONE\r\n"


def test_a_bye_ends_the_session_and_is_transient() -> None:
    wire = Wire(b"+ idling\r\n", b"* BYE autologout; idle timeout\r\n")

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the kind is the assertion
        imap.idle_once(wire, lambda: None)

    assert imap._classify(raised.value) == "transient"
    assert wire.sent[-1] != b"DONE\r\n"


def test_a_stop_ends_the_command_with_done() -> None:
    stop = threading.Event()
    stop.set()
    wire = Wire(b"+ idling\r\n", TAGGED)

    imap.idle_once(wire, lambda: None, stop=stop)

    assert wire.sent == [wire.tag + b" IDLE\r\n", b"DONE\r\n"]


def test_a_refused_idle_is_a_socket_error() -> None:
    class Refusing(Wire):
        def readline(self) -> bytes:
            return self.tag + b" NO IDLE not supported\r\n"

    with pytest.raises(OSError):
        imap.idle_once(Refusing(), lambda: None)
