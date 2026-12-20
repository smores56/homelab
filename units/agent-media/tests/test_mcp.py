"""The MCP transport's decisions, driven over the real listener.

Every request here is a JSON-RPC message a client would send, and every
assertion is about the answer the shipped handler gives: the handshake, the
notification that must not be answered, and the refusals a caller can tell
apart. A tool that is not registered is refused as an unknown tool, never as an
empty success.
"""

from __future__ import annotations

import json
import unittest

from sidecar_fixture import Sidecar

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}


class McpTest(unittest.TestCase):
    def setUp(self):
        sidecar = Sidecar()
        self.addCleanup(sidecar.close)
        self.sidecar = sidecar

    def rpc(self, message):
        return self.sidecar.raw(
            "POST",
            "/mcp",
            body=json.dumps(message).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )

    def rpc_json(self, message):
        status, headers, payload = self.rpc(message)
        return status, headers, json.loads(payload)

    def test_initialize_answers_the_protocol_and_the_server(self):
        status, headers, body = self.rpc_json(INITIALIZE)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(body["id"], 1)
        result = body["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertEqual(result["serverInfo"]["name"], "agent-media")
        self.assertIn("tools", result["capabilities"])

    def test_the_initialized_notification_is_not_answered(self):
        status, _headers, payload = self.rpc(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertEqual(status, 202)
        self.assertEqual(payload, b"")

    def test_ping_is_a_result_not_a_message(self):
        status, _headers, body = self.rpc_json({"jsonrpc": "2.0", "id": "p", "method": "ping"})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"], {})

    def test_tools_list_is_empty_until_a_tool_registers(self):
        status, _headers, body = self.rpc_json({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"], {"tools": []})

    def test_calling_an_unknown_tool_is_an_error_the_client_can_see(self):
        status, _headers, body = self.rpc_json(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "immich_album_list", "arguments": {}},
            }
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["error"]["code"], -32602)
        self.assertNotIn("result", body)

    def test_an_unknown_method_is_refused_by_code(self):
        status, _headers, body = self.rpc_json(
            {"jsonrpc": "2.0", "id": 4, "method": "resources/list"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["error"]["code"], -32601)

    def test_a_body_that_is_not_json_is_a_parse_error(self):
        status, headers, payload = self.sidecar.raw(
            "POST", "/mcp", body=b"{", headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(payload)["error"]["code"], -32700)

    def test_a_batch_is_refused_as_one_invalid_request(self):
        status, _headers, payload = self.sidecar.raw(
            "POST",
            "/mcp",
            body=json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}]).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(payload)["error"]["code"], -32600)

    def test_the_stream_half_is_not_offered(self):
        for method in ("GET", "DELETE"):
            with self.subTest(method=method):
                status, headers, _body = self.sidecar.raw(method, "/mcp")
                self.assertEqual(status, 405)
                self.assertEqual(headers["Allow"], "POST")
