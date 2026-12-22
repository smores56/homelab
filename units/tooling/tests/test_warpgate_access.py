"""Warpgate admin-API client, CLI and token-handling behavior."""

from __future__ import annotations

import io
import json
import ssl
import urllib.error
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from homelab.boot_helper import warpgate_access

TOKEN = "synthetic-warpgate-admin-token-do-not-print"
NOW = datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)
USER_ID = "11111111-1111-4111-8111-111111111111"
ROLE_ID = "22222222-2222-4222-8222-222222222222"


class FakeResponse:
    def __init__(
        self,
        status: int,
        payload: Any = None,
        *,
        raw: bytes | None = None,
    ) -> None:
        self.status = status
        if raw is not None:
            self.body = raw
        elif payload is None:
            self.body = b""
        else:
            self.body = json.dumps(payload).encode("utf-8")
        self.closed = False

    def read(self) -> bytes:
        return self.body

    def close(self) -> None:
        self.closed = True


@dataclass
class Recorded:
    method: str
    url: str
    path: str
    body: Any
    headers: dict[str, str]


class FakeTransport:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.recorded: list[Recorded] = []
        self.contexts: list[Any] = []
        self.timeouts: list[float] = []

    def __call__(self, request: Any, context: Any, timeout: float) -> Any:
        self.contexts.append(context)
        self.timeouts.append(timeout)
        self.recorded.append(
            Recorded(
                method=request.get_method(),
                url=request.full_url,
                path=request.full_url.split("/@warpgate/admin/api", 1)[1],
                body=json.loads(request.data.decode("utf-8")) if request.data else None,
                headers={key.lower(): value for key, value in request.header_items()},
            )
        )
        if not self.responses:
            raise AssertionError(f"unexpected request: {request.get_method()} {request.full_url}")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


class FakeContext:
    pass


def _run(
    args: list[str],
    responses: list[Any],
    *,
    stdin: str = TOKEN + "\n",
    now: datetime = NOW,
    base_url: str = warpgate_access.DEFAULT_BASE_URL,
) -> tuple[int, str, str, FakeTransport, list[str]]:
    transport = FakeTransport(responses)
    stdout = io.StringIO()
    stderr = io.StringIO()
    argv = list(args)
    context = cast(ssl.SSLContext, FakeContext())
    code = warpgate_access.command(
        argv,
        stdin=io.StringIO(stdin),
        stdout=stdout,
        stderr=stderr,
        opener=transport,
        context=context,
        base_url=base_url,
        now=now,
    )
    return code, stdout.getvalue(), stderr.getvalue(), transport, argv


def _users_response(*, username: str = "agent", user_id: str = USER_ID) -> FakeResponse:
    return FakeResponse(
        200,
        [{"id": user_id, "username": username, "description": "", "credential_policy": {}}],
    )


def _roles_response(*, role: str = "smortress-root", role_id: str = ROLE_ID) -> FakeResponse:
    return FakeResponse(
        200,
        [{"id": role_id, "name": role, "description": "", "is_default": False}],
    )


def _assignment(
    *,
    name: str = "smortress-root",
    expires_at: str | None = "2026-12-21T12:30:00Z",
    is_active: bool = True,
    is_expired: bool = False,
) -> dict[str, Any]:
    return {
        "id": ROLE_ID,
        "name": name,
        "description": "",
        "granted_at": "2026-12-21T11:00:00Z",
        "expires_at": expires_at,
        "is_expired": is_expired,
        "is_active": is_active,
    }


def test_duration_parsing_is_positive_and_has_no_hard_maximum() -> None:
    assert warpgate_access.parse_duration("30m") == timedelta(minutes=30)
    assert warpgate_access.parse_duration("2h") == timedelta(hours=2)
    assert warpgate_access.parse_duration("45s") == timedelta(seconds=45)
    assert warpgate_access.parse_duration("1d") == timedelta(days=1)
    assert warpgate_access.parse_duration("87600h") == timedelta(hours=87600)
    for invalid in ("", "0m", "0s", "-1m", "+2h", "1.5h", "30", "m", "10x", " 30m"):
        with pytest.raises(ValueError):
            warpgate_access.parse_duration(invalid)
    with pytest.raises(ValueError):
        warpgate_access.parse_duration("999999999999999999999999999d")


