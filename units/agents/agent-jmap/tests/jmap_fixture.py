"""Fake pinned-origin JMAP provider and loopback server harness.

The fake speaks the JMAP wire shape the adapter expects: fixed-origin session
discovery, batched API method calls, upload/download blobs and RFC 9661 Sieve
methods. Every request is recorded so tests can assert the exact Authorization
header, URL, using list and method arguments the shipped client sent. No test
here opens a real network connection to Thundermail or needs a credential.
"""

from __future__ import annotations

import base64
import copy
import http.client
import json
import socket
import threading
import urllib.parse
from dataclasses import dataclass
from typing import Any

from homelab.agent_jmap import server
from homelab.agent_jmap.jmap import (
    ACCOUNT,
    BLOB_CAPABILITY,
    CALENDAR_CAPABILITY,
    CORE_CAPABILITY,
    FALLBACK_SESSION_PATH,
    FIXED_ORIGIN,
    MAIL_CAPABILITY,
    SESSION_PATH,
    SIEVE_CAPABILITY,
    JMAPClient,
)

PASSWORD = "test-app-password"
OMIT = object()


def expected_basic(password: str = PASSWORD) -> str:
    token = base64.b64encode(f"{ACCOUNT}:{password}".encode()).decode("ascii")
    return f"Basic {token}"


def default_session_payload() -> dict[str, Any]:
    capabilities = [
        CORE_CAPABILITY,
        MAIL_CAPABILITY,
        SIEVE_CAPABILITY,
        BLOB_CAPABILITY,
        CALENDAR_CAPABILITY,
    ]
    return {
        "capabilities": {name: {"maxSizeUpload": 1000000} for name in capabilities},
        "accounts": {
            "acct-1": {
                "name": ACCOUNT,
                "isPersonal": True,
                "isReadOnly": False,
                "accountCapabilities": {name: {} for name in capabilities},
            }
        },
        "primaryAccounts": {name: "acct-1" for name in capabilities},
        "apiUrl": "https://mail.thundermail.com/jmap/api/",
        "uploadUrl": "https://mail.thundermail.com/jmap/upload/{accountId}/",
        "downloadUrl": (
            "https://mail.thundermail.com/jmap/download/{accountId}/{blobId}/{name}"
            "?type={type}&accept={accept}"
        ),
        "username": ACCOUNT,
        "state": "session-state",
    }


def default_folders() -> list[dict[str, Any]]:
    return [
        {
            "id": "f-inbox",
            "name": "Inbox",
            "role": "inbox",
            "parentId": None,
            "isSubscribed": True,
            "totalEmails": 4,
            "unreadEmails": 1,
        },
        {
            "id": "f-archive",
            "name": "Archive",
            "role": "archive",
            "parentId": None,
            "isSubscribed": True,
            "totalEmails": 0,
            "unreadEmails": 0,
        },
        {
            "id": "f-projects",
            "name": "Projects",
            "role": None,
            "parentId": None,
            "isSubscribed": True,
            "totalEmails": 0,
            "unreadEmails": 0,
        },
        {
            "id": "f-projects-homelab",
            "name": "Homelab",
            "role": None,
            "parentId": "f-projects",
            "isSubscribed": False,
            "totalEmails": 0,
            "unreadEmails": 0,
        },
        {
            "id": "f-old",
            "name": "Old",
            "role": None,
            "parentId": None,
            "isSubscribed": False,
            "totalEmails": 2,
            "unreadEmails": 0,
        },
        {
            "id": "f-empty",
            "name": "Scratch",
            "role": None,
            "parentId": None,
            "isSubscribed": False,
            "totalEmails": 0,
            "unreadEmails": 0,
        },
    ]


def default_scripts() -> list[dict[str, Any]]:
    return [
        {"id": "s-main", "name": "main", "isActive": True, "blobId": "b-main"},
        {"id": "s-human", "name": "human-rules", "isActive": False, "blobId": "b-human"},
        {"id": "s-managed", "name": "managed", "isActive": False, "blobId": "b-managed"},
        {"id": "s-agent", "name": "agent-rules", "isActive": False, "blobId": "b-agent"},
    ]


