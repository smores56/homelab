"""The pinned JMAP client: session discovery, batches and errors.

Session discovery goes to the fixed ``https://api.fastmail.com`` origin. The
session's ``apiUrl`` may name that host or exactly one regional label under
``api.fastmail.com`` (for example ``phl.api.fastmail.com``); every later request
is pinned to that validated session-selected origin. Requests use
``Authorization: Bearer`` derived from the request's single accepted token
header. The client refuses redirects, validates URLs strictly and never logs
headers or raw upstream error bodies.
"""

from __future__ import annotations

import http.client
import json
import re
import ssl
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

SESSION_ORIGIN = "https://api.fastmail.com"
SESSION_HOST = "api.fastmail.com"
REGIONAL_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.api\.fastmail\.com$")
SESSION_PATH = "/jmap/session"
FALLBACK_SESSION_PATH = "/.well-known/jmap"
CORE_CAPABILITY = "urn:ietf:params:jmap:core"
MAIL_CAPABILITY = "urn:ietf:params:jmap:mail"


class AdapterError(Exception):
    """A safe error the REST server can return as JSON."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class RequestError(AdapterError):
    """A malformed request or refused operation (4xx)."""


class ProviderError(AdapterError):
    """A provider method/SetError or HTTP refusal (4xx)."""


class UpstreamError(AdapterError):
    """A malformed, unexpected or transport-level provider fault (5xx)."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message, status)


class TransportError(Exception):
    """A connection-level fault from the pinned HTTPS transport."""


@dataclass(frozen=True)
class Session:
    """A validated JMAP session resource with its pinned API origin."""

    api_url: str
    origin: str
    capabilities: frozenset[str]
    account_capabilities: Mapping[str, frozenset[str]]
    primary: Mapping[str, str]
    accounts: frozenset[str]

    @property
    def api_origin(self) -> str:
        return self.origin

    def supports(self, capability: str, account_id: str | None = None) -> bool:
        if capability not in self.capabilities:
            return False
        if account_id is not None:
            account_caps = self.account_capabilities.get(account_id)
            if account_caps is None or capability not in account_caps:
                return False
        return True

    def primary_account(self, capability: str, label: str) -> str:
        if not self.supports(capability):
            raise RequestError(f"Fastmail does not advertise the JMAP {label} capability", 400)
        account = self.primary.get(capability)
        if not isinstance(account, str) or not account:
            raise RequestError(f"Fastmail has no primary account for JMAP {label}", 400)
        if account not in self.accounts:
            raise UpstreamError(f"Fastmail named an unknown JMAP {label} account", 502)
        if not self.supports(capability, account):
            raise RequestError(
                f"Fastmail does not advertise the JMAP {label} capability for the account",
                400,
            )
        return account


def _bearer(token: str) -> str:
    return f"Bearer {token}"


def _single_allowed_host(host: Any) -> bool:
    if not isinstance(host, str):
        return False
    return host == SESSION_HOST or REGIONAL_HOST_RE.fullmatch(host) is not None


def _malformed_url(value: str) -> bool:
    return any(
        ord(char) <= 0x20
        or ord(char) == 0x7F
        or 0x80 <= ord(char) <= 0x9F
        or char.isspace()
        or char == "\\"
        for char in value
    )


def _fastmail_url(value: Any, label: str) -> tuple[str, str]:
    """Return ``(origin, url)`` for an absolute URL on an allowed Fastmail API host."""
    if not isinstance(value, str) or not value.strip():
        raise UpstreamError(f"Fastmail {label} URL is missing", 502)
    text = value
    if _malformed_url(text) or "#" in text:
        raise UpstreamError(f"Fastmail {label} URL is malformed", 502)
    if text.startswith("//"):
        raise UpstreamError(f"Fastmail {label} URL is not on an allowed Fastmail API origin", 502)
    parsed = urllib.parse.urlsplit(text)
    host = parsed.hostname
    if (
        parsed.scheme != "https"
        or not _single_allowed_host(host)
        or parsed.netloc not in (host, f"{host}:443")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or not parsed.path.startswith("/")
    ):
        raise UpstreamError(f"Fastmail {label} URL is not on an allowed Fastmail API origin", 502)
    return f"https://{host}", text