def test_grant_default_ttl_is_30m_and_posts_new_assignment() -> None:
    code, out, err, transport, argv = _run(
        ["grant", "agent", "smortress-root"],
        [_users_response(), _roles_response(), FakeResponse(404), FakeResponse(201, _assignment())],
    )
    assert code == 0, err
    assert [item for item in transport.recorded] == [
        Recorded(
            "GET",
            f"{warpgate_access.DEFAULT_BASE_URL}/@warpgate/admin/api/users",
            "/users",
            None,
            transport.recorded[0].headers,
        ),
        Recorded(
            "GET",
            f"{warpgate_access.DEFAULT_BASE_URL}/@warpgate/admin/api/roles",
            "/roles",
            None,
            transport.recorded[1].headers,
        ),
        Recorded(
            "GET",
            f"{warpgate_access.DEFAULT_BASE_URL}/@warpgate/admin/api/users/{USER_ID}/roles/{ROLE_ID}",
            f"/users/{USER_ID}/roles/{ROLE_ID}",
            None,
            transport.recorded[2].headers,
        ),
        Recorded(
            "POST",
            f"{warpgate_access.DEFAULT_BASE_URL}/@warpgate/admin/api/users/{USER_ID}/roles/{ROLE_ID}",
            f"/users/{USER_ID}/roles/{ROLE_ID}",
            {"expires_at": "2026-12-21T12:30:00Z"},
            transport.recorded[3].headers,
        ),
    ]
    assert all(item.headers["x-warpgate-token"] == TOKEN for item in transport.recorded)
    assert "granted agent smortress-root expires_at=2026-12-21T12:30:00Z" in out
    assert TOKEN not in out and TOKEN not in err
    assert TOKEN not in " ".join(argv)


def test_grant_explicit_longer_ttl_and_permanent_use_expected_body() -> None:
    code, out, err, transport, _ = _run(
        ["grant", "agent", "smortress-root", "--ttl", "2h"],
        [_users_response(), _roles_response(), FakeResponse(404), FakeResponse(201, _assignment())],
    )
    assert code == 0, err
    assert transport.recorded[-1].body == {"expires_at": "2026-12-21T14:00:00Z"}
    assert "expires_at=2026-12-21T14:00:00Z" in out

    code, out, err, transport, _ = _run(
        ["grant", "agent", "smortress-root", "--permanent"],
        [_users_response(), _roles_response(), FakeResponse(404), FakeResponse(201, _assignment())],
    )
    assert code == 0, err
    assert transport.recorded[-1].body == {"expires_at": None}
    assert "expires_at=never" in out
    assert TOKEN not in out and TOKEN not in err


def test_grant_rejects_zero_negative_invalid_and_mutually_exclusive_ttl() -> None:
    for args in (
        ["grant", "agent", "smortress-root", "--ttl", "0m"],
        ["grant", "agent", "smortress-root", "--ttl", "-5m"],
        ["grant", "agent", "smortress-root", "--ttl", "forever"],
        ["grant", "agent", "smortress-root", "--ttl", "30m", "--permanent"],
    ):
        code, out, err, transport, argv = _run(args, [])
        assert code != 0
        assert transport.recorded == []
        assert TOKEN not in out and TOKEN not in err
        assert TOKEN not in " ".join(argv)
        assert "warpgate-access:" in err


