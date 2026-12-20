"""The tool registry and the Immich album tools.

A tool is a name, a JSON Schema and a handler over the client. The registry is
what makes the enabled-tools list load-bearing: a tool that is registered but
not enabled is invisible to ``tools/list`` and refused by ``tools/call``, so a
deployment enables exactly the capability it was reviewed for.

A tool that mutates declares the arguments that name its target, and the
registry writes one audit line per such call. The sink is proved writable
before the handler runs: a sidecar that cannot record a change does not make it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .audit import AuditError
from .caldav import CalDAV, CalDAVError
from .immich import Immich, ImmichError
from .mail import Mail, MailError
from .mirror import Mirror, MirrorError
from .sieve import READ_ONLY_SCRIPTS, WRITABLE_SCRIPTS, Sieve, SieveError


class ToolError(Exception):
    """A bad argument or a refused operation, reported as an MCP tool error."""


class UnknownTool(Exception):
    """A name that is not registered or not enabled."""


@dataclass(frozen=True)
class Clients:
    """The provider clients one registry hands to its tools."""

    immich: Immich
    mail: Mail
    sieve: Sieve
    mirror: Mirror
    caldav: CalDAV


@dataclass(frozen=True)
class ToolResult:
    """A tool's answer, and the audit outcome when it is not a plain success."""

    text: str
    outcome: str = "ok"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[Mapping[str, Any], Clients], str | ToolResult]
    mutates: bool = False
    target: tuple = ()


class Registry:
    def __init__(self, tools, enabled, clients, audit):
        self._tools = {tool.name: tool for tool in tools}
        self._clients = clients
        self._audit = audit
        unknown = sorted(set(enabled) - set(self._tools))
        if unknown:
            raise ValueError(f"enabled tool is not registered: {', '.join(unknown)}")
        unidentified = sorted(tool.name for tool in tools if tool.mutates and not tool.target)
        if unidentified:
            raise ValueError(f"mutating tool declares no target: {', '.join(unidentified)}")
        self.enabled = tuple(name for name in enabled if name in self._tools)

    def listed(self):
        return [
            {
                "name": self._tools[name].name,
                "description": self._tools[name].description,
                "inputSchema": self._tools[name].input_schema,
            }
            for name in self.enabled
        ]

    def call(self, name, arguments):
        if name not in self.enabled:
            raise UnknownTool(name)
        tool = self._tools[name]
        if not tool.mutates:
            result = tool.handler(arguments, self._clients)
            return result.text if isinstance(result, ToolResult) else result
        try:
            sink = self._audit.open()
        except AuditError as exc:
            raise ToolError(str(exc)) from None
        try:
            result = tool.handler(arguments, self._clients)
        except Exception:
            # The mutation did not land; a failed append must not mask why.
            try:
                self._audit.write(sink, tool.name, _target(tool, arguments), "failed")
            except AuditError:
                pass
            raise
        if isinstance(result, ToolResult):
            text, outcome = result.text, result.outcome
        else:
            text, outcome = result, "ok"
        try:
            self._audit.write(sink, tool.name, _target(tool, arguments), outcome)
        except AuditError as exc:
            raise ToolError(f"{exc}; the change was applied, so do not retry") from None
        return text


def _json(value):
    return json.dumps(value)


def _target(tool, arguments):
    """The declared target arguments, bounded: a line names a thing, not a body."""
    target = {}
    for key in tool.target:
        value = arguments.get(key)
        if isinstance(value, str):
            target[key] = value[:200]
        elif isinstance(value, list):
            target[key] = [item for item in value if isinstance(item, str)][:20]
    return target


def _string(arguments, key):
    value = arguments.get(key)
    if not isinstance(value, str) or not value:
        raise ToolError(f"{key} is required and must be a non-empty string")
    return value


def _strings(arguments, key):
    value = arguments.get(key)
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item for item in value)
    ):
        raise ToolError(f"{key} is required and must be a non-empty list of ids")
    return value


