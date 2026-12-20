"""The wire's non-standard answers: a limited provider, and a literal LIST name.

A limited provider answers a sweep that asks for too many bodies with ``NO [LIMIT] Too many
requests``, and its LIST is allowed to name a folder as a literal rather than a
quoted string. Both are refusals or names the collector used to read wrongly: a
``[LIMIT]`` arrived as an ``imaplib`` error and was classified fatal, so the
stream stopped instead of backing off, and a literally named folder was silently
dropped, which looks from the feed exactly like a folder the provider deleted.
"""

from __future__ import annotations

import builtins
import imaplib
from typing import cast

import pytest
from homelab.data_plane.collectors.stream import imap
from homelab.data_plane.errors import EpochError, PublishError


class Listing:
    """The slice of ``imaplib.IMAP4`` that ``folders`` reads."""

    def __init__(self, lines: builtins.list[object]) -> None:
        self.lines = lines

    def list(self) -> tuple[str, builtins.list[object]]:
        return "OK", builtins.list(self.lines)


def mailbox(lines: list[object]) -> imap.ImapMailbox:
    box = object.__new__(imap.ImapMailbox)
    box._client = cast("imaplib.IMAP4_SSL", Listing(lines))
    return box


@pytest.mark.parametrize(
    ("line", "name"),
    [
        (b'(\\HasNoChildren) "/" "INBOX"', "INBOX"),
        (b'(\\HasNoChildren) "/" "Archive.2024"', "Archive.2024"),
        (rb'(\HasNoChildren) "/" "a \"quoted\" name"', 'a "quoted" name'),
        (b'(\\HasNoChildren) "/" Sent', "Sent"),
        ((b'(\\HasNoChildren) "/" {5}', b"INBOX"), "INBOX"),
    ],
)
def test_a_list_line_names_its_folder(line: bytes | tuple[bytes, bytes], name: str) -> None:
    assert imap._list_name(line) == name


def test_a_list_line_without_a_name_is_refused() -> None:
    with pytest.raises(PublishError):
        imap._list_name(b'(\\HasNoChildren) "/"')


def test_a_literally_named_folder_is_listed_not_dropped() -> None:
    box = mailbox([(b'(\\HasNoChildren) "/" {5}', b"INBOX")])

    assert box.folders() == ["INBOX"]


def test_a_hierarchy_node_is_listed_but_is_not_a_folder() -> None:
    box = mailbox([b'(\\Noselect) "/" "Archive"', b'(\\HasNoChildren) "/" "INBOX"'])

    assert box.folders() == ["INBOX"]


def test_a_limit_answer_is_transient() -> None:
    assert imap._classify(imaplib.IMAP4.error("[LIMIT] Too many requests")) == "transient"


def test_a_limit_answer_the_collector_wrapped_is_transient() -> None:
    assert imap._classify(PublishError("[LIMIT] Too many requests")) == "transient"


def test_a_refused_login_is_fatal() -> None:
    error = imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")

    assert imap._classify(error) == "fatal"


def test_a_socket_error_is_transient() -> None:
    for error in (
        imaplib.IMAP4.abort("socket error"),
        OSError("broken pipe"),
        ConnectionResetError("connection reset by peer"),
    ):
        assert imap._classify(error) == "transient"


def test_a_refused_pass_is_fatal() -> None:
    for error in (EpochError("uidvalidity moved"), PublishError("a folder vanished")):
        assert imap._classify(error) == "fatal"


def test_an_answer_code_the_collector_does_not_know_stays_fatal() -> None:
    assert imap._classify(imaplib.IMAP4.error("NO [SERVERBUG] please try again")) == "fatal"


def test_an_unrelated_failure_is_unexpected() -> None:
    assert imap._classify(ValueError("not the wire")) == "unexpected"


def test_the_watchers_leave_room_for_the_rest_of_the_account() -> None:
    # The account allows 16 concurrent sessions across IMAP, POP3 and Sieve, so
    # the watchers take half of it and the pass, agent-media and a human keep the
    # other half.
    assert imap.MAX_IDLE_FOLDERS == 8