def test_active_assignment_updates_expiry_with_put_not_post() -> None:
    code, out, err, transport, _ = _run(
        ["grant", "agent", "smortress-root", "--ttl", "1h"],
        [
            _users_response(),
            _roles_response(),
            FakeResponse(200, _assignment(is_active=True)),
            FakeResponse(200, _assignment(expires_at="2026-12-21T13:00:00Z")),
        ],
    )
    assert code == 0, err
    assert [item.method for item in transport.recorded] == ["GET", "GET", "GET", "PUT"]
    assert transport.recorded[-1].path == f"/users/{USER_ID}/roles/{ROLE_ID}"
    assert transport.recorded[-1].body == {"expires_at": "2026-12-21T13:00:00Z"}
    assert "updated agent smortress-root expires_at=2026-12-21T13:00:00Z" in out


@pytest.mark.parametrize(
    ("is_expired", "expires_at"),
    [(True, "2026-12-21T11:00:00Z"), (False, None)],
)
def test_expired_or_revoked_assignment_is_reactivated_with_post(
    is_expired: bool, expires_at: str | None
) -> None:
    inactive = _assignment(
        is_active=False,
        is_expired=is_expired,
        expires_at=expires_at,
    )
    code, out, err, transport, _ = _run(
        ["grant", "agent", "smortress-root", "--ttl", "30m"],
        [
            _users_response(),
            _roles_response(),
            FakeResponse(200, inactive),
            FakeResponse(201, _assignment()),
        ],
    )
    assert code == 0, err
    assert [item.method for item in transport.recorded] == ["GET", "GET", "GET", "POST"]
    assert transport.recorded[-1].body == {"expires_at": "2026-12-21T12:30:00Z"}
    assert "granted agent smortress-root expires_at=2026-12-21T12:30:00Z" in out


def test_revoke_deletes_assignment_and_expects_204() -> None:
    code, out, err, transport, argv = _run(
        ["revoke", "agent", "smortress-root"],
        [_users_response(), _roles_response(), FakeResponse(204)],
    )
    assert code == 0, err
    assert [item.method for item in transport.recorded] == ["GET", "GET", "DELETE"]
    assert transport.recorded[-1].path == f"/users/{USER_ID}/roles/{ROLE_ID}"
    assert transport.recorded[-1].body is None
    assert out == "revoked agent smortress-root\n"
    assert TOKEN not in out and TOKEN not in err and TOKEN not in " ".join(argv)


def test_revoke_non_204_fails_closed() -> None:
    code, out, err, transport, _ = _run(
        ["revoke", "agent", "smortress-root"],
        [_users_response(), _roles_response(), FakeResponse(200, _assignment())],
    )
    assert code == 1
    assert "HTTP 200" in err
    assert TOKEN not in out and TOKEN not in err
    assert transport.recorded[-1].method == "DELETE"


def test_status_prints_user_role_expiry_and_active_expired_inactive_states() -> None:
    assignments = [
        _assignment(name="smortress-root", expires_at="2026-12-21T13:00:00Z", is_active=True),
        _assignment(
            name="other-role",
            expires_at="2026-12-20T00:00:00Z",
            is_active=False,
            is_expired=True,
        ),
        _assignment(
            name="revoked-role",
            expires_at=None,
            is_active=False,
            is_expired=False,
        ),
    ]
    code, out, err, transport, argv = _run(
        ["status", "agent"], [_users_response(), FakeResponse(200, assignments)]
    )
    assert code == 0, err
    assert [item.path for item in transport.recorded] == [
        "/users",
        f"/users/{USER_ID}/roles",
    ]
    assert out.splitlines() == [
        "agent smortress-root expires_at=2026-12-21T13:00:00Z state=active",
        "agent other-role expires_at=2026-12-20T00:00:00Z state=expired",
        "agent revoked-role expires_at=never state=inactive",
    ]
    assert TOKEN not in out and TOKEN not in err and TOKEN not in " ".join(argv)

    code, out, err, transport, _ = _run(
        ["status", "agent"], [_users_response(), FakeResponse(200, [])]
    )
    assert code == 0, err
    assert out == ""
    assert "svc:access" not in out