def _schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


ALBUM_ID = {"album_id": {"type": "string", "description": "Immich album id."}}
ASSET_IDS = {
    "asset_ids": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Immich asset ids.",
    }
}

ALBUM_TOOLS = (
    Tool(
        "immich_album_list",
        "List the albums in the library.",
        _schema({}),
        lambda _arguments, clients: _json(clients.immich.request("GET", "/api/albums")),
    ),
    Tool(
        "immich_album_create",
        "Create an album.",
        _schema({"name": {"type": "string", "description": "Album name."}}, ("name",)),
        lambda arguments, clients: _json(
            clients.immich.request("POST", "/api/albums", {"albumName": _string(arguments, "name")})
        ),
        mutates=True,
        target=("name",),
    ),
    Tool(
        "immich_album_rename",
        "Rename an album.",
        _schema(
            {**ALBUM_ID, "name": {"type": "string", "description": "New name."}},
            ("album_id", "name"),
        ),
        lambda arguments, clients: _json(
            clients.immich.request(
                "PATCH",
                f"/api/albums/{_string(arguments, 'album_id')}",
                {"albumName": _string(arguments, "name")},
            )
        ),
        mutates=True,
        target=("album_id", "name"),
    ),
    Tool(
        "immich_album_delete",
        "Delete an album. Its assets are kept; only the album goes.",
        _schema(ALBUM_ID, ("album_id",)),
        lambda arguments, clients: _json(
            clients.immich.request("DELETE", f"/api/albums/{_string(arguments, 'album_id')}")
        ),
        mutates=True,
        target=("album_id",),
    ),
    Tool(
        "immich_album_add_asset",
        "Add assets to an album.",
        _schema({**ALBUM_ID, **ASSET_IDS}, ("album_id", "asset_ids")),
        lambda arguments, clients: _json(
            clients.immich.request(
                "PUT",
                f"/api/albums/{_string(arguments, 'album_id')}/assets",
                {"ids": _strings(arguments, "asset_ids")},
            )
        ),
        mutates=True,
        target=("album_id", "asset_ids"),
    ),
    Tool(
        "immich_album_remove_asset",
        "Remove assets from an album. The assets stay in the library.",
        _schema({**ALBUM_ID, **ASSET_IDS}, ("album_id", "asset_ids")),
        lambda arguments, clients: _json(
            clients.immich.request(
                "DELETE",
                f"/api/albums/{_string(arguments, 'album_id')}/assets",
                {"ids": _strings(arguments, "asset_ids")},
            )
        ),
        mutates=True,
        target=("album_id", "asset_ids"),
    ),
    Tool(
        "immich_asset_search",
        "Search the library for assets.",
        _schema({"query": {"type": "string", "description": "Search text."}}, ("query",)),
        lambda arguments, clients: _json(
            clients.immich.request(
                "POST", "/api/search/metadata", {"query": _string(arguments, "query")}
            )
        ),
    ),
)


def _folder_name(arguments, key):
    name = _string(arguments, key)
    if not name.isascii():
        # Mailboxes are modified UTF-7 on the wire; a human name is a later task.
        raise ToolError(f"{key} is not an ASCII mailbox name: {name!r}")
    if name != name.strip() or any(character in name for character in "\r\n\x00"):
        raise ToolError(f"{key} is not a mailbox name: {name!r}")
    return name


def _folder(mail, imap, name):
    for folder in mail.folders(imap):
        if folder["name"].lower() == name.lower():
            return folder
    raise ToolError(f"no such folder: {name}")


def _mail_folder_list(_arguments, clients):
    with clients.mail.session() as imap:
        folders = clients.mail.folders(imap)
    return _json([{key: folder[key] for key in ("name", "flags", "system")} for folder in folders])


def _mail_folder_create(arguments, clients):
    name = _folder_name(arguments, "name")
    with clients.mail.session() as imap:
        clients.mail.create(imap, name)
    return _json({"created": name})


