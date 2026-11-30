"""The loopback HTTP surface, against a fake reader with a real view tree."""

from __future__ import annotations

import base64
import http.client
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from recovery.core import AuthResult, ResticError
from recovery.server import RecoveryServer
from recovery.snapshots import Snapshot, view_path
from recovery.units import UNIT_BY_NAME

BASIC = "Basic " + base64.b64encode(b"sam@sammohr.dev:pw").decode()
PHOTOS = Snapshot(
    "b" * 64,
    "bbbbbbbb",
    "2026-11-30T00:00:00Z",
    (
        "/var/lib/immich/dumps/.zfs/snapshot/r2",
        "/var/srv/photos/.zfs/snapshot/r2",
    ),
)
FILES = Snapshot(
    "c" * 64,
    "cccccccc",
    "2026-11-30T00:00:00Z",
    ("/var/srv/files/.zfs/snapshot/r2",),
)


class FakeReader:
    def __init__(self, root: Path) -> None:
        self.view = root / "view"
        (self.view / "photos" / "data" / "2016").mkdir(parents=True)
        (self.view / "photos" / "data" / "2016" / "a.jpg").write_text("jpeg")
        (self.view / "photos" / "data" / "2016" / "<script>.jpg").write_text("x")
        (self.view / "photos" / "data" / "2016" / "evil").symlink_to("/etc/passwd")
        (self.view / "photos" / "_state" / "immich-dumps").mkdir(parents=True)
        (self.view / "photos" / "_state" / "immich-dumps" / "db.dump").write_text("dump")
        (self.view / "files" / "data").mkdir(parents=True)
        (self.view / "files" / "data" / "hello.txt").write_text("hello")
        self.mode = "ok"
        self.locked = False
        self.dump_calls: list[tuple[str, str, str, bool]] = []

    def authenticate(self, header: str | None, client_ip: str) -> AuthResult:
        if self.mode == "limited":
            return AuthResult.LIMITED
        if self.mode == "unavailable":
            return AuthResult.UNAVAILABLE
        if header is None:
            return AuthResult.MISSING
        if header == BASIC:
            return AuthResult.OK
        return AuthResult.DENIED

    def snapshot(self, unit_name: str) -> Snapshot | None:
        if unit_name == "photos":
            return PHOTOS
        if unit_name == "files":
            return FILES
        return None

    def snapshot_path(self, unit_name: str, relative: str) -> str:
        snapshot = self.snapshot(unit_name)
        if snapshot is None:
            raise ResticError("locked")
        return view_path(snapshot, UNIT_BY_NAME[unit_name], relative)

    def dump_process(
        self, unit_name: str, relative: str, archive: str, *, whole: bool = False
    ) -> subprocess.Popen[bytes]:
        self.dump_calls.append((unit_name, relative, archive, whole))
        return subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdout.write('ARCHIVE')"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def lock(self) -> None:
        self.locked = True


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = FakeReader(Path(self.tmp.name))
        self.server = RecoveryServer(("127.0.0.1", 0), self.fake)  # type: ignore[arg-type]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        body = response.read()
        result = response.status, dict(response.getheaders()), body
        connection.close()
        return result

    def authed(self, path: str, **extra: str) -> tuple[int, dict[str, str], bytes]:
        return self.request("GET", path, {"Authorization": BASIC, **extra})

    def test_health_and_auth_gate(self) -> None:
        status, _, body = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ok")
        status, headers, _ = self.request("GET", "/")
        self.assertEqual(status, 401)
        self.assertIn("Basic", headers["WWW-Authenticate"])
        status, _, body = self.authed("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Photos", body)
        self.assertIn(b"Files", body)

    def test_pages_links_and_escaping(self) -> None:
        status, _, body = self.authed("/photos/")
        self.assertEqual(status, 200)
        self.assertIn(b"2016/", body)
        self.assertIn(b"_state/", body)
        status, _, body = self.authed("/photos/2016/")
        self.assertEqual(status, 200)
        self.assertIn(b"a.jpg", body)
        self.assertIn(b"/raw/photos/data/2016/a.jpg", body)
        self.assertIn(b"&lt;script&gt;.jpg", body)
        self.assertNotIn(b"/raw/photos/data/2016/evil", body)
        status, headers, _ = self.authed("/photos/2016/a.jpg")
        self.assertEqual(status, 302)
        self.assertEqual(headers["Location"], "/raw/photos/data/2016/a.jpg")

    def test_state_listing(self) -> None:
        status, _, body = self.authed("/photos/_state/")
        self.assertEqual(status, 200)
        self.assertIn(b"immich-dumps/", body)
        status, _, body = self.authed("/photos/_state/immich-dumps/")
        self.assertEqual(status, 200)
        self.assertIn(b"db.dump", body)

    def test_forward_auth_path_checks(self) -> None:
        status, _, _ = self.authed("/auth", **{"X-Original-URI": "/raw/photos/data/2016/a.jpg"})
        self.assertEqual(status, 200)
        status, _, _ = self.authed("/auth", **{"X-Original-URI": "/raw/photos/data/2016/evil"})
        self.assertEqual(status, 403)
        status, _, _ = self.authed("/auth", **{"X-Original-URI": "/raw/photos/data/../x"})
        self.assertEqual(status, 403)
        status, _, _ = self.authed("/auth", **{"X-Original-URI": "/raw/photos/data/2016/missing"})
        self.assertEqual(status, 404)
        status, _, _ = self.authed("/auth")
        self.assertEqual(status, 200)
        status, _, _ = self.authed("/auth", **{"X-Original-URI": "/"})
        self.assertEqual(status, 200)
        status, _, _ = self.authed("/auth", **{"X-Original-URI": "/photos/"})
        self.assertEqual(status, 200)

    def test_tar_streams_and_records(self) -> None:
        status, headers, body = self.authed("/tar/photos?path=2016&archive=zip")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ARCHIVE")
        self.assertEqual(headers["Content-Type"], "application/zip")
        self.assertEqual(self.fake.dump_calls[-1], ("photos", "2016", "zip", False))
        status, _, body = self.authed("/tar/photos?whole=1&archive=tar")
        self.assertEqual(status, 200)
        self.assertEqual(self.fake.dump_calls[-1], ("photos", "", "tar", True))
        status, _, _ = self.authed("/tar/photos?archive=exe")
        self.assertEqual(status, 400)

    def test_lock_and_denials(self) -> None:
        status, headers, _ = self.request("POST", "/lock", {"Authorization": BASIC})
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/")
        self.assertTrue(self.fake.locked)
        self.fake.mode = "limited"
        self.assertEqual(self.authed("/")[0], 429)
        self.fake.mode = "unavailable"
        self.assertEqual(self.authed("/")[0], 503)

    def test_bad_paths(self) -> None:
        self.assertEqual(self.authed("/photos/%2e%2e/")[0], 400)
        self.assertEqual(self.authed("/unknown/")[0], 404)
        self.assertEqual(self.authed("/photos/2016/evil")[0], 403)


if __name__ == "__main__":
    unittest.main()
