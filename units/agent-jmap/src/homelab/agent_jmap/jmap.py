"""The pinned JMAP client: session discovery, batches, blobs and errors.

Every request goes to the fixed origin ``https://mail.thundermail.com`` with
HTTP Basic derived from the request's single accepted password header. The
client refuses redirects, validates returned API/upload/download URLs against
that origin, and never logs headers or raw upstream error bodies.
"""

from __future__ import annotations

import base64
import http.client
import json
import re
import ssl
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FIXED_ORIGIN = "https://mail.thundermail.com"
FIXED_HOST = "mail.thundermail.com"
ACCOUNT = "smores@thundermail.com"
SESSION_PATH = "/jmap/session"
FALLBACK_SESSION_PATH = "/.well-known/jmap"
CORE_CAPABILITY = "urn:ietf:params:jmap:core"
MAIL_CAPABILITY = "urn:ietf:params:jmap:mail"
SIEVE_CAPABILITY = "urn:ietf:params:jmap:sieve"
BLOB_CAPABILITY = "urn:ietf:params:jmap:blob"
CALENDAR_CAPABILITY = "urn:ietf:params:jmap:calendars"

_PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9]*)\}")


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
    """A validated JMAP session resource on the fixed origin."""

    api_url: str
    upload_url: str | None
    download_url: str | None
    capabilities: frozenset[str]
    account_capabilities: Mapping[str, frozenset[str]]
    primary: Mapping[str, str]
    accounts: frozenset[str]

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
            raise RequestError(f"Thundermail does not advertise the JMAP {label} capability", 400)
        account = self.primary.get(capability)
        if not isinstance(account, str) or not account:
            raise RequestError(f"Thundermail has no primary account for JMAP {label}", 400)
        if account not in self.accounts:
            raise UpstreamError(f"Thundermail named an unknown JMAP {label} account", 502)
        if not self.supports(capability, account):
            raise RequestError(
                f"Thundermail does not advertise the JMAP {label} capability for the account",
                400,
            )
        return account


def _basic(password: str) -> str:
    token = base64.b64encode(f"{ACCOUNT}:{password}".encode()).decode("ascii")
    return f"Basic {token}"


def _origin_url(value: Any, label: str) -> str:
    """Return an absolute URL on the fixed origin or refuse it.

    Relative paths beginning with one slash resolve against the fixed origin;
    absolute URLs must carry the exact https origin. Other schemes, hosts,
    ports, userinfo, fragments, backslashes and control or whitespace characters
    are refused.
    """
    if not isinstance(value, str) or not value.strip():
        raise UpstreamError(f"Thundermail {label} URL is missing", 502)
    text = value.strip()
    if any(ord(char) <= 0x20 or ord(char) == 0x7F or char == "\\" for char in text):
        raise UpstreamError(f"Thundermail {label} URL is malformed", 502)
    if text.startswith("//"):
        raise UpstreamError(f"Thundermail {label} URL is not on the fixed origin", 502)
    candidate = FIXED_ORIGIN + text if text.startswith("/") else text
    parsed = urllib.parse.urlsplit(candidate)
    if (
        parsed.scheme != "https"
        or parsed.hostname != FIXED_HOST
        or parsed.netloc not in (FIXED_HOST, f"{FIXED_HOST}:443")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or not parsed.path.startswith("/")
    ):
        raise UpstreamError(
            f"Thundermail {label} URL is not on the fixed origin {FIXED_ORIGIN}",
            502,
        )
    return candidate


