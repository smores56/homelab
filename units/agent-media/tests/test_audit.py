"""The audit trail: one line per mutating tool call, refused when unwritable.

The sidecar is real and the state directory is a temporary one, so each case is
about the line the shipped dispatch wrote (or the mutation it refused to run).
A read never writes, and a provider failure still leaves one line naming it.
"""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
import unittest
from datetime import datetime
from typing import Any, cast

from fake_immich import FakeImmich
from homelab.agent_media import server, tools
from sidecar_fixture import Sidecar

KEY = "test-immich-key"
AUDIT = "audit.jsonl"


class AuditTest(unittest.TestCase):
    def setUp(self):
        fake = FakeImmich()
        self.addCleanup(fake.close)
        self.fake = fake

        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.workdir = workdir.name
        self.key_file = os.path.join(self.workdir, "agent-immich-api-key")
        with open(self.key_file, "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")
        self.state_dir = os.path.join(self.workdir, "media")
        self.sidecar = self.start(self.state_dir)

    def start(self, state_dir):
        sidecar = Sidecar(
            server.Settings(
                host="127.0.0.1",
                port=0,
                immich_url=self.fake.url,
                immich_key_file=self.key_file,
                state_dir=state_dir,
                enabled_tools=(
                    "immich_album_list",
                    "immich_album_create",
                    "immich_album_rename",
                    "immich_album_delete",
                    "immich_asset_search",
                ),
            )
        )
        self.addCleanup(sidecar.close)
        return sidecar

    def call(self, name, arguments=None, sidecar=None):
        status, _headers, body = (sidecar or self.sidecar).request(
            "POST",
            "/mcp",
            body=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments or {}},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        return body["result"]

    def lines(self, state_dir=None):
        path = os.path.join(state_dir or self.state_dir, AUDIT)
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def test_a_mutation_appends_one_line_naming_tool_target_and_outcome(self):
        result = self.call("immich_album_create", {"name": "Trips"})
        self.assertFalse(result["isError"])
        (line,) = self.lines()
        self.assertEqual(line["tool"], "immich_album_create")
        self.assertEqual(line["target"], {"name": "Trips"})
        self.assertEqual(line["outcome"], "ok")
        self.assertTrue(line["at"].endswith("Z"))
        datetime.fromisoformat(line["at"])
        self.assertEqual(self.fake.requests[0]["body"], {"albumName": "Trips"})

    def test_a_rename_records_both_names(self):
        self.call("immich_album_rename", {"album_id": "a2", "name": "New"})
        (line,) = self.lines()
        self.assertEqual(line["target"], {"album_id": "a2", "name": "New"})

    def test_an_undeclared_argument_is_not_recorded(self):
        self.call("immich_album_create", {"name": "Trips", "api_key": "top-secret"})
        path = os.path.join(self.state_dir, AUDIT)
        with open(path, encoding="utf-8") as handle:
            self.assertNotIn("top-secret", handle.read())
        (line,) = self.lines()
        self.assertEqual(line["target"], {"name": "Trips"})

    def test_an_argument_that_cannot_be_a_target_is_not_copied(self):
        result = self.call("immich_album_create", {"name": {"nested": "x" * 5000}})
        self.assertTrue(result["isError"])
        (line,) = self.lines()
        self.assertEqual(line["target"], {})
        self.assertLess(len(json.dumps(line)), 500)

    def test_a_read_writes_nothing(self):
        self.fake.responses[("GET", "/api/albums")] = (200, [])
        result = self.call("immich_album_list")
        self.assertFalse(result["isError"])
        self.assertFalse(os.path.exists(os.path.join(self.state_dir, AUDIT)))

    def test_an_unwritable_log_refuses_the_mutation(self):
        blocked = os.path.join(self.workdir, "blocked")
        with open(blocked, "w", encoding="utf-8") as handle:
            handle.write("not a directory\n")
        sidecar = self.start(os.path.join(blocked, "media"))

        result = self.call("immich_album_create", {"name": "Trips"}, sidecar=sidecar)

        self.assertTrue(result["isError"])
        self.assertIn("audit", result["content"][0]["text"])
        self.assertEqual(self.fake.requests, [])

    def test_a_mutation_refused_by_its_arguments_is_recorded_as_failed(self):
        result = self.call("immich_album_create", {})
        self.assertTrue(result["isError"])
        (line,) = self.lines()
        self.assertEqual(line["outcome"], "failed")
        self.assertEqual(line["target"], {})
        self.assertEqual(self.fake.requests, [])

    def test_a_provider_failure_is_recorded_as_failed(self):
        self.fake.responses[("DELETE", "/api/albums/a2")] = (500, {"message": "boom"})
        result = self.call("immich_album_delete", {"album_id": "a2"})
        self.assertTrue(result["isError"])
        (line,) = self.lines()
        self.assertEqual(line["outcome"], "failed")
        self.assertEqual(line["target"], {"album_id": "a2"})


