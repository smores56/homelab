"""Owner agent-access auth, Warpgate-role broker and loopback web tests."""

from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import threading
import urllib.parse
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from homelab.boot_helper import root_access
from homelab.boot_helper.cli import COMMANDS

REPO = Path(__file__).resolve().parents[3]
ASSETS = REPO / "units/materia/state/components/websites"
ROLE_LINES = (
    "agent admin expires_at=never state=active\n"
    "agent smortress-root expires_at=20261224050000Z state=active\n"
    "agent smorespro-root expires_at=20261224040000Z state=expired\n"
)


def test_commands_and_constants_are_exposed() -> None:
    assert COMMANDS["root-access-web"] is root_access.web_main
    assert COMMANDS["root-access-broker"] is root_access.broker_main
    assert root_access.HOSTS == ("smortress", "smoresnet", "smorespro")
    assert root_access.TTL_PRESETS == ("15m", "30m", "1h", "2h", "4h", "8h", "24h")
    assert root_access.DEFAULT_TTL == "1h"
    assert root_access.DEFAULT_SOCKET == Path("/run/root-access/control.sock")
    assert root_access.DEFAULT_ASSETS_DIR == Path("/var/lib/materia/components/websites")
    assert root_access.DEFAULT_BIND_ADDRESS == "127.0.0.1"
    assert root_access.DEFAULT_BIND_PORT == 8091
    assert root_access.AGENT_USERNAME == "agent"
    assert root_access.WARPGATE_ACCESS_PATH == "/var/lib/materia/scripts/warpgate-access.sh"
    assert [root_access.role_for_host(host) for host in root_access.HOSTS] == [
        "smortress-root",
        "smoresnet-root",
        "smorespro-root",
    ]


def test_password_hash_round_trip_and_validation() -> None:
    salt = bytes(range(16))
    encoded = root_access.hash_password("correct horse battery staple", salt=salt)
    assert encoded.startswith("scrypt$16384$8$1$")
    assert encoded.count("$") == 5
    assert root_access.verify_password("correct horse battery staple", encoded)
    assert not root_access.verify_password("wrong password", encoded)
    parsed = root_access.parse_password_hash(encoded)
    assert parsed.n == 16384 and parsed.r == 8 and parsed.p == 1
    assert len(parsed.salt) == 16 and len(parsed.digest) == 32

    for bad in (
        "",
        "scrypt$4096$8$1$c2FsdA$aGFzaA",
        "scrypt$16384$8$1$!!!$aGFzaA",
        "scrypt$16384$8$1$c2FsdA",
        "bcrypt$16384$8$1$c2FsdA$aGFzaA",
    ):
        with pytest.raises(ValueError):
            root_access.parse_password_hash(bad)
    with pytest.raises(ValueError):
        root_access.hash_password("")


def test_totp_matches_rfc6238_vector_and_skew() -> None:
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert root_access.totp_code(secret, at=59) == "287082"
    assert root_access.verify_totp(secret, "287082", at=59)
    assert root_access.verify_totp(secret, "287082", at=59 + 30)
    assert not root_access.verify_totp(secret, "287082", at=59 + 90)
    assert not root_access.verify_totp(secret, "28708", at=59)
    assert not root_access.verify_totp(secret, "abcdef", at=59)
    with pytest.raises(ValueError):
        root_access.parse_totp_secret("not base32 !!!")
    with pytest.raises(ValueError):
        root_access.parse_totp_secret("ABC")


