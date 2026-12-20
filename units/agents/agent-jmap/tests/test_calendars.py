"""Capability-gated calendar listing and structured event creation."""

from __future__ import annotations

import json

import pytest
from homelab.agent_jmap.jmap import (
    CALENDAR_CAPABILITY,
    CORE_CAPABILITY,
    FIXED_ORIGIN,
)
from jmap_fixture import FakeTransport, ServerHarness, expected_basic

VALID_EVENT = {
    "summary": "Planning",
    "start": "2026-12-20T15:00:00-05:00",
    "end": "2026-12-20T16:30:00-05:00",
}


def _without_session_calendar_capability() -> FakeTransport:
    transport = FakeTransport()
    del transport.session_payload["capabilities"][CALENDAR_CAPABILITY]
    return transport


def _without_account_calendar_capability() -> FakeTransport:
    transport = FakeTransport()
    del transport.session_payload["accounts"]["acct-1"]["accountCapabilities"][CALENDAR_CAPABILITY]
    return transport


def test_list_calendars_returns_normalized_calendars() -> None:
    with ServerHarness() as harness:
        result = harness.request("GET", "/calendars")
        assert result.status == 200
        assert result.headers["content-type"] == "application/json"
        assert result.body == [
            {
                "id": "cal-work",
                "name": "Work",
                "isDefault": True,
                "isVisible": True,
                "isSubscribed": True,
                "timeZone": "Etc/UTC",
            },
            {
                "id": "cal-private",
                "name": "Private",
                "isDefault": False,
                "isVisible": True,
                "isSubscribed": True,
                "timeZone": None,
            },
        ]
        args, using = harness.transport.api_bodies("Calendar/get")[0]
        assert using == [CORE_CAPABILITY, CALENDAR_CAPABILITY]
        assert args == {
            "accountId": "acct-1",
            "properties": [
                "id",
                "name",
                "isDefault",
                "isVisible",
                "isSubscribed",
                "timeZone",
            ],
        }
        assert harness.transport.calls[0]["url"].startswith(FIXED_ORIGIN + "/")
        assert all(
            call["headers"]["Authorization"] == expected_basic() for call in harness.transport.calls
        )
        assert harness.transport.api_bodies("CalendarEvent/set") == []


@pytest.mark.parametrize(
    "transport_factory",
    [_without_session_calendar_capability, _without_account_calendar_capability],
)
def test_absent_calendar_capability_refuses_both_routes_without_calendar_methods(
    transport_factory,
) -> None:
    transport = transport_factory()
    with ServerHarness(transport) as harness:
        listed = harness.request("GET", "/calendars")
        created = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body={
                "summary": "No capability",
                "start": "2026-01-01T10:00:00Z",
                "end": "2026-01-01T11:00:00Z",
            },
        )
    assert listed.status == 400
    assert listed.body["error"]["code"] == 400
    assert "calendars capability" in listed.body["error"]["message"]
    assert created.status == 400
    assert created.body["error"]["code"] == 400
    assert "calendars capability" in created.body["error"]["message"]
    assert transport.api_bodies("Calendar/get") == []
    assert transport.api_bodies("CalendarEvent/set") == []
    assert transport.events == []


def test_create_event_maps_structured_fields_to_jscalendar_create_only() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body={
                **VALID_EVENT,
                "description": "Line one\nLine two",
                "location": "Room 1",
            },
        )
        assert result.status == 201
        assert result.body == {
            "id": "evt-1",
            "calendarId": "cal-work",
            "summary": "Planning",
            "start": "2026-12-20T20:00:00Z",
            "end": "2026-12-20T21:30:00Z",
            "description": "Line one\nLine two",
            "location": "Room 1",
        }
        args, using = transport.api_bodies("CalendarEvent/set")[0]
        assert using == [CORE_CAPABILITY, CALENDAR_CAPABILITY]
        assert args == {
            "accountId": "acct-1",
            "create": {
                "new": {
                    "@type": "Event",
                    "calendarIds": {"cal-work": True},
                    "title": "Planning",
                    "start": "2026-12-20T20:00:00",
                    "timeZone": "Etc/UTC",
                    "duration": "PT1H30M",
                    "description": "Line one\nLine two",
                    "locations": {"1": {"@type": "Location", "name": "Room 1"}},
                }
            },
            "sendSchedulingMessages": False,
        }
        assert "update" not in args
        assert "destroy" not in args
        assert "participants" not in args["create"]["new"]
        assert "alerts" not in args["create"]["new"]
        assert "recurrenceRule" not in args["create"]["new"]
        assert transport.api_bodies("Calendar/get") == []
        assert len(transport.events) == 1
        assert transport.events[0]["id"] == "evt-1"
        assert transport.events[0]["calendarIds"] == {"cal-work": True}
        assert len(transport.calls) == 2
        assert all(call["headers"]["Authorization"] == expected_basic() for call in transport.calls)