def _mail_folder_rename(arguments, clients):
    name = _folder_name(arguments, "name")
    new_name = _folder_name(arguments, "new_name")
    with clients.mail.session() as imap:
        folder = _folder(clients.mail, imap, name)
        if folder["system"]:
            raise ToolError(f"refusing to rename {folder['name']}: it is a system folder")
        clients.mail.rename(imap, folder["name"], new_name)
    return _json({"renamed": folder["name"], "to": new_name})


def _mail_folder_delete(arguments, clients):
    name = _folder_name(arguments, "name")
    with clients.mail.session() as imap:
        folder = _folder(clients.mail, imap, name)
        canonical = folder["name"]
        if folder["system"]:
            raise ToolError(f"refusing to delete {canonical}: it is a system folder")
        messages = clients.mail.messages(imap, canonical)
        if messages:
            raise ToolError(f"refusing to delete {canonical}: {messages} messages remain")
        children = clients.mail.children(imap, canonical, folder["delimiter"])
        if children:
            raise ToolError(f"refusing to delete {canonical}: {children} sub-folders remain")
        clients.mail.delete(imap, canonical)
    return _json({"deleted": canonical})


FOLDER = {"name": {"type": "string", "description": "Mailbox name."}}

MAIL_TOOLS = (
    Tool(
        "mail_folder_list",
        "List the mail folders and whether each is a system folder.",
        _schema({}),
        _mail_folder_list,
    ),
    Tool(
        "mail_folder_create",
        "Create a mail folder.",
        _schema(FOLDER, ("name",)),
        _mail_folder_create,
        mutates=True,
        target=("name",),
    ),
    Tool(
        "mail_folder_rename",
        "Rename a mail folder. System folders are refused.",
        _schema(
            {**FOLDER, "new_name": {"type": "string", "description": "New mailbox name."}},
            ("name", "new_name"),
        ),
        _mail_folder_rename,
        mutates=True,
        target=("name", "new_name"),
    ),
    Tool(
        "mail_folder_delete",
        "Delete an empty mail folder. System folders and non-empty folders are refused.",
        _schema(FOLDER, ("name",)),
        _mail_folder_delete,
        mutates=True,
        target=("name",),
    ),
)


def _calendar_name(arguments, key):
    name = _string(arguments, key)
    if any(character in name for character in "\r\n\x00"):
        raise ToolError(f"{key} is not a calendar name: {name!r}")
    return name


def _event_uid(arguments, key="uid"):
    uid = _string(arguments, key)
    if any(character in uid for character in "/\\\r\n\x00"):
        raise ToolError(f"{key} is not an event id: {uid!r}")
    return uid


def _calendar(clients, name):
    calendars = clients.caldav.calendars()
    matches = [calendar for calendar in calendars if calendar["name"] == name]
    if not matches:
        raise ToolError(f"no such calendar: {name}")
    if len(matches) > 1:
        raise ToolError(f"more than one calendar is named {name}")
    return matches[0], len(calendars)


def _calendar_list(_arguments, clients):
    return _json(clients.caldav.calendars())


def _calendar_create(arguments, clients):
    name = _calendar_name(arguments, "name")
    clients.caldav.create(name)
    return _json({"created": name})


def _calendar_rename(arguments, clients):
    name = _calendar_name(arguments, "name")
    new_name = _calendar_name(arguments, "new_name")
    calendar, _total = _calendar(clients, name)
    if calendar["protected"]:
        raise ToolError(f"refusing to rename {name}: it is the default calendar")
    clients.caldav.rename(calendar, new_name)
    return _json({"renamed": name, "to": new_name})


