"""The Immich album tools, driven through the MCP endpoint.

Each case starts the real sidecar against a fake Immich on loopback, so the
assertion is about the request the tool made and the text the MCP client
receives. The credential is a file, because that is how the container gets it;
a missing file is a tool error, not a startup failure.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from fake_immich import FakeImmich
from homelab.agent_media import server
from sidecar_fixture import Sidecar

ALL_TOOLS = (
    "immich_album_list",
    "immich_album_create",
    "immich_album_rename",
    "immich_album_delete",
    "immich_album_add_asset",
    "immich_album_remove_asset",
    "immich_asset_search",
)

KEY = "test-immich-key"


class ImmichToolsTest(unittest.TestCase):
    def setUp(self):
        fake = FakeImmich()
        self.addCleanup(fake.close)
        self.fake = fake

        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.key_file = os.path.join(workdir.name, "agent-immich-api-key")
        self.state_dir = workdir.name
        with open(self.key_file, "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")

        sidecar = Sidecar(
            server.Settings(
                host="127.0.0.1",
                port=0,
                immich_url=fake.url,
                immich_key_file=self.key_file,
                state_dir=workdir.name,
                enabled_tools=ALL_TOOLS,
            )
        )
        self.addCleanup(sidecar.close)
        self.sidecar = sidecar

    def rpc(self, message):
        status, _headers, body = self.sidecar.request(
            "POST",
            "/mcp",
            body=json.dumps(message).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return status, body

    def call(self, name, arguments=None):
        return self.rpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )

    def test_tools_list_names_the_enabled_album_tools(self):
        _status, body = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        listed = [tool["name"] for tool in body["result"]["tools"]]
        self.assertEqual(listed, list(ALL_TOOLS))
        for tool in body["result"]["tools"]:
            self.assertIn("inputSchema", tool)
            self.assertTrue(tool["description"])

    def test_a_tool_that_is_not_enabled_is_refused(self):
        disabled = Sidecar(
            server.Settings(
                host="127.0.0.1",
                port=0,
                immich_url=self.fake.url,
                immich_key_file=self.key_file,
                state_dir=self.state_dir,
                enabled_tools=("immich_album_list",),
            )
        )
        self.addCleanup(disabled.close)
        status, _headers, body = disabled.request(
            "POST",
            "/mcp",
            body=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "immich_album_delete", "arguments": {}},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["error"]["code"], -32602)
        self.assertEqual(self.fake.requests, [])

    def test_list_reads_albums_with_the_credential(self):
        self.fake.responses[("GET", "/api/albums")] = (200, [{"id": "a1", "albumName": "Trips"}])
        _status, body = self.call("immich_album_list")
        result = body["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(
            json.loads(result["content"][0]["text"]), [{"id": "a1", "albumName": "Trips"}]
        )
        self.assertEqual(
            self.fake.requests[0],
            {
                "method": "GET",
                "path": "/api/albums",
                "api_key": KEY,
                "content_type": None,
                "body": None,
            },
        )

    def test_create_posts_the_album_name(self):
        self.fake.responses[("POST", "/api/albums")] = (201, {"id": "a2", "albumName": "Trips"})
        _status, body = self.call("immich_album_create", {"name": "Trips"})
        self.assertFalse(body["result"]["isError"])
        self.assertEqual(self.fake.requests[0]["body"], {"albumName": "Trips"})
        self.assertEqual(json.loads(body["result"]["content"][0]["text"])["id"], "a2")

    def test_rename_patches_the_album(self):
        _status, body = self.call("immich_album_rename", {"album_id": "a2", "name": "New"})
        self.assertFalse(body["result"]["isError"])
        self.assertEqual(self.fake.requests[0]["method"], "PATCH")
        self.assertEqual(self.fake.requests[0]["path"], "/api/albums/a2")
        self.assertEqual(self.fake.requests[0]["body"], {"albumName": "New"})

    def test_delete_removes_the_album_only(self):
        _status, body = self.call("immich_album_delete", {"album_id": "a2"})
        self.assertFalse(body["result"]["isError"])
        self.assertEqual(self.fake.requests[0]["method"], "DELETE")
        self.assertEqual(self.fake.requests[0]["path"], "/api/albums/a2")
        self.assertIsNone(self.fake.requests[0]["body"])

    def test_add_asset_puts_the_ids(self):
        _status, body = self.call(
            "immich_album_add_asset", {"album_id": "a2", "asset_ids": ["p1", "p2"]}
        )
        self.assertFalse(body["result"]["isError"])
        self.assertEqual(self.fake.requests[0]["method"], "PUT")
        self.assertEqual(self.fake.requests[0]["path"], "/api/albums/a2/assets")
        self.assertEqual(self.fake.requests[0]["body"], {"ids": ["p1", "p2"]})

    def test_remove_asset_deletes_the_ids(self):
        _status, body = self.call(
            "immich_album_remove_asset", {"album_id": "a2", "asset_ids": ["p1"]}
        )
        self.assertFalse(body["result"]["isError"])
        self.assertEqual(self.fake.requests[0]["method"], "DELETE")
        self.assertEqual(self.fake.requests[0]["path"], "/api/albums/a2/assets")
        self.assertEqual(self.fake.requests[0]["body"], {"ids": ["p1"]})

    def test_asset_search_posts_the_query(self):
        self.fake.responses[("POST", "/api/search/metadata")] = (200, {"items": [{"id": "p1"}]})
        _status, body = self.call("immich_asset_search", {"query": "beach"})
        self.assertFalse(body["result"]["isError"])
        self.assertEqual(self.fake.requests[0]["body"], {"query": "beach"})
        self.assertEqual(
            json.loads(body["result"]["content"][0]["text"]), {"items": [{"id": "p1"}]}
        )

    def test_a_provider_error_is_a_tool_error_with_the_status(self):
        self.fake.responses[("GET", "/api/albums")] = (500, {"message": "boom"})
        _status, body = self.call("immich_album_list")
        result = body["result"]
        self.assertTrue(result["isError"])
        self.assertIn("500", result["content"][0]["text"])

    def test_a_missing_credential_is_a_tool_error_not_a_crash(self):
        os.remove(self.key_file)
        _status, body = self.call("immich_album_list")
        result = body["result"]
        self.assertTrue(result["isError"])
        self.assertIn("credential", result["content"][0]["text"])
        self.assertEqual(self.fake.requests, [])

    def test_bad_arguments_are_refused_before_a_request(self):
        for name, arguments in (
            ("immich_album_create", {}),
            ("immich_album_add_asset", {"album_id": "a2", "asset_ids": "p1"}),
        ):
            with self.subTest(name=name):
                _status, body = self.call(name, arguments)
                self.assertTrue(body["result"]["isError"])
        self.assertEqual(self.fake.requests, [])
