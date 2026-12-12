"""The TinyFish MCP proxy: its pin, and the shared behavior contract.

The handler itself is tested once in ``apps/_shared/tests/proxy_contract.py``
against both proxies; this file names the configuration and keeps the few
assertions that are about *this* upstream, notably the MCP session headers.
"""

from __future__ import annotations

import json
import unittest

from apps._shared.tests.proxy_contract import FakeResponse, ProxyContract
from apps.tinyfish_proxy import proxy


class ProxyTest(ProxyContract, unittest.TestCase):
    proxy = proxy
    pinned_key = "pinned-tinyfish-key"
    response_body = b'{"jsonrpc":"2.0","id":1,"result":{}}'
    allowed_cases = (
        ("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
        ("DELETE", "/mcp", None),
        ("GET", "/mcp", None),
    )
    post_case = ("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    query_case = ("GET", "/mcp?session=abc", None)
    unknown_cases = (
        ("GET", "/"),
        ("POST", "/v1/chat/completions"),
        ("GET", "/mcp/other"),
        ("PUT", "/mcp"),
    )

    def test_upstream_is_pinned_as_a_constant(self):
        self.assertEqual(proxy.UPSTREAM_HOST, "agent.tinyfish.ai")
        self.assertEqual(proxy.UPSTREAM_PATH, "/mcp")
        self.assertEqual(proxy.CONFIG.fixed_path, "/mcp")

    def test_routes_are_exactly_the_mcp_surface(self):
        self.assertEqual(
            proxy.CONFIG.routes,
            frozenset(
                {
                    ("POST", "/mcp"),
                    ("GET", "/mcp"),
                    ("DELETE", "/mcp"),
                }
            ),
        )

    def test_session_headers_cross_and_caller_headers_do_not(self):
        response, _body = self.json_request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Authorization": "Bearer caller-supplied-token",
                "Mcp-Session-Id": "session-123",
                "Mcp-Protocol-Version": "2025-06-18",
                "X-Forwarded-For": "10.0.0.1",
                "Host": "evil.example",
            },
        )
        self.assertEqual(response.status, 200)
        sent = self.upstream.requests[0]
        self.assertEqual(sent["headers"]["Authorization"], "Bearer " + self.pinned_key)
        self.assertEqual(sent["headers"]["Mcp-Session-Id"], "session-123")
        self.assertEqual(sent["headers"]["Mcp-Protocol-Version"], "2025-06-18")
        self.assertNotIn("X-Forwarded-For", sent["headers"])
        self.assertNotIn("Host", sent["headers"])

    def _tool_call(self, name, arguments=None, request_id=1):
        params = {"name": name}
        if arguments is not None:
            params["arguments"] = arguments
        return self.json_request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": params},
        )

    def test_search_query_is_forwarded_and_logged(self):
        self.upstream.requests.clear()
        with self.assertLogs("proxy-core", level="INFO") as logs:
            response, _body = self._tool_call("search", {"query": "OpenCode agent boundary"})
        self.assertEqual(response.status, 200)
        self.assertEqual(
            json.loads(self.upstream.requests[0]["body"])["params"]["arguments"]["query"],
            "OpenCode agent boundary",
        )
        self.assertIn("OpenCode agent boundary", "\n".join(logs.output))
        self.assertIn("forwarded", "\n".join(logs.output))

    def test_srv_shaped_search_is_refused_before_the_upstream(self):
        self.upstream.requests.clear()
        with self.assertLogs("proxy-core", level="INFO") as logs:
            response, body = self._tool_call("search", {"query": "/srv/files/vault"})
        self.assertEqual(response.status, 400)
        self.assertIn("local path", json.loads(body)["error"]["message"])
        self.assertEqual(self.upstream.requests, [])
        self.assertIn("/srv/files/vault", "\n".join(logs.output))
        self.assertIn("local path", "\n".join(logs.output))

    def test_fetch_content_is_refused(self):
        self.upstream.requests.clear()
        with self.assertLogs("proxy-core", level="INFO"):
            response, body = self._tool_call("fetch_content", {"url": "https://example.invalid"})
        self.assertEqual(response.status, 400)
        self.assertIn("fetch_content", json.loads(body)["error"]["message"])
        self.assertEqual(self.upstream.requests, [])

    def test_query_filter_refuses_private_and_file_shaped_queries(self):
        for query in (
            "line\nbreak",
            "x" * (proxy.MAX_QUERY + 1),
            "read ~/.ssh",
            "/var/srv/files/vault",
            "/home/smores/.config/opencode/assistant-password",
            "/opt/data/workspace",
            "/var/lib/state/agent/local",
            "file:///etc/passwd",
            "user@example.com",
            "+1 (555) 123-4567",
            "A" * 120,
            "sk-" + "a" * 24,
            "ghp_" + "b" * 24,
        ):
            with self.subTest(query=query):
                self.assertIsNotNone(proxy.query_reason(query))
        for query in ("OpenCode agent boundary", "2026-12-11", "CVE-2024-12345"):
            with self.subTest(query=query):
                self.assertIsNone(proxy.query_reason(query))

    def test_sensitive_query_is_redacted_in_the_log(self):
        secret = "sk-" + "a" * 24
        with self.assertLogs("proxy-core", level="INFO") as logs:
            response, _body = self._tool_call("search", {"query": secret})
        self.assertEqual(response.status, 400)
        text = "\n".join(logs.output)
        self.assertIn("contains a secret", text)
        self.assertNotIn(secret, text)

    def test_session_header_on_the_response_survives(self):
        self.upstream.response = FakeResponse(
            headers=[("Content-Type", "text/event-stream"), ("Mcp-Session-Id", "session-123")],
            chunks=[b"event: message\n", b"data: {}\n\n"],
        )
        response, _body = self.json_request("GET", "/mcp")
        self.assertEqual(response.getheader("Mcp-Session-Id"), "session-123")
        self.assertEqual(response.getheader("Transfer-Encoding"), "chunked")


if __name__ == "__main__":
    unittest.main()
