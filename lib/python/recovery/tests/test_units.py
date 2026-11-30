"""The reader's unit table must be the storage layout's, not a second opinion."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from recovery.units import UNIT_BY_NAME, UNITS, snapshot_mountpoint, state_label

ROOT = Path(__file__).resolve().parents[4]


class StorageLayoutTests(unittest.TestCase):
    def test_units_and_primary_mounts_match_storage_layout(self) -> None:
        layout = ROOT / "hosts/server/scripts/storage-layout.sh"
        script = (
            f'source "{layout}"\n'
            'for unit in "${units[@]}"; do\n'
            "  for dataset in ${unit_datasets[$unit]}; do\n"
            '    printf "%s\\t%s\\n" "$unit" "${dataset_mount[$dataset]}"\n'
            "  done\n"
            "done\n"
        )
        result = subprocess.run(
            ["bash", "-c", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        mountpoints: dict[str, set[str]] = {}
        for line in result.stdout.splitlines():
            unit, mountpoint = line.split("\t")
            mountpoints.setdefault(unit, set()).add(mountpoint)
        self.assertEqual({unit.name for unit in UNITS}, set(mountpoints))
        for unit in UNITS:
            with self.subTest(unit=unit.name):
                self.assertIn(unit.primary_mount, mountpoints[unit.name])

    def test_names_and_labels_are_unique(self) -> None:
        self.assertEqual(len(UNIT_BY_NAME), len(UNITS))
        self.assertEqual(len({unit.name for unit in UNITS}), len(UNITS))
        self.assertEqual(len({unit.label for unit in UNITS}), len(UNITS))


class PathTests(unittest.TestCase):
    def test_snapshot_suffix_is_stripped(self) -> None:
        self.assertEqual(snapshot_mountpoint("/var/srv/photos/.zfs/snapshot/r2"), "/var/srv/photos")
        self.assertEqual(snapshot_mountpoint("/weird/path"), "/weird/path")

    def test_state_labels_are_readable(self) -> None:
        cases = {
            "/var/lib/immich/dumps": "immich-dumps",
            "/var/lib/immich/postgres": "immich-postgres",
            "/var/lib/syncthing/config": "syncthing-config",
            "/var/lib/agent/local": "agent-local",
            "/var/lib/opdshelf": "opdshelf",
            "/var/lib/navidrome": "navidrome",
        }
        for mountpoint, label in cases.items():
            with self.subTest(mountpoint=mountpoint):
                self.assertEqual(state_label(mountpoint), label)


if __name__ == "__main__":
    unittest.main()
