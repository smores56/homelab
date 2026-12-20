"""The fixed listener, health probe, private header and safe error surface."""

from __future__ import annotations

import inspect
import logging
from pathlib import Path

import pytest
from homelab.agent_jmap import server
from homelab.agent_jmap.jmap import FIXED_ORIGIN, JMAPClient
from jmap_fixture import (
    OMIT,
    PASSWORD,
    FakeTransport,
    ServerHarness,
    expected_basic,
    raw_http,
)


def test_listener_constants_are_the_fixed_jmap_bridge_address() -> None:
    assert server.LISTEN_HOST == "10.89.77.3"
    assert server.LISTEN_PORT == 18013
    signature = inspect.signature(server.make_server)
    assert signature.parameters["host"].default == "10.89.77.3"
    assert signature.parameters["port"].default == 18013


def test_main_binds_only_the_fixed_address_and_refuses_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bound: list[tuple[tuple[str, int], JMAPClient]] = []

    class FakeServer:
        def __init__(self, address: tuple[str, int], client: JMAPClient) -> None:
            bound.append((address, client))
            self.server_address = address
            self.client = client

        def serve_forever(self) -> None:
            return None

        def server_close(self) -> None:
            return None

    monkeypatch.setattr(server, "AdapterServer", FakeServer)
    monkeypatch.setenv("AGENT_JMAP_HOST", "0.0.0.0")
    monkeypatch.setenv("AGENT_JMAP_PORT", "9999")
    monkeypatch.setenv("AGENT_JMAP_ORIGIN", "https://evil.example")
    assert server.main([]) == 0
    assert len(bound) == 1
    assert bound[0][0] == ("10.89.77.3", 18013)
    assert isinstance(bound[0][1], JMAPClient)

    with pytest.raises(SystemExit):
        server.main(["--host", "0.0.0.0"])
    assert len(bound) == 1


def test_production_source_never_binds_wildcard_or_reads_environment() -> None:
    root = Path(__file__).resolve().parents[1]
    package = root / "src" / "homelab" / "agent_jmap"
    text = "\n".join(path.read_text(encoding="utf-8") for path in package.glob("*.py"))
    assert "0.0.0.0" not in text
    assert "os.environ" not in text
    assert "getenv(" not in text
    containerfile = (root / "image" / "Containerfile").read_text(encoding="utf-8")
    assert "0.0.0.0" not in containerfile
    assert "PublishPort" not in containerfile


def test_healthz_is_the_only_probe() -> None:
    with ServerHarness() as harness:
        get = harness.request("GET", "/healthz", password=OMIT)
        assert get.status == 200
        assert get.body == {"status": "ok"}
        assert get.headers["content-type"] == "application/json"
        assert get.headers["cache-control"] == "no-store"
        head = harness.request("HEAD", "/healthz", password=OMIT)
        assert head.status == 200
        assert head.raw == b""
        post = harness.request("POST", "/healthz", password=OMIT, body=b"{}")
        assert post.status == 405
        assert post.headers["allow"] == "GET"
        assert harness.request("GET", "/healthz?x=1", password=OMIT).status == 400
        for path in ("/", "/mcp", "/tools", "/metrics", "/healthz/", "/readyz"):
            assert harness.request("GET", path, password=OMIT).status == 404
        assert harness.transport.calls == []


def test_routes_reject_queries_and_unknown_methods_without_upstream() -> None:
    with ServerHarness() as harness:
        query = harness.request("GET", "/mail/folders?x=1")
        assert query.status == 400
        assert "query" in query.body["error"]["message"]
        assert harness.request("PUT", "/mail/folders", password=OMIT).status == 405
        allowed = harness.request("PUT", "/mail/folders", password=OMIT).headers["allow"]
        assert allowed == "GET, POST"
        deactivate_get = harness.request("GET", "/sieve/scripts/deactivate", password=OMIT)
        assert deactivate_get.status == 405
        assert deactivate_get.headers["allow"] == "POST"
        activate_get = harness.request("GET", "/sieve/scripts/x/activate", password=OMIT)
        assert activate_get.status == 405
        assert activate_get.headers["allow"] == "POST"
        assert harness.request("GET", "/sieve/validate", password=OMIT).status == 405
        assert harness.transport.calls == []


def test_missing_header_is_4xx_and_never_reaches_provider() -> None:
    with ServerHarness() as harness:
        result = harness.request("GET", "/mail/folders", password=OMIT)
    assert result.status == 400
    assert result.body["error"]["code"] == 400
    assert "missing" in result.body["error"]["message"]
    assert harness.transport.calls == []


def test_duplicate_empty_and_whitespace_headers_are_refused(caplog) -> None:
    with ServerHarness() as harness:
        with caplog.at_level(logging.DEBUG, logger="agent-jmap"):
            duplicate = harness.request(
                "GET",
                "/mail/folders",
                header_items=[
                    ("x-thundermail-password", "first-value"),
                    ("x-thundermail-password", "second-value"),
                ],
            )
            empty = harness.request(
                "GET", "/mail/folders", header_items=[("x-thundermail-password", "")]
            )
            whitespace = harness.request(
                "GET", "/mail/folders", header_items=[("x-thundermail-password", "   ")]
            )
        assert duplicate.status == 400
        assert "duplicate" in duplicate.body["error"]["message"]
        assert empty.status == 400
        assert "empty" in empty.body["error"]["message"]
        assert whitespace.status == 400
        assert harness.transport.calls == []
        combined = caplog.text + duplicate.raw.decode() + empty.raw.decode()
        assert "first-value" not in combined
        assert "second-value" not in combined