def _calendar_delete(arguments, clients):
    name = _calendar_name(arguments, "name")
    calendar, total = _calendar(clients, name)
    if calendar["protected"]:
        raise ToolError(f"refusing to delete {name}: it is the default calendar")
    if not calendar["default_known"]:
        raise ToolError(f"refusing to delete {name}: the default calendar could not be determined")
    if total < 2:
        raise ToolError(f"refusing to delete {name}: it is the only calendar")
    objects = clients.caldav.object_count(calendar)
    if objects:
        raise ToolError(f"refusing to delete {name}: {objects} objects remain")
    clients.caldav.delete(calendar)
    return _json({"deleted": name})


def _calendar_event_list(arguments, clients):
    calendar, _total = _calendar(clients, _calendar_name(arguments, "calendar"))
    return _json(clients.caldav.events(calendar))


def _calendar_event_create(arguments, clients):
    calendar, _total = _calendar(clients, _calendar_name(arguments, "calendar"))
    uid = _event_uid(arguments)
    ics = _ics(arguments)
    clients.caldav.create_event(calendar, uid, ics)
    return _json({"created": uid, "calendar": calendar["name"]})


def _calendar_event_update(arguments, clients):
    calendar, _total = _calendar(clients, _calendar_name(arguments, "calendar"))
    uid = _event_uid(arguments)
    ics = _ics(arguments)
    clients.caldav.update_event(calendar, uid, ics, etag=_etag(arguments))
    return _json({"updated": uid, "calendar": calendar["name"]})


def _calendar_event_delete(arguments, clients):
    calendar, _total = _calendar(clients, _calendar_name(arguments, "calendar"))
    uid = _event_uid(arguments)
    clients.caldav.delete_event(calendar, uid, etag=_etag(arguments))
    return _json({"deleted": uid, "calendar": calendar["name"]})


def _ics(arguments):
    ics = arguments.get("ics")
    if not isinstance(ics, str) or not ics.strip():
        raise ToolError("ics is required and must be a non-empty iCalendar body")
    return ics


def _etag(arguments):
    etag = arguments.get("etag")
    if etag is None:
        return None
    if not isinstance(etag, str) or not etag:
        raise ToolError("etag must be a non-empty string when given")
    return etag


CALENDAR = {"calendar": {"type": "string", "description": "Calendar display name."}}
EVENT_UID = {"uid": {"type": "string", "description": "Event uid, without .ics."}}
ETAG = {"etag": {"type": "string", "description": "The event's ETag, to refuse a stale write."}}
ICS = {"ics": {"type": "string", "description": "A complete iCalendar (VCALENDAR) body."}}

CALDAV_TOOLS = (
    Tool(
        "calendar_list",
        "List the calendars and which one is the default.",
        _schema({}),
        _calendar_list,
    ),
    Tool(
        "calendar_create",
        "Create a calendar.",
        _schema({"name": {"type": "string", "description": "Calendar name."}}, ("name",)),
        _calendar_create,
        mutates=True,
        target=("name",),
    ),
    Tool(
        "calendar_rename",
        "Rename a calendar. The default calendar is refused.",
        _schema(
            {
                "name": {"type": "string", "description": "Calendar name."},
                "new_name": {"type": "string", "description": "New calendar name."},
            },
            ("name", "new_name"),
        ),
        _calendar_rename,
        mutates=True,
        target=("name", "new_name"),
    ),
    Tool(
        "calendar_delete",
        "Delete an empty calendar. The default calendar and a non-empty one are refused.",
        _schema({"name": {"type": "string", "description": "Calendar name."}}, ("name",)),
        _calendar_delete,
        mutates=True,
        target=("name",),
    ),
    Tool(
        "calendar_event_list",
        "List the events of a calendar as hrefs, uids and ETags.",
        _schema(CALENDAR, ("calendar",)),
        _calendar_event_list,
    ),
    Tool(
        "calendar_event_create",
        "Create an event from an iCalendar body.",
        _schema({**CALENDAR, **EVENT_UID, **ICS}, ("calendar", "uid", "ics")),
        _calendar_event_create,
        mutates=True,
        target=("calendar", "uid"),
    ),
    Tool(
        "calendar_event_update",
        "Replace an event, optionally only if its ETag still matches.",
        _schema({**CALENDAR, **EVENT_UID, **ICS, **ETAG}, ("calendar", "uid", "ics")),
        _calendar_event_update,
        mutates=True,
        target=("calendar", "uid"),
    ),
    Tool(
        "calendar_event_delete",
        "Delete an event, optionally only if its ETag still matches.",
        _schema({**CALENDAR, **EVENT_UID, **ETAG}, ("calendar", "uid")),
        _calendar_event_delete,
        mutates=True,
        target=("calendar", "uid"),
    ),
)


