"""The TinyFish MCP proxy: its pin, and the shared behavior contract.

The handler itself is tested once in ``apps/_shared/tests/proxy_contract.py``
against both proxies; this file names the configuration and keeps the few
assertions that are about *this* upstream, notably the MCP session headers.
"""

from __future__ import annotations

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
