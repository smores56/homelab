"""The mail folder tools, driven through the MCP endpoint.

The IMAP connection is a fake with the same surface as ``imaplib``'s: the
commands the tools send and the folders they read are what the assertions are
about. The app password is a file, because that is how the container gets it.
"""

from __future__ import annotations

import imaplib
import json
import os
import tempfile
import unittest
from typing import Any, cast

from homelab.agent_media import server, tools
from homelab.agent_media.immich import Immich
from homelab.agent_media.mail import Mail
from sidecar_fixture import Sidecar

TOOLS = (
    "mail_folder_list",
    "mail_folder_create",
    "mail_folder_rename",
    "mail_folder_delete",
)
KEY = "test-app-password"

INBOX = (r"\HasNoChildren", "INBOX")
SENT = (r"\HasNoChildren \Sent", "Sent")
TRIPS = (r"\HasNoChildren", "Trips")
KEPT = (r"\HasChildren", "Kept")


class FakeImap:
    """The subset of ``imaplib.IMAP4_SSL`` the folder tools use."""

    def __init__(self, folders=(INBOX, SENT, TRIPS, KEPT), messages=None, children=None):
        self.folders = [list(folder) for folder in folders]
        self.messages = messages or {}
        self.children = children or {"Kept": 2}
        self.commands = []
        self.logged_out = False

    def login(self, user, password):
        self.commands.append(("LOGIN", user, password))
        return "OK", [b"logged in"]

    def logout(self):
        self.logged_out = True
        self.commands.append(("LOGOUT",))
        return "BYE", [b""]

    def list(self, directory='""', pattern="*"):
        self.commands.append(("LIST", directory, pattern))
        if pattern == "*":
            return "OK", [_line(flags, name) for flags, name in self.folders]
        prefix = pattern.strip('"').removesuffix("/*")
        hits = [
            _line(r"\HasNoChildren", f"{prefix}/child{index}")
            for index in range(self.children.get(prefix, 0))
        ]
        return "OK", hits or [None]

    def status(self, mailbox, what):
        self.commands.append(("STATUS", mailbox, what))
        name = mailbox.strip('"')
        return "OK", [f'"{name}" (MESSAGES {self.messages.get(name, 0)})'.encode()]

    def create(self, name):
        self.commands.append(("CREATE", name))
        self.folders.append([r"\HasNoChildren", name.strip('"')])
        return "OK", [b"created"]

    def rename(self, old, new):
        self.commands.append(("RENAME", old, new))
        return "OK", [b"renamed"]

    def delete(self, name):
        self.commands.append(("DELETE", name))
        return "OK", [b"deleted"]


def _line(flags, name):
    return f'({flags}) "/" "{name}"'.encode()


class FailingLogin(FakeImap):
    def login(self, user, password):
        raise imaplib.IMAP4.error("authentication failed")


class RefusingImap(FakeImap):
    """A server that answers NO: the folder is not empty on its side."""

    def create(self, name):
        self.commands.append(("CREATE", name))
        return "NO", [b"[CANNOT] Mailbox has children"]

    def delete(self, name):
        self.commands.append(("DELETE", name))
        return "NO", [b"[CANNOT] Mailbox has children"]


class BadImap(FakeImap):
    """A BAD reply: imaplib raises instead of returning it."""

    def create(self, name):
        self.commands.append(("CREATE", name))
        raise imaplib.IMAP4.error("BAD command error")


class AbortImap(FakeImap):
    """A socket that dies mid-session: imaplib raises abort."""

    def list(self, directory='""', pattern="*"):
        self.commands.append(("LIST", directory, pattern))
        raise imaplib.IMAP4.abort("socket error: EOF")


class LiteralImap(FakeImap):
    """A LIST answer whose mailbox name arrives as a literal."""

    def list(self, directory='""', pattern="*"):
        self.commands.append(("LIST", directory, pattern))
        if pattern == "*":
            return "OK", [(b'(\\HasNoChildren) "/" {6}', b"Trips1")]
        return "OK", [None]

    def status(self, mailbox, what):
        self.commands.append(("STATUS", mailbox, what))
        return "OK", [b'"Trips1" (UIDVALIDITY 7)']


