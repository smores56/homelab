"""The behavior every proxy over ``proxy_core`` must share.

The handler, body cap, credential replacement, relay and failure answers are one
implementation, so their assertions are one suite. Each app's test module
subclasses :class:`ProxyContract`, names its proxy module and the routes it
pins, and keeps only the tests that are about its own configuration. A hardening
that reaches one proxy therefore has to pass here for both.
"""

from __future__ import annotations

import http.client
import json
import socket
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest import mock


def _proxy_core():
    """Import the proxy core on demand so this test helper adds no runtime edge."""

    from importlib import import_module

    return import_module("homelab.proxy")


CALLER_KEY = "caller-supplied-token"

if TYPE_CHECKING:
    # The shortcut is only for the checker: the contract is a mixin, and a real
    # TestCase base would make pytest collect this class as a suite of its own.
    from unittest import TestCase as _ContractBase
else:
    _ContractBase = object


class FakeResponse:
    """The part of ``http.client.HTTPResponse`` the handler reads."""

    def __init__(self, status=200, reason="OK", headers=None, body=b"", chunks=None):
        self.status = status
        self.reason = reason
        if headers is None:
            # A body without a length would be relayed as a chunked stream with
            # nothing in it, so the default is the shape a provider returns.
            headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
        self._headers = list(headers)
        self._body = body
        self._chunks = list(chunks or [])
        self._replay = list(chunks or [])
        self._sent = False

    def reset(self):
        """Rewind, so one fake response can answer a subtest's requests."""
        self._sent = False
        self._chunks = list(self._replay)

    def getheader(self, name):
        for header, value in self._headers:
            if header.lower() == name.lower():
                return value
        return None

    def getheaders(self):
        return list(self._headers)

    def read(self, _amount=None):
        if self._sent:
            return b""
        self._sent = True
        return self._body

    def read1(self, _amount=None):
        return self._chunks.pop(0) if self._chunks else b""