def test_status_without_user_lists_each_users_roles() -> None:
    other_id = "33333333-3333-4333-8333-333333333333"
    users = FakeResponse(
        200,
        [
            {"id": USER_ID, "username": "agent"},
            {"id": other_id, "username": "someone"},
        ],
    )
    code, out, err, transport, _ = _run(
        ["status"],
        [
            users,
            FakeResponse(200, [_assignment()]),
            FakeResponse(200, [_assignment(name="other-role", is_active=False)]),
        ],
    )
    assert code == 0, err
    assert [item.path for item in transport.recorded] == [
        "/users",
        f"/users/{USER_ID}/roles",
        f"/users/{other_id}/roles",
    ]
    assert out.splitlines() == [
        "agent smortress-root expires_at=2026-12-21T12:30:00Z state=active",
        "someone other-role expires_at=2026-12-21T12:30:00Z state=inactive",
    ]


def test_known_host_posts_exact_public_key_body_and_validates() -> None:
    code, out, err, transport, argv = _run(
        ["known-host", "127.0.0.1", "22", "ssh-ed25519", "AAAAC3NzaC1lZDI1NTE5AAAA"],
        [FakeResponse(200, {"id": "known-host-id", "host": "127.0.0.1"})],
    )
    assert code == 0, err
    assert len(transport.recorded) == 1
    request = transport.recorded[0]
    assert request.method == "POST"
    assert request.path == "/ssh/known-hosts"
    assert request.body == {
        "host": "127.0.0.1",
        "port": 22,
        "key_type": "ssh-ed25519",
        "key_base64": "AAAAC3NzaC1lZDI1NTE5AAAA",
    }
    assert request.headers["x-warpgate-token"] == TOKEN
    assert out == "known host added: 127.0.0.1:22 ssh-ed25519\n"
    assert TOKEN not in out and TOKEN not in err and TOKEN not in " ".join(argv)
    assert "AAAAC3NzaC1lZDI1NTE5AAAA" not in out
    assert "AAAAC3NzaC1lZDI1NTE5AAAA" not in err

    invalid_cases = (
        ["", "22", "ssh-ed25519", "AAAA"],
        ["bad host", "22", "ssh-ed25519", "AAAA"],
        ["host", "0", "ssh-ed25519", "AAAA"],
        ["host", "65536", "ssh-ed25519", "AAAA"],
        ["host", "notaport", "ssh-ed25519", "AAAA"],
        ["host", "22", "", "AAAA"],
        ["host", "22", "ssh ed25519", "AAAA"],
        ["host", "22", "ssh-ed25519", ""],
        ["host", "22", "ssh-ed25519", "AAAA BBBB"],
    )
    for args in invalid_cases:
        code, out, err, transport, _ = _run(["known-host", *args], [])
        assert code == 1, args
        assert transport.recorded == [], args
        assert "warpgate-access:" in err
        assert TOKEN not in out and TOKEN not in err


def test_known_host_rejects_malformed_response() -> None:
    code, out, err, _, _ = _run(
        ["known-host", "host", "22", "ssh-ed25519", "AAAA"], [FakeResponse(200, ["not-a-map"])]
    )
    assert code == 1
    assert "malformed" in err
    assert TOKEN not in out and TOKEN not in err


