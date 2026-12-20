"""Capability-gated JMAP calendar listing and structured event creation.

Only `Calendar/get` and `CalendarEvent/set` create are issued. Timestamps are
validated as RFC 3339 instants with explicit offsets and normalized to a UTC
JSCalendar event (`start` as a local UTC wall time, `timeZone: Etc/UTC` and an
ISO 8601 `duration`). No raw iCalendar, attendees, scheduling, recurrence,
calendar mutation or event update/delete is accepted.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from .jmap import (
    CALENDAR_CAPABILITY,
    JMAPClient,
    RequestError,
    Session,
    UpstreamError,
    raise_set_errors,
)

CALENDAR_PROPERTIES = (
    "id",
    "name",
    "isDefault",
    "isVisible",
    "isSubscribed",
    "timeZone",
)
EVENT_FIELDS = frozenset({"summary", "start", "end", "description", "location"})
TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$"
)


def _has_control(text: str, allow_multiline: bool = False) -> bool:
    for char in text:
        code = ord(char)
        if allow_multiline and char in "\n\t":
            continue
        if code < 0x20 or 0x7F <= code <= 0x9F or char in "\u2028\u2029":
            return True
    return False


def _reject_raw_ical(text: str) -> None:
    upper = text.upper()
    if "BEGIN:VCALENDAR" in upper or "BEGIN:VEVENT" in upper:
        raise RequestError("raw iCalendar content is not accepted", 400)


def _validate_calendar_id(value: Any) -> str:
    if not isinstance(value, str) or not value or not value.strip():
        raise RequestError("calendar_id must be a non-empty string", 400)
    if value != value.strip():
        raise RequestError("calendar_id must not have surrounding whitespace", 400)
    if _has_control(value):
        raise RequestError("calendar_id contains a control character", 400)
    return value


def _object(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise RequestError("request body must be a JSON object", 400)
    return body


def _check_fields(body: dict[str, Any]) -> None:
    if "ical" in body or "ics" in body:
        raise RequestError("raw iCalendar fields are not accepted", 400)
    unknown = sorted(set(body) - EVENT_FIELDS)
    if unknown:
        raise RequestError(f"unknown request field: {', '.join(unknown)}", 400)


def _text_field(
    body: dict[str, Any],
    key: str,
    *,
    required: bool = False,
    allow_multiline: bool = False,
) -> str | None:
    if key not in body:
        if required:
            raise RequestError(f"{key} is required", 400)
        return None
    value = body[key]
    if not isinstance(value, str) or not value.strip():
        raise RequestError(f"{key} must be a non-empty string", 400)
    if _has_control(value, allow_multiline=allow_multiline):
        raise RequestError(f"{key} contains a control character", 400)
    _reject_raw_ical(value)
    return value


def _parse_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
        raise RequestError(
            f"{field} must be an RFC 3339 timestamp with an explicit offset",
            400,
        )
    normalized = value.replace("t", "T").replace("z", "Z")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        raise RequestError(f"{field} is not a valid date-time", 400) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise RequestError(f"{field} must include an explicit UTC offset", 400)
    return parsed.astimezone(UTC)


def _local_timestamp(value: datetime) -> str:
    base = value.strftime("%Y-%m-%dT%H:%M:%S")
    if value.microsecond:
        fraction = f"{value.microsecond:06d}".rstrip("0")
        return f"{base}.{fraction}"
    return base


def _utc_timestamp(value: datetime) -> str:
    return f"{_local_timestamp(value)}Z"


def _duration(delta: timedelta) -> str:
    total_microseconds = (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    if total_microseconds <= 0:
        raise RequestError("end must be after start", 400)
    seconds, microseconds = divmod(total_microseconds, 1_000_000)
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    date_part = f"{days}D" if days else ""
    time_part = ""
    if hours:
        time_part += f"{hours}H"
    if minutes:
        time_part += f"{minutes}M"
    if seconds or microseconds or (not date_part and not time_part):
        second_text = str(seconds)
        if microseconds:
            second_text += "." + f"{microseconds:06d}".rstrip("0")
        time_part += f"{second_text}S"
    if date_part and time_part:
        return f"P{date_part}T{time_part}"
    if date_part:
        return f"P{date_part}"
    return f"PT{time_part}"


def _session_account(client: JMAPClient, password: str) -> tuple[Session, str]:
    session = client.session(password)
    account = session.primary_account(CALENDAR_CAPABILITY, "calendars")
    return session, account


def _normalize_calendar(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise UpstreamError("Thundermail Calendar/get returned a malformed calendar", 502)
    calendar_id = raw.get("id")
    name = raw.get("name")
    if not isinstance(calendar_id, str) or not calendar_id:
        raise UpstreamError("Thundermail Calendar/get returned a calendar without an id", 502)
    if not isinstance(name, str) or not name:
        raise UpstreamError("Thundermail Calendar/get returned a calendar without a name", 502)
    time_zone = raw.get("timeZone")
    return {
        "id": calendar_id,
        "name": name,
        "isDefault": bool(raw.get("isDefault", False)),
        "isVisible": bool(raw.get("isVisible", True)),
        "isSubscribed": bool(raw.get("isSubscribed", False)),
        "timeZone": time_zone if isinstance(time_zone, str) and time_zone else None,
    }


def list_calendars(client: JMAPClient, password: str) -> list[dict[str, Any]]:
    session, account = _session_account(client, password)
    response = client.call(
        session,
        password,
        CALENDAR_CAPABILITY,
        "Calendar/get",
        {"accountId": account, "properties": list(CALENDAR_PROPERTIES)},
    )
    listed = response.get("list")
    if not isinstance(listed, list):
        raise UpstreamError("Thundermail Calendar/get returned no list", 502)
    return [_normalize_calendar(item) for item in listed]


def create_event(
    client: JMAPClient,
    password: str,
    calendar_id: str,
    body: Any,
) -> dict[str, Any]:
    calendar_id = _validate_calendar_id(calendar_id)
    parsed = _object(body)
    _check_fields(parsed)
    summary = _text_field(parsed, "summary", required=True)
    assert summary is not None
    start = _parse_timestamp(parsed.get("start"), "start")
    end = _parse_timestamp(parsed.get("end"), "end")
    if end <= start:
        raise RequestError("end must be after start", 400)
    description = _text_field(parsed, "description", allow_multiline=True)
    location = _text_field(parsed, "location")
    event: dict[str, Any] = {
        "@type": "Event",
        "calendarIds": {calendar_id: True},
        "title": summary,
        "start": _local_timestamp(start),
        "timeZone": "Etc/UTC",
        "duration": _duration(end - start),
    }
    if description is not None:
        event["description"] = description
    if location is not None:
        event["locations"] = {"1": {"@type": "Location", "name": location}}

    session, account = _session_account(client, password)
    response = client.call(
        session,
        password,
        CALENDAR_CAPABILITY,
        "CalendarEvent/set",
        {
            "accountId": account,
            "create": {"new": event},
            "sendSchedulingMessages": False,
        },
    )
    raise_set_errors(response)
    created = response.get("created")
    entry = created.get("new") if isinstance(created, dict) else None
    if not isinstance(entry, dict):
        raise UpstreamError("Thundermail CalendarEvent/set created no event", 502)
    event_id = entry.get("id")
    if not isinstance(event_id, str) or not event_id:
        raise UpstreamError("Thundermail CalendarEvent/set created an event without an id", 502)
    result: dict[str, Any] = {
        "id": event_id,
        "calendarId": calendar_id,
        "summary": summary,
        "start": _utc_timestamp(start),
        "end": _utc_timestamp(end),
    }
    if description is not None:
        result["description"] = description
    if location is not None:
        result["location"] = location
    return result