class MailToolsTest(unittest.TestCase):
    def setUp(self):
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.workdir = workdir.name
        self.key_file = os.path.join(self.workdir, "agent-thundermail-app-password")
        with open(self.key_file, "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")
        self.imap = FakeImap()
        self.sidecar = self.start(self.imap, self.key_file)

    def start(self, imap, key_file):
        mail = Mail(
            "mail.invalid",
            993,
            "smores@thundermail.com",
            key_file,
            connector=lambda _host, _port: imap,
        )
        clients = tools.Clients(
            immich=Immich("http://127.0.0.1:1", key_file),
            mail=mail,
            sieve=cast(Any, object()),
            mirror=cast(Any, object()),
            caldav=cast(Any, object()),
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

    def test_tools_list_names_the_enabled_folder_tools(self):
        _status, _headers, body = self.sidecar.request(
            "POST",
            "/mcp",
            body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual([tool["name"] for tool in body["result"]["tools"]], list(TOOLS))

    def test_list_names_the_folders_and_which_are_system(self):
        result = self.call("mail_folder_list")
        self.assertFalse(result["isError"])
        listed = json.loads(result["content"][0]["text"])
        self.assertEqual(
            [(folder["name"], folder["system"]) for folder in listed],
            [("INBOX", True), ("Sent", True), ("Trips", False), ("Kept", False)],
        )
        self.assertEqual(self.imap.commands[0], ("LOGIN", "smores@thundermail.com", KEY))
        self.assertTrue(self.imap.logged_out)

    def test_create_sends_the_quoted_mailbox_and_is_audited(self):
        result = self.call("mail_folder_create", {"name": "Trips 2026"})
        self.assertFalse(result["isError"])
        self.assertIn(("CREATE", '"Trips 2026"'), self.imap.commands)
        with open(os.path.join(self.workdir, "media", "audit.jsonl"), encoding="utf-8") as handle:
            line = json.loads(handle.readline())
        self.assertEqual(line["tool"], "mail_folder_create")
        self.assertEqual(line["target"], {"name": "Trips 2026"})

    def test_rename_refuses_a_system_folder(self):
        result = self.call("mail_folder_rename", {"name": "Sent", "new_name": "Outbox"})
        self.assertTrue(result["isError"])
        self.assertIn("system folder", result["content"][0]["text"])
        self.assertNotIn(("RENAME", '"Sent"', '"Outbox"'), self.imap.commands)

    def test_rename_moves_a_regular_folder(self):
        result = self.call("mail_folder_rename", {"name": "Trips", "new_name": "Travel"})
        self.assertFalse(result["isError"])
        self.assertIn(("RENAME", '"Trips"', '"Travel"'), self.imap.commands)

    def test_rename_an_unknown_folder_is_refused(self):
        result = self.call("mail_folder_rename", {"name": "Nope", "new_name": "Travel"})
        self.assertTrue(result["isError"])
        self.assertIn("no such folder", result["content"][0]["text"])
        self.assertFalse(any(command[0] == "RENAME" for command in self.imap.commands))

    def test_delete_refuses_a_non_empty_folder(self):
        self.imap.messages["Kept"] = 3
        result = self.call("mail_folder_delete", {"name": "Kept"})
        self.assertTrue(result["isError"])
        self.assertIn("3 messages remain", result["content"][0]["text"])
        self.assertNotIn(("DELETE", '"Kept"'), self.imap.commands)

    def test_delete_refuses_a_folder_that_still_has_children(self):
        result = self.call("mail_folder_delete", {"name": "Kept"})
        self.assertTrue(result["isError"])
        self.assertIn("2 sub-folders remain", result["content"][0]["text"])
        self.assertNotIn(("DELETE", '"Kept"'), self.imap.commands)

    def test_delete_refuses_inbox(self):
        for name in ("INBOX", "inbox"):
            with self.subTest(name=name):
                result = self.call("mail_folder_delete", {"name": name})
                self.assertTrue(result["isError"])
                self.assertIn("system folder", result["content"][0]["text"])

    def test_delete_removes_an_empty_folder(self):
        result = self.call("mail_folder_delete", {"name": "Trips"})
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"]), {"deleted": "Trips"})
        self.assertIn(("DELETE", '"Trips"'), self.imap.commands)

    def test_a_name_that_is_not_a_mailbox_is_refused(self):
        for name in (" Trips", "Trips\n"):
            with self.subTest(name=name):
                result = self.call("mail_folder_create", {"name": name})
                self.assertTrue(result["isError"])
        self.assertFalse(any(command[0] == "CREATE" for command in self.imap.commands))

    def test_a_missing_credential_is_a_tool_error(self):
        sidecar = self.start(FakeImap(), os.path.join(self.workdir, "absent"))
        result = self.call("mail_folder_list", sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("credential", result["content"][0]["text"])

    def test_a_refused_create_is_a_tool_error_and_a_failed_audit_line(self):
        sidecar = self.start(RefusingImap(), self.key_file)
        result = self.call("mail_folder_create", {"name": "Trips"}, sidecar=sidecar)
        self.assertTrue(result["isError"])
        text = result["content"][0]["text"]
        self.assertIn("CREATE Trips was refused: NO [CANNOT] Mailbox has children", text)
        self.assertNotIn("b'", text)
        with open(os.path.join(self.workdir, "media", "audit.jsonl"), encoding="utf-8") as handle:
            line = json.loads(handle.readline())
        self.assertEqual((line["tool"], line["outcome"]), ("mail_folder_create", "failed"))

    def test_a_bad_reply_is_a_tool_error(self):
        sidecar = self.start(BadImap(), self.key_file)
        result = self.call("mail_folder_create", {"name": "Trips"}, sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("the IMAP session failed: BAD command error", result["content"][0]["text"])

    def test_a_socket_failure_is_a_tool_error(self):
        sidecar = self.start(AbortImap(), self.key_file)
        result = self.call("mail_folder_list", sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("the IMAP session failed: socket error: EOF", result["content"][0]["text"])

    def test_a_non_ascii_name_is_refused(self):
        result = self.call("mail_folder_create", {"name": "Caf\u00e9"})
        self.assertTrue(result["isError"])
        self.assertIn("ASCII", result["content"][0]["text"])
        self.assertFalse(any(command[0] == "CREATE" for command in self.imap.commands))

    def test_a_literal_folder_name_is_read(self):
        sidecar = self.start(LiteralImap(), self.key_file)
        result = self.call("mail_folder_list", sidecar=sidecar)
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"])[0]["name"], "Trips1")

    def test_a_status_answer_without_a_count_is_a_tool_error(self):
        sidecar = self.start(LiteralImap(), self.key_file)
        result = self.call("mail_folder_delete", {"name": "Trips1"}, sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("names no message count", result["content"][0]["text"])

    def test_a_system_name_is_protected_without_a_flag(self):
        imap = FakeImap(folders=[(r"\HasNoChildren", "Archive")])
        sidecar = self.start(imap, self.key_file)
        result = self.call("mail_folder_delete", {"name": "Archive"}, sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("system folder", result["content"][0]["text"])
        self.assertNotIn(("DELETE", '"Archive"'), imap.commands)

    def test_the_session_logs_out_after_a_refusal(self):
        self.call("mail_folder_delete", {"name": "Sent"})
        self.assertTrue(self.imap.logged_out)

    def test_a_login_failure_is_a_tool_error(self):
        sidecar = self.start(FailingLogin(), self.key_file)
        result = self.call("mail_folder_list", sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("authentication failed", result["content"][0]["text"])