class FakeConnection:
    """The upstream connection: records what was sent, replays one response."""

    def __init__(self, response):
        self.response = response
        self.requests = []
        self.closed = False

    def request(self, method, target, body=None, headers=None):
        self.response.reset()
        self.requests.append(
            {"method": method, "target": target, "body": body, "headers": dict(headers or {})}
        )

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class ProxyContract(_ContractBase):
    """The shared half of each proxy's suite; subclasses supply the pin.

    Required attributes on the subclass: ``proxy`` (the app module),
    ``allowed_cases`` (``(method, path, payload)`` rows that reach the upstream),
    ``post_case`` (one routable POST for body tests), ``query_case`` (a route
    with a query string) and ``unknown_cases`` (``(method, path)`` rows refused
    locally). ``response_body``, ``pinned_key`` and ``max_body`` tune the fake
    upstream and the server.
    """

    proxy: Any = None
    pinned_key = "pinned-key-value"
    max_body = 4096
    response_body = b"{}"
    allowed_cases: tuple = ()
    post_case: tuple = ("POST", "", None)
    query_case: tuple = ("GET", "", None)
    unknown_cases: tuple = ()

    def setUp(self):
        self.server = self.proxy.make_server("127.0.0.1", 0, self.pinned_key, self.max_body)
        self.address = self.server.server_address
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.upstream = FakeConnection(FakeResponse(body=self.response_body))
        patcher = mock.patch.object(_proxy_core(), "open_upstream", return_value=self.upstream)
        self.open_upstream = patcher.start()
        self.addCleanup(patcher.stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    # -- helpers -----------------------------------------------------------

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*self.address, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, body=body, headers=headers or {})
        return connection.getresponse()

    def json_request(self, method, path, payload=None, headers=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        base = {"Content-Type": "application/json"}
        base.update(headers or {})
        response = self.request(method, path, body, base)
        return response, response.read()

    # -- (a) the allowed routes are forwarded --------------------------------

    def test_allowed_routes_reach_the_pinned_upstream(self):
        for method, path, payload in self.allowed_cases:
            with self.subTest(method=method, path=path):
                self.upstream.requests.clear()
                response, body = self.json_request(method, path, payload)
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(body), json.loads(self.response_body))
                self.assertEqual(len(self.upstream.requests), 1)
                sent = self.upstream.requests[0]
                self.assertEqual(sent["method"], method)
                self.assertEqual(sent["target"], path)
                self.assertEqual(sent["headers"]["Authorization"], "Bearer " + self.pinned_key)
                if payload is None:
                    self.assertEqual(sent["body"], b"")
                else:
                    self.assertEqual(json.loads(sent["body"]), payload)

    def test_query_string_is_forwarded_and_nothing_else_moves(self):
        method, path, payload = self.query_case
        response, _body = self.json_request(method, path, payload)
        self.assertEqual(response.status, 200)
        self.assertEqual(self.upstream.requests[0]["target"], path)

    def test_healthz_answers_locally_without_dialling_upstream(self):
        self.upstream.requests.clear()
        response = self.request("GET", "/healthz")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.read())["status"], "ok")
        self.assertEqual(self.upstream.requests, [])

    def test_streaming_response_is_relayed_chunk_by_chunk(self):
        chunks = [b'data: {"delta":1}\n\n', b'data: {"delta":2}\n\n', b"data: [DONE]\n\n"]
        self.upstream.response = FakeResponse(
            headers=[("Content-Type", "text/event-stream")], chunks=chunks
        )
        method, path, payload = self.post_case
        response, body = self.json_request(method, path, payload)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Transfer-Encoding"), "chunked")
        self.assertEqual(body, b"".join(chunks))

    # -- (b) unknown routes -------------------------------------------------

    def test_unknown_path_is_404_json_and_never_forwarded(self):
        for method, path in self.unknown_cases:
            with self.subTest(method=method, path=path):
                self.upstream.requests.clear()
                response, body = self.json_request(method, path, {})
                self.assertEqual(response.status, 404)
                self.assertEqual(json.loads(body)["error"]["code"], 404)
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                self.assertEqual(self.upstream.requests, [])

    # -- (c) and (e) the body cap ------------------------------------------

    def test_oversized_body_is_refused_before_it_is_read(self):
        _method, path, _payload = self.post_case
        connection = socket.create_connection(self.address, timeout=5)
        self.addCleanup(connection.close)
        connection.sendall(
            b"POST %s HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: %d\r\n\r\n" % (path.encode("utf-8"), self.max_body + 1)
        )
        answer = connection.recv(4096)
        self.assertIn(b"413", answer.split(b"\r\n", 1)[0])
        self.assertIn(b"Cache-Control: no-store", answer)
        self.assertEqual(self.upstream.requests, [])

    def test_body_at_the_cap_is_accepted(self):
        method, path, payload = self.post_case
        encoded = json.dumps(payload).encode("utf-8")
        response, _body = self.json_request(method, path, payload)
        self.assertEqual(response.status, 200)
        self.assertEqual(len(self.upstream.requests[0]["body"]), len(encoded))

    # -- (d) the credential -------------------------------------------------

    def test_inbound_authorization_is_replaced_not_forwarded(self):
        method, path, payload = self.post_case
        response, _body = self.json_request(
            method, path, payload, headers={"Authorization": "Bearer " + CALLER_KEY}
        )
        self.assertEqual(response.status, 200)
        sent = self.upstream.requests[0]
        self.assertEqual(sent["headers"]["Authorization"], "Bearer " + self.pinned_key)
        self.assertNotIn(CALLER_KEY, json.dumps(sent["headers"]))
        self.assertNotIn(CALLER_KEY, json.dumps({k.lower(): v for k, v in sent["headers"].items()}))

    def test_credential_bearing_headers_are_dropped(self):
        method, path, payload = self.post_case
        response, _body = self.json_request(
            method,
            path,
            payload,
            headers={
                "Cookie": "session=" + CALLER_KEY,
                "X-Api-Key": CALLER_KEY,
                "Proxy-Authorization": "Basic " + CALLER_KEY,
            },
        )
        self.assertEqual(response.status, 200)
        sent = self.upstream.requests[0]
        self.assertNotIn(CALLER_KEY, json.dumps(sent["headers"]))
        names = {name.lower() for name in sent["headers"]}
        self.assertFalse(names & {"cookie", "x-api-key", "proxy-authorization"})
        self.assertEqual(names, {"authorization", "content-length", "content-type"})

    # -- (f) the upstream cannot be moved ----------------------------------

    def test_upstream_is_fixed_regardless_of_request_arguments(self):
        method, path, payload = self.post_case
        response, _body = self.json_request(
            method,
            path,
            payload,
            headers={
                "Host": "attacker.invalid",
                "X-Forwarded-Host": "attacker.invalid",
                "X-Forwarded-For": "203.0.113.7",
                "X-Original-URL": "https://attacker.invalid/v1/models",
            },
        )
        self.assertEqual(response.status, 200)
        # No argument, so no request-derived value can reach the dial.
        self.open_upstream.assert_called_once_with(self.proxy.CONFIG)
        sent = self.upstream.requests[0]
        self.assertEqual(sent["target"], path)
        self.assertNotIn(
            "attacker.invalid",
            json.dumps({k: v for k, v in sent["headers"].items() if k.lower() != "authorization"}),
        )

    def test_upstream_redirect_is_not_followed_and_location_is_dropped(self):
        self.upstream.response = FakeResponse(
            status=302,
            reason="Found",
            headers=[
                ("Location", "https://attacker.invalid/steal"),
                ("Content-Type", "text/plain"),
            ],
            body=b"",
        )
        method, path, payload = self.post_case
        response, _body = self.json_request(method, path, payload)
        self.assertEqual(response.status, 302)
        self.assertIsNone(response.getheader("Location"))
        self.assertEqual(len(self.upstream.requests), 1)

    def test_response_headers_pass_through(self):
        self.upstream.response = FakeResponse(
            headers=[("Content-Type", "application/json"), ("X-Upstream-Header", "value")],
            body=b"{}",
        )
        method, path, payload = self.post_case
        response, _body = self.json_request(method, path, payload)
        self.assertEqual(response.getheader("X-Upstream-Header"), "value")

    # -- failure paths ------------------------------------------------------

    def test_upstream_error_is_a_502_json_without_cache(self):
        method, path, payload = self.post_case
        with mock.patch.object(_proxy_core(), "open_upstream", side_effect=OSError("refused")):
            response, body = self.json_request(method, path, payload)
        self.assertEqual(response.status, 502)
        self.assertEqual(json.loads(body)["error"]["code"], 502)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")

    def test_key_loading_strips_whitespace_and_refuses_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            key_file = Path(directory) / "key"
            key_file.write_text(self.pinned_key + "\n", encoding="utf-8")
            self.assertEqual(self.proxy.load_key(str(key_file)), self.pinned_key)
            key_file.write_text("\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                self.proxy.load_key(str(key_file))
            with self.assertRaises(OSError):
                self.proxy.load_key(str(Path(directory) / "absent"))