def default_calendars() -> list[dict[str, Any]]:
    return [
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


def default_blob_data() -> dict[str, bytes]:
    return {
        "b-main": b'require "include";\ninclude :personal "human-rules";\n',
        "b-human": b'require ["fileinto"];\nfileinto "Projects";\n',
        "b-managed": b"keep;\n",
        "b-agent": b"keep;\n",
    }


class FakeTransport:
    """An in-memory JMAP provider with recorded requests and fault hooks."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.session_payload = default_session_payload()
        self.session_path = SESSION_PATH
        self.folders = default_folders()
        self.scripts = default_scripts()
        self.blob_data = default_blob_data()
        self.calendars = default_calendars()
        self.events: list[dict[str, Any]] = []
        self.upload_counter = 0
        self.folder_counter = 0
        self.script_counter = 0
        self.event_counter = 0
        self.raw_hook: Any = None
        self.api_hook: Any = None
        self.api_url = FIXED_ORIGIN + "/jmap/api/"

    def record(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
    ) -> dict[str, Any]:
        call = {
            "method": method,
            "url": url,
            "headers": copy.deepcopy(headers),
            "body": body,
        }
        self.calls.append(call)
        return call

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        call = self.record(method, url, headers, body)
        if self.raw_hook is not None:
            override = self.raw_hook(method, url, headers, body)
            if override is not None:
                return override
        if url in (FIXED_ORIGIN + SESSION_PATH, FIXED_ORIGIN + FALLBACK_SESSION_PATH):
            if url == FIXED_ORIGIN + self.session_path:
                return (
                    200,
                    {"content-type": "application/json"},
                    json.dumps(self.session_payload).encode(),
                )
            return 404, {}, b"{}"
        if method == "POST" and url == self.api_url:
            return self._api(call)
        upload_prefix = FIXED_ORIGIN + "/jmap/upload/"
        if method == "POST" and url.startswith(upload_prefix):
            account = urllib.parse.urlsplit(url).path.removeprefix("/jmap/upload/").rstrip("/")
            self.upload_counter += 1
            blob_id = f"b-upload-{self.upload_counter}"
            payload = bytes(body or b"")
            self.blob_data[blob_id] = payload
            content_type = headers.get("Content-Type", "application/octet-stream")
            response = {
                "accountId": urllib.parse.unquote(account),
                "blobId": blob_id,
                "type": content_type,
                "size": len(payload),
            }
            return 201, {"content-type": "application/json"}, json.dumps(response).encode()
        download_prefix = FIXED_ORIGIN + "/jmap/download/"
        if method == "GET" and url.startswith(download_prefix):
            parsed = urllib.parse.urlsplit(url)
            parts = parsed.path.removeprefix("/jmap/download/").split("/")
            if len(parts) < 2:
                return 404, {}, b"{}"
            blob_id = urllib.parse.unquote(parts[1])
            if blob_id not in self.blob_data:
                return 404, {}, b"{}"
            return 200, {"content-type": "application/sieve"}, self.blob_data[blob_id]
        return 404, {"content-type": "application/json"}, b'{"error":"not found"}'

    def _api(self, call: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
        payload = json.loads((call["body"] or b"{}").decode())
        method, arguments, call_id = payload["methodCalls"][0]
        using = payload.get("using")
        if self.api_hook is not None:
            override = self.api_hook(method, arguments, using)
            if override is not None:
                response_name, response_args = override
                result = {
                    "methodResponses": [[response_name, response_args, call_id]],
                    "sessionState": "state-1",
                }
                return 200, {"content-type": "application/json"}, json.dumps(result).encode()
        response_args = self._builtin(method, arguments)
        result = {
            "methodResponses": [[method, response_args, call_id]],
            "sessionState": "state-1",
        }
        return 200, {"content-type": "application/json"}, json.dumps(result).encode()

    def _builtin(self, method: str, arguments: dict[str, Any]) -> dict[str, Any]:
        account = arguments.get("accountId")
        if method == "Mailbox/get":
            return {
                "accountId": account,
                "state": "mail-state",
                "list": copy.deepcopy(self.folders),
                "notFound": [],
            }
        if method == "Mailbox/set":
            response: dict[str, Any] = {"accountId": account, "newState": "mail-state"}
            if "create" in arguments:
                created = {}
                for key, mailbox in arguments["create"].items():
                    self.folder_counter += 1
                    folder_id = f"f-new-{self.folder_counter}"
                    self.folders.append(
                        {
                            "id": folder_id,
                            "name": mailbox.get("name"),
                            "role": None,
                            "parentId": mailbox.get("parentId"),
                            "isSubscribed": False,
                            "totalEmails": 0,
                            "unreadEmails": 0,
                        }
                    )
                    created[key] = {
                        "id": folder_id,
                        "name": mailbox.get("name"),
                        "parentId": mailbox.get("parentId"),
                    }
                response["created"] = created
            if "update" in arguments:
                updated = {}
                for folder_id, patch in arguments["update"].items():
                    for folder in self.folders:
                        if folder["id"] == folder_id:
                            folder.update(patch)
                            updated[folder_id] = None
                response["updated"] = updated
            if "destroy" in arguments:
                destroyed = []
                for folder_id in arguments["destroy"]:
                    self.folders = [f for f in self.folders if f["id"] != folder_id]
                    destroyed.append(folder_id)
                response["destroyed"] = destroyed
            return response
        if method == "SieveScript/get":
            script_list = []
            for script in self.scripts:
                item = {
                    "id": script["id"],
                    "name": script["name"],
                    "isActive": script["isActive"],
                }
                if script.get("blobId") is not None:
                    item["blobId"] = script["blobId"]
                script_list.append(item)
            return {
                "accountId": account,
                "state": "sieve-state",
                "list": script_list,
                "notFound": [],
            }
        if method == "SieveScript/validate":
            return {"error": None}
        if method == "SieveScript/set":
            response: dict[str, Any] = {"accountId": account, "newState": "sieve-state"}
            if "onSuccessActivateScript" in arguments:
                target = arguments["onSuccessActivateScript"]
                for script in self.scripts:
                    script["isActive"] = script["id"] == target
            if arguments.get("onSuccessDeactivateScript") is True:
                for script in self.scripts:
                    script["isActive"] = False
            if "create" in arguments:
                created = {}
                for key, spec in arguments["create"].items():
                    self.script_counter += 1
                    script_id = f"s-new-{self.script_counter}"
                    self.scripts.append(
                        {
                            "id": script_id,
                            "name": spec.get("name"),
                            "isActive": False,
                            "blobId": spec.get("blobId"),
                        }
                    )
                    created[key] = {"id": script_id}
                response["created"] = created
            if "update" in arguments:
                updated = {}
                for script_id, patch in arguments["update"].items():
                    for script in self.scripts:
                        if script["id"] == script_id:
                            if "blobId" in patch:
                                script["blobId"] = patch["blobId"]
                            updated[script_id] = None
                response["updated"] = updated
            if "destroy" in arguments:
                destroyed = []
                for script_id in arguments["destroy"]:
                    self.scripts = [s for s in self.scripts if s["id"] != script_id]
                    destroyed.append(script_id)
                response["destroyed"] = destroyed
            return response
        if method == "Calendar/get":
            return {
                "accountId": account,
                "state": "calendar-state",
                "list": copy.deepcopy(self.calendars),
                "notFound": [],
            }
        if method == "CalendarEvent/set":
            response: dict[str, Any] = {
                "accountId": account,
                "newState": "calendar-state",
            }
            if "create" in arguments:
                created = {}
                for key, spec in arguments["create"].items():
                    calendar_ids = spec.get("calendarIds") if isinstance(spec, dict) else None
                    if not isinstance(calendar_ids, dict) or not calendar_ids:
                        response["notCreated"] = {
                            key: {
                                "type": "invalidProperties",
                                "description": "calendarIds is required",
                            }
                        }
                        return response
                    known = {calendar["id"] for calendar in self.calendars}
                    unknown = [cid for cid in calendar_ids if cid not in known]
                    if unknown:
                        response["notCreated"] = {
                            key: {
                                "type": "invalidProperties",
                                "description": f"unknown calendar: {unknown[0]}",
                            }
                        }
                        return response
                    self.event_counter += 1
                    event_id = f"evt-{self.event_counter}"
                    self.events.append({"id": event_id, **copy.deepcopy(spec)})
                    created[key] = {"id": event_id}
                response["created"] = created
            if "update" in arguments or "destroy" in arguments:
                response["notDestroyed"] = {
                    "unexpected": {
                        "type": "forbidden",
                        "description": "adapter must not update or destroy events",
                    }
                }
            return response
        if method == "Blob/get":
            items = []
            not_found = []
            for blob_id in arguments.get("ids", []):
                if blob_id in self.blob_data:
                    item: dict[str, Any] = {"id": blob_id}
                    if "data:asText" in arguments.get("properties", []):
                        item["data:asText"] = self.blob_data[blob_id].decode("utf-8")
                    items.append(item)
                else:
                    not_found.append(blob_id)
            return {"list": items, "notFound": not_found}
        return {"accountId": account}

    def api_bodies(self, method: str) -> list[tuple[dict[str, Any], list[str]]]:
        """Return (arguments, using) for every recorded call of one method."""
        found: list[tuple[dict[str, Any], list[str]]] = []
        for call in self.calls:
            if call["method"] != "POST" or call["url"] != self.api_url:
                continue
            if not call["body"]:
                continue
            payload = json.loads(call["body"].decode())
            call_method, arguments, _call_id = payload["methodCalls"][0]
            if call_method == method:
                found.append((arguments, payload["using"]))
        return found


@dataclass
class HttpResult:
    status: int
    headers: dict[str, str]
    body: Any
    raw: bytes


class ServerHarness:
    """The real adapter server on a loopback ephemeral port, stopped after use."""

    def __init__(self, transport: FakeTransport | None = None) -> None:
        self.transport = transport if transport is not None else FakeTransport()
        self.client = JMAPClient(self.transport)
        self.httpd = server.AdapterServer(("127.0.0.1", 0), self.client)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.httpd.server_address[1]

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def __enter__(self) -> ServerHarness:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        headers: dict[str, str] | None = None,
        header_items: list[tuple[str, str]] | None = None,
        password: Any = PASSWORD,
    ) -> HttpResult:
        raw_body: bytes | None
        if isinstance(body, (dict, list)):
            raw_body = json.dumps(body).encode("utf-8")
            if header_items is None and (headers is None or "Content-Type" not in headers):
                headers = dict(headers or {})
                headers["Content-Type"] = "application/json"
        elif isinstance(body, str):
            raw_body = body.encode("utf-8")
        elif isinstance(body, bytes):
            raw_body = body
        else:
            raw_body = None
        items: list[tuple[str, str]] = []
        if header_items is not None:
            items.extend(header_items)
        else:
            if password is not OMIT:
                items.append(("x-thundermail-password", str(password)))
            for name, value in (headers or {}).items():
                items.append((name, value))
        present = {name.lower() for name, _value in items}
        if "connection" not in present:
            items.append(("Connection", "close"))
        if raw_body is not None and "content-length" not in present:
            items.append(("Content-Length", str(len(raw_body))))
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest(method, path, skip_accept_encoding=True)
            for name, value in items:
                conn.putheader(name, value)
            conn.endheaders(raw_body)
            response = conn.getresponse()
            payload = response.read()
            response_headers = {name.lower(): value for name, value in response.getheaders()}
            parsed: Any = None
            if payload and response_headers.get("content-type", "").startswith("application/json"):
                parsed = json.loads(payload.decode("utf-8"))
            return HttpResult(response.status, response_headers, parsed, payload)
        finally:
            conn.close()


def raw_http(port: int, request: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(request)
        sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