def test_create_event_with_minimal_fields_omits_optional_properties() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request(
            "POST",
            "/calendars/cal-private/events",
            body={
                "summary": "Minimal",
                "start": "2027-01-01T00:30:00+02:00",
                "end": "2027-01-01T02:30:00+02:00",
            },
        )
        assert result.status == 201
        assert result.body == {
            "id": "evt-1",
            "calendarId": "cal-private",
            "summary": "Minimal",
            "start": "2026-12-31T22:30:00Z",
            "end": "2027-01-01T00:30:00Z",
        }
        assert "description" not in result.body
        assert "location" not in result.body
        event = transport.api_bodies("CalendarEvent/set")[0][0]["create"]["new"]
        assert event["calendarIds"] == {"cal-private": True}
        assert event["start"] == "2026-12-31T22:30:00"
        assert event["timeZone"] == "Etc/UTC"
        assert event["duration"] == "PT2H"
        assert "description" not in event
        assert "locations" not in event


@pytest.mark.parametrize(
    ("start", "end", "expected_duration", "expected_local_start"),
    [
        ("2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z", "PT1S", "2026-01-01T00:00:00"),
        ("2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z", "PT1M", "2026-01-01T00:00:00"),
        ("2026-01-01T00:00:00Z", "2026-01-01T01:00:00Z", "PT1H", "2026-01-01T00:00:00"),
        ("2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "P1D", "2026-01-01T00:00:00"),
        (
            "2026-01-01T00:00:00.500+00:00",
            "2026-01-01T00:00:01.250+00:00",
            "PT0.75S",
            "2026-01-01T00:00:00.5",
        ),
    ],
)
def test_event_timestamps_normalize_to_utc_local_start_and_duration(
    start: str, end: str, expected_duration: str, expected_local_start: str
) -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body={"summary": "Timing", "start": start, "end": end},
        )
    assert result.status == 201
    event = transport.api_bodies("CalendarEvent/set")[0][0]["create"]["new"]
    assert event["start"] == expected_local_start
    assert event["timeZone"] == "Etc/UTC"
    assert event["duration"] == expected_duration


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"summary": "Missing times"},
        {"start": "2026-01-01T10:00:00Z", "end": "2026-01-01T11:00:00Z"},
        {"summary": "Missing end", "start": "2026-01-01T10:00:00Z"},
        {"summary": "Missing start", "end": "2026-01-01T11:00:00Z"},
        {"summary": "", "start": "2026-01-01T10:00:00Z", "end": "2026-01-01T11:00:00Z"},
        {"summary": " ", "start": "2026-01-01T10:00:00Z", "end": "2026-01-01T11:00:00Z"},
        {"summary": 4, "start": "2026-01-01T10:00:00Z", "end": "2026-01-01T11:00:00Z"},
        {
            "summary": "bad\x00summary",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
        },
        {
            "summary": "Raw",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "description": 5,
        },
        {
            "summary": "Raw",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "location": "Room\n2",
        },
        {
            "summary": "Raw",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "description": "BEGIN:VCALENDAR\nVERSION:2.0",
        },
        {
            "summary": "BEGIN:VEVENT",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
        },
        {
            "summary": "Unknown",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "attendees": ["a@example.com"],
        },
        {
            "summary": "Unknown",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "participants": {},
        },
        {
            "summary": "Unknown",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "recurrenceRule": {},
        },
        {
            "summary": "Unknown",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "timeZone": "Europe/Berlin",
        },
        {
            "summary": "Unknown",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "calendar_id": "cal-work",
        },
        {
            "summary": "Unknown",
            "start": "2026-01-01T10:00:00Z",
            "end": "2026-01-01T11:00:00Z",
            "extra": True,
        },
    ],
)
def test_create_event_rejects_invalid_structured_fields_before_upstream(
    body: dict[str, object],
) -> None:
    with ServerHarness() as harness:
        result = harness.request("POST", "/calendars/cal-work/events", body=body)
        assert result.status == 400
        assert result.body["error"]["code"] == 400
        assert harness.transport.calls == []


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-01-01T10:00:00",
        "2026-01-01",
        "2026-01-01 10:00:00Z",
        "2026-01-01T10:00:00+0000",
        "2026-01-01T10:00:00+00",
        "2026-01-01T10:00:00.123",
        "2026-01-01T10:00:00 UTC",
        "2026-02-30T10:00:00Z",
        "2026-01-01T25:00:00Z",
        "2026-01-01T10:00:00+25:00",
        "not a timestamp",
        "",
    ],
)
def test_missing_offset_ambiguous_or_invalid_timestamps_are_refused(
    timestamp: str,
) -> None:
    with ServerHarness() as harness:
        start = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body={"summary": "Bad start", "start": timestamp, "end": "2026-01-01T11:00:00Z"},
        )
        end = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body={"summary": "Bad end", "start": "2026-01-01T10:00:00Z", "end": timestamp},
        )
        assert start.status == 400
        assert end.status == 400
        assert harness.transport.calls == []


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-01-01T10:00:00Z", "2026-01-01T10:00:00Z"),
        ("2026-01-01T11:00:00Z", "2026-01-01T10:00:00Z"),
        ("2026-01-01T10:00:00+02:00", "2026-01-01T09:00:00+02:00"),
    ],
)
def test_invalid_time_ranges_are_refused(start: str, end: str) -> None:
    with ServerHarness() as harness:
        result = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body={"summary": "Backwards", "start": start, "end": end},
        )
        assert result.status == 400
        assert "end must be after start" in result.body["error"]["message"]
        assert harness.transport.calls == []


