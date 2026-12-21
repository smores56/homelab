"""Root-wrapper client for Warpgate role grants, revocations and known hosts.

The wrapper reads the static admin token from the Podman secret and pipes it
over stdin; this module sends it only in the ``X-Warpgate-Token`` request
header to the loopback admin API over HTTPS with hostname verification against
Warpgate's generated certificate. It never writes the token anywhere and never
includes it in output or exceptions.
"""

from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, TextIO

DEFAULT_BASE_URL = "https://localhost:18020"
ADMIN_PREFIX = "/@warpgate/admin/api"
DEFAULT_CERT_PATH = Path("/var/lib/state/warpgate/tls.certificate.pem")
DEFAULT_TIMEOUT = 30.0
DURATION_PATTERN = re.compile(r"([0-9]+)([smhd])")


class AccessError(RuntimeError):
    """A fail-closed CLI or admin API error with no secret material."""


class ResponseLike(Protocol):
    def read(self) -> bytes: ...


Opener = Callable[[urllib.request.Request, ssl.SSLContext, float], Any]


@dataclass(frozen=True)
class GrantResult:
    action: str
    user: str
    role: str
    expires_at: str | None


def parse_duration(text: str) -> timedelta:
    """Parse a positive simple duration such as ``30m`` or ``2h``."""
    if not isinstance(text, str):
        raise ValueError("duration must be text")
    match = DURATION_PATTERN.fullmatch(text)
    if match is None:
        raise ValueError(f"invalid duration: {text!r} (expected a positive number and s/m/h/d)")
    amount = int(match.group(1))
    if amount <= 0:
        raise ValueError("duration must be positive")
    unit = match.group(2)
    kwargs = {
        "s": "seconds",
        "m": "minutes",
        "h": "hours",
        "d": "days",
    }[unit]
    try:
        return timedelta(**{kwargs: amount})
    except (OverflowError, ValueError):
        raise ValueError("duration is out of range") from None


def format_rfc3339(moment: datetime) -> str:
    """Render an aware moment as a UTC RFC3339 timestamp."""
    if moment.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def create_ssl_context(cert_path: Path | str = DEFAULT_CERT_PATH) -> ssl.SSLContext:
    """Trust only Warpgate's generated certificate, with hostname verification on."""
    context = ssl.create_default_context(cafile=str(cert_path))
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    return context


def _default_open(request: urllib.request.Request, context: ssl.SSLContext, timeout: float) -> Any:
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def _expect_list(value: Any, endpoint: str) -> list[Any]:
    if not isinstance(value, list):
        raise AccessError(f"{endpoint}: malformed response")
    return value


