"""The shared IMAP corpus, read by the media app's LIST parser.

`tests/fixtures/imap/corpus.json` is the same data the platform collector runs.
The app's policy is the other one: a LIST line it cannot read is dropped, and
every folder it did read is still listed. The corpus is what keeps the two
readers agreeing on which lines are readable.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from apps.agent_media.mail import Mail, quote, unquote

CORPUS = json.loads(
    (Path(__file__).resolve().parents[3] / "tests/fixtures/imap/corpus.json").read_text(
        encoding="utf-8"
    )
)


class FakeImap:
    """The one method ``Mail.folders`` reads."""

    def __init__(self, data):
        self.data = data

    def list(self, directory='""', pattern="*"):
        return "OK", self.data


def list_folders(data):
    return Mail(key_file="unused").folders(FakeImap(data))


class ListCorpusTests(unittest.TestCase):
    def test_valid_lines_name_the_folder(self):
        names = [case["name"] for case in CORPUS["list"] if not case.get("malformed")]
        lines = [case["line"].encode() for case in CORPUS["list"] if not case.get("malformed")]
        self.assertEqual([folder["name"] for folder in list_folders(lines)], names)

    def test_malformed_lines_are_dropped(self):
        lines = [case["line"].encode() for case in CORPUS["list"] if case.get("malformed")]
        self.assertEqual(list_folders(lines), [])

    def test_a_literal_is_the_name(self):
        cases = [case for case in CORPUS["literal"] if not case.get("malformed")]
        data = [(case["header"].encode(), case["part"].encode()) for case in cases]
        self.assertEqual(
            [folder["name"] for folder in list_folders(data)],
            [case["name"] for case in cases],
        )

    def test_malformed_literals_are_dropped(self):
        data = [
            (case["header"].encode(), case["part"].encode())
            for case in CORPUS["literal"]
            if case.get("malformed")
        ]
        self.assertEqual(list_folders(data), [])

    def test_a_name_it_cannot_decode_is_dropped(self):
        data = []
        for case in CORPUS["non_utf8"]:
            if "line_hex" in case:
                data.append(bytes.fromhex(case["line_hex"]))
            else:
                data.append((bytes.fromhex(case["header_hex"]), bytes.fromhex(case["part_hex"])))
        self.assertEqual(list_folders(data), [])

    def test_a_dropped_line_does_not_drop_the_others(self):
        readable = CORPUS["list"][0]["line"].encode()
        malformed = next(case["line"].encode() for case in CORPUS["list"] if case.get("malformed"))
        unreadable = bytes.fromhex(CORPUS["non_utf8"][0]["line_hex"])
        self.assertEqual(
            [folder["name"] for folder in list_folders([malformed, readable, unreadable])],
            [CORPUS["list"][0]["name"]],
        )

    def test_astring_quoting_round_trips(self):
        for case in CORPUS["astring"]:
            with self.subTest(name=case["name"]):
                self.assertEqual(quote(case["name"]), case["quoted"])
                self.assertEqual(unquote(case["quoted"]), case["name"])


if __name__ == "__main__":
    unittest.main()