def test_name_resolution_failures_do_not_continue() -> None:
    code, out, err, transport, _ = _run(
        ["grant", "ghost", "smortress-root"],
        [FakeResponse(200, [{"id": USER_ID, "username": "agent"}])],
    )
    assert code == 1
    assert "user not found" in err
    assert len(transport.recorded) == 1
    assert TOKEN not in out and TOKEN not in err

    code, out, err, transport, _ = _run(
        ["grant", "agent", "ghost-role"],
        [
            _users_response(),
            FakeResponse(200, [{"id": ROLE_ID, "name": "smortress-root"}]),
        ],
    )
    assert code == 1
    assert "role not found" in err
    assert len(transport.recorded) == 2
    assert TOKEN not in out and TOKEN not in err


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(200, {"not": "a list"}),
        FakeResponse(200, [{"id": USER_ID}]),
        FakeResponse(200, ["not-a-map"]),
        FakeResponse(200, payload=None, raw=b"{not-json"),
        FakeResponse(500, {"error": "boom"}),
        FakeResponse(403, {"error": "forbidden"}),
    ],
)
def test_malformed_and_non_2xx_responses_fail_closed(response: FakeResponse) -> None:
    code, out, err, _, _ = _run(["grant", "agent", "smortress-root"], [response])
    assert code == 1
    assert TOKEN not in out and TOKEN not in err
    assert "warpgate-access:" in err


def test_malformed_assignment_and_roles_fail_closed() -> None:
    cases = [
        [_users_response(), _roles_response(), FakeResponse(200, {"is_active": "yes"})],
        [_users_response(), _roles_response(), FakeResponse(200, {"no_fields": True})],
        [_users_response(), FakeResponse(200, {"not": "a-list"})],
    ]
    for responses in cases:
        code, out, err, _, _ = _run(["grant", "agent", "smortress-root"], responses)
        assert code == 1
        assert "malformed" in err
        assert TOKEN not in out and TOKEN not in err


def test_http_error_and_transport_errors_never_echo_token_or_exception_text() -> None:
    transport = FakeTransport([])
    client = warpgate_access.AdminClient(
        TOKEN,
        opener=transport,
        context=cast(ssl.SSLContext, FakeContext()),
    )
    missing = urllib.error.HTTPError(
        "https://localhost:18020/@warpgate/admin/api/users",
        403,
        f"forbidden {TOKEN}",
        cast(Any, {}),
        None,
    )
    transport.responses.append(missing)
    with pytest.raises(warpgate_access.AccessError) as excinfo:
        client.request_json("GET", "/users")
    assert TOKEN not in str(excinfo.value)
    assert TOKEN not in repr(excinfo.value)

    transport.responses.append(RuntimeError(f"transport exploded with {TOKEN}"))
    with pytest.raises(warpgate_access.AccessError) as excinfo:
        client.request_json("GET", "/users")
    assert TOKEN not in str(excinfo.value)
    assert "transport failure" in str(excinfo.value)

    code, out, err, transport, argv = _run(
        ["status", "agent"],
        [RuntimeError(f"transport exploded with {TOKEN}")],
    )
    assert code == 1
    assert TOKEN not in out and TOKEN not in err
    assert TOKEN not in " ".join(argv)
    assert transport.recorded


def test_token_must_be_present_and_https_context_trusts_certificate_with_localhost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, out, err, transport, _ = _run(["status", "agent"], [], stdin="\n")
    assert code == 1
    assert "token is empty" in err
    assert transport.recorded == []
    assert TOKEN not in out and TOKEN not in err

    calls: list[dict[str, Any]] = []

    def fake_create_default_context(*args: Any, **kwargs: Any) -> ssl.SSLContext:
        calls.append({"args": args, "kwargs": kwargs})
        return ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    monkeypatch.setattr(ssl, "create_default_context", fake_create_default_context)
    cert = tmp_path / "tls.certificate.pem"
    context = warpgate_access.create_ssl_context(cert)
    assert calls == [{"args": (), "kwargs": {"cafile": str(cert)}}]
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED

    seen_urls: list[str] = []
    seen_contexts: list[Any] = []
    sentinel_context = cast(ssl.SSLContext, FakeContext())

    def transport_fn(request: Any, passed_context: Any, timeout: float) -> FakeResponse:
        seen_urls.append(request.full_url)
        seen_contexts.append(passed_context)
        assert timeout == warpgate_access.DEFAULT_TIMEOUT
        if len(seen_urls) == 1:
            return _users_response()
        return FakeResponse(200, [])

    stdout = io.StringIO()
    stderr = io.StringIO()
    code = warpgate_access.command(
        ["status", "agent"],
        stdin=io.StringIO(TOKEN),
        stdout=stdout,
        stderr=stderr,
        opener=transport_fn,
        context=sentinel_context,
        now=NOW,
    )
    assert code == 0, stderr.getvalue()
    assert seen_urls == [
        "https://localhost:18020/@warpgate/admin/api/users",
        f"https://localhost:18020/@warpgate/admin/api/users/{USER_ID}/roles",
    ]
    assert seen_contexts == [sentinel_context, sentinel_context]
    assert TOKEN not in stdout.getvalue() and TOKEN not in stderr.getvalue()

    with pytest.raises(warpgate_access.AccessError):
        warpgate_access.AdminClient(
            TOKEN,
            opener=transport,
            context=cast(ssl.SSLContext, FakeContext()),
            base_url="http://localhost:18020",
        )


