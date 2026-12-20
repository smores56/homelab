"""The loopback HTTP surface: the forward-auth gate, health, and the lock switch."""

from __future__ import annotations

import base64
import http.client
import tempfile
import threading
import unittest
from typing import cast

from homelab.recovery.core import AuthResult, Reader
from homelab.recovery.server import RecoveryServer

BASIC = "Basic " + base64.b64encode(b"sam@sammohr.dev:pw").decode()
WRONG = "Basic " + base64.b64encode(b"sam@sammohr.dev:wrong").decode()
CHALLENGE = 'Basic realm="Smores recovery"'


class FakeReader:
    """Stands in for the core reader: a lock flag, an unlock count, and a mode."""

    def __init__(self) -> None:
        self.mode = "ok"
        self.locked = True
        self.unlocks = 0
        self._lock = threading.Lock()

    def authenticate(
        self, header: str | None, client_ip: str, *, unlock: bool = True
    ) -> AuthResult:
        with self._lock:
            if self.mode == "limited":
                return AuthResult.LIMITED
            if self.mode == "unavailable":
                return AuthResult.UNAVAILABLE
            if header is None:
                return AuthResult.MISSING
            if header != BASIC:
                return AuthResult.DENIED
            # The lock endpoint authenticates with unlock=False, so a lock must
            # never start the mount it is about to drop.
            if self.locked and unlock:
                self.locked = False
                self.unlocks += 1
            return AuthResult.OK

    def lock(self) -> None:
        with self._lock:
            self.locked = True


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = FakeReader()
        self.server = RecoveryServer(("127.0.0.1", 0), cast(Reader, self.fake))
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

    def authed(
        self, method: str, path: str, header: str = BASIC
    ) -> tuple[int, dict[str, str], bytes]:
        return self.request(method, path, {"Authorization": header})

    def test_health_is_public(self) -> None:
        status, headers, body = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ok")
        self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")

    def test_unauthenticated_demands_a_basic_login(self) -> None:
        status, headers, _ = self.request("GET", "/auth")
        self.assertEqual(status, 401)
        self.assertTrue(headers["WWW-Authenticate"].startswith(CHALLENGE))
        status, headers, _ = self.request("POST", "/lock")
        self.assertEqual(status, 401)
        self.assertTrue(headers["WWW-Authenticate"].startswith(CHALLENGE))
        self.assertTrue(self.fake.locked)

    def test_wrong_password_is_refused(self) -> None:
        status, headers, _ = self.authed("GET", "/auth", header=WRONG)
        self.assertEqual(status, 401)
        self.assertTrue(headers["WWW-Authenticate"].startswith(CHALLENGE))
        self.assertTrue(self.fake.locked)
        self.assertEqual(self.fake.unlocks, 0)

    def test_forward_auth_accepts_and_unlocks_once(self) -> None:
        status, _, body = self.authed("GET", "/auth")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ok")
        self.assertFalse(self.fake.locked)
        self.assertEqual(self.fake.unlocks, 1)
        self.assertEqual(self.authed("GET", "/auth")[0], 200)
        self.assertEqual(self.fake.unlocks, 1)
        self.assertEqual(self.request("GET", "/health")[0], 200)

    def test_unlock_is_single_flight(self) -> None:
        barrier = threading.Barrier(4)
        statuses: list[int] = []

        def worker() -> None:
            barrier.wait()
            statuses.append(self.authed("GET", "/auth")[0])

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(statuses, [200] * 4)
        self.assertEqual(self.fake.unlocks, 1)

    def test_throttled_and_unavailable_are_denials(self) -> None:
        self.fake.mode = "limited"
        status, headers, _ = self.authed("GET", "/auth")
        self.assertEqual(status, 403)
        self.assertEqual(headers["Retry-After"], "60")
        self.fake.mode = "unavailable"
        self.assertEqual(self.authed("GET", "/auth")[0], 503)

    def test_lock_relocks_and_forgets_the_session(self) -> None:
        self.assertEqual(self.authed("GET", "/auth")[0], 200)
        status, headers, _ = self.authed("POST", "/lock")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/")
        self.assertTrue(self.fake.locked)
        self.assertEqual(self.request("GET", "/auth")[0], 401)
        self.assertEqual(self.authed("GET", "/auth")[0], 200)
        self.assertEqual(self.fake.unlocks, 2)

    def test_lock_does_not_unlock_a_locked_reader(self) -> None:
        status, _, _ = self.request("POST", "/lock", {"Authorization": BASIC})
        self.assertEqual(status, 303)
        self.assertEqual(self.fake.unlocks, 0)
        self.assertTrue(self.fake.locked)

    def test_unknown_routes_are_not_found(self) -> None:
        self.assertEqual(self.authed("GET", "/photos/2016/")[0], 404)
        self.assertEqual(self.authed("GET", "/tar/photos")[0], 404)
        self.assertEqual(self.authed("POST", "/unlock")[0], 404)


if __name__ == "__main__":
    unittest.main()
