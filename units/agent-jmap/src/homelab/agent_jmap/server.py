"""The fixed-address HTTP REST server for the secret-free-at-rest adapter.

Production binds only ``10.89.77.3:18013`` and reads no environment overrides.
Every non-health request requires exactly one valid private password header from
the gateway; the header is converted to HTTP Basic per request and never logged,
echoed, persisted or forwarded. ``GET /healthz`` is the only probe.
"""

from __future__ import annotations

import json
import logging
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

from . import calendars, folders, sieve
from .jmap import AdapterError, JMAPClient, RequestError

LOG = logging.getLogger("agent-jmap")

LISTEN_HOST = "10.89.77.3"
LISTEN_PORT = 18013
PASSWORD_HEADER = "x-thundermail-password"
HEALTH_PATH = "/healthz"
MAX_BODY_BYTES = 1 << 20


def password_from_header_values(values: list[str]) -> str:
    """Validate the single private header value without ever echoing it."""
    if not values:
        raise RequestError("the x-thundermail-password header is missing", 400)
    if len(values) != 1:
        raise RequestError("duplicate x-thundermail-password headers", 400)
    value = values[0]
    if not isinstance(value, str) or not value or not value.strip():
        raise RequestError("the x-thundermail-password header is empty", 400)
    if value != value.strip() or any(ord(char) < 0x20 or ord(char) > 0x7E for char in value):
        raise RequestError(
            "the x-thundermail-password header must be one ASCII value without control characters",
            400,
        )
    return value


def extract_password(headers: Any) -> str:
    values = headers.get_all(PASSWORD_HEADER) or []
    return password_from_header_values(values)


def _error(status: int, message: str) -> dict[str, Any]:
    return {"error": {"message": message, "type": "agent_jmap_error", "code": status}}


def _redact(message: str, password: str) -> str:
    if password and password in message:
        return message.replace(password, "[redacted]")
    return message


