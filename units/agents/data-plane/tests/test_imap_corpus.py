"""The local IMAP LIST corpus for the platform's LIST parser.

The corpus is data, not code: it pins which LIST answers are readable and the
folder name each one holds, including malformed refusals, literal names and
non-UTF-8 refusals. A pass that cannot read a LIST line must not commit.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from homelab.data_plane.collectors.stream.imap import _list_name
from homelab.data_plane.errors import PublishError

CORPUS = json.loads(
    (Path(__file__).resolve().parent / "fixtures/imap/corpus.json").read_text(encoding="utf-8")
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


if __name__ == "__main__":
    unittest.main()