def _script_name(arguments, key):
    name = _string(arguments, key)
    if not name.isascii() or any(character in name for character in "\r\n\x00"):
        raise ToolError(f"{key} is not a script name: {name!r}")
    return name


def _agent_writable(name):
    if name in WRITABLE_SCRIPTS:
        return
    if name in READ_ONLY_SCRIPTS:
        raise ToolError(f"refusing to write {name}: it is read-only for the agent")
    raise ToolError(
        f"refusing to write {name}: the agent writes only {', '.join(WRITABLE_SCRIPTS)}"
    )


def _sieve_script_list(_arguments, clients):
    with clients.sieve.session() as session:
        return _json(session.listscripts())


def _sieve_script_get(arguments, clients):
    name = _script_name(arguments, "name")
    with clients.sieve.session() as session:
        return _json({"name": name, "script": session.getscript(name)})


def _sieve_script_put(arguments, clients):
    name = _script_name(arguments, "name")
    _agent_writable(name)
    script = arguments.get("script")
    if not isinstance(script, str):
        raise ToolError("script is required and must be a string")
    if not script.strip():
        raise ToolError("script must not be empty: an empty upload would erase the script")
    with clients.sieve.session() as session:
        try:
            clients.mirror.sync(session)
        except MirrorError as exc:
            raise ToolError(f"refusing to write {name}: {exc}") from None
        session.checkscript(script)
        session.putscript(name, script)
        try:
            clients.mirror.sync(session)
        except MirrorError as exc:
            # The script is uploaded; the mirror is repaired by the next mutation.
            return ToolResult(
                _json(
                    {
                        "written": name,
                        "bytes": len(script.encode("utf-8")),
                        "mirror": "stale",
                        "reason": str(exc),
                    }
                ),
                "partial",
            )
    return _json({"written": name, "bytes": len(script.encode("utf-8"))})


SCRIPT_NAME = {"name": {"type": "string", "description": "Sieve script name."}}

SIEVE_TOOLS = (
    Tool(
        "sieve_script_list",
        "List the Sieve scripts and which one is active.",
        _schema({}),
        _sieve_script_list,
    ),
    Tool(
        "sieve_script_get",
        "Read one Sieve script.",
        _schema(SCRIPT_NAME, ("name",)),
        _sieve_script_get,
    ),
    Tool(
        "sieve_script_put",
        "Compile and upload a Sieve script. Only main and agent-rules are writable; "
        "main is expected to keep the includes of managed, human-rules and agent-rules.",
        _schema(
            {
                **SCRIPT_NAME,
                "script": {"type": "string", "description": "Sieve source."},
            },
            ("name", "script"),
        ),
        _sieve_script_put,
        mutates=True,
        target=("name",),
    ),
)


ALL_TOOLS = ALBUM_TOOLS + MAIL_TOOLS + SIEVE_TOOLS + CALDAV_TOOLS


def build_registry(enabled, clients, audit):
    return Registry(ALL_TOOLS, enabled, clients, audit)


__all__ = [
    "ALBUM_TOOLS",
    "ALL_TOOLS",
    "CALDAV_TOOLS",
    "CalDAVError",
    "Clients",
    "ImmichError",
    "MAIL_TOOLS",
    "MailError",
    "SIEVE_TOOLS",
    "SieveError",
    "ToolResult",
    "Registry",
    "Tool",
    "ToolError",
    "UnknownTool",
    "build_registry",
]
