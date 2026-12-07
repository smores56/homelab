"""Latest verified snapshot selection and the view's stable paths."""

from __future__ import annotations

import unittest

from recovery.snapshots import Snapshot, select_latest, view_path, view_paths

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


class ViewPathTests(unittest.TestCase):
    """A snapshot path is served at a stable path, whatever namespace it records."""

    def test_the_service_namespace_is_unchanged(self) -> None:
        for path in ("/raw", "/raw/photos", "/state", "/state/immich", "/state/apps"):
            with self.subTest(path=path):
                self.assertEqual(view_path(path), path)

    def test_a_pre_migration_stage_path_maps_to_the_service_namespace(self) -> None:
        cases = {
            "/photos": "/raw/photos",
            "/files": "/raw/files",
            "/repo-archive": "/raw/repo-archive",
            "/lib/opdshelf": "/state/opdshelf",
            "/lib/immich/postgres": "/state/immich/postgres",
            "/lib/agent/media": "/state/agent/media",
            "/lib/state/opdshelf": "/state/opdshelf",
            "/lib/state/immich/postgres": "/state/immich/postgres",
            "/lib/state/agent/media": "/state/agent/media",
        }
        for old, new in cases.items():
            with self.subTest(old=old):
                self.assertEqual(view_path(old), new)

    def test_a_pre_2026_host_path_maps_by_its_mountpoint(self) -> None:
        cases = {
            "/var/srv/git/.zfs/snapshot/r2": "/raw/git",
            "/var/lib/apps/.zfs/snapshot/ssd": "/state/apps",
            "/var/lib/immich/postgres/.zfs/snapshot/hdd": "/state/immich/postgres",
            "/var/lib/state/opdshelf/.zfs/snapshot/hdd": "/state/opdshelf",
        }
        for old, new in cases.items():
            with self.subTest(old=old):
                self.assertEqual(view_path(old), new)

    def test_a_legacy_snapshot_keeps_the_source_it_recorded(self) -> None:
        snapshot = Snapshot(
            "a" * 64,
            "aaaaaaaa",
            "2026-11-29T00:00:00Z",
            ("/photos", "/lib/immich/postgres"),
        )
        self.assertEqual(
            view_paths(snapshot),
            (("/raw/photos", "/photos"), ("/state/immich/postgres", "/lib/immich/postgres")),
        )

    def test_an_unknown_host_tree_drops_the_whole_snapshot(self) -> None:
        # Cache is a lifecycle root, not a backup root: no stable path exists.
        path = "/var/lib/cache/immich/media/.zfs/snapshot/r2"
        self.assertIsNone(view_path(path))
        snapshot = Snapshot("a" * 64, "aaaaaaaa", "2026-12-01T00:00:00Z", (path,))
        self.assertIsNone(view_paths(snapshot))

    def test_an_unknown_stage_path_is_served_as_it_is(self) -> None:
        self.assertEqual(view_path("/new-group"), "/new-group")
        self.assertEqual(view_path("/lib/new-service"), "/lib/new-service")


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