def _expect_mapping(value: Any, endpoint: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AccessError(f"{endpoint}: malformed response")
    return value


def _quote_segment(value: str) -> str:
    return urllib.parse.quote(value, safe="")


class AdminClient:
    """Tiny HTTPS JSON client for the Warpgate admin API."""

    def __init__(
        self,
        token: str,
        *,
        opener: Opener = _default_open,
        context: ssl.SSLContext | None = None,
        base_url: str = DEFAULT_BASE_URL,
        cert_path: Path | str = DEFAULT_CERT_PATH,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        if not isinstance(token, str) or not token:
            raise AccessError("admin token is empty")
        if not base_url.startswith("https://"):
            raise AccessError("admin API URL must use HTTPS")
        self._token = token
        self._opener = opener
        self._context = context if context is not None else create_ssl_context(cert_path)
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def request_json(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        expected_statuses: tuple[int, ...] = (200,),
        allow_not_found: bool = False,
    ) -> Any:
        url = f"{self._base_url}{ADMIN_PREFIX}{path}"
        data: bytes | None = None
        headers = {"Accept": "application/json", "X-Warpgate-Token": self._token}
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        response: Any = None
        try:
            try:
                response = self._opener(request, self._context, self._timeout)
            except urllib.error.HTTPError as exc:
                if allow_not_found and exc.code == 404:
                    return None
                raise AccessError(f"{method} {path}: HTTP {exc.code}") from None
            except urllib.error.URLError:
                raise AccessError(f"{method} {path}: transport failure") from None
            except Exception as exc:
                # Never echo an arbitrary transport exception: it could carry
                # request context, including the admin token in a hostile test.
                raise AccessError(
                    f"{method} {path}: transport failure ({type(exc).__name__})"
                ) from None

            status = getattr(response, "status", None)
            if status is None and callable(getattr(response, "getcode", None)):
                status = response.getcode()
            if not isinstance(status, int):
                raise AccessError(f"{method} {path}: malformed HTTP response")
            if allow_not_found and status == 404:
                return None
            if status not in expected_statuses:
                raise AccessError(f"{method} {path}: HTTP {status}")
            if status == 204:
                return None
            try:
                raw = response.read()
            except Exception as exc:
                raise AccessError(
                    f"{method} {path}: could not read response ({type(exc).__name__})"
                ) from None
            if isinstance(raw, str):
                raw = raw.encode("utf-8")
            if not isinstance(raw, (bytes, bytearray)):
                raise AccessError(f"{method} {path}: malformed response body")
            try:
                return json.loads(bytes(raw).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise AccessError(f"{method} {path}: malformed JSON response") from None
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()


def _resolve_named(
    client: AdminClient,
    endpoint: str,
    name_field: str,
    wanted: str,
    kind: str,
) -> tuple[str, str]:
    if not isinstance(wanted, str) or not wanted:
        raise AccessError(f"{kind} name is empty")
    values = _expect_list(client.request_json("GET", endpoint, expected_statuses=(200,)), endpoint)
    matches: list[tuple[str, str]] = []
    for item in values:
        if not isinstance(item, dict):
            raise AccessError(f"{endpoint}: malformed entry")
        item_id = item.get("id")
        item_name = item.get(name_field)
        if not isinstance(item_id, str) or not item_id or not isinstance(item_name, str):
            raise AccessError(f"{endpoint}: malformed entry")
        if item_name.casefold() == wanted.casefold():
            matches.append((item_id, item_name))
    if not matches:
        raise AccessError(f"{kind} not found: {wanted}")
    if len(matches) > 1:
        raise AccessError(f"{kind} is ambiguous: {wanted}")
    return matches[0]


def resolve_user(client: AdminClient, username: str) -> tuple[str, str]:
    return _resolve_named(client, "/users", "username", username, "user")


def resolve_role(client: AdminClient, role: str) -> tuple[str, str]:
    return _resolve_named(client, "/roles", "name", role, "role")


def _validate_assignment(value: Any, endpoint: str) -> dict[str, Any]:
    assignment = _expect_mapping(value, endpoint)
    if not isinstance(assignment.get("is_active"), bool):
        raise AccessError(f"{endpoint}: malformed assignment")
    if "is_expired" in assignment and not isinstance(assignment["is_expired"], bool):
        raise AccessError(f"{endpoint}: malformed assignment")
    if "expires_at" in assignment and assignment["expires_at"] is not None:
        if not isinstance(assignment["expires_at"], str):
            raise AccessError(f"{endpoint}: malformed assignment")
    return assignment


def _assignment_path(user_id: str, role_id: str) -> str:
    return f"/users/{_quote_segment(user_id)}/roles/{_quote_segment(role_id)}"


def _expiry_body(expires_at: datetime | None) -> dict[str, str | None]:
    return {"expires_at": None if expires_at is None else format_rfc3339(expires_at)}


def grant(
    client: AdminClient,
    username: str,
    role: str,
    *,
    expires_at: datetime | None,
) -> GrantResult:
    user_id, canonical_user = resolve_user(client, username)
    role_id, canonical_role = resolve_role(client, role)
    path = _assignment_path(user_id, role_id)
    body = _expiry_body(expires_at)
    existing = client.request_json("GET", path, expected_statuses=(200,), allow_not_found=True)
    if existing is not None:
        assignment = _validate_assignment(existing, f"GET {path}")
        if assignment["is_active"]:
            updated = client.request_json("PUT", path, body=body, expected_statuses=(200,))
            _validate_assignment(updated, f"PUT {path}")
            return GrantResult("updated", canonical_user, canonical_role, body["expires_at"])
    created = client.request_json("POST", path, body=body, expected_statuses=(200, 201))
    _validate_assignment(created, f"POST {path}")
    return GrantResult("created", canonical_user, canonical_role, body["expires_at"])


def revoke(client: AdminClient, username: str, role: str) -> tuple[str, str]:
    user_id, canonical_user = resolve_user(client, username)
    role_id, canonical_role = resolve_role(client, role)
    path = _assignment_path(user_id, role_id)
    client.request_json("DELETE", path, expected_statuses=(204,))
    return canonical_user, canonical_role


def _assignment_lines(user_name: str, value: Any, endpoint: str) -> list[str]:
    lines: list[str] = []
    for entry in _expect_list(value, endpoint):
        assignment = _validate_assignment(entry, endpoint)
        role_name = assignment.get("name")
        if not isinstance(role_name, str) or not role_name:
            raise AccessError(f"{endpoint}: malformed assignment")
        expires_at = assignment.get("expires_at")
        if expires_at is None:
            expiry = "never"
        elif isinstance(expires_at, str):
            expiry = expires_at
        else:
            raise AccessError(f"{endpoint}: malformed assignment")
        if assignment["is_active"]:
            state = "active"
        elif assignment.get("is_expired") is True:
            state = "expired"
        else:
            state = "inactive"
        lines.append(f"{user_name} {role_name} expires_at={expiry} state={state}")
    return lines


def status(client: AdminClient, username: str | None = None) -> list[str]:
    if username is not None:
        user_id, canonical_user = resolve_user(client, username)
        users = [(user_id, canonical_user)]
    else:
        raw_users = _expect_list(
            client.request_json("GET", "/users", expected_statuses=(200,)), "/users"
        )
        users = []
        for item in raw_users:
            if not isinstance(item, dict):
                raise AccessError("/users: malformed entry")
            user_id = item.get("id")
            user_name = item.get("username")
            if not isinstance(user_id, str) or not user_id:
                raise AccessError("/users: malformed entry")
            if not isinstance(user_name, str):
                raise AccessError("/users: malformed entry")
            users.append((user_id, user_name))
    lines: list[str] = []
    for user_id, user_name in users:
        endpoint = f"/users/{_quote_segment(user_id)}/roles"
        roles = client.request_json("GET", endpoint, expected_statuses=(200,))
        lines.extend(_assignment_lines(user_name, roles, f"GET {endpoint}"))
    return lines


def _validate_known_host(
    host: str, port: int | str, key_type: str, key_base64: str
) -> tuple[str, int]:
    if not isinstance(host, str) or not host or any(char.isspace() for char in host):
        raise AccessError("host must be a non-empty value without whitespace")
    if isinstance(port, bool):
        raise AccessError("port must be an integer between 1 and 65535")
    try:
        port_number = int(port) if isinstance(port, int) else int(str(port), 10)
    except (TypeError, ValueError):
        raise AccessError("port must be an integer between 1 and 65535") from None
    if not 1 <= port_number <= 65535:
        raise AccessError("port must be an integer between 1 and 65535")
    if not isinstance(key_type, str) or not key_type or any(char.isspace() for char in key_type):
        raise AccessError("key type must be a non-empty value without whitespace")
    if (
        not isinstance(key_base64, str)
        or not key_base64
        or any(char.isspace() for char in key_base64)
    ):
        raise AccessError("key material must be a non-empty value without whitespace")
    return host, port_number


def add_known_host(
    client: AdminClient,
    host: str,
    port: int | str,
    key_type: str,
    key_base64: str,
) -> tuple[str, int]:
    valid_host, valid_port = _validate_known_host(host, port, key_type, key_base64)
    body = {
        "host": valid_host,
        "port": valid_port,
        "key_type": key_type,
        "key_base64": key_base64,
    }
    response = client.request_json("POST", "/ssh/known-hosts", body=body, expected_statuses=(200,))
    _expect_mapping(response, "POST /ssh/known-hosts")
    return valid_host, valid_port


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="warpgate-access",
        description="Grant, revoke, inspect and pre-seed Warpgate access.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    grant_parser = sub.add_parser("grant", help="grant a role window to a user")
    grant_parser.add_argument("user")
    grant_parser.add_argument("role")
    grant_parser.add_argument("--ttl", help="duration such as 30m or 2h (default 30m)")
    grant_parser.add_argument(
        "--permanent",
        action="store_true",
        help="grant without an expiry (no TTL)",
    )

    revoke_parser = sub.add_parser("revoke", help="revoke a user's role assignment")
    revoke_parser.add_argument("user")
    revoke_parser.add_argument("role")

    status_parser = sub.add_parser("status", help="show role assignments and expiry state")
    status_parser.add_argument("user", nargs="?")

    known = sub.add_parser("known-host", help="pre-seed a target SSH host key")
    known.add_argument("host")
    known.add_argument("port")
    known.add_argument("key_type")
    known.add_argument("key_base64")
    return parser


def command(
    argv: list[str],
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    opener: Opener = _default_open,
    context: ssl.SSLContext | None = None,
    cert_path: Path | str = DEFAULT_CERT_PATH,
    base_url: str = DEFAULT_BASE_URL,
    now: datetime | None = None,
) -> int:
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    parser = _build_parser()
    try:
        try:
            args = parser.parse_args(argv)
        except SystemExit as exc:
            code = exc.code
            return code if isinstance(code, int) else 2

        expires_at: datetime | None = None
        if args.command == "grant":
            if args.permanent and args.ttl is not None:
                raise AccessError("--ttl and --permanent are mutually exclusive")
            if not args.permanent:
                duration = parse_duration(args.ttl if args.ttl is not None else "30m")
                moment = now if now is not None else datetime.now(UTC)
                if moment.tzinfo is None:
                    moment = moment.replace(tzinfo=UTC)
                expires_at = moment.astimezone(UTC) + duration

        if args.command == "known-host":
            valid = _validate_known_host(args.host, args.port, args.key_type, args.key_base64)
            host, port, key_type, key_base64 = (
                valid[0],
                str(valid[1]),
                args.key_type,
                args.key_base64,
            )
        else:
            host = port = key_type = key_base64 = ""

        token = (stdin if stdin is not None else sys.stdin).read().strip()
        if not token:
            raise AccessError("admin token is empty")
        client = AdminClient(
            token,
            opener=opener,
            context=context,
            base_url=base_url,
            cert_path=cert_path,
        )

        if args.command == "grant":
            result = grant(client, args.user, args.role, expires_at=expires_at)
            verb = "granted" if result.action == "created" else "updated"
            expiry = result.expires_at or "never"
            out.write(f"{verb} {result.user} {result.role} expires_at={expiry}\n")
        elif args.command == "revoke":
            user_name, role_name = revoke(client, args.user, args.role)
            out.write(f"revoked {user_name} {role_name}\n")
        elif args.command == "status":
            for line in status(client, args.user):
                out.write(f"{line}\n")
        elif args.command == "known-host":
            add_known_host(client, host, port, key_type, key_base64)
            out.write(f"known host added: {host}:{port} {key_type}\n")
        return 0
    except (AccessError, ValueError) as exc:
        err.write(f"warpgate-access: {exc}\n")
        return 1
    except Exception as exc:
        err.write(f"warpgate-access: {type(exc).__name__}\n")
        return 1


COMMANDS = {"warpgate-access": command}
