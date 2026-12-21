"""A CalDAV server on loopback, for the transport and the pass that reads it.

The fake speaks the methods and XML Fastmail's CalDAV service answers --
PROPFIND for the principal, home and collections, REPORT for the listing, GET
for bytes -- so the requests a client sends and the objects it parses are what a
suite asserts on.
Its calendars are plain dicts a test mutates between passes: change an ``etag``,
drop an object or a whole collection, and the next pass sees exactly that.

The ``serve`` and ``key_file`` fixtures live in ``conftest.py`` beside this, so
every suite in the directory shares one server and one credential.
"""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

KEY = "test-app-password"
USER = "sam.mohr@fastmail.com"
BASE = "/dav/cal/"
PRINCIPAL = "/principals/me/"
HOME = "/dav/cal/smores/"


def basic(password: str) -> str:
    token = base64.b64encode(f"{USER}:{password}".encode()).decode("ascii")
    return f"Basic {token}"


def multistatus(*responses: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
        + "".join(responses)
        + "</d:multistatus>"
    ).encode()


def response(href: str, prop: str, status: str = "200 OK") -> str:
    return (
        f"<d:response><d:href>{href}</d:href>"
        f"<d:propstat><d:prop>{prop}</d:prop>"
        f"<d:status>HTTP/1.1 {status}</d:status></d:propstat></d:response>"
    )


def propstats(href: str, prop: str, statuses: tuple[str, ...]) -> str:
    """One response carrying the same property under several propstats."""
    body = "".join(
        f"<d:propstat><d:prop>{prop}</d:prop><d:status>HTTP/1.1 {status}</d:status></d:propstat>"
        for status in statuses
    )
    return f"<d:response><d:href>{href}</d:href>{body}</d:response>"


class FakeCalDAV:
    """Calendars as collections, objects as ``.ics`` resources."""

    def __init__(
        self,
        calendars: dict[str, dict] | None = None,
        *,
        principal: str = PRINCIPAL,
        home: str = HOME,
        refuse_auth: bool = False,
        truncate: bool = False,
        redirect: str | None = None,
        etag_propstats: tuple[str, ...] = ("200 OK",),
    ) -> None:
        self.calendars = calendars if calendars is not None else default_calendars()
        self.redirect = redirect
        self.principal = principal
        self.home = home
        self.refuse_auth = refuse_auth
        self.truncate = truncate
        self.etag_propstats = etag_propstats
        self.requests: list[dict] = []
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._httpd.daemon_threads = True
        Thread(target=self._httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self._httpd.server_address[1]}{BASE}"

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def gets(self) -> list[dict]:
        """The GETs since the last :meth:`forget`, which is what a body costs."""

        return [request for request in self.requests if request["method"] == "GET"]

    def forget(self) -> None:
        self.requests.clear()

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length else b""
                outer.requests.append(
                    {
                        "method": method,
                        "path": self.path,
                        "depth": self.headers.get("Depth"),
                        "authorization": self.headers.get("Authorization"),
                        "body": body.decode("utf-8"),
                    }
                )
                status, payload, headers = outer.route(method, self.path, body)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if payload:
                    self.wfile.write(payload)

            def do_PROPFIND(self) -> None:
                self._handle("PROPFIND")

            def do_REPORT(self) -> None:
                self._handle("REPORT")

            def do_GET(self) -> None:
                self._handle("GET")

            def log_message(self, format: str, *_args: object) -> None:
                pass

        return Handler

    def route(self, method: str, path: str, body: bytes):
        if self.redirect is not None:
            return 302, b"", {"Location": self.redirect}
        if self.refuse_auth:
            return 401, b"", {}
        if method == "PROPFIND":
            return self._propfind(path, body)
        if method == "REPORT":
            return self._report(path)
        if method == "GET":
            return self._get(path)
        return 405, b"", {}

    def _propfind(self, path: str, body: bytes):
        text = body.decode("utf-8")
        xml = {"Content-Type": "application/xml"}
        if "current-user-principal" in text:
            prop = (
                f"<d:current-user-principal><d:href>{self.principal}</d:href>"
                "</d:current-user-principal>"
            )
            return 207, multistatus(response(path, prop)), xml
        if "calendar-home-set" in text:
            prop = f"<c:calendar-home-set><d:href>{self.home}</d:href></c:calendar-home-set>"
            return 207, multistatus(response(path, prop)), xml
        if path != self.home or "displayname" not in text:
            return 404, b"", {}
        responses = [
            response(
                self.home,
                "<d:displayname>Calendars</d:displayname>"
                "<d:resourcetype><d:collection/></d:resourcetype>",
            )
        ]
        for href, calendar in self.calendars.items():
            responses.append(
                response(
                    href,
                    f"<d:displayname>{calendar['displayname']}</d:displayname>"
                    "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>",
                )
            )
        return 207, multistatus(*responses), xml

    def _report(self, path: str):
        xml = {"Content-Type": "application/xml"}
        if self.truncate:
            return (
                507,
                b"<d:error><d:number-of-matches-within-limits/></d:error>",
                xml,
            )
        calendar = self.calendars.get(path)
        if calendar is None:
            return 404, b"", {}
        responses = [
            propstats(path + name, f"<d:getetag>{obj['etag']}</d:getetag>", self.etag_propstats)
            for name, obj in calendar["objects"].items()
        ]
        return 207, multistatus(*responses), xml

    def _get(self, path: str):
        for href, calendar in self.calendars.items():
            if path.startswith(href):
                obj = calendar["objects"].get(path[len(href) :])
                if obj is not None:
                    return 200, obj["body"], {"ETag": obj["etag"]}
        return 404, b"", {}


def default_calendars() -> dict[str, dict]:
    return {
        HOME + "personal/": {
            "displayname": "Personal",
            "objects": {"e1.ics": {"etag": '"1"', "body": b"BEGIN:VCALENDAR\r\n"}},
        }
    }
