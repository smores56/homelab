"""In-process tests for the TinyFish MCP proxy.

No network and no TLS: the upstream connection is replaced with a fake that
records the request it was given and replays a canned response, so every
assertion is about what the shipped handler does with a request rather than
about a provider on the internet. The HTTP server itself is real, on a random
loopback port, and the client is a real ``http.client`` connection.
"""

from __future__ import annotations

import http.client
import json
import threading
import unittest
from unittest import mock

from apps._shared import proxy_core
from apps.tinyfish_proxy import proxy

PINNED_KEY = "pinned-tinyfish-key"
CALLER_KEY = "caller-supplied-token"
CAP = 4096


class FakeResponse:
    def __init__(self, status=200, reason="OK", headers=None, body=b"", chunks=None):
        self.status = status
        self.reason = reason
        if headers is None:
            headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
        self._headers = list(headers)
        self._body = body
        self._chunks = list(chunks or [])
        self._replay = list(chunks or [])
        self._sent = False

    def reset(self):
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


class ProxyTest(unittest.TestCase):
    def setUp(self):
        self.server = proxy.make_server("127.0.0.1", 0, PINNED_KEY, CAP)
        self.address = self.server.server_address
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.upstream = FakeConnection(FakeResponse(body=b'{"jsonrpc":"2.0","id":1,"result":{}}'))
        patcher = mock.patch.object(proxy_core, "open_upstream", return_value=self.upstream)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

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

    def test_mcp_routes_reach_the_pinned_upstream(self):
        cases = (
            ("POST", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
            ("DELETE", None),
            ("GET", None),
        )
        for method, payload in cases:
            with self.subTest(method=method):
                self.upstream.requests.clear()
                response, _body = self.json_request(method, "/mcp", payload)
                self.assertEqual(response.status, 200)
                self.assertEqual(len(self.upstream.requests), 1)
                sent = self.upstream.requests[0]
                self.assertEqual(sent["method"], method)
                self.assertEqual(sent["target"], "/mcp")
                self.assertEqual(sent["headers"]["Authorization"], "Bearer " + PINNED_KEY)

    def test_mcp_session_headers_cross_and_caller_credentials_do_not(self):
        response, _body = self.json_request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Authorization": "Bearer " + CALLER_KEY,
                "Mcp-Session-Id": "session-123",
                "Mcp-Protocol-Version": "2025-06-18",
                "X-Forwarded-For": "10.0.0.1",
                "Host": "evil.example",
            },
        )
        self.assertEqual(response.status, 200)
        sent = self.upstream.requests[0]
        self.assertEqual(sent["headers"]["Authorization"], "Bearer " + PINNED_KEY)
        self.assertEqual(sent["headers"]["Mcp-Session-Id"], "session-123")
        self.assertEqual(sent["headers"]["Mcp-Protocol-Version"], "2025-06-18")
        self.assertNotIn("X-Forwarded-For", sent["headers"])
        self.assertNotIn("Host", sent["headers"])

    def test_session_header_on_the_response_survives(self):
        self.upstream.response = FakeResponse(
            headers=[("Content-Type", "text/event-stream"), ("Mcp-Session-Id", "session-123")],
            chunks=[b"event: message\n", b"data: {}\n\n"],
        )
        response, _body = self.json_request("GET", "/mcp")
        self.assertEqual(response.getheader("Mcp-Session-Id"), "session-123")
        self.assertEqual(response.getheader("Transfer-Encoding"), "chunked")

    def test_query_string_is_forwarded_and_nothing_else_moves(self):
        self.json_request("POST", "/mcp?session=abc", {"id": 1})
        self.assertEqual(self.upstream.requests[0]["target"], "/mcp?session=abc")

    def test_healthz_answers_locally_without_dialling_upstream(self):
        self.upstream.requests.clear()
        response = self.request("GET", "/healthz")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.read())["status"], "ok")
        self.assertEqual(self.upstream.requests, [])

    def test_unknown_path_is_404_json_and_never_forwarded(self):
        for method, path in (
            ("GET", "/"),
            ("POST", "/v1/chat/completions"),
            ("GET", "/mcp/other"),
            ("PUT", "/mcp"),
        ):
            with self.subTest(method=method, path=path):
                self.upstream.requests.clear()
                response = self.request(method, path)
                self.assertEqual(response.status, 404)
                self.assertEqual(json.loads(response.read())["error"]["code"], 404)
                self.assertEqual(self.upstream.requests, [])

    def test_oversized_body_is_refused_before_it_is_read(self):
        response = self.request(
            "POST", "/mcp", body=b"x" * (CAP + 1), headers={"Content-Type": "application/json"}
        )
        self.assertEqual(response.status, 413)
        self.assertEqual(self.upstream.requests, [])

    def test_upstream_redirect_is_not_followed_and_location_is_dropped(self):
        self.upstream.response = FakeResponse(
            status=302,
            reason="Found",
            headers=[("Location", "https://elsewhere.example/"), ("Content-Length", "0")],
            body=b"",
        )
        response, _body = self.json_request("POST", "/mcp", {"id": 1})
        self.assertEqual(response.status, 302)
        self.assertIsNone(response.getheader("Location"))

    def test_upstream_is_fixed_regardless_of_request_arguments(self):
        self.json_request("POST", "/mcp", {"id": 1, "url": "https://elsewhere.example/mcp"})
        self.assertEqual(self.upstream.requests[0]["target"], "/mcp")
        self.assertEqual(proxy.UPSTREAM_HOST, "agent.tinyfish.ai")
        self.assertEqual(proxy.UPSTREAM_PATH, "/mcp")

    def test_key_loading_strips_whitespace_and_refuses_empty(self):
        with mock.patch("builtins.open", mock.mock_open(read_data="  key-value\n")):
            self.assertEqual(proxy.load_key("ignored"), "key-value")
        with mock.patch("builtins.open", mock.mock_open(read_data=" \n")):
            with self.assertRaises(ValueError):
                proxy.load_key("ignored")
