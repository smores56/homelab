"""The Sieve tools, driven through the MCP endpoint.

The ManageSieve server is a fake speaking the real framing (capability lines and
a size-prefixed literal), so the client's protocol handling is exercised rather
than mocked: what the server received and stored is what the assertions are
about. TLS is the one part the fake does not model; the connector is the seam.
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import socketserver
import tempfile
import threading
import unittest

from sidecar_fixture import Sidecar

from apps.agent_media import server, tools
from apps.agent_media.immich import Immich
from apps.agent_media.mirror import Mirror
from apps.agent_media.sieve import Sieve, strings

TOOLS = ("sieve_script_list", "sieve_script_get", "sieve_script_put")
KEY = "test-app-password"
GREETING = (
    b'"IMPLEMENTATION" "FakeManageSieve"\r\n'
    b'"VERSION" "1.0"\r\n'
    b'"SASL" "PLAIN"\r\n'
    b'"SIEVE" "fileinto"\r\n'
    b'OK "ready"\r\n'
)


class FakeSieveServer:
    def __init__(
        self,
        scripts=None,
        active="main",
        refuse_check=False,
        password=KEY,
        quoted_get=False,
        bye_on=(),
        literal_no=False,
        fail_getscript_after=None,
        prompt_literals=False,
    ):
        self.prompt_literals = prompt_literals
        self.password = password
        self.fail_getscript_after = fail_getscript_after
        self.getscript_calls = 0
        self.quoted_get = quoted_get
        self.bye_on = bye_on
        self.literal_no = literal_no
        self.scripts = scripts or {
            "main": 'require "include";\ninclude :personal "human-rules";\n',
            "human-rules": 'require "fileinto";\n',
            "managed": "keep;\n",
            "agent-rules": "keep;\n",
        }
        self.active = active
        self.refuse_check = refuse_check
        self.commands = []
        self.literals = []
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                outer.serve(self.rfile, self.wfile)

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def serve(self, reader, writer):
        writer.write(GREETING)
        while True:
            raw = reader.readline()
            if not raw:
                return
            line = raw.decode().rstrip("\r\n")
            self.commands.append(line)
            command = line.split(" ", 1)[0].upper()
            if command in self.bye_on:
                writer.write(b'BYE "shutting down"\r\n')
                return
            if command == "AUTHENTICATE":
                token = strings(line)[1] if len(strings(line)) > 1 else ""
                decoded = base64.b64decode(token).decode("utf-8", "replace")
                if decoded != f"\0smores@thundermail.com\0{self.password}":
                    writer.write(b'NO "invalid credentials"\r\n')
                    continue
                writer.write(b'OK "logged in"\r\n')
            elif command == "LISTSCRIPTS":
                for name in self.scripts:
                    suffix = " ACTIVE" if name == self.active else ""
                    writer.write(f'"{name}"{suffix}\r\n'.encode())
                writer.write(b'OK "done"\r\n')
            elif command == "GETSCRIPT":
                self.getscript_calls += 1
                if (
                    self.fail_getscript_after is not None
                    and self.getscript_calls > self.fail_getscript_after
                ):
                    writer.write(b'NO "mirror test: not now"\r\n')
                    continue
                script = self.scripts.get(strings(line)[0])
                if script is None:
                    writer.write(b'NO "no such script"\r\n')
                    continue
                data = script.encode()
                if self.quoted_get:
                    escaped = data.replace(b"\\", b"\\\\").replace(b'"', b'\\"')
                    writer.write(b'"' + escaped + b'"\r\nOK\r\n')
                else:
                    writer.write(f"{{{len(data)}}}\r\n".encode() + data + b"\r\nOK\r\n")
            elif command in ("CHECKSCRIPT", "PUTSCRIPT"):
                size = int(re.search(r"\{(\d+)\}", line)[1])
                if self.prompt_literals:
                    # Stalwart acknowledges the command before reading the octets.
                    writer.write(f"OK Ready for {size} bytes.\r\n".encode())
                    writer.flush()
                data = reader.read(size)
                reader.readline()
                self.literals.append(data.decode())
                if command == "CHECKSCRIPT":
                    if self.literal_no:
                        writer.write(b"NO {18}\r\nsyntax is bad here\r\n")
                    elif self.refuse_check or "syntax-error" in data.decode():
                        writer.write(b'NO "line 1: unknown command"\r\n')
                    else:
                        writer.write(b"OK\r\n")
                else:
                    self.scripts[strings(line)[0]] = data.decode()
                    writer.write(b"OK\r\n")
            else:
                writer.write(b'NO "unknown command"\r\n')


class ClosingServer(FakeSieveServer):
    """A server that drops the connection as soon as a session starts."""

    def serve(self, reader, writer):
        writer.write(GREETING)
        writer.flush()
        self.commands.append("<closed>")
        writer.close()


class SieveToolsTest(unittest.TestCase):
    def setUp(self):
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.workdir = workdir.name
        self.key_file = os.path.join(self.workdir, "agent-thundermail-app-password")
        with open(self.key_file, "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")
        self.server = FakeSieveServer()
        self.addCleanup(self.server.close)
        self.sidecar = self.start(self.server, self.key_file)

    def start(self, fake, key_file):
        sieve = Sieve(
            "127.0.0.1",
            4190,
            "smores@thundermail.com",
            key_file,
            connector=lambda _host, _port: socket.create_connection(("127.0.0.1", fake.port), 5),
        )
        clients = tools.Clients(
            immich=Immich("http://127.0.0.1:1", key_file),
            mail=object(),
            sieve=sieve,
            mirror=Mirror(os.path.join(self.workdir, "media")),
            caldav=object(),
        )
        sidecar = Sidecar(
            server.Settings(
                host="127.0.0.1",
                port=0,
                state_dir=os.path.join(self.workdir, "media"),
                enabled_tools=TOOLS,
            ),
            clients,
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

    def audit(self):
        path = os.path.join(self.workdir, "media", "audit.jsonl")
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def mirrored(self):
        directory = os.path.join(self.workdir, "media", "sieve")
        return sorted(os.listdir(directory))

    def test_list_names_the_scripts_and_the_active_one(self):
        result = self.call("sieve_script_list")
        self.assertFalse(result["isError"])
        listed = json.loads(result["content"][0]["text"])
        self.assertEqual(
            [(script["name"], script["active"]) for script in listed],
            [
                ("main", True),
                ("human-rules", False),
                ("managed", False),
                ("agent-rules", False),
            ],
        )

    def test_get_reads_the_script_through_a_literal(self):
        result = self.call("sieve_script_get", {"name": "agent-rules"})
        self.assertFalse(result["isError"])
        self.assertEqual(
            json.loads(result["content"][0]["text"]),
            {"name": "agent-rules", "script": "keep;\n"},
        )

    def test_put_compiles_before_it_uploads(self):
        result = self.call(
            "sieve_script_put", {"name": "agent-rules", "script": 'fileinto "News";\n'}
        )
        self.assertFalse(result["isError"])
        self.assertEqual(self.server.scripts["agent-rules"], 'fileinto "News";\n')
        compiles = [command for command in self.server.commands if command.startswith("CHECK")]
        uploads = [command for command in self.server.commands if command.startswith("PUTSCRIPT")]
        self.assertEqual(len(compiles), 1)
        self.assertEqual(uploads, ['PUTSCRIPT "agent-rules" {17}'])
        self.assertEqual(self.server.literals[0], 'fileinto "News";\n')
        (line,) = self.audit()
        self.assertEqual(
            (line["tool"], line["target"], line["outcome"]),
            ("sieve_script_put", {"name": "agent-rules"}, "ok"),
        )

    def test_a_script_that_does_not_compile_is_refused(self):
        result = self.call("sieve_script_put", {"name": "main", "script": "syntax-error here;\n"})
        self.assertTrue(result["isError"])
        self.assertIn("does not compile", result["content"][0]["text"])
        self.assertFalse(any(command.startswith("PUTSCRIPT") for command in self.server.commands))
        self.assertIn('include :personal "human-rules"', self.server.scripts["main"])
        self.assertEqual(self.audit()[0]["outcome"], "failed")

    def test_a_read_only_script_is_refused_before_the_wire(self):
        for name in ("human-rules", "managed"):
            with self.subTest(name=name):
                result = self.call("sieve_script_put", {"name": name, "script": "keep;\n"})
                self.assertTrue(result["isError"])
                self.assertIn("read-only", result["content"][0]["text"])
        self.assertFalse(
            any(command.startswith(("CHECK", "PUTSCRIPT")) for command in self.server.commands)
        )

    def test_a_script_the_agent_does_not_own_is_refused(self):
        result = self.call("sieve_script_put", {"name": "somewhere-else", "script": "keep;\n"})
        self.assertTrue(result["isError"])
        self.assertIn("main, agent-rules", result["content"][0]["text"])

    def test_a_non_ascii_script_name_is_refused(self):
        result = self.call("sieve_script_get", {"name": "caf\u00e9"})
        self.assertTrue(result["isError"])
        self.assertIn("not a script name", result["content"][0]["text"])

    def test_a_missing_credential_is_a_tool_error(self):
        sidecar = self.start(FakeSieveServer(), os.path.join(self.workdir, "absent"))
        result = self.call("sieve_script_list", sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("credential", result["content"][0]["text"])

    def test_the_password_travels_as_sasl_plain(self):
        self.call("sieve_script_list")
        self.assertEqual(self.server.commands[0].split(" ")[0], "AUTHENTICATE")
        self.assertNotIn(KEY, self.server.commands[0])

    def test_a_wrong_password_is_a_tool_error(self):
        wrong = os.path.join(self.workdir, "wrong-password")
        with open(wrong, "w", encoding="utf-8") as handle:
            handle.write("not-the-password\n")
        result = self.call("sieve_script_list", sidecar=self.start(self.server, wrong))
        self.assertTrue(result["isError"])
        self.assertIn("invalid credentials", result["content"][0]["text"])

    def test_a_quoted_getscript_body_is_read(self):
        fake = FakeSieveServer(scripts={"agent-rules": "keep;"}, quoted_get=True)
        self.addCleanup(fake.close)
        result = self.call(
            "sieve_script_get", {"name": "agent-rules"}, sidecar=self.start(fake, self.key_file)
        )
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"])["script"], "keep;")

    def test_bye_is_a_tool_error(self):
        fake = FakeSieveServer(bye_on=("LISTSCRIPTS",))
        self.addCleanup(fake.close)
        result = self.call("sieve_script_list", sidecar=self.start(fake, self.key_file))
        self.assertTrue(result["isError"])
        self.assertIn("ended the session", result["content"][0]["text"])

    def test_a_literal_refusal_body_keeps_the_reason(self):
        fake = FakeSieveServer(literal_no=True)
        self.addCleanup(fake.close)
        result = self.call(
            "sieve_script_put",
            {"name": "agent-rules", "script": "keep;\n"},
            sidecar=self.start(fake, self.key_file),
        )
        self.assertTrue(result["isError"])
        self.assertIn("syntax is bad here", result["content"][0]["text"])

    def test_every_compile_is_refused_when_the_server_says_so(self):
        fake = FakeSieveServer(refuse_check=True)
        self.addCleanup(fake.close)
        result = self.call(
            "sieve_script_put",
            {"name": "agent-rules", "script": "keep;\n"},
            sidecar=self.start(fake, self.key_file),
        )
        self.assertTrue(result["isError"])
        self.assertIn("does not compile", result["content"][0]["text"])

    def test_a_utf8_body_is_measured_in_octets(self):
        result = self.call(
            "sieve_script_put", {"name": "agent-rules", "script": 'fileinto "\u00e9";\n'}
        )
        self.assertFalse(result["isError"])
        self.assertIn('PUTSCRIPT "agent-rules" {15}', self.server.commands)
        self.assertEqual(self.server.scripts["agent-rules"], 'fileinto "\u00e9";\n')

    def test_an_empty_script_is_refused(self):
        for script in ("", "  \n"):
            with self.subTest(script=script):
                result = self.call("sieve_script_put", {"name": "main", "script": script})
                self.assertTrue(result["isError"])
                self.assertIn("must not be empty", result["content"][0]["text"])
        self.assertFalse(any(command.startswith("PUTSCRIPT") for command in self.server.commands))

    def test_active_is_read_as_a_token(self):
        fake = FakeSieveServer(
            scripts={"main": "keep;\n", "inactive": "keep;\n", "active": "keep;\n"}
        )
        self.addCleanup(fake.close)
        result = self.call("sieve_script_list", sidecar=self.start(fake, self.key_file))
        listed = json.loads(result["content"][0]["text"])
        self.assertEqual(
            [(script["name"], script["active"]) for script in listed],
            [("main", True), ("inactive", False), ("active", False)],
        )

    def test_a_refused_get_keeps_the_server_reason(self):
        result = self.call("sieve_script_get", {"name": "absent"})
        self.assertTrue(result["isError"])
        self.assertIn("no such script", result["content"][0]["text"])

    def test_put_mirrors_the_scripts_before_and_after(self):
        result = self.call(
            "sieve_script_put", {"name": "agent-rules", "script": 'fileinto "News";\n'}
        )
        self.assertFalse(result["isError"])
        self.assertEqual(
            self.mirrored(),
            ["active", "agent-rules.sieve", "human-rules.sieve", "main.sieve", "managed.sieve"],
        )
        with open(os.path.join(self.workdir, "media", "sieve", "active"), encoding="utf-8") as h:
            self.assertEqual(h.read(), "main\n")
        with open(
            os.path.join(self.workdir, "media", "sieve", "agent-rules.sieve"), encoding="utf-8"
        ) as h:
            self.assertEqual(h.read(), 'fileinto "News";\n')
        order = [command.split(" ")[0] for command in self.server.commands]
        self.assertEqual(order.count("AUTHENTICATE"), 1)
        self.assertEqual(order.count("LISTSCRIPTS"), 2)
        self.assertLess(order.index("LISTSCRIPTS"), order.index("PUTSCRIPT"))
        self.assertLess(order.index("PUTSCRIPT"), len(order) - 1 - order[::-1].index("LISTSCRIPTS"))

    def test_the_mirror_drops_a_script_that_left_the_server(self):
        directory = os.path.join(self.workdir, "media", "sieve")
        os.makedirs(directory)
        with open(os.path.join(directory, "gone.sieve"), "w", encoding="utf-8") as handle:
            handle.write("keep;\n")
        self.call("sieve_script_put", {"name": "agent-rules", "script": "keep;\n"})
        self.assertNotIn("gone.sieve", self.mirrored())

    def test_an_unwritable_mirror_refuses_the_write(self):
        os.makedirs(os.path.join(self.workdir, "media"), exist_ok=True)
        with open(os.path.join(self.workdir, "media", "sieve"), "w", encoding="utf-8") as handle:
            handle.write("not a directory\n")
        result = self.call("sieve_script_put", {"name": "agent-rules", "script": "keep;\n"})
        self.assertTrue(result["isError"])
        self.assertIn("refusing to write agent-rules", result["content"][0]["text"])
        self.assertFalse(any(command.startswith("PUTSCRIPT") for command in self.server.commands))

    def test_a_failed_post_sync_is_partial_and_the_next_write_repairs_it(self):
        fake = FakeSieveServer(fail_getscript_after=4)
        self.addCleanup(fake.close)
        sidecar = self.start(fake, self.key_file)

        result = self.call(
            "sieve_script_put", {"name": "agent-rules", "script": "keep;\n"}, sidecar=sidecar
        )

        self.assertFalse(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertEqual(payload["mirror"], "stale")
        self.assertEqual(fake.scripts["agent-rules"], "keep;\n")
        (line,) = self.audit()
        self.assertEqual(line["outcome"], "partial")

        fake.fail_getscript_after = None
        repaired = self.call(
            "sieve_script_put", {"name": "main", "script": "keep;\n"}, sidecar=sidecar
        )
        self.assertFalse(repaired["isError"])
        self.assertEqual(self.audit()[-1]["outcome"], "ok")
        with open(
            os.path.join(self.workdir, "media", "sieve", "main.sieve"), encoding="utf-8"
        ) as h:
            self.assertEqual(h.read(), "keep;\n")

    def test_a_failed_pre_sync_read_refuses_the_write(self):
        fake = FakeSieveServer(fail_getscript_after=1)
        self.addCleanup(fake.close)
        sidecar = self.start(fake, self.key_file)

        result = self.call(
            "sieve_script_put", {"name": "agent-rules", "script": "keep;\n"}, sidecar=sidecar
        )

        self.assertTrue(result["isError"])
        self.assertIn("refusing to write agent-rules", result["content"][0]["text"])
        self.assertFalse(any(command.startswith("PUTSCRIPT") for command in fake.commands))
        self.assertEqual(self.audit()[0]["outcome"], "failed")

    def test_a_ready_for_bytes_acknowledgement_is_not_the_result(self):
        fake = FakeSieveServer(prompt_literals=True)
        self.addCleanup(fake.close)
        sidecar = self.start(fake, self.key_file)

        result = self.call(
            "sieve_script_put", {"name": "agent-rules", "script": "keep;\n"}, sidecar=sidecar
        )

        self.assertFalse(result["isError"])
        self.assertEqual(fake.scripts["agent-rules"], "keep;\n")
        self.assertEqual(self.audit()[0]["outcome"], "ok")

    def test_a_refusal_after_the_acknowledgement_is_read(self):
        fake = FakeSieveServer(prompt_literals=True)
        self.addCleanup(fake.close)
        sidecar = self.start(fake, self.key_file)

        result = self.call(
            "sieve_script_put", {"name": "main", "script": "syntax-error;\n"}, sidecar=sidecar
        )

        self.assertTrue(result["isError"])
        self.assertIn("does not compile", result["content"][0]["text"])
        self.assertFalse(any(command.startswith("PUTSCRIPT") for command in fake.commands))

    def test_a_dropped_connection_is_a_tool_error(self):
        fake = ClosingServer()
        self.addCleanup(fake.close)
        sidecar = self.start(fake, self.key_file)
        result = self.call("sieve_script_list", sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("connection closed", result["content"][0]["text"])
