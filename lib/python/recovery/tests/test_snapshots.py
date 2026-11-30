"""Latest verified snapshot selection and the view-to-snapshot path mapping."""

from __future__ import annotations

import unittest

from recovery.snapshots import SnapshotError, select_latest, view_path
from recovery.units import UNIT_BY_NAME

PHOTOS_PATHS = [
    "/var/lib/immich/dumps/.zfs/snapshot/r2",
    "/var/lib/immich/postgres/.zfs/snapshot/r2",
    "/var/srv/photos/.zfs/snapshot/r2",
]


def raw(
    sid: str,
    short: str,
    time: str,
    tags: list[str],
    paths: list[str],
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
                    ["/var/srv/files/.zfs/snapshot/r2"],
                ),
            ]
        )
        self.assertEqual(latest["photos"].id, "b" * 64)
        self.assertEqual(latest["files"].id, "c" * 64)

    def test_unverified_unknown_and_malformed_are_ignored(self) -> None:
        latest = select_latest(
            [
                raw("a" * 64, "aaaaaaaa", "2026-11-30T00:00:00Z", ["unit:photos"], PHOTOS_PATHS),
                raw(
                    "b" * 64,
                    "bbbbbbbb",
                    "2026-11-30T00:00:00Z",
                    ["unit:unknown", "verified"],
                    PHOTOS_PATHS,
                ),
                raw(
                    "c" * 64,
                    "cccccccc",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    "not-a-list",
                ),  # type: ignore[arg-type]
                {"tags": ["unit:files", "verified"]},
                raw(
                    "d" * 64,
                    "dddddddd",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/var/srv/files/.zfs/snapshot/r2"],
                ),
            ]
        )
        self.assertEqual(set(latest), {"files"})
        self.assertEqual(latest["files"].id, "d" * 64)

    def test_duplicate_times_are_tie_broken_by_id(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/var/srv/files/.zfs/snapshot/r2"],
                ),
                raw(
                    "b" * 64,
                    "bbbbbbbb",
                    "2026-11-30T00:00:00Z",
                    ["unit:files", "verified"],
                    ["/var/srv/files/.zfs/snapshot/r2"],
                ),
            ]
        )
        self.assertEqual(latest["files"].id, "b" * 64)


class MappingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:photos", "verified"],
                    PHOTOS_PATHS,
                )
            ]
        )
        self.photos = UNIT_BY_NAME["photos"]

    def test_primary_is_the_unit_dataset(self) -> None:
        self.assertEqual(
            self.latest["photos"].primary_path(self.photos),
            "/var/srv/photos/.zfs/snapshot/r2",
        )

    def test_state_datasets_are_labelled(self) -> None:
        self.assertEqual(
            self.latest["photos"].state_paths(self.photos),
            (
                ("immich-dumps", "/var/lib/immich/dumps/.zfs/snapshot/r2"),
                ("immich-postgres", "/var/lib/immich/postgres/.zfs/snapshot/r2"),
            ),
        )

    def test_primary_view_path(self) -> None:
        self.assertEqual(
            view_path(self.latest["photos"], self.photos, "2016/a.jpg"),
            "/var/srv/photos/.zfs/snapshot/r2/2016/a.jpg",
        )

    def test_state_view_path(self) -> None:
        self.assertEqual(
            view_path(self.latest["photos"], self.photos, "_state/immich-dumps/db.dump"),
            "/var/lib/immich/dumps/.zfs/snapshot/r2/db.dump",
        )

    def test_root_view_path_is_the_primary_dataset(self) -> None:
        self.assertEqual(
            view_path(self.latest["photos"], self.photos, ""),
            "/var/srv/photos/.zfs/snapshot/r2",
        )

    def test_traversal_and_unknown_state_are_refused(self) -> None:
        for relative in ("../etc/passwd", "_state/../x", "_state/unknown/x", "_state"):
            with self.subTest(relative=relative):
                with self.assertRaises(SnapshotError):
                    view_path(self.latest["photos"], self.photos, relative)

    def test_missing_primary_falls_back_to_the_first_path(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:photos", "verified"],
                    [PHOTOS_PATHS[0]],
                )
            ]
        )
        self.assertEqual(latest["photos"].primary_path(self.photos), PHOTOS_PATHS[0])
        self.assertEqual(latest["photos"].state_paths(self.photos), ())

    def test_duplicate_state_labels_get_a_suffix(self) -> None:
        latest = select_latest(
            [
                raw(
                    "a" * 64,
                    "aaaaaaaa",
                    "2026-11-30T00:00:00Z",
                    ["unit:photos", "verified"],
                    [
                        PHOTOS_PATHS[2],
                        "/var/lib/opdshelf/.zfs/snapshot/r2",
                        "/srv/opdshelf/.zfs/snapshot/r2",
                    ],
                )
            ]
        )
        labels = [label for label, _ in latest["photos"].state_paths(self.photos)]
        self.assertEqual(labels, ["opdshelf", "opdshelf-2"])

    def test_snapshot_without_paths_is_refused_by_view_path(self) -> None:
        latest = select_latest(
            [raw("a" * 64, "aaaaaaaa", "2026-11-30T00:00:00Z", ["unit:photos", "verified"], [])]
        )
        with self.assertRaises(SnapshotError):
            view_path(latest["photos"], self.photos, "x")


if __name__ == "__main__":
    unittest.main()
