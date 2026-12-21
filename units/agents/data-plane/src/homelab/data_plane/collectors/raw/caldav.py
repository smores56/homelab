"""Read-only CalDAV transport for the Fastmail calendar feed.

Fastmail's CalDAV discovery root is ``https://caldav.fastmail.com/dav/`` and
takes the collectors' app password over HTTP Basic. The client asks the root for
the current user principal, the principal for its calendar home, and the home
for its collections; a calendar is a collection and an event is one
``<uid>.ics`` resource inside it. This module is only the wire: discovery
(principal, home, collections), one ``calendar-query`` listing of etags, and a
``GET`` for an object's bytes.

It deliberately makes no decision about what a feed should contain. An etag is
returned exactly as the server sent it; whether a changed etag means "fetch",
whether a resource missing from a listing means "deleted", and what a page's
metadata carries are the collector's calls (``raw/calendar.py``). Keeping the
transport this narrow is what lets a pass diff etags against a ledger without
re-reading bodies, and it is why this module never writes: absence and
replication logic cannot be expressed in terms of a single response.
"""

from __future__ import annotations

import base64
import http.client
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import cast
from xml.etree import ElementTree

from ...errors import DataPlaneError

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
CALENDARS_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:"><d:prop>'
    "<d:displayname/><d:resourcetype/>"
    "</d:prop></d:propfind>"
)
#: A bare VCALENDAR comp-filter lists every object resource -- events, tasks,
#: and anything else a collection holds -- so a listing cannot silently omit a
#: VTODO-only calendar.
LISTING_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><d:getetag/></d:prop>"
    '<c:filter><c:comp-filter name="VCALENDAR"/></c:filter>'
    "</c:calendar-query>"
)


class CalDAVError(DataPlaneError):
    """A provider or transport failure: an HTTP error, bad XML, or a refusal."""


class TruncatedReport(CalDAVError):
    """The server answered a calendar-query with a matches limit (507).

    A truncated listing is indistinguishable from mass deletion, so it is its
    own error rather than a generic failure the caller might read as "empty".
    """


def _default_port(scheme: str) -> int | None:
    if scheme == "https":
        return 443
    if scheme == "http":
        return 80
    return None