def _api_url(value: Any) -> tuple[str, str]:
    """Resolve and validate a session ``apiUrl``.

    Relative paths beginning with one slash resolve only against the fixed
    session origin; absolute URLs must be HTTPS on ``api.fastmail.com`` or
    exactly one regional label under it.
    """
    if not isinstance(value, str) or not value.strip():
        raise UpstreamError("Fastmail apiUrl URL is missing", 502)
    text = value
    if _malformed_url(text) or "#" in text:
        raise UpstreamError("Fastmail apiUrl URL is malformed", 502)
    if text.startswith("//"):
        raise UpstreamError("Fastmail apiUrl URL is not on an allowed Fastmail API origin", 502)
    candidate = SESSION_ORIGIN + text if text.startswith("/") else text
    return _fastmail_url(candidate, "apiUrl")


def _origin_url(value: Any, label: str, origin: str | None = None) -> str:
    """Return an absolute URL on an allowed host, or pinned to exact ``origin``."""
    if origin is None:
        return _fastmail_url(value, label)[1]
    parsed_origin = urllib.parse.urlsplit(origin)
    if (
        parsed_origin.scheme != "https"
        or not _single_allowed_host(parsed_origin.hostname)
        or parsed_origin.netloc != parsed_origin.hostname
        or parsed_origin.path not in ("", "/")
        or parsed_origin.query
        or parsed_origin.fragment
    ):
        raise UpstreamError("Fastmail request origin is not an allowed API origin", 502)
    resolved_origin, text = _fastmail_url(value, label)
    if resolved_origin != origin:
        raise UpstreamError(
            f"Fastmail {label} URL is not on the session-selected origin {origin}", 502
        )
    return text


def _parse_session(payload: Any) -> Session:
    if not isinstance(payload, dict):
        raise UpstreamError("Fastmail session is not a JSON object", 502)
    api_origin, api_url = _api_url(payload.get("apiUrl"))
    raw_capabilities = payload.get("capabilities")
    if not isinstance(raw_capabilities, dict):
        raise UpstreamError("Fastmail session has no capabilities object", 502)
    capabilities = frozenset(key for key in raw_capabilities if isinstance(key, str) and key)
    raw_accounts = payload.get("accounts")
    if not isinstance(raw_accounts, dict):
        raise UpstreamError("Fastmail session has no accounts object", 502)
    accounts = frozenset(key for key in raw_accounts if isinstance(key, str) and key)
    if len(accounts) != len(raw_accounts):
        raise UpstreamError("Fastmail session has a malformed account id", 502)
    account_capabilities: dict[str, frozenset[str]] = {}
    for account_id, raw_account in raw_accounts.items():
        if not isinstance(raw_account, dict):
            raise UpstreamError("Fastmail session has a malformed account", 502)
        account_caps_raw = raw_account.get("accountCapabilities")
        if not isinstance(account_caps_raw, dict):
            raise UpstreamError("Fastmail session account has no accountCapabilities", 502)
        account_capabilities[account_id] = frozenset(
            key for key in account_caps_raw if isinstance(key, str) and key
        )
    raw_primary = payload.get("primaryAccounts", {})
    if not isinstance(raw_primary, dict):
        raise UpstreamError("Fastmail session has a malformed primaryAccounts map", 502)
    primary: dict[str, str] = {}
    for capability, account_id in raw_primary.items():
        if not isinstance(capability, str) or not isinstance(account_id, str):
            raise UpstreamError("Fastmail session has a malformed primaryAccounts entry", 502)
        if account_id and account_id not in accounts:
            raise UpstreamError("Fastmail session names an unknown primary account", 502)
        primary[capability] = account_id
    return Session(
        api_url=api_url,
        origin=api_origin,
        capabilities=capabilities,
        account_capabilities=account_capabilities,
        primary=primary,
        accounts=accounts,
    )


def _set_error_message(entry: Any) -> str:
    if not isinstance(entry, dict):
        return str(entry)
    error_type = entry.get("type")
    description = entry.get("description")
    if not isinstance(error_type, str) or not error_type:
        error_type = "providerError"
    if isinstance(description, str) and description:
        return f"{error_type}: {description}"
    return error_type


def _provider_error(args: Mapping[str, Any]) -> ProviderError:
    return ProviderError(_set_error_message(args), 400)


def raise_set_errors(
    response: Mapping[str, Any],
    sections: Sequence[str] = ("notCreated", "notUpdated", "notDestroyed"),
) -> None:
    """Turn any non-empty JMAP /set error map into a 4xx ProviderError."""
    for section in sections:
        entries = response.get(section)
        if entries is None:
            continue
        if not isinstance(entries, dict):
            raise UpstreamError(f"Fastmail {section} response is malformed", 502)
        for entry in entries.values():
            raise ProviderError(f"{section}: {_set_error_message(entry)}", 400)


