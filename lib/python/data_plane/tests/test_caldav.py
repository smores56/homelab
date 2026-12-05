"""The CalDAV transport against a fake server on loopback.

The fake speaks the same methods and XML Stalwart answers -- PROPFIND for the
principal, home and collections, REPORT for the listing, GET for bytes -- so the
requests the client sends and the objects it parses are what the assertions are
about. Nothing here writes: the collector that will diff etags against a ledger
is a later task, and this suite pins only the read half.
"""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from data_plane.collectors.raw.caldav import CalDAVError, CalendarClient, TruncatedReport

KEY = "test-app-password"
USER = "smores@thundermail.com"
BASE = "/dav/cal/"
PRINCIPAL = "/principals/me/"
HOME = "/dav/cal/smores/"
DAV = "{DAV:}"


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
        etag_propstats: tuple[str, ...] = ("200 OK",),
    ) -> None:
        self.calendars = calendars if calendars is not None else default_calendars()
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

            def log_message(self, *_args) -> None:
                pass

        return Handler

    def route(self, method: str, path: str, body: bytes):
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


@pytest.fixture
def serve():
    servers: list[FakeCalDAV] = []

    def start(**kwargs) -> FakeCalDAV:
        server = FakeCalDAV(**kwargs)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


@pytest.fixture
def key_file(tmp_path: Path) -> str:
    path = tmp_path / "agent-thundermail-app-password"
    path.write_text(KEY + "\n", encoding="utf-8")
    return str(path)


def test_discovery_walks_principal_home_and_collections(serve, key_file):
    fake = serve()
    calendars = CalendarClient(fake.url, USER, key_file).calendars()

    assert calendars == [
        {"href": HOME + "personal/", "displayname": "Personal", "slug": "personal"}
    ]
    assert [(r["method"], r["path"], r["depth"]) for r in fake.requests] == [
        ("PROPFIND", BASE, "0"),
        ("PROPFIND", PRINCIPAL, "0"),
        ("PROPFIND", HOME, "1"),
    ]
    assert "current-user-principal" in fake.requests[0]["body"]
    assert "calendar-home-set" in fake.requests[1]["body"]
    assert "displayname" in fake.requests[2]["body"]
    assert "resourcetype" in fake.requests[2]["body"]


def test_a_bare_configuration_url_resolves_through_the_home_set(serve, key_file):
    fake = serve()
    client = CalendarClient(fake.url, USER, key_file)

    assert client.home() == HOME
    client.calendars()
    collections = [r["path"] for r in fake.requests if r["depth"] == "1"]
    assert collections == [HOME]


def test_a_collection_without_a_display_name_falls_back_to_its_segment(serve, key_file):
    fake = serve(
        calendars={
            HOME + "work/": {"displayname": "", "objects": {}},
            HOME + "personal/": {"displayname": "Personal", "objects": {}},
        }
    )
    calendars = CalendarClient(fake.url, USER, key_file).calendars()

    assert calendars == [
        {"href": HOME + "work/", "displayname": "work", "slug": "work"},
        {"href": HOME + "personal/", "displayname": "Personal", "slug": "personal"},
    ]


def test_listing_returns_href_etag_and_decoded_uid(serve, key_file):
    fake = serve(
        calendars={
            HOME + "personal/": {
                "displayname": "Personal",
                "objects": {
                    "e1.ics": {"etag": '"1"', "body": b"one"},
                    "a%20b.ics": {"etag": '"2"', "body": b"two"},
                },
            }
        }
    )
    listing = CalendarClient(fake.url, USER, key_file).listing(HOME + "personal/")

    assert listing == [
        {"href": HOME + "personal/e1.ics", "etag": '"1"', "uid": "e1"},
        {"href": HOME + "personal/a%20b.ics", "etag": '"2"', "uid": "a b"},
    ]
    report = fake.requests[-1]
    assert (report["method"], report["depth"]) == ("REPORT", "1")
    assert '<c:comp-filter name="VCALENDAR"/>' in report["body"]
    assert "VEVENT" not in report["body"]


def test_get_returns_the_bytes_and_the_etag(serve, key_file):
    body = b"BEGIN:VCALENDAR\r\nUID:e1\r\nEND:VCALENDAR\r\n"
    fake = serve(
        calendars={
            HOME + "personal/": {
                "displayname": "Personal",
                "objects": {"e1.ics": {"etag": '"7"', "body": body}},
            }
        }
    )
    etag, payload = CalendarClient(fake.url, USER, key_file).get(HOME + "personal/e1.ics")

    assert etag == '"7"'
    assert payload == body


def test_a_cross_origin_href_is_refused_before_the_credential_is_sent(serve, key_file):
    elsewhere = serve()
    fake = serve(
        calendars={
            HOME + "personal/": {"displayname": "Personal", "objects": {}},
            elsewhere.url + "smores/personal/": {"displayname": "Elsewhere", "objects": {}},
        }
    )

    with pytest.raises(CalDAVError, match="another origin"):
        CalendarClient(fake.url, USER, key_file).calendars()
    assert elsewhere.requests == []


def test_a_refused_authentication_raises_a_transport_error(serve, key_file):
    fake = serve(refuse_auth=True)

    with pytest.raises(CalDAVError) as refusal:
        CalendarClient(fake.url, USER, key_file).principal()
    assert "401" in str(refusal.value)


def test_a_404_propstat_before_a_200_still_parses(serve, key_file):
    fake = serve(
        calendars={
            HOME + "personal/": {
                "displayname": "Personal",
                "objects": {"e1.ics": {"etag": '"1"', "body": b"one"}},
            }
        },
        etag_propstats=("404 Not Found", "200 OK"),
    )

    listing = CalendarClient(fake.url, USER, key_file).listing(HOME + "personal/")
    assert [resource["etag"] for resource in listing] == ['"1"']


def test_an_etag_only_in_a_refused_propstat_is_an_error(serve, key_file):
    fake = serve(
        calendars={
            HOME + "personal/": {
                "displayname": "Personal",
                "objects": {"e1.ics": {"etag": '"1"', "body": b"one"}},
            }
        },
        etag_propstats=("404 Not Found",),
    )

    with pytest.raises(CalDAVError, match="refused .*etag"):
        CalendarClient(fake.url, USER, key_file).listing(HOME + "personal/")


def test_a_truncated_report_raises_its_own_error(serve, key_file):
    fake = serve(truncate=True)

    with pytest.raises(TruncatedReport) as refusal:
        CalendarClient(fake.url, USER, key_file).listing(HOME + "personal/")
    assert "507" in str(refusal.value)
    assert issubclass(TruncatedReport, CalDAVError)


def test_a_missing_credential_is_a_transport_error(serve, tmp_path):
    fake = serve()
    client = CalendarClient(fake.url, USER, str(tmp_path / "absent"))

    with pytest.raises(CalDAVError, match="credential"):
        client.principal()


def test_the_password_is_read_again_for_each_request(serve, key_file):
    fake = serve()
    client = CalendarClient(fake.url, USER, key_file)

    client.principal()
    Path(key_file).write_text("rotated\n", encoding="utf-8")
    client.principal()

    assert [r["authorization"] for r in fake.requests] == [basic(KEY), basic("rotated")]