class RegistryAuditTest(unittest.TestCase):
    """The two branches the HTTP suite cannot reach without a full disk."""

    def registry(self, audit):
        return tools.Registry(tools.ALBUM_TOOLS, ("immich_album_create",), _clients(), audit)

    def test_a_mutating_tool_must_declare_its_target(self):
        untargeted = tools.Tool(
            "unnameable", "", {"type": "object"}, lambda _arguments, _client: "ok", mutates=True
        )
        with self.assertRaises(ValueError):
            tools.Registry((untargeted,), ("unnameable",), _clients(), _FullAudit())

    def test_every_album_mutation_declares_a_target(self):
        mutating = {tool.name for tool in tools.ALBUM_TOOLS if tool.mutates}
        self.assertEqual(
            mutating,
            {
                "immich_album_create",
                "immich_album_rename",
                "immich_album_delete",
                "immich_album_add_asset",
                "immich_album_remove_asset",
            },
        )

    def test_an_append_after_the_change_does_not_read_as_a_refusal(self):
        client = _Client()
        clients = _clients(client)
        registry = tools.Registry(
            tools.ALBUM_TOOLS, ("immich_album_create",), clients, _FullAudit()
        )

        with self.assertRaises(tools.ToolError) as raised:
            registry.call("immich_album_create", {"name": "Trips"})

        self.assertEqual(client.calls, [("POST", "/api/albums", {"albumName": "Trips"})])
        self.assertIn("applied", str(raised.exception))
        self.assertIn("do not retry", str(raised.exception))

    def test_a_failed_change_keeps_its_own_error_when_the_append_also_fails(self):
        registry = tools.Registry(
            tools.ALBUM_TOOLS, ("immich_album_create",), _clients(), _FullAudit()
        )

        with self.assertRaises(tools.ToolError) as raised:
            registry.call("immich_album_create", {})

        self.assertIn("name is required", str(raised.exception))


def _clients(client: Any = None):
    return tools.Clients(
        immich=cast(Any, client or _Client()),
        mail=cast(Any, object()),
        sieve=cast(Any, object()),
        mirror=cast(Any, object()),
        caldav=cast(Any, object()),
    )


class _Client:
    def __init__(self):
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        return {"id": "a1"}


class _FullAudit:
    """A sink that opens but cannot take the line: a disk that filled up."""

    def open(self):
        return object()

    def write(self, _handle, _tool, _target, _outcome):
        raise tools.AuditError(
            "the audit log could not be appended to /state/audit.jsonl: [Errno 28]"
        )


class StateDirSettingTest(unittest.TestCase):
    def test_the_environment_names_the_sink(self):
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        key_file = os.path.join(workdir.name, "key")
        with open(key_file, "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")
        fake = FakeImmich()
        self.addCleanup(fake.close)

        settings = dataclasses.replace(
            server.Settings.from_env(
                {
                    "AGENT_MEDIA_HOST": "127.0.0.1",
                    "AGENT_MEDIA_IMMICH_URL": fake.url,
                    "AGENT_MEDIA_IMMICH_KEY_FILE": key_file,
                    "AGENT_MEDIA_STATE_DIR": os.path.join(workdir.name, "media"),
                    "AGENT_MEDIA_ENABLED_TOOLS": "immich_album_create",
                }
            ),
            port=0,
        )
        sidecar = Sidecar(settings)
        self.addCleanup(sidecar.close)
        sidecar.request(
            "POST",
            "/mcp",
            body=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "immich_album_create", "arguments": {"name": "Trips"}},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )

        with open(os.path.join(settings.state_dir, AUDIT), encoding="utf-8") as handle:
            self.assertEqual(json.loads(handle.readline())["tool"], "immich_album_create")

    def test_the_default_dataset_is_the_sidecar_state_dir(self):
        self.assertEqual(server.Settings.from_env({}).state_dir, "/var/lib/state/agent/media")

    def test_the_environment_names_the_state_dir(self):
        settings = server.Settings.from_env({"AGENT_MEDIA_STATE_DIR": "/tmp/media"})
        self.assertEqual(settings.state_dir, "/tmp/media")