@pytest.mark.parametrize(
    "body",
    [
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n",
        b'{"summary": "x", "ics": "BEGIN:VCALENDAR"}',
        b'{"summary": "x", "ical": "BEGIN:VCALENDAR"}',
        b"not json",
    ],
)
def test_raw_ical_bodies_are_refused_before_upstream(body: bytes) -> None:
    with ServerHarness() as harness:
        result = harness.request(
            "POST",
            "/calendars/cal-work/events",
            body=body,
            headers={"Content-Type": "text/calendar"},
        )
        assert result.status == 400
        assert harness.transport.calls == []


def test_non_object_json_body_is_refused() -> None:
    with ServerHarness() as harness:
        for body in ([], ["summary"], "summary"):
            result = harness.request("POST", "/calendars/cal-work/events", body=body)
            assert result.status == 400
        empty = harness.request("POST", "/calendars/cal-work/events", body=b"")
        assert empty.status == 400
        assert harness.transport.calls == []


@pytest.mark.parametrize("calendar_id", ["%20", "bad%01id", "%09cal"])
def test_invalid_calendar_id_is_refused_before_upstream(calendar_id: str) -> None:
    with ServerHarness() as harness:
        result = harness.request(
            "POST",
            f"/calendars/{calendar_id}/events",
            body=VALID_EVENT,
        )
        assert result.status == 400
        assert harness.transport.calls == []


def test_unknown_calendar_id_provider_refusal_maps_to_4xx() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request(
            "POST",
            "/calendars/missing-calendar/events",
            body=VALID_EVENT,
        )
    assert result.status == 400
    assert result.body["error"]["code"] == 400
    assert (
        "invalidProperties: unknown calendar: missing-calendar" in result.body["error"]["message"]
    )
    assert transport.api_bodies("CalendarEvent/set")[0][0]["create"]["new"]["calendarIds"] == {
        "missing-calendar": True
    }
    assert transport.events == []


def test_provider_forbidden_event_create_maps_to_4xx() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "CalendarEvent/set",
        {
            "accountId": "acct-1",
            "notCreated": {"new": {"type": "forbidden", "description": "read-only calendar"}},
        },
    )
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/calendars/cal-work/events", body=VALID_EVENT)
    assert result.status == 400
    assert "forbidden: read-only calendar" in result.body["error"]["message"]
    assert transport.events == []


def test_malformed_provider_calendar_responses_are_5xx_faults() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "Calendar/get",
        {"accountId": "acct-1", "list": [{"name": "no id"}], "notFound": []},
    )
    with ServerHarness(transport) as harness:
        listed = harness.request("GET", "/calendars")
    assert listed.status == 502
    assert listed.body["error"]["code"] == 502

    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "CalendarEvent/set",
        {"accountId": "acct-1", "created": {"new": {}}},
    )
    with ServerHarness(transport) as harness:
        created = harness.request("POST", "/calendars/cal-work/events", body=VALID_EVENT)
    assert created.status == 502
    assert created.body["error"]["code"] == 502


def test_calendar_mutation_and_event_update_delete_routes_are_absent() -> None:
    with ServerHarness() as harness:
        absent = [
            ("POST", "/calendars"),
            ("PATCH", "/calendars/cal-work"),
            ("DELETE", "/calendars/cal-work"),
            ("POST", "/calendars/cal-work/ical"),
            ("POST", "/calendars/cal-work/import"),
            ("GET", "/calendars/cal-work/events/evt-1"),
            ("PATCH", "/calendars/cal-work/events/evt-1"),
            ("DELETE", "/calendars/cal-work/events/evt-1"),
            ("POST", "/calendars/cal-work/events/evt-1"),
            ("PUT", "/calendars/cal-work/events/evt-1"),
        ]
        for method, path in absent:
            result = harness.request(method, path, body=VALID_EVENT if method != "GET" else None)
            assert result.status in (404, 405), (method, path, result.status)
        for method in ("PUT", "PATCH", "DELETE"):
            result = harness.request(method, "/calendars/cal-work/events")
            assert result.status == 405
            assert result.headers["allow"] == "POST"
        assert harness.transport.calls == []


def test_calendar_source_issues_only_get_and_set_create() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        assert harness.request("GET", "/calendars").status == 200
        assert harness.request("POST", "/calendars/cal-work/events", body=VALID_EVENT).status == 201
    methods = []
    for call in transport.calls:
        if call["method"] == "POST" and call["body"]:
            payload = json.loads(call["body"].decode())
            methods.append(payload["methodCalls"][0][0])
            payload_text = call["body"].decode()
            assert '"update"' not in payload_text
            assert '"destroy"' not in payload_text
            assert "participants" not in payload_text
            assert 'sendSchedulingMessages":true' not in payload_text
    assert methods == ["Calendar/get", "CalendarEvent/set"]
    assert transport.api_bodies("Calendar/get")
    assert all(event["calendarIds"] == {"cal-work": True} for event in transport.events)