def test_malformed_headers_fail_without_echoing_or_logging(caplog, capsys) -> None:
    with ServerHarness() as harness:
        with caplog.at_level(logging.DEBUG, logger="agent-jmap"):
            non_ascii = harness.request("GET", "/mail/folders", password="super-secret-pässwörd")
            raw_request = (
                b"POST /mail/folders HTTP/1.1\r\n"
                b"Host: agent-jmap\r\n"
                b"x-thundermail-password: bad\x01super-secret-value\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 2\r\n"
                b"Connection: close\r\n\r\n{}"
            )
            raw_result = raw_http(harness.port, raw_request)
        assert non_ascii.status == 400
        assert "control characters" in non_ascii.body["error"]["message"]
        assert b" 400 " in raw_result.split(b"\r\n", 1)[0]
        captured = capsys.readouterr()
        combined = (
            caplog.text + captured.out + captured.err + non_ascii.raw.decode() + raw_result.decode()
        )
        assert "super-secret-pässwörd" not in combined
        assert "super-secret-value" not in combined
        assert harness.transport.calls == []


def test_each_request_computes_basic_auth_per_request_without_logging(caplog, capsys) -> None:
    first = "first-signing-password"
    second = "second-signing-password"
    with ServerHarness() as harness:
        with caplog.at_level(logging.DEBUG, logger="agent-jmap"):
            one = harness.request("GET", "/mail/folders", password=first)
            two = harness.request("GET", "/mail/folders", password=second)
        assert one.status == 200
        assert two.status == 200
        assert len(harness.transport.calls) == 4
        auth = [call["headers"]["Authorization"] for call in harness.transport.calls]
        assert auth[0] == auth[1] == expected_basic(first)
        assert auth[2] == auth[3] == expected_basic(second)
        assert all(call["url"].startswith(FIXED_ORIGIN) for call in harness.transport.calls)
        captured = capsys.readouterr()
        combined = caplog.text + captured.out + captured.err + one.raw.decode() + two.raw.decode()
        assert first not in combined
        assert second not in combined
        assert first not in repr(harness.client.__dict__)
        assert second not in repr(harness.client.__dict__)


def test_no_credential_or_state_is_persisted_in_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with ServerHarness() as harness:
        assert harness.request("GET", "/mail/folders").status == 200
    assert list(tmp_path.rglob("*")) == []
    transport = FakeTransport()
    client = JMAPClient(transport)
    session = client.session(PASSWORD)
    assert PASSWORD not in repr(client.__dict__)
    assert PASSWORD not in repr(session)


def test_provider_error_containing_password_is_redacted(caplog, capsys) -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "error",
        {"type": "serverFail", "description": f"leaked {PASSWORD} in provider text"},
    )
    with ServerHarness(transport) as harness:
        with caplog.at_level(logging.DEBUG, logger="agent-jmap"):
            result = harness.request("GET", "/mail/folders")
        assert result.status == 400
        assert PASSWORD not in result.raw.decode()
        assert "[redacted]" in result.body["error"]["message"]
        captured = capsys.readouterr()
        assert PASSWORD not in caplog.text
        assert PASSWORD not in captured.out + captured.err
        # The upstream HTTP call did receive the Basic credential.
        assert all(call["headers"]["Authorization"] == expected_basic() for call in transport.calls)


def test_unexpected_exception_with_password_returns_fixed_500_without_leak(caplog, capsys) -> None:
    transport = FakeTransport()

    def explode(method: str, url: str, headers: dict[str, str], body: bytes | None):
        raise RuntimeError(f"secret {PASSWORD}")

    transport.raw_hook = explode
    with ServerHarness(transport) as harness:
        with caplog.at_level(logging.DEBUG, logger="agent-jmap"):
            result = harness.request("GET", "/mail/folders")
        assert result.status == 500
        assert result.body == {
            "error": {
                "message": "internal adapter error",
                "type": "agent_jmap_error",
                "code": 500,
            }
        }
        assert PASSWORD not in result.raw.decode()
        assert "RuntimeError" in caplog.text
        assert PASSWORD not in caplog.text
        captured = capsys.readouterr()
        assert PASSWORD not in captured.out + captured.err


def test_provider_401_is_4xx_json_without_upstream_body_or_secret() -> None:
    transport = FakeTransport()
    transport.raw_hook = lambda method, url, headers, body: (
        401,
        {"www-authenticate": "Basic"},
        b"upstream denied test-app-password",
    )
    with ServerHarness(transport) as harness:
        result = harness.request("GET", "/mail/folders")
    assert result.status == 401
    assert result.body["error"]["code"] == 401
    assert result.body["error"]["message"] == "Thundermail authentication failed"
    assert PASSWORD not in result.raw.decode()
    assert b"upstream denied" not in result.raw


def test_request_body_limits_are_refused() -> None:
    with ServerHarness() as harness:
        too_big = harness.request(
            "POST",
            "/sieve/validate",
            body=b"x",
            header_items=[
                ("x-thundermail-password", PASSWORD),
                ("Content-Type", "application/json"),
                ("Content-Length", str(server.MAX_BODY_BYTES + 1)),
            ],
        )
        assert too_big.status == 413
        assert harness.transport.calls == []


def test_bad_content_length_is_refused_without_hanging() -> None:
    with ServerHarness() as harness:
        raw_request = (
            b"POST /sieve/validate HTTP/1.1\r\n"
            b"Host: agent-jmap\r\n"
            b"x-thundermail-password: " + PASSWORD.encode() + b"\r\n"
            b"Content-Length: nope\r\n"
            b"Connection: close\r\n\r\n"
        )
        response = raw_http(harness.port, raw_request)
        assert b" 400 " in response.split(b"\r\n", 1)[0]
        assert b"Content-Length is not an integer" in response
        assert harness.transport.calls == []
