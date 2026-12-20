"""The pinned JMAP client: origins, redirects, batches, blobs and error mapping."""

from __future__ import annotations

import json

import pytest
from homelab.agent_jmap import jmap
from homelab.agent_jmap.jmap import (
    ACCOUNT,
    BLOB_CAPABILITY,
    CORE_CAPABILITY,
    FALLBACK_SESSION_PATH,
    FIXED_ORIGIN,
    MAIL_CAPABILITY,
    SESSION_PATH,
    SIEVE_CAPABILITY,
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
    PASSWORD,
    FakeTransport,
    default_session_payload,
    expected_basic,
)


def test_fixed_origin_and_account_are_constants() -> None:
    assert FIXED_ORIGIN == "https://mail.thundermail.com"
    assert ACCOUNT == "smores@thundermail.com"


def test_session_discovery_uses_fixed_origin_and_basic_auth() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    assert session.api_url == "https://mail.thundermail.com/jmap/api/"
    assert session.upload_url is not None
    assert session.download_url is not None
    assert MAIL_CAPABILITY in session.capabilities
    assert SIEVE_CAPABILITY in session.capabilities
    assert session.primary_account(MAIL_CAPABILITY, "mail") == "acct-1"
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == FIXED_ORIGIN + SESSION_PATH
    assert call["headers"]["Authorization"] == expected_basic()
    assert call["headers"]["Accept"] == "application/json"


def test_session_falls_back_to_well_known_when_direct_path_is_absent() -> None:
    transport = FakeTransport()
    transport.session_path = FALLBACK_SESSION_PATH
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    assert session.primary_account(SIEVE_CAPABILITY, "Sieve") == "acct-1"
    assert [call["url"] for call in transport.calls] == [
        FIXED_ORIGIN + SESSION_PATH,
        FIXED_ORIGIN + FALLBACK_SESSION_PATH,
    ]
    assert all(call["headers"]["Authorization"] == expected_basic() for call in transport.calls)


def test_session_refuses_redirects_without_following_them() -> None:
    transport = FakeTransport()
    transport.raw_hook = lambda method, url, headers, body: (
        302,
        {"location": "https://evil.example/jmap"},
        b"",
    )
    client = JMAPClient(transport)
    with pytest.raises(UpstreamError) as raised:
        client.session(PASSWORD)
    assert raised.value.status == 502
    assert "redirect refused" in str(raised.value)
    assert len(transport.calls) == 1
    assert transport.calls[0]["url"] == FIXED_ORIGIN + SESSION_PATH