def test_signed_session_cookie_csrf_and_expiry() -> None:
    key = bytes.fromhex("11" * 32)
    value, session = root_access.create_session(key, now=1000, ttl=60, nonce="ab" * 16)
    assert value.startswith("v1.1060.")
    parsed = root_access.parse_session(key, value, now=1001)
    assert parsed is not None
    assert parsed.expires == 1060
    assert parsed.csrf == session.csrf
    assert len(parsed.csrf) == 64
    assert root_access.csrf_token(key, "ab" * 16) == session.csrf
    assert root_access.verify_csrf(parsed, session.csrf)
    assert not root_access.verify_csrf(parsed, "00" * 32)
    assert root_access.parse_session(key, value, now=1060) is None
    assert root_access.parse_session(bytes(32), value, now=1001) is None
    tampered = value[:-1] + ("0" if value[-1] != "0" else "1")
    assert root_access.parse_session(key, tampered, now=1001) is None

    header = root_access.cookie_header("root_access_session", value, max_age=12)
    assert "HttpOnly" in header and "Secure" in header and "SameSite=Lax" in header
    assert header.startswith("root_access_session=")
    expired = root_access.cookie_header("root_access_session", "", expires_immediately=True)
    assert "Max-Age=0" in expired


def test_login_csrf_and_throttle_window() -> None:
    key = bytes.fromhex("22" * 32)
    token = root_access.login_csrf_token(key)
    assert len(token) == 64
    nonce = root_access.login_nonce(key, now=100)
    parsed_nonce = root_access.parse_login_nonce(key, nonce, now=101)
    assert parsed_nonce is not None
    cand = root_access.login_form_csrf(key, parsed_nonce)
    assert root_access.validate_login_csrf(key, parsed_nonce, cand)
    assert not root_access.validate_login_csrf(key, parsed_nonce, token)
    assert root_access.parse_login_nonce(key, nonce, now=1000) is None

    throttle = root_access.LoginThrottle(limit=3, window_seconds=10, max_entries=2)
    now = 100.0
    assert not throttle.is_blocked("a", now=now)
    for index in range(3):
        throttle.record_failure("a", now=now + index)
    assert throttle.is_blocked("a", now=now + 3)
    throttle.record_success("a")
    assert not throttle.is_blocked("a", now=now + 3)
    for index, key_name in enumerate(("b", "c", "d")):
        throttle.record_failure(key_name, now=now + index)
    assert len(throttle._failures) <= 2  # bounded memory
    assert not throttle.is_blocked("b", now=now + 10 + 1)