def _parse_session(payload: Any) -> Session:
    if not isinstance(payload, dict):
        raise UpstreamError("Thundermail session is not a JSON object", 502)
    api_url = _origin_url(payload.get("apiUrl"), "apiUrl")
    upload_raw = payload.get("uploadUrl")
    download_raw = payload.get("downloadUrl")
    upload_url = None if upload_raw is None else _origin_url(upload_raw, "uploadUrl")
    download_url = None if download_raw is None else _origin_url(download_raw, "downloadUrl")
    raw_capabilities = payload.get("capabilities")
    if not isinstance(raw_capabilities, dict):
        raise UpstreamError("Thundermail session has no capabilities object", 502)
    capabilities = frozenset(key for key in raw_capabilities if isinstance(key, str) and key)
    raw_accounts = payload.get("accounts")
    if not isinstance(raw_accounts, dict):
        raise UpstreamError("Thundermail session has no accounts object", 502)
    accounts = frozenset(key for key in raw_accounts if isinstance(key, str) and key)
    if len(accounts) != len(raw_accounts):
        raise UpstreamError("Thundermail session has a malformed account id", 502)
    account_capabilities: dict[str, frozenset[str]] = {}
    for account_id, raw_account in raw_accounts.items():
        if not isinstance(raw_account, dict):
            raise UpstreamError("Thundermail session has a malformed account", 502)
        account_caps_raw = raw_account.get("accountCapabilities")
        if not isinstance(account_caps_raw, dict):
            raise UpstreamError("Thundermail session account has no accountCapabilities", 502)
        account_capabilities[account_id] = frozenset(
            key for key in account_caps_raw if isinstance(key, str) and key
        )
    raw_primary = payload.get("primaryAccounts", {})
    if not isinstance(raw_primary, dict):
        raise UpstreamError("Thundermail session has a malformed primaryAccounts map", 502)
    primary: dict[str, str] = {}
    for capability, account_id in raw_primary.items():
        if not isinstance(capability, str) or not isinstance(account_id, str):
            raise UpstreamError("Thundermail session has a malformed primaryAccounts entry", 502)
        if account_id and account_id not in accounts:
            raise UpstreamError("Thundermail session names an unknown primary account", 502)
        primary[capability] = account_id
    return Session(
        api_url=api_url,
        upload_url=upload_url,
        download_url=download_url,
        capabilities=capabilities,
        account_capabilities=account_capabilities,
        primary=primary,
        accounts=accounts,
    )


def _expand_template(template: str, values: Mapping[str, str], label: str) -> str:
    placeholders = set(_PLACEHOLDER.findall(template))
    unknown = placeholders - set(values)
    if unknown:
        raise UpstreamError(f"Thundermail session {label} URL has an unknown placeholder", 502)
    expanded = template
    for key, value in values.items():
        expanded = expanded.replace("{" + key + "}", urllib.parse.quote(value, safe=""))
    return _origin_url(expanded, label)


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
            raise UpstreamError(f"Thundermail {section} response is malformed", 502)
        for entry in entries.values():
            raise ProviderError(f"{section}: {_set_error_message(entry)}", 400)


class HttpsTransport:
    """One HTTPS connection per request to the already-validated fixed origin."""

    def __init__(self, timeout: float = 30.0) -> None:
        self.timeout = timeout

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        parsed = urllib.parse.urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != FIXED_HOST
            or parsed.netloc not in (FIXED_HOST, f"{FIXED_HOST}:443")
        ):
            raise TransportError("refusing to send a request off the fixed origin")
        target = parsed.path or "/"
        if parsed.query:
            target += "?" + parsed.query
        connection = http.client.HTTPSConnection(
            parsed.hostname, parsed.port or 443, timeout=self.timeout
        )
        try:
            connection.request(method, target, body=body, headers=dict(headers))
            response = connection.getresponse()
            payload = response.read()
            response_headers = {name.lower(): value for name, value in response.getheaders()}
            return response.status, response_headers, payload
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise TransportError(
                f"Thundermail transport failed: {exc.__class__.__name__}"
            ) from None
        finally:
            connection.close()