def test_api_call_refuses_redirects_without_following() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    transport.calls.clear()

    def redirect(method: str, url: str, headers: dict[str, str], body: bytes | None):
        return 307, {"location": FIXED_ORIGIN + "/elsewhere"}, b""

    transport.raw_hook = redirect
    with pytest.raises(UpstreamError) as raised:
        client.call(session, PASSWORD, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 502
    assert "redirect refused" in str(raised.value)
    assert [call["url"] for call in transport.calls] == [session.api_url]


@pytest.mark.parametrize(
    "field",
    ["apiUrl", "uploadUrl", "downloadUrl"],
)
@pytest.mark.parametrize(
    "bad_url",
    [
        "https://evil.example/jmap",
        "http://mail.thundermail.com/jmap",
        "https://mail.thundermail.com:8443/jmap",
        "https://user@mail.thundermail.com/jmap",
        "https://mail.thundermail.com.evil.example/jmap",
        "//evil.example/jmap",
        "https://mail.thundermail.com/jmap#fragment",
        "https://mail.thundermail.com\\@evil.example/jmap",
        "https://mail.thundermail.com/jmap with space",
        "https://mail.thundermail.com/jmap\r\nInjected: yes",
    ],
)
def test_non_origin_session_urls_are_refused(field: str, bad_url: str) -> None:
    payload = default_session_payload()
    payload[field] = bad_url
    with pytest.raises(UpstreamError) as raised:
        _parse_session(payload)
    assert raised.value.status == 502


def test_relative_session_urls_resolve_on_the_fixed_origin() -> None:
    payload = default_session_payload()
    payload["apiUrl"] = "/jmap/api/"
    payload["uploadUrl"] = "/jmap/upload/{accountId}/"
    payload["downloadUrl"] = "/jmap/download/{accountId}/{blobId}/{name}"
    session = _parse_session(payload)
    assert session.api_url == "https://mail.thundermail.com/jmap/api/"
    assert session.upload_url == "https://mail.thundermail.com/jmap/upload/{accountId}/"
    assert (
        session.download_url
        == "https://mail.thundermail.com/jmap/download/{accountId}/{blobId}/{name}"
    )


def test_origin_url_refuses_missing_and_malformed_values() -> None:
    for value in (None, "", "   ", "ftp://mail.thundermail.com/x", "/x#y"):
        with pytest.raises(UpstreamError):
            _origin_url(value, "request")


def test_https_transport_refuses_off_origin_urls_before_connecting() -> None:
    transport = HttpsTransport()
    for url in (
        "https://evil.example/",
        "http://mail.thundermail.com/",
        "https://mail.thundermail.com:8443/",
        "https://user@mail.thundermail.com/",
    ):
        with pytest.raises(TransportError):
            transport.request("GET", url, {})


def test_session_missing_returns_provider_404() -> None:
    transport = FakeTransport()
    transport.raw_hook = lambda method, url, headers, body: (404, {}, b"{}")
    client = JMAPClient(transport)
    with pytest.raises(ProviderError) as raised:
        client.session(PASSWORD)
    assert raised.value.status == 404
    assert [call["url"] for call in transport.calls] == [
        FIXED_ORIGIN + SESSION_PATH,
        FIXED_ORIGIN + FALLBACK_SESSION_PATH,
    ]


def test_batch_call_sends_using_account_and_basic_header() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    transport.calls.clear()
    response = client.call(
        session,
        PASSWORD,
        MAIL_CAPABILITY,
        "Mailbox/get",
        {"accountId": "acct-1", "properties": ["id", "name"]},
        extra_using=(BLOB_CAPABILITY,),
    )
    assert response["accountId"] == "acct-1"
    assert len(transport.calls) == 1
    call = transport.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == FIXED_ORIGIN + "/jmap/api/"
    assert call["headers"]["Authorization"] == expected_basic()
    assert call["headers"]["Content-Type"] == "application/json"
    payload = json.loads(call["body"].decode())
    assert payload["using"] == [CORE_CAPABILITY, MAIL_CAPABILITY, BLOB_CAPABILITY]
    assert payload["methodCalls"] == [
        ["Mailbox/get", {"accountId": "acct-1", "properties": ["id", "name"]}, "0"]
    ]


def test_method_error_response_maps_to_provider_4xx() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "error",
        {"type": "unknownMethod", "description": "not supported"},
    )
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    with pytest.raises(ProviderError) as raised:
        client.call(session, PASSWORD, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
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
    session = client.session(PASSWORD)
    transport.raw_hook = lambda method, url, headers, body: (status, {}, b"upstream body")
    with pytest.raises(error_class) as raised:
        client.call(session, PASSWORD, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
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
    session = client.session(PASSWORD)
    transport.raw_hook = lambda method, url, headers, body: raw
    with pytest.raises(UpstreamError) as raised:
        client.call(session, PASSWORD, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 502


def test_transport_faults_are_upstream_502() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)

    def broken(method: str, url: str, headers: dict[str, str], body: bytes | None):
        raise OSError("secret-path-error")

    transport.raw_hook = broken
    with pytest.raises(UpstreamError) as raised:
        client.call(session, PASSWORD, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert raised.value.status == 502
    assert "OSError" in str(raised.value)
    assert "secret-path-error" not in str(raised.value)


def test_upload_and_download_expand_templates_on_fixed_origin() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    transport.calls.clear()
    blob_id = client.upload_blob(session, PASSWORD, "acct-1", b"keep;\n")
    assert blob_id == "b-upload-1"
    upload = transport.calls[0]
    assert upload["method"] == "POST"
    assert upload["url"] == FIXED_ORIGIN + "/jmap/upload/acct-1/"
    assert upload["headers"]["Authorization"] == expected_basic()
    assert upload["headers"]["Content-Type"] == "application/sieve"
    assert upload["body"] == b"keep;\n"

    transport.calls.clear()
    body = client.download_blob(session, PASSWORD, "acct-1", blob_id, name="agent rules.sieve")
    assert body == b"keep;\n"
    download = transport.calls[0]
    assert download["method"] == "GET"
    assert download["url"].startswith(FIXED_ORIGIN + "/jmap/download/acct-1/b-upload-1/")
    assert "{" not in download["url"]
    assert "type=application%2Fsieve" in download["url"]
    assert "accept=application%2Fsieve" in download["url"]
    assert download["headers"]["Authorization"] == expected_basic()
    assert download["headers"]["Accept"] == "application/sieve"


def test_missing_blob_urls_and_unknown_placeholders_are_faults() -> None:
    payload = default_session_payload()
    del payload["uploadUrl"]
    del payload["downloadUrl"]
    session = _parse_session(payload)
    transport = FakeTransport()
    client = JMAPClient(transport)
    with pytest.raises(UpstreamError):
        client.upload_blob(session, PASSWORD, "acct-1", b"keep;\n")
    with pytest.raises(UpstreamError):
        client.download_blob(session, PASSWORD, "acct-1", "b-main")

    payload = default_session_payload()
    payload["uploadUrl"] = FIXED_ORIGIN + "/jmap/upload/{unknown}/"
    session = _parse_session(payload)
    with pytest.raises(UpstreamError):
        client.upload_blob(session, PASSWORD, "acct-1", b"keep;\n")
    assert transport.calls == []


def test_blob_get_uses_rfc_9404_method_and_handles_missing() -> None:
    payload = default_session_payload()
    del payload["downloadUrl"]
    session = _parse_session(payload)
    transport = FakeTransport()
    client = JMAPClient(transport)
    transport.calls.clear()
    item = client.blob_get(session, PASSWORD, "acct-1", "b-main")
    assert item["id"] == "b-main"
    assert item["data:asText"].startswith('require "include";')
    args, using = transport.api_bodies("Blob/get")[0]
    assert using == [CORE_CAPABILITY, BLOB_CAPABILITY]
    assert args == {
        "accountId": "acct-1",
        "ids": ["b-main"],
        "properties": ["data:asText", "size"],
    }
    with pytest.raises(ProviderError) as raised:
        client.blob_get(session, PASSWORD, "acct-1", "b-missing")
    assert raised.value.status == 404


def test_blob_get_malformed_or_missing_data_is_fault() -> None:
    payload = default_session_payload()
    del payload["downloadUrl"]
    session = _parse_session(payload)

    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: ("Blob/get", {"list": "bad"})
    client = JMAPClient(transport)
    with pytest.raises(UpstreamError):
        client.blob_get(session, PASSWORD, "acct-1", "b-main")

    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "Blob/get",
        {"list": [{"id": "b-main"}]},
    )
    client = JMAPClient(transport)
    with pytest.raises(UpstreamError):
        client.blob_get(session, PASSWORD, "acct-1", "b-main")


def test_account_selection_requires_capability_primary_and_account_capability() -> None:
    payload = default_session_payload()
    del payload["primaryAccounts"][MAIL_CAPABILITY]
    session = _parse_session(payload)
    with pytest.raises(RequestError) as raised:
        session.primary_account(MAIL_CAPABILITY, "mail")
    assert raised.value.status == 400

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


def test_client_and_session_hold_no_password() -> None:
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    client.call(session, PASSWORD, MAIL_CAPABILITY, "Mailbox/get", {"accountId": "acct-1"})
    assert PASSWORD not in repr(client.__dict__)
    assert PASSWORD not in repr(session)
    assert "password" not in repr(session).lower()
    assert set(session.__dataclass_fields__) == {
        "api_url",
        "upload_url",
        "download_url",
        "capabilities",
        "account_capabilities",
        "primary",
        "accounts",
    }
    # The Authorization header is derived per call, not stored as an attribute.
    for call in transport.calls:
        assert call["headers"]["Authorization"] == expected_basic()


def test_fixed_origin_ignores_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_JMAP_ORIGIN", "https://evil.example")
    monkeypatch.setenv("AGENT_JMAP_URL", "https://evil.example")
    monkeypatch.setenv("AGENT_JMAP_ACCOUNT", "attacker@evil.example")
    transport = FakeTransport()
    client = JMAPClient(transport)
    client.session(PASSWORD)
    assert all(call["url"].startswith(FIXED_ORIGIN + "/") for call in transport.calls)
    assert transport.calls[0]["headers"]["Authorization"] == expected_basic()
    assert jmap.ACCOUNT == "smores@thundermail.com"
