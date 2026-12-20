"""The calendar tools, driven through the MCP endpoint.

The CalDAV server is a fake on loopback speaking the same methods and XML the
sidecar sends, including the principal/inbox chain that publishes the default
calendar, so the request a tool makes and the state it leaves behind are what
the assertions are about.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any, cast
from xml.etree import ElementTree

from homelab.agent_media import server, tools
from homelab.agent_media.caldav import CalDAV
from homelab.agent_media.immich import Immich
from sidecar_fixture import Sidecar

TOOLS = (
    "calendar_list",
    "calendar_create",
    "calendar_rename",
    "calendar_delete",
    "calendar_event_list",
    "calendar_event_create",
    "calendar_event_update",
    "calendar_event_delete",
)
KEY = "test-app-password"
BASE = "/dav/cal/"
HOME = "/dav/cal/smores/"
PRINCIPAL = "/principals/me/"
INBOX = "/dav/cal/inbox/"
DAV = "{DAV:}"
CAL = "{urn:ietf:params:xml:ns:caldav}"


def slug(name):
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    return cleaned or "calendar"


def _multistatus(*responses):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
        + "".join(responses)
        + "</d:multistatus>"
    ).encode()


def _calendar(href, name, default=False):
    prop = (
        f"<d:displayname>{name}</d:displayname>"
        "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
    )
    if default:
        prop += (
            f"<c:schedule-default-calendar-URL><d:href>{href}</d:href>"
            "</c:schedule-default-calendar-URL>"
        )
    return (
        f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>{prop}</d:prop>"
        "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
    )


class FakeCalDAV:
    """Calendars as collections, objects as .ics resources."""

    def __init__(
        self,
        calendars=None,
        default="/dav/cal/smores/personal/",
        refuse_proppatch=False,
        no_inbox=False,
    ):
        self.calendars = {"Personal": {}} if calendars is None else calendars
        self.default = default
        self.refuse_proppatch = refuse_proppatch
        self.no_inbox = no_inbox
        self.requests = []
        self.etags = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self, method):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length else b""
                headers = dict(self.headers)
                outer.requests.append(
                    {
                        "method": method,
                        "path": self.path,
                        "depth": headers.get("Depth"),
                        "if_match": headers.get("If-Match"),
                        "if_none_match": headers.get("If-None-Match"),
                        "body": body.decode(),
                    }
                )
                status, payload = outer.route(method, self.path, body, headers)
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                if payload:
                    self.send_header("Content-Type", "application/xml")
                self.end_headers()
                if payload:
                    self.wfile.write(payload)

            def do_PROPFIND(self):
                self._handle("PROPFIND")

            def do_MKCALENDAR(self):
                self._handle("MKCALENDAR")

            def do_PROPPATCH(self):
                self._handle("PROPPATCH")

            def do_REPORT(self):
                self._handle("REPORT")

            def do_PUT(self):
                self._handle("PUT")

            def do_DELETE(self):
                self._handle("DELETE")

            def log_message(self, format: str, *_args: object) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}{BASE}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def href(self, name):
        return f"{HOME}{slug(name)}/"

    def route(self, method, path, body, headers):
        if method == "PROPFIND":
            return self.propfind(path, body)
        if method == "MKCALENDAR":
            name = _displayname(body)
            if path != self.href(name) or name in self.calendars:
                return 403, b""
            self.calendars[name] = {}
            return 201, b""
        if method == "PROPPATCH":
            name = self.name_at(path)
            if name is None:
                return 404, b""
            status = "403 Forbidden" if self.refuse_proppatch else "200 OK"
            self.calendars[_displayname(body)] = self.calendars.pop(name)
            return 207, _multistatus(
                f"<d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                f"<d:displayname/></d:prop><d:status>HTTP/1.1 {status}</d:status>"
                "</d:propstat></d:response>"
            )
        if method == "REPORT":
            name = self.name_at(path)
            if name is None:
                return 404, b""
            events_only = "VEVENT" in body.decode()
            responses = [
                (
                    f"<d:response><d:href>{self.href(name)}{uid}.ics</d:href>"
                    f"<d:propstat><d:prop><d:getetag>{etag}</d:getetag></d:prop>"
                    "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
                )
                for uid, (etag, ics) in self.calendars[name].items()
                if not events_only or "BEGIN:VEVENT" in ics
            ]
            return 207, _multistatus(*responses)
        if method == "PUT":
            name, uid = self.event_at(path)
            if name is None:
                return 409, b""
            events = self.calendars[name]
            condition = headers.get("If-Match")
            if headers.get("If-None-Match") == "*" and uid in events:
                return 412, b""
            if condition == "*" and uid not in events:
                return 412, b""
            if condition and condition != "*" and events.get(uid, (None,))[0] != condition:
                return 412, b""
            self.etags += 1
            events[uid] = (f'"{self.etags}"', body.decode())
            return 201, b""
        if method == "DELETE":
            name = self.name_at(path)
            if name is not None:
                self.calendars.pop(name)
                return 204, b""
            name, uid = self.event_at(path)
            if name is None:
                return 404, b""
            if (
                headers.get("If-Match")
                and self.calendars[name].get(uid, (None,))[0] != headers["If-Match"]
            ):
                return 412, b""
            self.calendars[name].pop(uid, None)
            return 204, b""
        return 405, b""

    def propfind(self, path, body):
        text = body.decode()
        if "current-user-principal" in text:
            return 207, _multistatus(
                f"<d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                f"<d:current-user-principal><d:href>{PRINCIPAL}</d:href>"
                "</d:current-user-principal></d:prop><d:status>HTTP/1.1 200 OK</d:status>"
                "</d:propstat></d:response>"
            )
        if "calendar-home-set" in text and "schedule-inbox-URL" not in text:
            return 207, _multistatus(
                f"<d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                f"<c:calendar-home-set><d:href>{HOME}</d:href></c:calendar-home-set>"
                "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
            )
        if "schedule-inbox-URL" in text:
            inbox = (
                ""
                if self.no_inbox
                else f"<c:schedule-inbox-URL><d:href>{INBOX}</d:href></c:schedule-inbox-URL>"
            )
            return 207, _multistatus(
                f"<d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                f"{inbox}"
                f"<c:calendar-home-set><d:href>{HOME}</d:href></c:calendar-home-set>"
                "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
            )
        if "schedule-default-calendar-URL" in text:
            if self.default is None:
                return 207, _multistatus(
                    f"<d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                    "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
                )
            return 207, _multistatus(
                f"<d:response><d:href>{path}</d:href><d:propstat><d:prop>"
                f"<c:schedule-default-calendar-URL><d:href>{self.default}</d:href>"
                "</c:schedule-default-calendar-URL></d:prop>"
                "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
            )
        if path != HOME or "displayname" not in text:
            return 404, b""
        responses = [_calendar(HOME, "Calendars")]
        responses += [
            _calendar(self.href(name), name, default=self.href(name) == self.default)
            for name in self.calendars
        ]
        return 207, _multistatus(*responses)

    def name_at(self, path):
        for name in self.calendars:
            if self.href(name) == path:
                return name
        return None

    def event_at(self, path):
        for name in self.calendars:
            prefix = self.href(name)
            if path.startswith(prefix):
                return name, path[len(prefix) :].removesuffix(".ics")
        return None, None


class EmptyCalDAV(FakeCalDAV):
    """A server that promises more body than it sends."""

    def route(self, method, path, body, headers):
        return 207, b""


def _displayname(body):
    root = ElementTree.fromstring(body)
    element = root.find(f".//{DAV}displayname")
    return None if element is None else element.text


class CalendarToolsTest(unittest.TestCase):
    def setUp(self):
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.workdir = workdir.name
        self.key_file = os.path.join(self.workdir, "agent-thundermail-app-password")
        with open(self.key_file, "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")
        self.fake = FakeCalDAV()
        self.addCleanup(self.fake.close)
        self.sidecar = self.start(self.fake, self.key_file)

    def start(self, fake, key_file):
        clients = tools.Clients(
            immich=Immich("http://127.0.0.1:1", key_file),
            mail=cast(Any, object()),
            sieve=cast(Any, object()),
            mirror=cast(Any, object()),
            caldav=CalDAV(fake.url, "smores@thundermail.com", key_file),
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

    def test_list_names_the_calendars_and_the_default(self):
        self.fake.calendars["Work"] = {}
        result = self.call("calendar_list")
        self.assertFalse(result["isError"])
        self.assertEqual(
            json.loads(result["content"][0]["text"]),
            [
                {
                    "name": "Personal",
                    "href": "/dav/cal/smores/personal/",
                    "protected": True,
                    "default_known": True,
                },
                {
                    "name": "Work",
                    "href": "/dav/cal/smores/work/",
                    "protected": False,
                    "default_known": True,
                },
            ],
        )

    def test_create_a_calendar_at_its_own_path(self):
        result = self.call("calendar_create", {"name": "Trips 2026"})
        self.assertFalse(result["isError"])
        self.assertIn("Trips 2026", self.fake.calendars)
        self.assertEqual(self.fake.requests[-1]["method"], "MKCALENDAR")
        self.assertEqual(self.fake.requests[-1]["path"], "/dav/cal/smores/trips-2026/")

    def test_rename_a_calendar(self):
        result = self.call("calendar_rename", {"name": "Personal", "new_name": "Home"})
        self.assertTrue(result["isError"])
        self.assertIn("default calendar", result["content"][0]["text"])
        self.fake.default = None
        result = self.call("calendar_rename", {"name": "Personal", "new_name": "Home"})
        self.assertFalse(result["isError"])
        self.assertIn("Home", self.fake.calendars)

    def test_a_refused_proppatch_is_an_error(self):
        self.fake.calendars["Work"] = {}
        self.fake.refuse_proppatch = True
        result = self.call("calendar_rename", {"name": "Work", "new_name": "Home"})
        self.assertTrue(result["isError"])
        self.assertIn("403", result["content"][0]["text"])

    def test_a_non_empty_calendar_is_not_deleted(self):
        self.fake.calendars["Work"] = {"e1": ('"1"', "BEGIN:VEVENT")}
        result = self.call("calendar_delete", {"name": "Work"})
        self.assertTrue(result["isError"])
        self.assertIn("1 objects remain", result["content"][0]["text"])

    def test_a_calendar_with_only_a_task_is_not_deleted(self):
        self.fake.calendars["Work"] = {"t1": ('"1"', "BEGIN:VTODO")}
        result = self.call("calendar_delete", {"name": "Work"})
        self.assertTrue(result["isError"])
        self.assertIn("1 objects remain", result["content"][0]["text"])

    def test_the_default_calendar_is_not_deleted(self):
        self.fake.calendars["Work"] = {}
        result = self.call("calendar_delete", {"name": "Personal"})
        self.assertTrue(result["isError"])
        self.assertIn("default calendar", result["content"][0]["text"])

    def test_an_undiscoverable_default_refuses_the_delete(self):
        sidecar = self.start(FakeCalDAV(no_inbox=True), self.key_file)
        result = self.call("calendar_delete", {"name": "Personal"}, sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("could not be determined", result["content"][0]["text"])

    def test_no_default_configured_still_allows_an_empty_delete(self):
        self.fake.calendars["Work"] = {}
        self.fake.default = None
        result = self.call("calendar_delete", {"name": "Work"})
        self.assertFalse(result["isError"])
        self.assertNotIn("Work", self.fake.calendars)

    def test_the_only_calendar_is_not_deleted(self):
        self.fake.default = "/dav/cal/smores/elsewhere/"
        result = self.call("calendar_delete", {"name": "Personal"})
        self.assertTrue(result["isError"])
        self.assertIn("only calendar", result["content"][0]["text"])

    def test_an_empty_calendar_is_deleted(self):
        self.fake.calendars["Work"] = {}
        result = self.call("calendar_delete", {"name": "Work"})
        self.assertFalse(result["isError"])
        self.assertNotIn("Work", self.fake.calendars)

    def test_events_round_trip(self):
        created = self.call(
            "calendar_event_create",
            {"calendar": "Personal", "uid": "e1", "ics": "BEGIN:VEVENT\nEND:VEVENT\n"},
        )
        self.assertFalse(created["isError"])
        self.assertEqual(self.fake.requests[-1]["if_none_match"], "*")

        listed = self.call("calendar_event_list", {"calendar": "Personal"})
        events = json.loads(listed["content"][0]["text"])
        self.assertEqual([event["uid"] for event in events], ["e1"])
        self.assertEqual(events[0]["etag"], '"1"')

        updated = self.call(
            "calendar_event_update",
            {
                "calendar": "Personal",
                "uid": "e1",
                "ics": "BEGIN:VEVENT\nEND:VEVENT\n",
                "etag": '"1"',
            },
        )
        self.assertFalse(updated["isError"])
        self.assertEqual(self.fake.requests[-1]["if_match"], '"1"')

        deleted = self.call(
            "calendar_event_delete", {"calendar": "Personal", "uid": "e1", "etag": '"2"'}
        )
        self.assertFalse(deleted["isError"])
        self.assertEqual(self.fake.calendars["Personal"], {})

    def test_an_update_without_an_etag_requires_the_event_to_exist(self):
        result = self.call(
            "calendar_event_update",
            {"calendar": "Personal", "uid": "e1", "ics": "BEGIN:VEVENT"},
        )
        self.assertTrue(result["isError"])
        self.assertEqual(self.fake.requests[-1]["if_match"], "*")
        self.assertIn("412", result["content"][0]["text"])

    def test_a_stale_etag_is_refused(self):
        self.fake.calendars["Personal"]["e1"] = ('"7"', "BEGIN:VEVENT")
        result = self.call(
            "calendar_event_delete", {"calendar": "Personal", "uid": "e1", "etag": '"1"'}
        )
        self.assertTrue(result["isError"])
        self.assertIn("412", result["content"][0]["text"])
        self.assertIn("e1", self.fake.calendars["Personal"])

    def test_an_event_uid_that_is_a_path_is_refused(self):
        for uid in ("../e1", "a/b", "x\\y"):
            with self.subTest(uid=uid):
                result = self.call(
                    "calendar_event_create",
                    {"calendar": "Personal", "uid": uid, "ics": "BEGIN:VEVENT"},
                )
                self.assertTrue(result["isError"])
                self.assertIn("not an event id", result["content"][0]["text"])

    def test_malformed_xml_is_a_tool_error(self):
        fake = EmptyCalDAV()
        self.addCleanup(fake.close)
        result = self.call("calendar_list", sidecar=self.start(fake, self.key_file))
        self.assertTrue(result["isError"])
        self.assertIn("XML", result["content"][0]["text"])

    def test_a_missing_credential_is_a_tool_error(self):
        sidecar = self.start(self.fake, os.path.join(self.workdir, "absent"))
        result = self.call("calendar_list", sidecar=sidecar)
        self.assertTrue(result["isError"])
        self.assertIn("credential", result["content"][0]["text"])

    def test_a_write_is_audited_with_the_calendar_and_uid(self):
        self.call(
            "calendar_event_create",
            {"calendar": "Personal", "uid": "e1", "ics": "BEGIN:VEVENT"},
        )
        with open(os.path.join(self.workdir, "media", "audit.jsonl"), encoding="utf-8") as handle:
            line = json.loads(handle.readline())
        self.assertEqual(line["tool"], "calendar_event_create")
        self.assertEqual(line["target"], {"calendar": "Personal", "uid": "e1"})
        self.assertEqual(line["outcome"], "ok")
