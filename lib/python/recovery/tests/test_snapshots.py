"""Latest verified snapshot selection, named by the snapshot's own unit tags."""

from __future__ import annotations

import unittest

from recovery.snapshots import select_latest

PHOTOS_PATHS = ["/lib/immich/postgres", "/photos"]


def raw(
    sid: str,
    short: str,
    time: str,
    tags: list[str],
    paths: object,
) -> dict[str, object]:
    return {"id": sid, "short_id": short, "time": time, "tags": tags, "paths": paths}


class LatestTests(unittest.TestCase):
    def test_newest_verified_wins_per_unit(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-29T00:00:00Z",
                    ["unit:photos", "verified"],
                    PHOTOS_PATHS,
                ),
                raw(
                    "b" * 64,
                    "bbbbbbbb",
                    "2026-11-30T00:00:00Z",
                    ["unit:photos", "verified"],
                    PHOTOS_PATHS,
                ),
                raw(
                    "c" * 64,
                    "cccccccc",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/files"],
                ),
            ]
        )
        self.assertEqual(latest["photos"].id, "b" * 64)
        self.assertEqual(latest["files"].id, "c" * 64)

    def test_unit_names_come_from_the_tags(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:books", "verified"],
                    ["/books"],
                ),
                raw("b" * 64, "bbbbbbbb", "2026-11-30T00:00:00Z", ["unit:", "verified"], ["/x"]),
            ]
        )
        self.assertEqual(set(latest), {"books"})
        self.assertEqual(latest["books"].paths, ("/books",))

    def test_one_snapshot_can_name_several_units(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:photos", "unit:files", "verified"],
                    PHOTOS_PATHS,
                )
            ]
        )
        self.assertEqual(set(latest), {"photos", "files"})
        self.assertIs(latest["photos"], latest["files"])

    def test_unverified_and_malformed_are_ignored(self) -> None:
        latest = select_latest(
            [
                raw("a" * 64, "aaaaaaaa", "2026-11-30T00:00:00Z", ["unit:photos"], PHOTOS_PATHS),
                raw("b" * 64, "bbbbbbbb", "2026-11-30T00:00:00Z", ["unit:files", "verified"], "no"),
                {"tags": ["unit:files", "verified"]},
                raw(
                    "c" * 64,
                    "cccccccc",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/files"],
                ),
            ]
        )
        self.assertEqual(set(latest), {"files"})
        self.assertEqual(latest["files"].id, "c" * 64)

    def test_duplicate_times_are_tie_broken_by_id(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/files"],
                ),
                raw(
                    "b" * 64,
                    "bbbbbbbb",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/files"],
                ),
            ]
        )
        self.assertEqual(latest["files"].id, "b" * 64)


if __name__ == "__main__":
    unittest.main()


class PathRefusalTests(unittest.TestCase):
    """A stage path is symlinked verbatim, so anything that could escape is refused."""

    def test_relative_empty_and_traversing_paths_drop_the_snapshot(self) -> None:
        for paths in (["photos"], ["/photos/../etc"], ["/photos/"], ["/"], [""]):
            with self.subTest(paths=paths):
                latest = select_latest(
                    [
                        raw(
                            "a" * 64,
                            "aaaaaaaa",
                            "2026-11-30T00:00:00Z",
                            ["unit:photos", "verified"],
                            paths,
                        )
                    ]
                )
                self.assertEqual(latest, {})
