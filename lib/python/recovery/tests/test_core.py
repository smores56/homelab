"""The mount/auth core, driven by a fake restic and a real on-disk view."""

from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from recovery.blob import USERNAME, encrypt_blob, write_blob
from recovery.core import AuthResult, Config, Reader, parse_basic

STRONG = "correct horse battery staple anchor window"
FAST = {"name": "scrypt", "n": 16384, "r": 8, "p": 1}
PLAINTEXT = {
    "repository": "s3:https://example.invalid/bucket/repo",
    "username": USERNAME,
    "restic_password": "repo-password",
    "r2": {
        "endpoint": "https://example.invalid",
        "access_key_id": "AKIAEXAMPLE",
        "secret_access_key": "secret-example",
        "region": "auto",
    },
}
SNAPSHOTS = [
    {
        "id": "a" * 64,
        "short_id": "aaaaaaaa",
        "time": "2026-11-29T00:00:00Z",
        "tags": ["unit:photos", "verified"],
        "paths": ["/raw/photos", "/state/immich"],
    },
    {
        "id": "b" * 64,
        "short_id": "bbbbbbbb",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:photos", "verified"],
        "paths": ["/raw/photos", "/state/immich"],
    },
    {
        "id": "c" * 64,
        "short_id": "cccccccc",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:files", "verified"],
        "paths": ["/raw/files"],
    },
    {
        "id": "d" * 64,
        "short_id": "dddddddd",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:agent-local", "verified"],
        "paths": ["/state/agent/local"],
    },
    {
        "id": "e" * 64,
        "short_id": "eeeeeeee",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:git", "verified"],
        "paths": ["/var/srv/git/.zfs/snapshot/r2"],
    },
    {
        "id": "f" * 64,
        "short_id": "ffffffff",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:books", "verified"],
        "paths": ["/books", "/lib/opdshelf"],
    },
    {
        "id": "0" * 64,
        "short_id": "00000000",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:wallpapers", "verified"],
        "paths": ["/var/lib/cache/immich/media/.zfs/snapshot/r2"],
    },
]
FAKE_RESTIC = f"""#!/usr/bin/env python3
import json, os, signal, sys, time

SNAPSHOTS = json.loads(r'''{json.dumps(SNAPSHOTS)}''')
LOG = os.environ.get("FAKE_RESTIC_LOG")

def note(text):
    if LOG:
        with open(LOG, "a") as handle:
            handle.write(text + "\\n")

args = sys.argv[1:]
note(" ".join(args))

if args[0] == "snapshots":
    print(json.dumps(SNAPSHOTS))
    raise SystemExit(0)

if args[0] == "mount":
    mnt = args[-1]
    for snapshot in SNAPSHOTS:
        for path in snapshot["paths"]:
            target = os.path.join(mnt, "ids", snapshot["short_id"], path.lstrip("/"))
            os.makedirs(target, exist_ok=True)
            with open(os.path.join(target, "hello.txt"), "w") as handle:
                handle.write("hello")
    note("mounted")
    def stop(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    while True:
        time.sleep(0.05)

raise SystemExit(2)
"""