def test_no_token_file_persistence_or_token_in_failure_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    def forbid_write(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("warpgate-access must not write files")

    monkeypatch.setattr(Path, "write_text", forbid_write)
    monkeypatch.setattr(Path, "write_bytes", forbid_write)
    code, out, err, transport, argv = _run(
        ["grant", "agent", "smortress-root", "--ttl", "30m"],
        [_users_response(), _roles_response(), FakeResponse(404), FakeResponse(201, _assignment())],
    )
    assert code == 0, err
    assert TOKEN not in out and TOKEN not in err and TOKEN not in " ".join(argv)
    assert all(TOKEN not in item.url for item in transport.recorded)
    assert all(TOKEN not in json.dumps(item.body or {}) for item in transport.recorded)
    assert TOKEN in transport.recorded[0].headers["x-warpgate-token"]
    assert list(tmp_path.iterdir()) == []


AGENT_KEY_PAIR = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA"


def _agent_key_file(tmp_path: Path, text: str = AGENT_KEY_PAIR + " warpgate-agent\n") -> str:
    path = tmp_path / "id_ed25519_warpgate.pub"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _agent_user_response() -> FakeResponse:
    return FakeResponse(
        200,
        {
            "id": USER_ID,
            "username": "agent",
            "description": "Coding sandbox Warpgate SSH user",
            "credential_policy": {"ssh": ["PublicKey"]},
        },
    )


def _final_key_responses(
    key_id: str = "key-id", stored_key: str = AGENT_KEY_PAIR + " warpgate-agent"
) -> list[FakeResponse]:
    return [
        FakeResponse(200, [{"id": key_id, "openssh_public_key": stored_key}]),
        FakeResponse(200, []),
        FakeResponse(200, []),
        _agent_user_response(),
    ]


def test_sync_agent_key_creates_missing_user_and_registers_public_key(tmp_path: Path) -> None:
    key_path = _agent_key_file(tmp_path)
    code, out, err, transport, argv = _run(
        ["sync-agent-key", key_path],
        [
            FakeResponse(200, []),
            FakeResponse(
                201,
                {
                    "id": USER_ID,
                    "username": "agent",
                    "description": "Coding sandbox Warpgate SSH user",
                    "credential_policy": {},
                },
            ),
            FakeResponse(200, []),
            FakeResponse(201, {"id": "key-id", "label": "agent-coding"}),
            *_final_key_responses(),
        ],
    )
    assert code == 0, err
    assert out == "agent public key synced\n"
    assert TOKEN not in out and TOKEN not in err and TOKEN not in " ".join(argv)
    assert AGENT_KEY_PAIR.split()[1] not in out and AGENT_KEY_PAIR.split()[1] not in err
    recorded = [(item.method, item.path) for item in transport.recorded]
    assert recorded == [
        ("GET", "/users"),
        ("POST", "/users"),
        ("GET", f"/users/{USER_ID}/credentials/public-keys"),
        ("POST", f"/users/{USER_ID}/credentials/public-keys"),
        ("GET", f"/users/{USER_ID}/credentials/public-keys"),
        ("GET", f"/users/{USER_ID}/credentials/passwords"),
        ("GET", f"/users/{USER_ID}/credentials/otp"),
        ("PUT", f"/users/{USER_ID}"),
    ]
    assert transport.recorded[1].body == {
        "username": "agent",
        "description": "Coding sandbox Warpgate SSH user",
    }
    assert transport.recorded[3].body == {
        "label": "agent-coding",
        "openssh_public_key": AGENT_KEY_PAIR,
    }
    assert transport.recorded[-1].body == {
        "username": "agent",
        "description": "Coding sandbox Warpgate SSH user",
        "credential_policy": {"ssh": ["PublicKey"]},
        "rate_limit_bytes_per_second": None,
        "allowed_ip_ranges": None,
    }
    assert all(item.headers["x-warpgate-token"] == TOKEN for item in transport.recorded)
    assert not any("roles" in item.path for item in transport.recorded)


def test_sync_agent_key_reuses_user_removes_stale_duplicates_and_fallback_credentials(
    tmp_path: Path,
) -> None:
    key_path = _agent_key_file(tmp_path)
    code, out, err, transport, _ = _run(
        ["sync-agent-key", key_path],
        [
            _users_response(),
            FakeResponse(
                200,
                [
                    {
                        "id": "stale-key",
                        "openssh_public_key": "ssh-ed25519 AAAAother other",
                    },
                    {
                        "id": "keep-key",
                        "openssh_public_key": AGENT_KEY_PAIR + " old-comment",
                    },
                    {
                        "id": "duplicate-key",
                        "openssh_public_key": AGENT_KEY_PAIR + " duplicate",
                    },
                ],
            ),
            FakeResponse(204),
            FakeResponse(204),
            FakeResponse(
                200,
                [{"id": "keep-key", "openssh_public_key": AGENT_KEY_PAIR + " warpgate-agent"}],
            ),
            FakeResponse(200, [{"id": "password-1"}, {"id": "password-2"}]),
            FakeResponse(204),
            FakeResponse(204),
            FakeResponse(200, [{"id": "otp-1"}]),
            FakeResponse(204),
            _agent_user_response(),
        ],
    )
    assert code == 0, err
    assert out == "agent public key synced\n"
    assert TOKEN not in out and TOKEN not in err
    recorded = [(item.method, item.path) for item in transport.recorded]
    assert recorded == [
        ("GET", "/users"),
        ("GET", f"/users/{USER_ID}/credentials/public-keys"),
        ("DELETE", f"/users/{USER_ID}/credentials/public-keys/stale-key"),
        ("DELETE", f"/users/{USER_ID}/credentials/public-keys/duplicate-key"),
        ("GET", f"/users/{USER_ID}/credentials/public-keys"),
        ("GET", f"/users/{USER_ID}/credentials/passwords"),
        ("DELETE", f"/users/{USER_ID}/credentials/passwords/password-1"),
        ("DELETE", f"/users/{USER_ID}/credentials/passwords/password-2"),
        ("GET", f"/users/{USER_ID}/credentials/otp"),
        ("DELETE", f"/users/{USER_ID}/credentials/otp/otp-1"),
        ("PUT", f"/users/{USER_ID}"),
    ]
    assert not any(
        item.path.endswith("/public-keys") and item.method == "POST" for item in transport.recorded
    )
    assert not any("roles" in item.path for item in transport.recorded)


def test_sync_agent_key_replaces_stale_key_without_creating_user(tmp_path: Path) -> None:
    key_path = _agent_key_file(tmp_path)
    code, out, err, transport, _ = _run(
        ["sync-agent-key", key_path],
        [
            _users_response(),
            FakeResponse(
                200,
                [{"id": "stale-key", "openssh_public_key": "ssh-ed25519 AAAAother other"}],
            ),
            FakeResponse(204),
            FakeResponse(201, {"id": "new-key", "label": "agent-coding"}),
            *_final_key_responses("new-key", AGENT_KEY_PAIR + " warpgate-agent"),
        ],
    )
    assert code == 0, err
    assert out == "agent public key synced\n"
    assert [item.method for item in transport.recorded[:4]] == ["GET", "GET", "DELETE", "POST"]
    assert not any(item.method == "POST" and item.path == "/users" for item in transport.recorded)
    assert transport.recorded[3].body == {
        "label": "agent-coding",
        "openssh_public_key": AGENT_KEY_PAIR,
    }
    assert TOKEN not in out and TOKEN not in err


def test_sync_agent_key_rejects_invalid_or_missing_public_key_files(tmp_path: Path) -> None:
    invalid_cases = (
        "",
        AGENT_KEY_PAIR + "\n" + AGENT_KEY_PAIR + "\n",
        "ssh-rsa AAAAC3NzaC1yc2EAAAADAQABAAABAQ warpgate-agent\n",
        "ssh-ed25519 not-base64! warpgate-agent\n",
        "ssh-ed25519\n",
    )
    for index, text in enumerate(invalid_cases):
        path = tmp_path / f"bad-{index}.pub"
        path.write_text(text, encoding="utf-8")
        code, out, err, transport, argv = _run(["sync-agent-key", str(path)], [])
        assert code == 1, text
        assert transport.recorded == []
        assert out == ""
        assert "agent public key" in err
        assert TOKEN not in out and TOKEN not in err and TOKEN not in " ".join(argv)

    missing = tmp_path / "missing.pub"
    code, out, err, transport, _ = _run(["sync-agent-key", str(missing)], [])
    assert code == 1
    assert transport.recorded == []
    assert "cannot read agent public key" in err
    assert TOKEN not in out and TOKEN not in err


def test_sync_agent_key_fails_closed_on_malformed_and_nonconverging_responses(
    tmp_path: Path,
) -> None:
    key_path = _agent_key_file(tmp_path)
    cases = [
        [_users_response(), FakeResponse(200, {"not": "a-list"})],
        [
            _users_response(),
            FakeResponse(200, [{"id": "key-id", "openssh_public_key": AGENT_KEY_PAIR}]),
            FakeResponse(
                200,
                [
                    {"id": "one", "openssh_public_key": AGENT_KEY_PAIR + " one"},
                    {"id": "two", "openssh_public_key": AGENT_KEY_PAIR + " two"},
                ],
            ),
        ],
        [_users_response(), FakeResponse(500, {"error": "boom"})],
    ]
    for responses in cases:
        code, out, err, transport, _ = _run(["sync-agent-key", key_path], responses)
        assert code == 1
        assert out == ""
        assert "warpgate-access:" in err
        assert TOKEN not in out and TOKEN not in err
        assert AGENT_KEY_PAIR.split()[1] not in out and AGENT_KEY_PAIR.split()[1] not in err
        assert all(TOKEN not in json.dumps(item.body or {}) for item in transport.recorded)


def test_sync_agent_key_never_writes_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key_path = _agent_key_file(tmp_path)
    monkeypatch.chdir(tmp_path)

    def forbid_write(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("warpgate-access must not write files")

    monkeypatch.setattr(Path, "write_text", forbid_write)
    monkeypatch.setattr(Path, "write_bytes", forbid_write)
    code, out, err, transport, _ = _run(
        ["sync-agent-key", key_path],
        [
            _users_response(),
            FakeResponse(
                200,
                [{"id": "key-id", "openssh_public_key": AGENT_KEY_PAIR + " warpgate-agent"}],
            ),
            *_final_key_responses(),
        ],
    )
    assert code == 0, err
    assert out == "agent public key synced\n"
    assert TOKEN not in out and TOKEN not in err
    assert transport.recorded
    assert list(tmp_path.iterdir()) == [Path(key_path)]
