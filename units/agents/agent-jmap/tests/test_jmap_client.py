"""The pinned JMAP client: origins, redirects, batches and error mapping."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from homelab.agent_jmap import jmap
from homelab.agent_jmap.jmap import (
    CORE_CAPABILITY,
    FALLBACK_SESSION_PATH,
    MAIL_CAPABILITY,
    SESSION_HOST,
    SESSION_ORIGIN,
    SESSION_PATH,
    AdapterError,
    HttpsTransport,
    JMAPClient,
    ProviderError,
    RequestError,
    TransportError,
    UpstreamError,
    _origin_url,
    _parse_session,
)
from jmap_fixture import (
    TOKEN,
    FakeTransport,
    default_session_payload,
    expected_bearer,
)


def test_fixed_session_origin_is_a_constant_with_no_account_or_basic_helper() -> None:
    assert SESSION_ORIGIN == "https://api.fastmail.com"
    assert SESSION_HOST == "api.fastmail.com"
    assert not hasattr(jmap, "ACCOUNT")
    assert not hasattr(jmap, "_basic")


def test_session_discovery_uses_fixed_origin_and_bearer_auth() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    assert session.api_url == "https://phl.api.fastmail.com/jmap/api/"
    assert session.api_origin == "https://phl.api.fastmail.com"
    assert not hasattr(session, "upload_url")
    assert not hasattr(session, "download_url")
    assert MAIL_CAPABILITY in session.capabilities
    assert session.primary_account(MAIL_CAPABILITY, "mail") == "acct-1"
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == SESSION_ORIGIN + SESSION_PATH
    assert call["headers"]["Authorization"] == expected_bearer()
    assert call["headers"]["Accept"] == "application/json"


def test_session_falls_back_to_well_known_when_direct_path_is_absent() -> None:
    transport = FakeTransport()
    transport.session_path = FALLBACK_SESSION_PATH
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    assert session.primary_account(MAIL_CAPABILITY, "mail") == "acct-1"
    assert [call["url"] for call in transport.calls] == [
        SESSION_ORIGIN + SESSION_PATH,
        SESSION_ORIGIN + FALLBACK_SESSION_PATH,
    ]
    assert all(call["headers"]["Authorization"] == expected_bearer() for call in transport.calls)


def test_session_refuses_redirects_without_following_them() -> None:
    transport = FakeTransport()
    transport.raw_hook = lambda method, url, headers, body: (
        302,
        {"location": "https://evil.example/jmap"},
        b"",
    )
    client = JMAPClient(transport)
    with pytest.raises(UpstreamError) as raised:
        client.session(TOKEN)
    assert raised.value.status == 502
    assert "redirect refused" in str(raised.value)
    assert len(transport.calls) == 1
    assert transport.calls[0]["url"] == SESSION_ORIGIN + SESSION_PATH


def test_api_call_refuses_redirects_without_following() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    transport.calls.clear()

    def redirect(method: str, url: str, headers: dict[str, str], body: bytes | None):
        return 307, {"location": "https://api.fastmail.com/elsewhere"}, b""

    transport.raw_hook = redirect
    with pytest.raises(UpstreamError) as raised:
        client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 502
    assert "redirect refused" in str(raised.value)
    assert [call["url"] for call in transport.calls] == [session.api_url]


@pytest.mark.parametrize(
    "api_url",
    [
        "https://api.fastmail.com/jmap/api/",
        "https://phl.api.fastmail.com/jmap/api/",
        "https://us-west.api.fastmail.com/jmap/api/",
        "https://phl.api.fastmail.com:443/jmap/api/",
    ],
)
def test_session_api_url_accepts_global_host_and_single_regional_label(api_url: str) -> None:
    payload = default_session_payload()
    payload["apiUrl"] = api_url
    session = _parse_session(payload)
    assert session.api_url == api_url
    host = api_url.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
    assert session.api_origin == f"https://{host}"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://evil.example/jmap",
        "http://api.fastmail.com/jmap",
        "http://phl.api.fastmail.com/jmap",
        "https://api.fastmail.com:8443/jmap",
        "https://phl.api.fastmail.com:80/jmap",
        "https://user@api.fastmail.com/jmap",
        "https://user:password@phl.api.fastmail.com/jmap",
        "https://api.fastmail.com.evil.example/jmap",
        "https://phl.api.fastmail.com.evil.example/jmap",
        "https://www.fastmail.com/jmap",
        "https://evil.phl.api.fastmail.com/jmap",
        "https://phl.us.api.fastmail.com/jmap",
        "https://-phl.api.fastmail.com/jmap",
        "https://phl-.api.fastmail.com/jmap",
        "https://api.fastmail.com",
        "//evil.example/jmap",
        "https://api.fastmail.com/jmap#fragment",
        "https://api.fastmail.com/jmap#",
        "https://api.fastmail.com\\@evil.example/jmap",
        "https://api.fastmail.com/jmap with space",
        " https://api.fastmail.com/jmap",
        "https://api.fastmail.com/jmap\r\nInjected: yes",
        "jmap/api",
    ],
)
def test_non_allowed_session_api_urls_are_refused(bad_url: str) -> None:
    payload = default_session_payload()
    payload["apiUrl"] = bad_url
    with pytest.raises(UpstreamError) as raised:
        _parse_session(payload)
    assert raised.value.status == 502


def test_upload_and_download_urls_are_ignored_and_never_contacted() -> None:
    payload = default_session_payload()
    payload["uploadUrl"] = "https://www.fastmailusercontent.com/upload/{accountId}/"
    payload["downloadUrl"] = "https://evil.example/download/{accountId}/{blobId}"
    session = _parse_session(payload)
    assert session.api_origin == "https://phl.api.fastmail.com"
    assert "fastmailusercontent.com" not in repr(session)
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert [call["url"] for call in transport.calls] == [
        SESSION_ORIGIN + SESSION_PATH,
        "https://phl.api.fastmail.com/jmap/api/",
    ]
    assert not any("fastmailusercontent.com" in call["url"] for call in transport.calls)


def test_relative_api_url_resolves_only_against_the_session_origin() -> None:
    payload = default_session_payload()
    payload["apiUrl"] = "/jmap/api/"
    payload["uploadUrl"] = "/jmap/upload/{accountId}/"
    payload["downloadUrl"] = "/jmap/download/{accountId}/{blobId}/{name}"
    session = _parse_session(payload)
    assert session.api_url == "https://api.fastmail.com/jmap/api/"
    assert session.api_origin == "https://api.fastmail.com"


def test_origin_url_refuses_missing_and_malformed_values() -> None:
    for value in (None, "", "   ", "ftp://api.fastmail.com/x", "/x#y", "/x"):
        with pytest.raises(UpstreamError):
            _origin_url(value, "request")


def test_origin_url_pins_the_exact_session_selected_origin() -> None:
    assert (
        _origin_url(
            "https://phl.api.fastmail.com/jmap/api/",
            "request",
            "https://phl.api.fastmail.com",
        )
        == "https://phl.api.fastmail.com/jmap/api/"
    )
    for origin, value in (
        ("https://phl.api.fastmail.com", "https://api.fastmail.com/jmap/api/"),
        ("https://api.fastmail.com", "https://phl.api.fastmail.com/jmap/api/"),
        ("https://phl.api.fastmail.com", "https://evil.example/jmap/api/"),
        ("https://evil.example", "https://evil.example/jmap/api/"),
        ("http://phl.api.fastmail.com", "http://phl.api.fastmail.com/jmap/api/"),
    ):
        with pytest.raises(UpstreamError):
            _origin_url(value, "request", origin)


def test_call_refuses_tampered_session_origin_or_off_origin_api_url() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    transport.calls.clear()
    for tampered in (
        replace(session, api_url="https://api.fastmail.com/jmap/api/"),
        replace(session, api_url="https://evil.example/jmap/api/"),
        replace(session, origin="https://evil.example"),
        replace(session, origin="http://phl.api.fastmail.com"),
    ):
        with pytest.raises(UpstreamError) as raised:
            client.call(
                tampered,
                TOKEN,
                MAIL_CAPABILITY,
                "Mailbox/get",
                {"accountId": "acct-1"},
            )
        assert raised.value.status == 502
    assert transport.calls == []


def test_https_transport_refuses_off_origin_urls_before_connecting() -> None:
    transport = HttpsTransport()
    for url in (
        "https://evil.example/",
        "http://api.fastmail.com/",
        "https://api.fastmail.com:8443/",
        "https://user@api.fastmail.com/",
        "https://evil.phl.api.fastmail.com/",
        "https://phl.api.fastmail.com/jmap#fragment",
        "https://phl.api.fastmail.com\\@evil.example/",
    ):
        with pytest.raises(TransportError):
            transport.request("GET", url, {})


def test_session_missing_returns_provider_404() -> None:
    transport = FakeTransport()
    transport.raw_hook = lambda method, url, headers, body: (404, {}, b"{}")
    client = JMAPClient(transport)
    with pytest.raises(ProviderError) as raised:
        client.session(TOKEN)
    assert raised.value.status == 404
    assert [call["url"] for call in transport.calls] == [
        SESSION_ORIGIN + SESSION_PATH,
        SESSION_ORIGIN + FALLBACK_SESSION_PATH,
    ]


def test_batch_call_sends_using_account_and_bearer_header_to_regional_host() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    transport.calls.clear()
    response = client.call(
        session,
        TOKEN,
        MAIL_CAPABILITY,
        "Mailbox/get",
        {"accountId": "acct-1", "properties": ["id", "name"]},
    )
    assert response["accountId"] == "acct-1"
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "https://phl.api.fastmail.com/jmap/api/"
    assert call["headers"]["Authorization"] == expected_bearer()
    assert call["headers"]["Content-Type"] == "application/json"
    payload = json.loads(call["body"].decode())
    assert payload["using"] == [CORE_CAPABILITY, MAIL_CAPABILITY]
    assert payload["methodCalls"] == [
        ["Mailbox/get", {"accountId": "acct-1", "properties": ["id", "name"]}, "0"]
    ]


def test_bare_api_host_session_sends_later_call_to_that_host() -> None:
    transport = FakeTransport()
    transport.session_payload["apiUrl"] = "https://api.fastmail.com/jmap/api/"
    transport.api_url = "https://api.fastmail.com/jmap/api/"
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    transport.calls.clear()
    client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert [call["url"] for call in transport.calls] == ["https://api.fastmail.com/jmap/api/"]


def test_method_error_response_maps_to_provider_4xx() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "error",
        {"type": "unknownMethod", "description": "not supported"},
    )
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    with pytest.raises(ProviderError) as raised:
        client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 400
    assert "unknownMethod: not supported" in str(raised.value)


@pytest.mark.parametrize(
    ("status", "error_class", "expected_status"),
    [
        (401, ProviderError, 401),
        (403, ProviderError, 403),
        (400, ProviderError, 400),
        (429, ProviderError, 429),
        (500, UpstreamError, 502),
        (503, UpstreamError, 502),
    ],
)
def test_http_status_mapping_separates_provider_and_fault(
    status: int, error_class: type[AdapterError], expected_status: int
) -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    transport.raw_hook = lambda method, url, headers, body: (status, {}, b"upstream body")
    with pytest.raises(error_class) as raised:
        client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == expected_status
    assert "upstream body" not in str(raised.value)


@pytest.mark.parametrize(
    "raw",
    [
        (200, {}, b"not json"),
        (200, {}, json.dumps(["not", "an", "object"]).encode()),
        (200, {}, json.dumps({"methodResponses": "bad"}).encode()),
        (200, {}, json.dumps({"methodResponses": []}).encode()),
        (
            200,
            {},
            json.dumps({"methodResponses": [["Mailbox/get", {}, "other-call-id"]]}).encode(),
        ),
        (
            200,
            {},
            json.dumps({"methodResponses": [["Mailbox/get", "bad-args", "0"]]}).encode(),
        ),
        (
            200,
            {},
            json.dumps({"methodResponses": [["Mailbox/set", {}, "0"]]}).encode(),
        ),
    ],
)
def test_malformed_api_responses_are_upstream_faults(raw: tuple[int, dict, bytes]) -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    transport.raw_hook = lambda method, url, headers, body: raw
    with pytest.raises(UpstreamError) as raised:
        client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 502


def test_transport_faults_are_upstream_502() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)

    def broken(method: str, url: str, headers: dict[str, str], body: bytes | None):
        raise OSError("secret-path-error")

    transport.raw_hook = broken
    with pytest.raises(UpstreamError) as raised:
        client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 502
    assert "OSError" in str(raised.value)
    assert "secret-path-error" not in str(raised.value)


def test_account_selection_requires_capability_primary_and_account_capability() -> None:
    payload = default_session_payload()
    del payload["primaryAccounts"][MAIL_CAPABILITY]
    session = _parse_session(payload)
    with pytest.raises(RequestError) as raised:
        session.primary_account(MAIL_CAPABILITY, "mail")
    assert raised.value.status == 400
    assert str(raised.value).startswith("Fastmail ")

    payload = default_session_payload()
    del payload["capabilities"][MAIL_CAPABILITY]
    session = _parse_session(payload)
    with pytest.raises(RequestError):
        session.primary_account(MAIL_CAPABILITY, "mail")

    payload = default_session_payload()
    del payload["accounts"]["acct-1"]["accountCapabilities"][MAIL_CAPABILITY]
    session = _parse_session(payload)
    with pytest.raises(RequestError):
        session.primary_account(MAIL_CAPABILITY, "mail")

    payload = default_session_payload()
    payload["primaryAccounts"][MAIL_CAPABILITY] = "missing-account"
    with pytest.raises(UpstreamError):
        _parse_session(payload)


def test_session_requires_account_capabilities_on_every_account() -> None:
    payload = default_session_payload()
    del payload["accounts"]["acct-1"]["accountCapabilities"]
    with pytest.raises(UpstreamError) as raised:
        _parse_session(payload)
    assert raised.value.status == 502

    payload = default_session_payload()
    payload["accounts"]["acct-1"]["accountCapabilities"] = None
    with pytest.raises(UpstreamError):
        _parse_session(payload)


def test_client_and_session_hold_no_token() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(TOKEN)
    client.call(session, TOKEN, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert TOKEN not in repr(client.__dict__)
    assert TOKEN not in repr(session)
    assert "password" not in repr(session).lower()
    assert "token" not in repr(session).lower()
    assert set(session.__dataclass_fields__) == {
        "api_url",
        "origin",
        "capabilities",
        "account_capabilities",
        "primary",
        "accounts",
    }
    # The Authorization header is derived per call, not stored as an attribute.
    for call in transport.calls:
        assert call["headers"]["Authorization"] == expected_bearer()


def test_fixed_session_origin_ignores_environment_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_JMAP_ORIGIN", "https://evil.example")
    monkeypatch.setenv("AGENT_JMAP_URL", "https://evil.example")
    monkeypatch.setenv("AGENT_JMAP_ACCOUNT", "attacker@evil.example")
    transport = FakeTransport()
    client = JMAPClient(transport)
    client.session(TOKEN)
    assert all(
        call["url"].startswith((SESSION_ORIGIN + "/", "https://phl.api.fastmail.com/"))
        for call in transport.calls
    )
    assert transport.calls[0]["headers"]["Authorization"] == expected_bearer()