class Handler(BaseHTTPRequestHandler):
    server_version = "agent-jmap/0.1"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        return None

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        path = self.path.split("?", 1)[0]
        LOG.info("%s %s -> %s", self.command, path, code)

    def do_GET(self) -> None:
        self._dispatch()

    def do_HEAD(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def do_PUT(self) -> None:
        self._dispatch()

    def do_PATCH(self) -> None:
        self._dispatch()

    def do_DELETE(self) -> None:
        self._dispatch()

    def do_OPTIONS(self) -> None:
        self._dispatch()

    def _dispatch(self) -> None:
        try:
            self._handle_route()
        except Exception as exc:  # noqa: BLE001 - last-line safe JSON error
            LOG.error("agent-jmap request failed: %s", type(exc).__name__)
            self._json(500, _error(500, "internal adapter error"))

    def _handle_route(self) -> None:
        password = ""
        try:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            if path == HEALTH_PATH:
                if parsed.query:
                    raise RequestError("query parameters are not accepted", 400)
                if self.command not in ("GET", "HEAD"):
                    self._method_not_allowed("GET")
                    return
                self._json(200, {"status": "ok"}, send_body=self.command != "HEAD")
                return
            if parsed.query:
                raise RequestError("query parameters are not accepted", 400)
            parts = path.split("/")[1:]
            if any(part == "" for part in parts):
                self._json(404, _error(404, "not found"))
                return
            decoded = [urllib.parse.unquote(part) for part in parts]
            route = self._match(decoded, self.command)
            if route is None:
                if self._known_path(decoded):
                    self._method_not_allowed(self._allowed_methods(decoded))
                else:
                    self._json(404, _error(404, "not found"))
                return
            password = extract_password(self.headers)
            self._run_route(route, password)
        except AdapterError as exc:
            self._json(exc.status, _error(exc.status, _redact(str(exc), password)))
        except Exception as exc:
            LOG.error("agent-jmap request failed: %s", type(exc).__name__)
            self._json(500, _error(500, "internal adapter error"))

    @staticmethod
    def _match(parts: list[str], method: str) -> tuple[str, Any] | None:
        if parts == ["mail", "folders"]:
            if method == "GET":
                return ("mail_list", None)
            if method == "POST":
                return ("mail_create", None)
            return None
        if len(parts) == 3 and parts[:2] == ["mail", "folders"]:
            if method == "PATCH":
                return ("mail_rename", parts[2])
            if method == "DELETE":
                return ("mail_delete", parts[2])
            return None
        if parts == ["sieve", "scripts"] and method == "GET":
            return ("sieve_list", None)
        if parts == ["sieve", "validate"] and method == "POST":
            return ("sieve_validate", None)
        if parts == ["sieve", "scripts", "deactivate"]:
            if method == "POST":
                return ("sieve_deactivate", None)
            return None
        if len(parts) == 3 and parts[:2] == ["sieve", "scripts"]:
            if method == "GET":
                return ("sieve_get", parts[2])
            if method == "PUT":
                return ("sieve_put", parts[2])
            if method == "DELETE":
                return ("sieve_delete", parts[2])
            return None
        if len(parts) == 4 and parts[:2] == ["sieve", "scripts"] and parts[3] == "activate":
            if method == "POST":
                return ("sieve_activate", parts[2])
            return None
        if parts == ["calendars"] and method == "GET":
            return ("calendar_list", None)
        if len(parts) == 3 and parts[0] == "calendars" and parts[2] == "events":
            if method == "POST":
                return ("calendar_create", parts[1])
            return None
        return None

    @staticmethod
    def _known_path(parts: list[str]) -> bool:
        if parts == ["mail", "folders"]:
            return True
        if len(parts) == 3 and parts[:2] == ["mail", "folders"]:
            return True
        if parts == ["sieve", "scripts"]:
            return True
        if parts == ["sieve", "validate"]:
            return True
        if len(parts) == 3 and parts[:2] == ["sieve", "scripts"]:
            return True
        if len(parts) == 4 and parts[:2] == ["sieve", "scripts"] and parts[3] == "activate":
            return True
        if parts == ["calendars"]:
            return True
        if len(parts) == 3 and parts[0] == "calendars" and parts[2] == "events":
            return True
        return False

    @staticmethod
    def _allowed_methods(parts: list[str]) -> str:
        if parts == ["mail", "folders"]:
            return "GET, POST"
        if len(parts) == 3 and parts[:2] == ["mail", "folders"]:
            return "PATCH, DELETE"
        if parts == ["sieve", "scripts"]:
            return "GET"
        if parts == ["sieve", "validate"]:
            return "POST"
        if parts == ["sieve", "scripts", "deactivate"]:
            return "POST"
        if len(parts) == 3 and parts[:2] == ["sieve", "scripts"]:
            return "GET, PUT, DELETE"
        if len(parts) == 4 and parts[:2] == ["sieve", "scripts"] and parts[3] == "activate":
            return "POST"
        if parts == ["calendars"]:
            return "GET"
        if len(parts) == 3 and parts[0] == "calendars" and parts[2] == "events":
            return "POST"
        return ""

    def _read_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return b""
        try:
            length = int(raw_length)
        except ValueError:
            raise RequestError("Content-Length is not an integer", 400) from None
        if length < 0:
            raise RequestError("Content-Length must not be negative", 400)
        if length > MAX_BODY_BYTES:
            raise RequestError("request body is too large", 413)
        data = self.rfile.read(length)
        if len(data) != length:
            raise RequestError("request body ended before Content-Length", 400)
        return data

    def _json_body(self) -> dict[str, Any]:
        raw = self._read_body()
        if not raw:
            raise RequestError("request body must be a JSON object", 400)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RequestError("request body is not valid JSON", 400) from None
        if not isinstance(parsed, dict):
            raise RequestError("request body must be a JSON object", 400)
        return parsed

    def _optional_empty_object(self) -> None:
        raw = self._read_body()
        if not raw or not raw.strip():
            return
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RequestError("request body is not valid JSON", 400) from None
        if not isinstance(parsed, dict) or parsed:
            raise RequestError("request body must be an empty JSON object", 400)

    def _run_route(self, route: tuple[str, Any], password: str) -> None:
        action, argument = route
        client = cast(AdapterServer, self.server).client
        if action == "mail_list":
            self._json(200, folders.list_folders(client, password))
        elif action == "mail_create":
            self._json(201, folders.create_folder(client, password, self._json_body()))
        elif action == "mail_rename":
            self._json(
                200,
                folders.rename_folder(client, password, argument, self._json_body()),
            )
        elif action == "mail_delete":
            self._json(200, folders.delete_folder(client, password, argument))
        elif action == "sieve_list":
            self._json(200, sieve.list_scripts(client, password))
        elif action == "sieve_get":
            self._json(200, sieve.get_script(client, password, argument))
        elif action == "sieve_validate":
            self._json(200, sieve.validate_script(client, password, self._json_body()))
        elif action == "sieve_put":
            self._json(
                200,
                sieve.put_script(client, password, argument, self._json_body()),
            )
        elif action == "sieve_activate":
            self._json(200, sieve.activate_script(client, password, argument))
        elif action == "sieve_deactivate":
            self._optional_empty_object()
            self._json(200, sieve.deactivate_script(client, password))
        elif action == "sieve_delete":
            self._json(200, sieve.delete_script(client, password, argument))
        elif action == "calendar_list":
            self._json(200, calendars.list_calendars(client, password))
        elif action == "calendar_create":
            self._json(
                201,
                calendars.create_event(client, password, argument, self._json_body()),
            )
        else:
            raise RequestError("not found", 404)

    def _method_not_allowed(self, allow: str) -> None:
        headers = (("Allow", allow),) if allow else ()
        self._json(405, _error(405, "method not allowed"), headers=headers)

    def _json(
        self,
        status: int,
        body: Any,
        headers: tuple[tuple[str, str], ...] = (),
        send_body: bool = True,
    ) -> None:
        payload = json.dumps(body).encode("utf-8")
        self._send(status, payload if send_body else b"", headers, length=len(payload))

    def _send(
        self,
        status: int,
        payload: bytes,
        headers: tuple[tuple[str, str], ...] = (),
        length: int | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload) if length is None else length))
        self.end_headers()
        if payload and self.command != "HEAD":
            self.wfile.write(payload)


class AdapterServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], client: JMAPClient) -> None:
        self.client = client
        super().__init__(address, Handler)


def make_server(
    host: str = LISTEN_HOST,
    port: int = LISTEN_PORT,
    client: JMAPClient | None = None,
) -> AdapterServer:
    return AdapterServer((host, port), client if client is not None else JMAPClient())


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        raise SystemExit("agent-jmap takes no arguments or environment overrides")
    server = make_server()
    LOG.info("agent-jmap listening on %s:%s", server.server_address[0], server.server_address[1])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
