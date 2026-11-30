"""The mount/auth core, driven by a fake restic and a real on-disk view."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from recovery.blob import USERNAME, encrypt_blob, write_blob
from recovery.core import AuthResult, Config, Reader, ResticError, parse_basic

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
        "paths": [
            "/var/lib/immich/dumps/.zfs/snapshot/r2",
            "/var/lib/immich/postgres/.zfs/snapshot/r2",
            "/var/srv/photos/.zfs/snapshot/r2",
        ],
    },
    {
        "id": "b" * 64,
        "short_id": "bbbbbbbb",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:photos", "verified"],
        "paths": [
            "/var/lib/immich/dumps/.zfs/snapshot/r2",
            "/var/lib/immich/postgres/.zfs/snapshot/r2",
            "/var/srv/photos/.zfs/snapshot/r2",
        ],
    },
    {
        "id": "c" * 64,
        "short_id": "cccccccc",
        "time": "2026-11-30T00:00:00Z",
        "tags": ["unit:files", "verified"],
        "paths": ["/var/srv/files/.zfs/snapshot/r2"],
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

if args[0] == "dump":
    sys.stdout.write("DUMP:" + "|".join(args))
    raise SystemExit(0)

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

    def test_unlock_builds_the_view_and_selects_latest(self) -> None:
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertTrue(self.reader.is_unlocked())
        photos = self.reader.view / "photos"
        self.assertEqual(
            os.readlink(photos / "data"),
            str(self.reader.mnt / "ids" / "bbbbbbbb" / "var/srv/photos/.zfs/snapshot/r2"),
        )
        self.assertEqual(
            os.readlink(photos / "_state" / "immich-dumps"),
            str(self.reader.mnt / "ids" / "bbbbbbbb" / "var/lib/immich/dumps/.zfs/snapshot/r2"),
        )
        self.assertTrue((self.reader.view / "files" / "data").is_symlink())
        self.assertFalse((self.reader.view / "books").exists())
        self.assertTrue(self.reader.password_file.exists())
        self.assertEqual(self.reader.password_file.stat().st_mode & 0o777, 0o600)

    def test_view_paths_and_dump(self) -> None:
        self.reader.authenticate(basic(), "127.0.0.1")
        self.assertEqual(
            self.reader.snapshot_path("photos", "2016/a.jpg"),
            "/var/srv/photos/.zfs/snapshot/r2/2016/a.jpg",
        )
        self.assertEqual(
            self.reader.snapshot_path("photos", "_state/immich-dumps/db.dump"),
            "/var/lib/immich/dumps/.zfs/snapshot/r2/db.dump",
        )
        proc = self.reader.dump_process("photos", "2016/a.jpg", "zip")
        out, _ = proc.communicate(timeout=10)
        self.assertEqual(
            out.decode(),
            "DUMP:dump|--no-lock|--archive|zip|"
            + "b" * 64
            + "|/var/srv/photos/.zfs/snapshot/r2/2016/a.jpg",
        )
        whole = self.reader.dump_process("photos", "", "tar", whole=True)
        out, _ = whole.communicate(timeout=10)
        self.assertIn("|" + "b" * 64 + "|/", out.decode())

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
        with self.assertRaises(ResticError):
            self.reader.dump_process("photos", "x", "zip")
        self.assertEqual(self.reader.authenticate(basic(), "127.0.0.1"), AuthResult.OK)
        self.assertEqual(self.mount_count(), 2)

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

    def test_dump_requires_unlock(self) -> None:
        with self.assertRaises(ResticError):
            self.reader.dump_process("photos", "x", "zip")
        self.reader.authenticate(basic(), "127.0.0.1")
        with self.assertRaises(ResticError):
            self.reader.dump_process("photos", "x", "exe")


if __name__ == "__main__":
    unittest.main()
