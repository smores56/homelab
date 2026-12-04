"""The CalDAV client: calendars as collections, events as ``.ics`` resources.

Stalwart's CalDAV lives at ``https://mail.thundermail.com/dav/cal/`` and takes
the same app password as mail over HTTP Basic. A calendar is a collection with
a display name; an event is one ``<uid>.ics`` inside it.

The scheduling default (RFC 6638) is not a property of the calendar home: it is
published on the account's scheduling inbox, reached through the principal's
``current-user-principal`` and ``schedule-inbox-URL``. When it cannot be
discovered, the tools refuse a calendar delete rather than guess.

Empty means no object resource at all, not no VEVENT: a VTODO-only calendar is
not empty. The emptiness check and the DELETE are two requests, so an object
that arrives in between is deleted with its calendar; CalDAV has no
compare-and-delete that would close the window.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import re
import urllib.error
import urllib.parse
import urllib.request
from xml.etree import ElementTree

DEFAULT_URL = "https://mail.thundermail.com/dav/cal/"
DEFAULT_USER = "smores@thundermail.com"
DEFAULT_KEY_FILE = "/run/secrets/agent-thundermail-app-password"

DAV = "{DAV:}"
CALDAV = "{urn:ietf:params:xml:ns:caldav}"

PRINCIPAL_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/>'
    "</d:prop></d:propfind>"
)
HOME_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><c:calendar-home-set/></d:prop></d:propfind>"
)
INBOX_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><c:schedule-inbox-URL/></d:prop></d:propfind>"
)
DEFAULT_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><c:schedule-default-calendar-URL/></d:prop></d:propfind>"
)
CALENDARS_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:"><d:prop>'
    "<d:displayname/><d:resourcetype/>"
    "</d:prop></d:propfind>"
)
EVENTS_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><d:getetag/></d:prop>"
    '<c:filter><c:comp-filter name="VCALENDAR">'
    '<c:comp-filter name="VEVENT"/></c:comp-filter></c:filter>'
    "</c:calendar-query>"
)
OBJECTS_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><d:getetag/></d:prop>"
    '<c:filter><c:comp-filter name="VCALENDAR"/></c:filter>'
    "</c:calendar-query>"
)


class CalDAVError(Exception):
    """A provider or transport failure, reported to the client as a tool error."""


def _escape(text):
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def _mkcalendar_body(name):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
        f"<d:set><d:prop><d:displayname>{_escape(name)}</d:displayname>"
        "</d:prop></d:set></c:mkcalendar>"
    )


def _rename_body(name):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<d:propertyupdate xmlns:d="DAV:">'
        f"<d:set><d:prop><d:displayname>{_escape(name)}</d:displayname>"
        "</d:prop></d:set></d:propertyupdate>"
    )


class CalDAV:
    def __init__(self, url=DEFAULT_URL, user=DEFAULT_USER, key_file=DEFAULT_KEY_FILE, timeout=30):
        self.url = url if url.endswith("/") else url + "/"
        self.user = user
        self.key_file = key_file
        self.timeout = timeout
        parsed = urllib.parse.urlsplit(self.url)
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        self.path = parsed.path

    def _password(self):
        try:
            with open(self.key_file, encoding="utf-8") as handle:
                password = handle.read().strip()
        except OSError:
            raise CalDAVError(f"the mail credential is missing at {self.key_file}") from None
        if not password:
            raise CalDAVError(f"the mail credential at {self.key_file} is empty")
        return password

    def request(self, method, href, body=None, headers=None):
        """One DAV request; an href is a path on this server or a full URL."""
        target = href
        if not href.startswith("http"):
            target = self.origin + href
        elif not href.startswith(self.origin + "/"):
            raise CalDAVError(f"refusing to send the credential to another origin: {href}")
        data = None if body is None else body.encode("utf-8")
        request_headers = {
            "Authorization": "Basic "
            + base64.b64encode(f"{self.user}:{self._password()}".encode()).decode("ascii"),
            "Accept": "application/xml, text/calendar",
        }
        if data is not None:
            request_headers["Content-Type"] = "application/xml; charset=utf-8"
        request_headers.update(headers or {})
        request = urllib.request.Request(target, data=data, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            with exc:
                detail = exc.read(200)
            raise CalDAVError(f"{method} {href} -> {exc.code}: {detail!r}") from None
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise CalDAVError(f"{method} {href} failed: {exc}") from None

    def calendars(self):
        home = self.home()
        _status, payload = self.request("PROPFIND", home, CALENDARS_BODY, {"Depth": "1"})
        root = _parse(payload)
        default, discoverable = self.default()
        calendars = []
        for response in root.iter(DAV + "response"):
            href = _collection(_text(response.find(DAV + "href")))
            resource = _prop(response, DAV + "resourcetype")
            if href is None or href == home:
                continue
            if resource is None or resource.find(CALDAV + "calendar") is None:
                continue
            name = _prop_text(response, DAV + "displayname") or href.rstrip("/").rsplit("/", 1)[-1]
            calendars.append(
                {
                    "name": name,
                    "href": href,
                    "protected": default is not None and href == default,
                    "default_known": discoverable,
                }
            )
        return calendars

    def principal(self):
        return self._href_prop(self.path, PRINCIPAL_BODY, DAV + "current-user-principal")

    def home(self):
        """The calendar home: the principal's calendar-home-set, or the configured URL.

        Stalwart's collections live under ``/dav/cal/<account>/``; the bare
        ``/dav/cal/`` answers PROPFIND but is not a home, and MKCALENDAR there
        is a 404. The configured URL is the discovery entry point.
        """
        principal = self.principal()
        discovered = (
            None
            if principal is None
            else self._href_prop(principal, HOME_BODY, CALDAV + "calendar-home-set")
        )
        return discovered or self.url

    def default(self):
        """``(href, discoverable)`` for the scheduling default.

        Discoverable means the principal and its scheduling inbox answered: the
        property being absent then means the account has no default calendar,
        which is different from not being able to tell.
        """
        principal = self.principal()
        if principal is None:
            return None, False
        inbox = self._href_prop(principal, INBOX_BODY, CALDAV + "schedule-inbox-URL")
        if inbox is None:
            return None, False
        return self._href_prop(inbox, DEFAULT_BODY, CALDAV + "schedule-default-calendar-URL"), True

    def _href_prop(self, href, body, tag):
        try:
            _status, payload = self.request("PROPFIND", href, body, {"Depth": "0"})
        except CalDAVError:
            return None
        root = _parse(payload)
        for response in root.iter(DAV + "response"):
            prop = _prop(response, tag)
            href = None if prop is None else prop.find(DAV + "href")
            if href is not None and (href.text or "").strip():
                return _collection(href.text.strip())
        return None

    def events(self, calendar):
        return self._resources(calendar, EVENTS_BODY)

    def object_count(self, calendar):
        return len(self._resources(calendar, OBJECTS_BODY))

    def _resources(self, calendar, body):
        _status, payload = self.request("REPORT", calendar["href"], body, {"Depth": "1"})
        root = _parse(payload)
        resources = []
        for response in root.iter(DAV + "response"):
            href = _text(response.find(DAV + "href"))
            if href is None or not href.endswith(".ics") or href == calendar["href"]:
                continue
            resources.append(
                {
                    "href": href,
                    "etag": _text(_prop(response, DAV + "getetag")),
                    "uid": urllib.parse.unquote(href.rstrip("/").rsplit("/", 1)[-1]).removesuffix(
                        ".ics"
                    ),
                }
            )
        return resources

    def create(self, name):
        self.request("MKCALENDAR", self.home() + _slug(name) + "/", _mkcalendar_body(name))

    def rename(self, calendar, name):
        _status, payload = self.request("PROPPATCH", calendar["href"], _rename_body(name))
        _require_multistatus(payload, f"PROPPATCH {calendar['href']}")

    def delete(self, calendar):
        self.request("DELETE", calendar["href"])

    def event_href(self, calendar, uid):
        return calendar["href"] + urllib.parse.quote(uid, safe="") + ".ics"

    def create_event(self, calendar, uid, ics):
        self.request(
            "PUT",
            self.event_href(calendar, uid),
            ics,
            {"Content-Type": "text/calendar; charset=utf-8", "If-None-Match": "*"},
        )

    def update_event(self, calendar, uid, ics, etag=None):
        self.request(
            "PUT",
            self.event_href(calendar, uid),
            ics,
            {"Content-Type": "text/calendar; charset=utf-8", "If-Match": etag or "*"},
        )

    def delete_event(self, calendar, uid, etag=None):
        headers = {"If-Match": etag} if etag else {}
        self.request("DELETE", self.event_href(calendar, uid), None, headers)


def _slug(name):
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    if cleaned:
        return cleaned
    return "calendar-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]


def _collection(href):
    """A collection path: no origin, one trailing slash."""
    if href is None:
        return None
    path = urllib.parse.urlsplit(href).path if href.startswith("http") else href
    return path if path.endswith("/") else path + "/"


def _parse(payload):
    try:
        return ElementTree.fromstring(payload)
    except ElementTree.ParseError:
        raise CalDAVError("the server answered with XML this client cannot read") from None


def _prop(response, tag):
    """A property from any 2xx propstat: RFC 4918 allows several, in any order."""
    for propstat in response.findall(DAV + "propstat"):
        status = propstat.findtext(DAV + "status") or ""
        if " 2" not in status:
            continue
        prop = propstat.find(DAV + "prop")
        if prop is None:
            continue
        element = prop.find(tag)
        if element is not None:
            return element
    return None


def _prop_text(response, tag):
    return _text(_prop(response, tag))


def _text(element):
    return None if element is None else (element.text or "").strip() or None


def _require_multistatus(payload, what):
    codes = [
        int(match[1])
        for propstat in _parse(payload).iter(DAV + "propstat")
        if (match := re.search(r"\s(\d{3})\s", propstat.findtext(DAV + "status") or ""))
    ]
    failing = [code for code in codes if not 200 <= code < 300]
    if failing:
        raise CalDAVError(f"{what} was refused: {failing}")


__all__ = ["CalDAV", "CalDAVError"]
