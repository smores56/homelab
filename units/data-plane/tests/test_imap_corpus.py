"""The shared IMAP corpus, read by the platform's LIST parser.

The corpus is data, not code: `homelab.agent_media` runs the same file against its
own reader. The two sides keep separate implementations because their failure
policies differ -- a pass that cannot read a LIST line must not commit, while the
media app drops the line and keeps the folders it understood -- so what they
share is the answer, not the source.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from homelab.agent_media.mail import Mail
from homelab.data_plane.collectors.stream.imap import _list_name
from homelab.data_plane.errors import PublishError

CORPUS = json.loads(
    (
        Path(__file__).resolve().parents[3] / "units/agent-media/tests/fixtures/imap/corpus.json"
    ).read_text(encoding="utf-8")
)


class FakeImap:
    """The one method ``Mail.folders`` reads."""

    def __init__(self, data):
        self.data = data

    def list(self, directory='""', pattern="*"):
        return "OK", self.data


def app_names(data):
    return [folder["name"] for folder in Mail(key_file="unused").folders(FakeImap(data))]


def platform_outcome(raw):
    """What the platform reader answers: a name, or a refused pass."""

    try:
        return ("read", _list_name(raw))
    except PublishError:
        return ("refused", None)


def app_outcome(raw):
    """What the media reader answers: a name, or a dropped line."""

    names = app_names([raw])
    return ("read", names[0]) if names else ("refused", None)


def datum(case, literal):
    if "line_hex" in case:
        return bytes.fromhex(case["line_hex"])
    if literal:
        if "header_hex" in case:
            return (bytes.fromhex(case["header_hex"]), bytes.fromhex(case["part_hex"]))
        return (case["header"].encode(), case["part"].encode())
    return case["line"].encode()


def corpus_cases():
    """Every datum with the answer both readers must give it."""

    for case in CORPUS["list"]:
        yield datum(case, literal=False), case
    for case in CORPUS["literal"]:
        yield datum(case, literal=True), case
    for case in CORPUS["non_utf8"]:
        yield datum(case, literal="part" in case or "part_hex" in case), case


def expected(case):
    return ("refused", None) if case.get("malformed") else ("read", case["name"])


def describe(raw):
    return raw.hex() if isinstance(raw, bytes) else repr(raw)


class ListCorpusTests(unittest.TestCase):
    def test_valid_lines_name_the_folder(self):
        for case in CORPUS["list"]:
            if case.get("malformed"):
                continue
            with self.subTest(line=case["line"]):
                self.assertEqual(_list_name(case["line"].encode()), case["name"])

    def test_malformed_lines_refuse_the_pass(self):
        for case in CORPUS["list"]:
            if not case.get("malformed"):
                continue
            with self.subTest(line=case["line"]):
                with self.assertRaises(PublishError):
                    _list_name(case["line"].encode())

    def test_a_literal_is_the_name(self):
        for case in CORPUS["literal"]:
            if case.get("malformed"):
                continue
            with self.subTest(header=case["header"]):
                self.assertEqual(
                    _list_name((case["header"].encode(), case["part"].encode())),
                    case["name"],
                )

    def test_a_malformed_literal_refuses_the_pass(self):
        for case in CORPUS["literal"]:
            if not case.get("malformed"):
                continue
            with self.subTest(header=case["header"]):
                with self.assertRaises(PublishError):
                    _list_name((case["header"].encode(), case["part"].encode()))

    def test_a_name_it_cannot_decode_refuses_the_pass(self):
        for case in CORPUS["non_utf8"]:
            with self.subTest(case=case):
                with self.assertRaises(PublishError):
                    if "line_hex" in case:
                        _list_name(bytes.fromhex(case["line_hex"]))
                    else:
                        _list_name(
                            (bytes.fromhex(case["header_hex"]), bytes.fromhex(case["part_hex"]))
                        )


class DifferentialCorpusTests(unittest.TestCase):
    """Both readers, replayed over one session, answered against one table.

    The policy is the difference -- the platform refuses the pass, the app drops
    the row -- and the corpus pins the part they must share: which answers are
    readable and the name each one holds.
    """

    def test_both_readers_agree_with_the_corpus(self):
        for raw, case in corpus_cases():
            with self.subTest(case=describe(raw)):
                self.assertEqual(platform_outcome(raw), expected(case))
                self.assertEqual(app_outcome(raw), expected(case))


if __name__ == "__main__":
    unittest.main()
