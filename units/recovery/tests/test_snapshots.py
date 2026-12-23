"""Latest verified snapshot selection and the view's stable paths."""

from __future__ import annotations

import unittest

from homelab.recovery.snapshots import Snapshot, select_latest, view_path, view_paths

PHOTOS_PATHS = ["/raw/photos", "/state/immich"]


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
                    ["/raw/files"],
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
                    ["/raw/books"],
                ),
                raw(
                    "b" * 64, "bbbbbbbb", "2026-11-30T00:00:00Z", ["unit:", "verified"], ["/raw/x"]
                ),
            ]
        )
        self.assertEqual(set(latest), {"books"})
        self.assertEqual(latest["books"].paths, ("/raw/books",))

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
                    ["/raw/files"],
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
                    ["/raw/files"],
                ),
                raw(
                    "b" * 64,
                    "bbbbbbbb",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/raw/files"],
                ),
            ]
        )
        self.assertEqual(latest["files"].id, "b" * 64)


if __name__ == "__main__":
    unittest.main()


class ViewPathTests(unittest.TestCase):
    """A snapshot path is served only in the stable /raw and /state namespace."""

    def test_the_service_namespace_is_unchanged(self) -> None:
        for path in ("/raw", "/raw/photos", "/state", "/state/immich"):
            with self.subTest(path=path):
                self.assertEqual(view_path(path), path)

    def test_stage_paths_outside_the_service_namespace_are_not_served(self) -> None:
        for old in (
            "/photos",
            "/files",
            "/repo-archive",
            "/new-group",
            "/lib/opdshelf",
            "/lib/immich/postgres",
            "/lib/state/opdshelf",
            "/lib/state/immich/postgres",
            "/var/srv/photos/.zfs/snapshot/r2",
            "/var/lib/immich/postgres/.zfs/snapshot/hdd",
            "/var/lib/state/opdshelf/.zfs/snapshot/hdd",
        ):
            with self.subTest(old=old):
                self.assertIsNone(view_path(old))

    def test_a_snapshot_with_any_legacy_path_is_dropped_whole(self) -> None:
        snapshot = Snapshot(
            "a" * 64,
            "aaaaaaaa",
            "2026-11-29T00:00:00Z",
            ("/photos", "/lib/immich/postgres"),
        )
        self.assertIsNone(view_paths(snapshot))

    def test_an_unknown_host_tree_drops_the_whole_snapshot(self) -> None:
        # Cache is a lifecycle root, not a backup root: no stable path exists.
        path = "/var/lib/cache/immich/media/.zfs/snapshot/r2"
        self.assertIsNone(view_path(path))
        snapshot = Snapshot("a" * 64, "aaaaaaaa", "2026-12-01T00:00:00Z", (path,))
        self.assertIsNone(view_paths(snapshot))


class PathRefusalTests(unittest.TestCase):
    """A stage path is symlinked verbatim, so anything that could escape is refused."""

    def test_relative_empty_and_traversing_paths_drop_the_snapshot(self) -> None:
        for paths in (["raw/photos"], ["/raw/../etc"], ["/raw/photos/"], ["/"], [""]):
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