def basic(username: str = USERNAME, password: str = STRONG) -> str:
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return f"Basic {token}"


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.blob_path = self.root / "recovery.secret"
        write_blob(self.blob_path, encrypt_blob(PLAINTEXT, STRONG, kdf=FAST))
        self.fake = self.root / "restic"
        self.fake.write_text(FAKE_RESTIC)
        self.fake.chmod(0o755)
        self.log = self.root / "restic.log"
        self.env = patch.dict(os.environ, {"FAKE_RESTIC_LOG": str(self.log)})
        self.env.start()
        self.reader = self.make_reader()

    def tearDown(self) -> None:
        self.reader.lock()
        self.env.stop()
        self.tmp.cleanup()

    def make_reader(self, blob_paths: tuple[Path, ...] | None = None) -> Reader:
        return Reader(
            Config(
                blob_paths=blob_paths or (self.blob_path,),
                runtime_dir=self.root / "run",
                cache_dir=self.root / "cache",
                restic=str(self.fake),
                mount_timeout=10,
            )
        )

    def mount_count(self) -> int:
        if not self.log.exists():
            return 0
        return sum(1 for line in self.log.read_text().splitlines() if line.startswith("mount "))

    def test_parse_basic(self) -> None:
        self.assertEqual(parse_basic(basic()), (USERNAME, STRONG))
        self.assertIsNone(parse_basic(None))
        self.assertIsNone(parse_basic("Bearer token"))
        self.assertIsNone(parse_basic("Basic !!!"))
        self.assertIsNone(parse_basic("Basic " + base64.b64encode(b"nocolon").decode()))

    def test_unlock_builds_the_service_view_and_selects_latest(self) -> None:
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertTrue(self.reader.is_unlocked())
        view = self.reader.view
        self.assertEqual(
            os.readlink(view / "raw" / "photos"),
            str(self.reader.mnt / "ids" / "bbbbbbbb" / "raw" / "photos"),
        )
        self.assertEqual(
            os.readlink(view / "state" / "immich"),
            str(self.reader.mnt / "ids" / "bbbbbbbb" / "state" / "immich"),
        )
        self.assertTrue((view / "raw" / "files").is_symlink())
        self.assertFalse((view / "raw" / "music").exists())
        self.assertTrue(self.reader.password_file.exists())
        self.assertEqual(self.reader.password_file.stat().st_mode & 0o777, 0o600)

    def test_services_share_one_real_state_tree(self) -> None:
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        state = self.reader.view / "state"
        self.assertTrue(state.is_dir())
        self.assertFalse(state.is_symlink())
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        self.assertEqual(
            os.readlink(state / "agent" / "local"),
            str(self.reader.mnt / "ids" / "dddddddd" / "state" / "agent" / "local"),
        )
        self.assertEqual(
            os.readlink(state / "immich"),
            str(self.reader.mnt / "ids" / "bbbbbbbb" / "state" / "immich"),
        )
        self.assertEqual(
            sorted(child.name for child in state.iterdir()), ["agent", "immich", "opdshelf"]
        )

    def test_a_pre_migration_snapshot_is_linked_at_its_stable_path(self) -> None:
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        view = self.reader.view
        # A host-path snapshot reads its mountpoint but is served under /raw.
        self.assertEqual(
            os.readlink(view / "raw" / "git"),
            str(
                self.reader.mnt
                / "ids"
                / "eeeeeeee"
                / "var"
                / "srv"
                / "git"
                / ".zfs"
                / "snapshot"
                / "r2"
            ),
        )
        # An old stage-path snapshot reads /books and /lib/opdshelf.
        self.assertEqual(
            os.readlink(view / "raw" / "books"),
            str(self.reader.mnt / "ids" / "ffffffff" / "books"),
        )
        self.assertEqual(
            os.readlink(view / "state" / "opdshelf"),
            str(self.reader.mnt / "ids" / "ffffffff" / "lib" / "opdshelf"),
        )
        self.assertFalse((view / "var").exists())
        self.assertFalse((view / "lib").exists())

    def test_an_unknown_host_path_is_skipped(self) -> None:
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertFalse((self.reader.view / "raw" / "wallpapers").exists())
        self.assertEqual(
            sorted(child.name for child in self.reader.view.iterdir()),
            ["raw", "state"],
        )

    def test_auth_outcomes_and_no_mount_on_failure(self) -> None:
        self.assertEqual(self.reader.authenticate(None, "127.0.0.1"), AuthResult.MISSING)
        self.assertEqual(
            self.reader.authenticate(basic(username="other@example.com"), "127.0.0.1"),
            AuthResult.DENIED,
        )
        self.assertEqual(
            self.reader.authenticate(basic(password="wrong"), "127.0.0.1"),
            AuthResult.DENIED,
        )
        self.assertEqual(self.mount_count(), 0)
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertEqual(self.mount_count(), 1)

    def test_lock_clears_state_and_reunlocks(self) -> None:
        self.reader.authenticate(basic(), "127.0.0.1")
        self.reader.lock()
        self.assertFalse(self.reader.is_unlocked())
        self.assertFalse(self.reader.password_file.exists())
        self.assertIsNone(self.reader.snapshot("photos"))
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertEqual(self.mount_count(), 2)

    def test_a_dead_mount_is_not_unlocked_and_is_rebuilt(self) -> None:
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertTrue(self.reader.is_unlocked())
        # FUSE disconnects underneath a restic that keeps running.
        shutil.rmtree(self.reader.mnt)
        self.assertFalse(self.reader.is_unlocked())
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertTrue(self.reader.is_unlocked())
        self.assertTrue((self.reader.view / "raw" / "photos").is_symlink())

    def test_single_flight_unlock(self) -> None:
        barrier = threading.Barrier(2)
        results: list[AuthResult] = []

        def worker() -> None:
            barrier.wait()
            results.append(self.reader.authenticate(basic(), "10.0.0.1"))

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(results, [AuthResult.OK, AuthResult.OK])
        self.assertEqual(self.mount_count(), 1)

    def test_rate_limit_is_per_ip(self) -> None:
        for _ in range(5):
            self.assertEqual(
                self.reader.authenticate(basic(password="wrong"), "10.0.0.1"),
                AuthResult.DENIED,
            )
        self.assertEqual(
            self.reader.authenticate(basic(password="wrong"), "10.0.0.1"),
            AuthResult.LIMITED,
        )
        self.assertEqual(self.reader.authenticate(basic(), "10.0.0.2"), AuthResult.OK)

    def test_missing_and_malformed_blob_are_unavailable(self) -> None:
        missing = self.make_reader((self.root / "missing",))
        self.assertEqual(missing.authenticate(basic(), "127.0.0.1"), AuthResult.UNAVAILABLE)
        broken_path = self.root / "broken"
        broken_path.write_text("{}")
        broken = self.make_reader((broken_path,))
        self.assertEqual(broken.authenticate(basic(), "127.0.0.1"), AuthResult.UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()
