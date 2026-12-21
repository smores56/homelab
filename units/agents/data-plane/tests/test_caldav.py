"""The CalDAV transport against a fake server on loopback.

The fake speaks the same methods and XML Fastmail's CalDAV service answers --
PROPFIND for the principal, home and collections, REPORT for the listing, GET
for bytes -- so the requests the client sends and the objects it parses are what
the assertions are about. Nothing here writes: the collector that will diff etags against a ledger
is a later task, and this suite pins only the read half.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from caldav_fake import BASE, HOME, KEY, PRINCIPAL, USER, basic
from homelab.data_plane.collectors.raw.caldav import CalDAVError, CalendarClient, TruncatedReport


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


def test_a_redirect_to_another_origin_is_refused(serve, key_file):
    """A 3xx must not move the credential to a host the guard never saw.

    urllib's default redirect handler rebuilds the request with the same
    Authorization header, so a compromised or misconfigured provider could
    collect the app password from any origin it names.
    """

    target = serve()
    fake = serve(redirect=target.url + "elsewhere/")

    with pytest.raises(CalDAVError, match="302"):
        CalendarClient(fake.url, USER, key_file).get(HOME + "personal/x.ics")
    assert target.requests == []