def test_web_secrets_load_two_files_and_generate_process_session_key(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    encoded = root_access.hash_password("owner-secret-password", salt=b"1" * 16)
    (runtime / "password-hash").write_text(encoded + "\n", encoding="utf-8")
    (runtime / "totp-secret").write_text("GEZDGNBVGY3TQOJQ\n", encoding="utf-8")
    first = root_access.load_web_secrets(runtime)
    second = root_access.load_web_secrets(runtime)
    assert len(first.session_key) == 32
    assert first.session_key != second.session_key
    fixed = bytes.fromhex("ab" * 32)
    loaded = root_access.load_web_secrets(runtime, session_key=fixed)
    assert loaded.session_key == fixed


def test_broker_validation_rejects_unlisted_inputs() -> None:
    broker = root_access.Broker()
    assert broker.validate_request({"action": "status", "host": "smortress"})
    for bad in (
        None,
        [],
        {},
        {"action": "run", "host": "smortress"},
        {"action": "status", "host": "other"},
        {"action": "status", "host": "smortress", "ttl": "1h"},
        {"action": "grant", "host": "smortress"},
        {"action": "grant", "host": "smortress", "ttl": "5m"},
        {"action": "grant", "host": "smortress", "ttl": ["1h"]},
        {"action": "revoke", "host": "smortress", "extra": 1},
        {"action": "status; id", "host": "smortress"},
    ):
        with pytest.raises(root_access.BrokerError) as raised:
            broker.validate_request(bad)
        assert raised.value.code.startswith("invalid-")


def test_broker_uses_warpgate_wrapper_argv_and_parses_roles(tmp_path: Path) -> None:
    wrapper = "/stub/warpgate-access.sh"
    calls: list[tuple[list[str], str | None, dict[str, str]]] = []

    def runner(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        calls.append((argv, kwargs.get("input"), dict(kwargs["env"])))
        if argv[1] == "status":
            return SimpleNamespace(returncode=0, stdout=ROLE_LINES)
        if argv[1] == "grant":
            return SimpleNamespace(
                returncode=0, stdout="granted agent smortress-root expires_at=20261224050000Z\n"
            )
        return SimpleNamespace(returncode=0, stdout="revoked agent smorespro-root\n")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "SSH_AUTH_SOCK": "/tmp/agent.sock",
    }
    broker = root_access.Broker(env=env, runner=runner, warpgate_access_path=wrapper)

    active = broker.handle_request({"action": "status", "host": "smortress"})
    assert active == {
        "ok": True,
        "host": "smortress",
        "role": "smortress-root",
        "active": True,
        "state": "active",
        "expires": "20261224050000Z",
    }
    active_argv, active_stdin, active_env = calls[-1]
    assert active_argv == [wrapper, "status", "agent"]
    assert active_stdin is None
    assert "SSH_AUTH_SOCK" not in active_env
    assert active_env["LC_ALL"] == "C"

    none = broker.handle_request({"action": "status", "host": "smoresnet"})
    assert none == {
        "ok": True,
        "host": "smoresnet",
        "role": "smoresnet-root",
        "active": False,
        "state": "none",
        "expires": None,
    }
    expired = broker.handle_request({"action": "status", "host": "smorespro"})
    assert expired == {
        "ok": True,
        "host": "smorespro",
        "role": "smorespro-root",
        "active": False,
        "state": "expired",
        "expires": "20261224040000Z",
    }

    granted = broker.handle_request({"action": "grant", "host": "smortress", "ttl": "2h"})
    assert granted == {
        "ok": True,
        "host": "smortress",
        "role": "smortress-root",
        "action": "grant",
        "ttl": "2h",
        "message": "role granted",
    }
    grant_argv, grant_stdin, _ = calls[-1]
    assert grant_argv == [wrapper, "grant", "agent", "smortress-root", "--ttl", "2h"]
    assert grant_stdin is None

    revoked = broker.handle_request({"action": "revoke", "host": "smorespro"})
    assert revoked == {
        "ok": True,
        "host": "smorespro",
        "role": "smorespro-root",
        "action": "revoke",
        "message": "role revoked",
    }
    revoke_argv, revoke_stdin, _ = calls[-1]
    assert revoke_argv == [wrapper, "revoke", "agent", "smorespro-root"]
    assert revoke_stdin is None


def test_broker_status_parser_handles_permanent_and_rejects_malformed() -> None:
    assert root_access.Broker.parse_status("", "smortress-root") == {
        "active": False,
        "state": "none",
        "expires": None,
        "role": "smortress-root",
    }
    permanent = root_access.Broker.parse_status(
        "agent smortress-root expires_at=never state=active\n", "smortress-root"
    )
    assert permanent == {
        "active": True,
        "state": "active",
        "expires": None,
        "role": "smortress-root",
    }
    for bad in (
        "garbage\n",
        "other smortress-root expires_at=never state=active\n",
        "agent smortress-root expires_at=never state=weird\n",
        "agent smortress-root expires_at=never state=active\n"
        "agent smortress-root expires_at=never state=active\n",
    ):
        with pytest.raises(root_access.BrokerError):
            root_access.Broker.parse_status(bad, "smortress-root")


def test_broker_failures_are_fixed_and_do_not_leak_output(tmp_path: Path) -> None:
    wrapper = "/stub/warpgate-access.sh"

    def runner(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        if argv[1] == "status":
            return SimpleNamespace(returncode=1, stdout="SECRET-CANARY")
        return SimpleNamespace(returncode=0, stdout="SECRET-CANARY\n")

    broker = root_access.Broker(warpgate_access_path=wrapper, runner=runner)
    failure = broker.handle_request({"action": "status", "host": "smortress"})
    assert failure == {"ok": False, "error": "command-failed"}
    grant = broker.handle_request({"action": "grant", "host": "smortress", "ttl": "1h"})
    assert grant["ok"] is True
    assert "SECRET-CANARY" not in json.dumps(grant)
    assert grant["message"] == "role granted"

    def timeout_runner(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        raise subprocess.TimeoutExpired(argv, 20)

    timeout_broker = root_access.Broker(warpgate_access_path=wrapper, runner=timeout_runner)
    assert timeout_broker.handle_request({"action": "status", "host": "smortress"}) == {
        "ok": False,
        "error": "command-timeout",
    }

    def missing_runner(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        raise FileNotFoundError(argv[0])

    missing = root_access.Broker(warpgate_access_path=wrapper, runner=missing_runner)
    assert missing.handle_request({"action": "status", "host": "smortress"}) == {
        "ok": False,
        "error": "host-unavailable",
    }


def test_broker_socket_checks_peer_and_round_trips_json(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    socket_path = runtime / "control.sock"
    broker = root_access.Broker(
        runtime_dir=runtime,
        socket_path=socket_path,
        allowed_peer_uids=(os.getuid(),),
        warpgate_access_path="/stub/warpgate-access.sh",
        runner=lambda argv, **kwargs: SimpleNamespace(returncode=0, stdout=""),
    )
    ready = threading.Event()
    stop = threading.Event()
    thread = threading.Thread(
        target=broker.serve,
        kwargs={"ready": ready.set, "stop": stop},
        daemon=True,
    )
    thread.start()
    assert ready.wait(2)
    try:
        response = root_access.broker_request(
            socket_path, {"action": "status", "host": "smortress"}, timeout=2
        )
        assert response == {
            "ok": True,
            "host": "smortress",
            "role": "smortress-root",
            "active": False,
            "state": "none",
            "expires": None,
        }
        bad = root_access.broker_request(
            socket_path, {"action": "status", "host": "nope"}, timeout=2
        )
        assert bad == {"ok": False, "error": "invalid-host"}
    finally:
        stop.set()
        thread.join(3)
    assert not socket_path.exists()


class FakeBroker:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = {
            "smortress": {
                "active": False,
                "state": "none",
                "expires": None,
                "role": "smortress-root",
            },
            "smoresnet": {
                "active": True,
                "state": "active",
                "expires": "20261224050000Z",
                "role": "smoresnet-root",
            },
            "smorespro": {
                "active": False,
                "state": "expired",
                "expires": "20261224040000Z",
                "role": "smorespro-root",
            },
        }

    def __call__(self, request: Mapping[str, Any]) -> dict[str, Any]:
        captured = dict(request)
        self.requests.append(captured)
        if captured["action"] == "status":
            return {"ok": True, "host": captured["host"], **self.status[captured["host"]]}
        if captured["action"] == "grant":
            return {"ok": True, "host": captured["host"], "message": "role granted"}
        return {"ok": True, "host": captured["host"], "message": "role revoked"}


def _request(
    connection: http.client.HTTPConnection,
    method: str,
    path: str,
    *,
    body: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, list[str]], str]:
    encoded = urllib.parse.urlencode(body) if body is not None else None
    request_headers = dict(headers or {})
    if encoded is not None:
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    connection.request(method, path, body=encoded, headers=request_headers)
    response = connection.getresponse()
    data = response.read().decode("utf-8", errors="replace")
    header_map: dict[str, list[str]] = {}
    for key, value in response.getheaders():
        header_map.setdefault(key.lower(), []).append(value)
    return response.status, header_map, data


def _cookie_pair(set_cookies: list[str], name: str) -> tuple[str, str]:
    for header in set_cookies:
        first = header.split(";", 1)[0]
        key, _, value = first.partition("=")
        if key == name:
            return first, value
    raise AssertionError(f"missing cookie {name}: {set_cookies}")


@pytest.fixture
def web_server(tmp_path: Path):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    password_hash = root_access.hash_password("owner-secret-password", salt=b"1" * 16)
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    session_key = "ab" * 32
    (runtime / "password-hash").write_text(password_hash + "\n", encoding="utf-8")
    (runtime / "totp-secret").write_text(secret + "\n", encoding="utf-8")
    now = [1_800_000_000.0]
    broker = FakeBroker()
    app = root_access.WebApp(
        secrets=root_access.load_web_secrets(runtime, session_key=bytes.fromhex(session_key)),
        assets_dir=ASSETS,
        socket_path=tmp_path / "control.sock",
        throttle=root_access.LoginThrottle(clock=lambda: now[0]),
        broker=broker,
        clock=lambda: now[0],
    )
    server = root_access.create_web_server(app, host="127.0.0.1", port=0)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    host = str(server.server_address[0])
    port = int(server.server_address[1])
    try:
        yield SimpleNamespace(
            app=app,
            broker=broker,
            now=now,
            secret=secret,
            port=port,
            connection=lambda: http.client.HTTPConnection(host, port, timeout=3),
            csrf=root_access.login_csrf_token(bytes.fromhex(session_key)),
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_web_requires_login_sets_signed_cookie_and_renders_hosts(web_server: Any) -> None:
    connection = web_server.connection()
    status, headers, body = _request(connection, "GET", "/")
    assert status == 200
    assert "<title>Agent access roles</title>" in body
    assert 'action="/login"' in body
    assert 'name="password"' in body and 'name="totp"' in body
    assert web_server.csrf in body
    assert "<script" not in body and "style=" not in body
    assert "unsafe-inline" not in headers["content-security-policy"][0]
    assert headers["x-content-type-options"] == ["nosniff"]

    wrong = _request(
        connection,
        "POST",
        "/login",
        body={"csrf": web_server.csrf, "password": "wrong", "totp": "000000"},
    )
    assert wrong[0] == 401
    assert "Invalid password or code." in wrong[2]

    code = root_access.totp_code(web_server.secret, at=web_server.now[0])
    ok = _request(
        connection,
        "POST",
        "/login",
        body={
            "csrf": web_server.csrf,
            "password": "owner-secret-password",
            "totp": code,
        },
    )
    assert ok[0] == 303
    assert ok[1]["location"] == ["/"]
    cookie_header = ok[1]["set-cookie"][0]
    for flag in ("HttpOnly", "Secure", "SameSite=Lax"):
        assert flag in cookie_header
    _, cookie_value = _cookie_pair(ok[1]["set-cookie"], "root_access_session")
    assert "owner-secret-password" not in cookie_value
    assert code not in cookie_value

    connection = web_server.connection()
    status, headers, body = _request(
        connection, "GET", "/", headers={"Cookie": f"root_access_session={cookie_value}"}
    )
    assert status == 200
    for needle in (
        "smortress",
        "smoresnet",
        "smorespro",
        "smortress-root",
        "smoresnet-root",
        "smorespro-root",
    ):
        assert needle in body
    assert '<option value="1h" selected>1h</option>' in body
    for preset in ("15m", "30m", "2h", "4h", "8h", "24h"):
        assert f'<option value="{preset}">{preset}</option>' in body
    assert "Active" in body and "Inactive" in body
    assert "Turn on" in body and "Turn off" in body
    assert "20261224050000Z" in body
    assert web_server.broker.requests[:3] == [
        {"action": "status", "host": host} for host in ("smortress", "smoresnet", "smorespro")
    ]
    assert headers["cache-control"] == ["no-store"]
    csrf_match = re.findall(r'name="csrf" value="([0-9a-f]{64})"', body)
    assert csrf_match and len(set(csrf_match)) == 1
    session_csrf = csrf_match[0]

    status, headers, body = _request(
        web_server.connection(),
        "POST",
        "/action",
        body={
            "csrf": session_csrf,
            "host": "smortress",
            "action": "grant",
            "ttl": "2h",
        },
        headers={"Cookie": f"root_access_session={cookie_value}"},
    )
    assert status == 303
    assert headers["location"] == ["/?ok=granted"]
    assert web_server.broker.requests[-1] == {
        "action": "grant",
        "host": "smortress",
        "ttl": "2h",
    }

    status, headers, _ = _request(
        web_server.connection(),
        "POST",
        "/action",
        body={"csrf": session_csrf, "host": "smorespro", "action": "off"},
        headers={"Cookie": f"root_access_session={cookie_value}"},
    )
    assert status == 303 and headers["location"] == ["/?ok=revoked"]
    assert web_server.broker.requests[-1] == {"action": "revoke", "host": "smorespro"}

    status, headers, _ = _request(
        web_server.connection(),
        "POST",
        "/logout",
        body={"csrf": session_csrf},
        headers={"Cookie": f"root_access_session={cookie_value}"},
    )
    assert status == 303 and headers["location"] == ["/login?ok=logged-out"]
    assert any("Max-Age=0" in header for header in headers["set-cookie"])


def test_web_rejects_bad_csrf_host_ttl_and_serves_same_origin_assets(web_server: Any) -> None:
    connection = web_server.connection()
    status, headers, _ = _request(
        connection, "POST", "/action", body={"host": "smortress", "action": "revoke"}
    )
    assert status == 303 and headers["location"] == ["/login"]

    cookie, _ = root_access.create_session(
        web_server.app.secrets.session_key, now=web_server.now[0]
    )
    auth = {"Cookie": f"root_access_session={cookie}"}
    session = root_access.parse_session(
        web_server.app.secrets.session_key, cookie, now=web_server.now[0]
    )
    assert session is not None
    for body, expected in (
        ({"csrf": "0" * 64, "host": "smortress", "action": "grant"}, 403),
        ({"csrf": session.csrf, "host": "other", "action": "grant"}, 400),
        (
            {"csrf": session.csrf, "host": "smortress", "action": "grant", "ttl": "5m"},
            400,
        ),
        ({"csrf": session.csrf, "host": "smortress", "action": "other"}, 400),
    ):
        status, _, _ = _request(web_server.connection(), "POST", "/action", body=body, headers=auth)
        assert status == expected, body

    for path, content_type in (
        ("/style.css", "text/css"),
        ("/root-access.css", "text/css"),
        ("/favicon.ico", "image/x-icon"),
        ("/fonts/work-sans-latin.woff2", "font/woff2"),
    ):
        connection = web_server.connection()
        status, headers, body = _request(connection, "GET", path)
        assert status == 200, path
        assert headers["content-type"][0].startswith(content_type)
        assert body
    status, _, body = _request(web_server.connection(), "GET", "/../secrets/vault.yml")
    assert status == 404 and "ENC[" not in body

    connection = web_server.connection()
    status, headers, body = _request(connection, "HEAD", "/style.css")
    assert status == 200 and body == ""


def test_web_login_is_throttled_after_five_failures(web_server: Any) -> None:
    for _ in range(5):
        status, _, _ = _request(
            web_server.connection(),
            "POST",
            "/login",
            body={"csrf": web_server.csrf, "password": "bad", "totp": "000000"},
        )
        assert status == 401
    blocked = _request(
        web_server.connection(),
        "POST",
        "/login",
        body={"csrf": web_server.csrf, "password": "bad", "totp": "000000"},
    )
    assert blocked[0] == 429
    assert blocked[1]["retry-after"] == ["300"]
    web_server.now[0] += 301
    code = root_access.totp_code(web_server.secret, at=web_server.now[0])
    ok = _request(
        web_server.connection(),
        "POST",
        "/login",
        body={
            "csrf": web_server.csrf,
            "password": "owner-secret-password",
            "totp": code,
        },
    )
    assert ok[0] == 303


def test_web_fails_closed_on_missing_credentials_without_printing_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "password-hash").write_text("secret-value-canary", encoding="utf-8")
    (runtime / "totp-secret").write_text("JBSWY3DPEHPK3PXP", encoding="utf-8")
    assert root_access.web_main(["--runtime-dir", str(runtime)]) == 1
    captured = capsys.readouterr()
    assert "password-hash is malformed" in captured.err
    assert "secret-value-canary" not in captured.out + captured.err
