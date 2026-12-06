"""The shared IMAP corpus, read by the platform's LIST parser.

The corpus is data, not code: `apps/agent_media` runs the same file against its
own reader. The two sides keep separate implementations because their failure
policies differ -- a pass that cannot read a LIST line must not commit, while the
media app drops the line and keeps the folders it understood -- so what they
share is the answer, not the source.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from data_plane.collectors.stream.imap import _list_name
from data_plane.errors import PublishError

CORPUS = json.loads(
    (Path(__file__).resolve().parents[4] / "tests/fixtures/imap/corpus.json").read_text(
        encoding="utf-8"
    )
)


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
            with self.subTest(header=case["header"]):
                self.assertEqual(
                    _list_name((case["header"].encode(), case["part"].encode())),
                    case["name"],
                )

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


if __name__ == "__main__":
    unittest.main()