class _RedirectsRefused(urllib.request.HTTPRedirectHandler):
    """Refuse a 3xx instead of re-sending the credential to the redirect target.

    urllib rebuilds a redirected request with the original headers, and the
    same-origin guard only sees hrefs this client names -- never a Location the
    server picks. A provider with nothing to redirect has no reason to answer
    one here, so the refusal is total.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class CalendarClient:
    """One account's CalDAV reads; the credential never leaves its origin."""

    def __init__(self, url: str, user: str, key_file: str, timeout: int = 30) -> None:
        self.url = url if url.endswith("/") else url + "/"
        self.user = user
        self.key_file = key_file
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_RedirectsRefused())
        parts = urllib.parse.urlsplit(self.url)
        self.scheme = parts.scheme.lower()
        self.host = (parts.hostname or "").lower()
        self.port = parts.port or _default_port(self.scheme)
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.path = parts.path or "/"

    def _password(self) -> str:
        # Read on every call: the app password can be rotated under the unit.
        try:
            with open(self.key_file, encoding="utf-8") as handle:
                password = handle.read().strip()
        except OSError:
            raise CalDAVError(f"the mail credential is missing at {self.key_file}") from None
        if not password:
            raise CalDAVError(f"the mail credential at {self.key_file} is empty")
        return password

    def _same_origin(self, parts: urllib.parse.SplitResult) -> bool:
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port or _default_port(scheme)
        return (scheme, host, port) == (self.scheme, self.host, self.port)

    def _strip_origin(self, href: str) -> str:
        """An href's path on this origin; refuse any other origin."""
        parts = urllib.parse.urlsplit(href)
        if parts.scheme or parts.netloc:
            if not self._same_origin(parts):
                raise CalDAVError(f"refusing to send the credential to another origin: {href}")
            path = parts.path or "/"
        else:
            path = href
        return path if path.startswith("/") else "/" + path

    def _collection(self, href: str) -> str:
        """A collection path: no origin, exactly one trailing slash."""
        path = self._strip_origin(href)
        return path if path.endswith("/") else path + "/"

    def _target(self, href: str) -> str:
        parts = urllib.parse.urlsplit(href)
        if parts.scheme or parts.netloc:
            if not self._same_origin(parts):
                raise CalDAVError(f"refusing to send the credential to another origin: {href}")
            return href
        return self.origin + (href if href.startswith("/") else "/" + href)

    def request(
        self,
        method: str,
        href: str,
        body: str | bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """One DAV request; an href is a path on this server or a full URL."""
        target = self._target(href)
        data = body.encode("utf-8") if isinstance(body, str) else body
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
            with self._opener.open(request, timeout=self.timeout) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            code = exc.code
            try:
                detail = exc.read(200)
            finally:
                exc.close()
            if code == 507:
                raise TruncatedReport(f"{method} {href} -> 507: {detail!r}") from None
            raise CalDAVError(f"{method} {href} -> {code}: {detail!r}") from None
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise CalDAVError(f"{method} {href} failed: {exc}") from None

    def _propfind(self, href: str, body: str, *, depth: str) -> ElementTree.Element:
        _status, _headers, payload = self.request("PROPFIND", href, body, {"Depth": depth})
        return _parse(payload)

    def principal(self) -> str | None:
        """The account principal, or None when the server names none."""
        root = self._propfind(self.path, PRINCIPAL_BODY, depth="0")
        href = _href_property(root, DAV + "current-user-principal")
        return None if href is None else self._collection(href)

    def home(self) -> str:
        """The principal's calendar-home-set, or the configured URL.

        The configured URL is the discovery entry point: ``/dav/cal/`` answers
        PROPFIND but is not a home, so a server that cannot name a home set (or
        refuses the principal) falls back to the path the caller supplied.
        """
        try:
            principal = self.principal()
        except CalDAVError:
            return self.url
        if principal is None:
            return self.url
        try:
            root = self._propfind(principal, HOME_BODY, depth="0")
        except CalDAVError:
            return self.url
        href = _href_property(root, CALDAV + "calendar-home-set")
        return self.url if href is None else self._collection(href)

    def calendars(self) -> list[dict[str, str]]:
        """The calendar collections under the home, each with a stable slug."""
        home = self.home()
        root = self._propfind(home, CALENDARS_BODY, depth="1")
        calendars: list[dict[str, str]] = []
        for response in root.iter(DAV + "response"):
            href_text = _text(response.find(DAV + "href"))
            if href_text is None:
                continue
            href = self._collection(href_text)
            if href == home:
                continue
            resource = _property(response, DAV + "resourcetype")[0]
            if resource is None or resource.find(CALDAV + "calendar") is None:
                continue
            displayname = _text(_property(response, DAV + "displayname")[0])
            calendars.append(
                {
                    "href": href,
                    "displayname": displayname or _segment(href),
                    "slug": _segment(href),
                }
            )
        return calendars

    def listing(self, href: str) -> list[dict[str, str]]:
        """Every object resource in a collection: href, etag and decoded uid."""
        collection = self._collection(href)
        _status, _headers, payload = self.request(
            "REPORT", collection, LISTING_BODY, {"Depth": "1"}
        )
        root = _parse(payload)
        resources: list[dict[str, str]] = []
        for response in root.iter(DAV + "response"):
            href_text = _text(response.find(DAV + "href"))
            if href_text is None:
                continue
            path = self._strip_origin(href_text)
            if not path.endswith(".ics"):
                continue
            etag_element, refused = _property(response, DAV + "getetag")
            if etag_element is None:
                reason = "refused" if refused else "returned no"
                raise CalDAVError(f"the server {reason} etag for {path}")
            resources.append(
                {
                    "href": path,
                    "etag": cast(str, _text(etag_element)),
                    "uid": urllib.parse.unquote(_basename(path)).removesuffix(".ics"),
                }
            )
        return resources

    def get(self, href: str) -> tuple[str | None, bytes]:
        """The object's bytes and its ETag, exactly as the server sent them."""
        _status, headers, payload = self.request("GET", href)
        return headers.get("ETag"), payload


def _segment(href: str) -> str:
    """The last path segment of a collection href, which is its stable name."""
    return _basename(urllib.parse.urlsplit(href).path)


def _basename(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


def _parse(payload: bytes) -> ElementTree.Element:
    try:
        return ElementTree.fromstring(payload)
    except ElementTree.ParseError:
        raise CalDAVError("the server answered with XML this client cannot read") from None


def _is_success(status: str | None) -> bool:
    match = re.search(r"\s(\d{3})(?:\s|$)", status or "")
    return match is not None and 200 <= int(match.group(1)) < 300


def _property(response: ElementTree.Element, tag: str) -> tuple[ElementTree.Element | None, bool]:
    """A property and whether it was only seen under a non-2xx propstat.

    RFC 4918 allows several propstats in any order, so every 2xx one is
    searched before a refusal is reported; a 404 before the 200 is normal and
    must not hide the value.
    """
    refused = False
    for propstat in response.findall(DAV + "propstat"):
        prop = propstat.find(DAV + "prop")
        if prop is None:
            continue
        element = prop.find(tag)
        if element is None:
            continue
        if _is_success(propstat.findtext(DAV + "status")):
            return element, False
        refused = True
    return None, refused


def _text(element: ElementTree.Element | None) -> str | None:
    return None if element is None else (element.text or "").strip() or None


def _href_property(root: ElementTree.Element, tag: str) -> str | None:
    """The href inside a property, from the first response that carries it."""
    for response in root.iter(DAV + "response"):
        prop = _property(response, tag)[0]
        if prop is None:
            continue
        href = prop.find(DAV + "href")
        if href is not None:
            text = (href.text or "").strip()
            if text:
                return text
    return None


__all__ = ["CalDAVError", "CalendarClient", "TruncatedReport"]