class JMAPClient:
    """Session discovery, batched JMAP calls and blob transfer.

    The password is only accepted as a method argument and is never stored on
    the client or a Session; every Authorization header is computed per call.
    """

    def __init__(self, transport: Any = None) -> None:
        self._transport = transport if transport is not None else HttpsTransport()

    def _request(
        self,
        password: str,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        target = _origin_url(url, "request")
        request_headers = {
            "Authorization": _basic(password),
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
                f"Thundermail transport failed: {exc.__class__.__name__}", 502
            ) from None
        if not isinstance(status, int) or not isinstance(response_body, (bytes, bytearray)):
            raise UpstreamError("Thundermail transport returned a malformed response", 502)
        if 300 <= status <= 399:
            raise UpstreamError("Thundermail redirect refused", 502)
        return status, response_headers, bytes(response_body)

    @staticmethod
    def _raise_http(status: int) -> None:
        if status in (401, 403):
            raise ProviderError("Thundermail authentication failed", status)
        if 400 <= status < 500:
            raise ProviderError(f"Thundermail rejected the request (HTTP {status})", status)
        raise UpstreamError(f"Thundermail request failed (HTTP {status})", 502)

    def session(self, password: str) -> Session:
        """GET the fixed session resource, accepting no redirects."""
        last_status = 404
        for path in (SESSION_PATH, FALLBACK_SESSION_PATH):
            status, _headers, body = self._request(password, "GET", FIXED_ORIGIN + path)
            if status == 200:
                try:
                    payload = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise UpstreamError("Thundermail session is not JSON", 502) from None
                return _parse_session(payload)
            if status == 404:
                last_status = status
                continue
            self._raise_http(status)
        raise ProviderError("Thundermail JMAP session was not found", last_status)

    def call(
        self,
        session: Session,
        password: str,
        capability: str,
        method: str,
        arguments: Mapping[str, Any],
        call_id: str = "0",
        extra_using: Sequence[str] = (),
    ) -> dict[str, Any]:
        using: list[str] = [CORE_CAPABILITY]
        for capability_name in (capability, *extra_using):
            if capability_name and capability_name not in using:
                using.append(capability_name)
        payload = {
            "using": using,
            "methodCalls": [[method, dict(arguments), call_id]],
        }
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        status, _headers, response_body = self._request(
            password,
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
            raise UpstreamError("Thundermail API response is not JSON", 502) from None
        if not isinstance(response, dict):
            raise UpstreamError("Thundermail API response is not an object", 502)
        method_responses = response.get("methodResponses")
        if not isinstance(method_responses, list):
            raise UpstreamError("Thundermail API response has no methodResponses", 502)
        selected: Any = None
        for item in method_responses:
            if isinstance(item, list) and len(item) == 3 and item[2] == call_id:
                selected = item
                break
        if selected is None:
            raise UpstreamError("Thundermail API response has no matching call id", 502)
        response_name, response_args, _response_id = selected
        if not isinstance(response_args, dict):
            raise UpstreamError("Thundermail API method response is malformed", 502)
        if response_name == "error":
            raise _provider_error(response_args)
        if response_name != method:
            raise UpstreamError("Thundermail API method response does not match", 502)
        return response_args

    def upload_blob(
        self,
        session: Session,
        password: str,
        account_id: str,
        data: bytes,
        content_type: str = "application/sieve",
    ) -> str:
        if session.upload_url is None:
            raise UpstreamError("Thundermail session has no uploadUrl", 502)
        target = _expand_template(session.upload_url, {"accountId": account_id}, "uploadUrl")
        status, _headers, response_body = self._request(
            password,
            "POST",
            target,
            {"Content-Type": content_type},
            data,
        )
        if not 200 <= status < 300:
            self._raise_http(status)
        try:
            payload = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise UpstreamError("Thundermail upload response is not JSON", 502) from None
        if not isinstance(payload, dict):
            raise UpstreamError("Thundermail upload response is not an object", 502)
        blob_id = payload.get("blobId")
        if not isinstance(blob_id, str) or not blob_id:
            raise UpstreamError("Thundermail upload response has no blobId", 502)
        return blob_id

    def download_blob(
        self,
        session: Session,
        password: str,
        account_id: str,
        blob_id: str,
        name: str = "script.sieve",
        content_type: str = "application/sieve",
    ) -> bytes:
        if session.download_url is None:
            raise UpstreamError("Thundermail session has no downloadUrl", 502)
        target = _expand_template(
            session.download_url,
            {
                "accountId": account_id,
                "blobId": blob_id,
                "name": name,
                "type": content_type,
                "accept": content_type,
            },
            "downloadUrl",
        )
        status, _headers, body = self._request(
            password,
            "GET",
            target,
            {"Accept": content_type},
        )
        if status != 200:
            self._raise_http(status)
        return body

    def blob_get(
        self,
        session: Session,
        password: str,
        account_id: str,
        blob_id: str,
        as_text: bool = True,
    ) -> dict[str, Any]:
        """Fetch a blob through the RFC 9404 Blob/get method."""
        property_name = "data:asText" if as_text else "data:asBase64"
        response = self.call(
            session,
            password,
            BLOB_CAPABILITY,
            "Blob/get",
            {
                "accountId": account_id,
                "ids": [blob_id],
                "properties": [property_name, "size"],
            },
            extra_using=(BLOB_CAPABILITY,),
        )
        not_found = response.get("notFound")
        if isinstance(not_found, list) and blob_id in not_found:
            raise ProviderError("blob not found", 404)
        listed = response.get("list")
        if not isinstance(listed, list):
            raise UpstreamError("Thundermail Blob/get returned no list", 502)
        for item in listed:
            if isinstance(item, dict) and item.get("id") == blob_id:
                data = item.get(property_name)
                if not isinstance(data, str):
                    raise UpstreamError("Thundermail Blob/get returned no data", 502)
                return item
        raise ProviderError("blob not found", 404)