class HttpsTransport:
    """One HTTPS connection per request to an allowed Fastmail API host."""

    def __init__(self, timeout: float = 30.0) -> None:
        self.timeout = timeout

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        try:
            origin, _validated = _fastmail_url(url, "request")
        except UpstreamError:
            raise TransportError(
                "refusing to send a request off an allowed Fastmail API origin"
            ) from None
        parsed = urllib.parse.urlsplit(url)
        target = parsed.path or "/"
        if parsed.query:
            target += "?" + parsed.query
        connection = http.client.HTTPSConnection(
            origin.removeprefix("https://"), 443, timeout=self.timeout
        )
        try:
            connection.request(method, target, body=body, headers=dict(headers))
            response = connection.getresponse()
            payload = response.read()
            response_headers = {name.lower(): value for name, value in response.getheaders()}
            return response.status, response_headers, payload
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise TransportError(f"Fastmail transport failed: {exc.__class__.__name__}") from None
        finally:
            connection.close()


class JMAPClient:
    """Session discovery and batched JMAP calls.

    The token is only accepted as a method argument and is never stored on the
    client or a Session; every Authorization header is computed per call.
    """

    def __init__(self, transport: Any = None) -> None:
        self._transport = transport if transport is not None else HttpsTransport()

    def _request(
        self,
        origin: str,
        token: str,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        target = _origin_url(url, "request", origin)
        request_headers = {
            "Authorization": _bearer(token),
            "Accept": "application/json",
        }
        if headers:
            request_headers.update(headers)
        try:
            status, response_headers, response_body = self._transport.request(
                method, target, request_headers, body
            )
        except TransportError as exc:
            raise UpstreamError(str(exc), 502) from None
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise UpstreamError(
                f"Fastmail transport failed: {exc.__class__.__name__}", 502
            ) from None
        if not isinstance(status, int) or not isinstance(response_body, (bytes, bytearray)):
            raise UpstreamError("Fastmail transport returned a malformed response", 502)
        if 300 <= status <= 399:
            raise UpstreamError("Fastmail redirect refused", 502)
        return status, response_headers, bytes(response_body)

    @staticmethod
    def _raise_http(status: int) -> None:
        if status in (401, 403):
            raise ProviderError("Fastmail authentication failed", status)
        if 400 <= status < 500:
            raise ProviderError(f"Fastmail rejected the request (HTTP {status})", status)
        raise UpstreamError(f"Fastmail request failed (HTTP {status})", 502)

    def session(self, token: str) -> Session:
        """GET the fixed session resource, accepting no redirects."""
        last_status = 404
        for path in (SESSION_PATH, FALLBACK_SESSION_PATH):
            status, _headers, body = self._request(
                SESSION_ORIGIN, token, "GET", SESSION_ORIGIN + path
            )
            if status == 200:
                try:
                    payload = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise UpstreamError("Fastmail session is not JSON", 502) from None
                return _parse_session(payload)
            if status == 404:
                last_status = status
                continue
            self._raise_http(status)
        raise ProviderError("Fastmail JMAP session was not found", last_status)

    def call(
        self,
        session: Session,
        token: str,
        capability: str,
        method: str,
        arguments: Mapping[str, Any],
        call_id: str = "0",
    ) -> dict[str, Any]:
        using: list[str] = [CORE_CAPABILITY]
        if capability and capability not in using:
            using.append(capability)
        payload = {
            "using": using,
            "methodCalls": [[method, dict(arguments), call_id]],
        }
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        status, _headers, response_body = self._request(
            session.origin,
            token,
            "POST",
            session.api_url,
            {"Content-Type": "application/json"},
            body,
        )
        if not 200 <= status < 300:
            self._raise_http(status)
        try:
            response = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise UpstreamError("Fastmail API response is not JSON", 502) from None
        if not isinstance(response, dict):
            raise UpstreamError("Fastmail API response is not an object", 502)
        method_responses = response.get("methodResponses")
        if not isinstance(method_responses, list):
            raise UpstreamError("Fastmail API response has no methodResponses", 502)
        selected: Any = None
        for item in method_responses:
            if isinstance(item, list) and len(item) == 3 and item[2] == call_id:
                selected = item
                break
        if selected is None:
            raise UpstreamError("Fastmail API response has no matching call id", 502)
        response_name, response_args, _response_id = selected
        if not isinstance(response_args, dict):
            raise UpstreamError("Fastmail API method response is malformed", 502)
        if response_name == "error":
            raise _provider_error(response_args)
        if response_name != method:
            raise UpstreamError("Fastmail API method response does not match", 502)
        return response_args
