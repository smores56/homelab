"""Owner-only loopback UI and root Unix-socket broker for Warpgate access roles.

The web process runs unprivileged and only renders fixed same-origin forms. It
authenticates the owner with a scrypt password hash plus RFC 6238 TOTP, keeps a
signed stateless session cookie and a per-session CSRF token, and asks the
root-only broker over a Unix socket for fixed status/grant/revoke commands.
The broker maps the three homelab hosts to the coding agent's Warpgate roles
and invokes the existing root-only `warpgate-access.sh` wrapper; the browser
never sees the Warpgate admin token.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import hmac
import html
import http.cookies
import http.server
import json
import os
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

HOSTS = ("smortress", "smoresnet", "smorespro")
TTL_PRESETS = ("15m", "30m", "1h", "2h", "4h", "8h", "24h")
DEFAULT_TTL = "1h"

DEFAULT_BIND_ADDRESS = "127.0.0.1"
DEFAULT_BIND_PORT = 8091
DEFAULT_RUNTIME_DIR = Path("/run/root-access")
DEFAULT_SOCKET = DEFAULT_RUNTIME_DIR / "control.sock"
DEFAULT_ASSETS_DIR = Path("/var/lib/materia/components/websites")
WARPGATE_ACCESS_PATH = "/var/lib/materia/scripts/warpgate-access.sh"
AGENT_USERNAME = "agent"
ROLE_SUFFIX = "-root"

WEB_USER_UID = 65532
WEB_USER_GID = 65532
MAX_REQUEST_BYTES = 4096
MAX_RESPONSE_BYTES = 8192
MAX_FORM_BYTES = 4096
COMMAND_TIMEOUT = 20.0
BROKER_TIMEOUT = 25.0

SESSION_COOKIE = "root_access_session"
LOGIN_COOKIE = "root_access_login"
SESSION_TTL_SECONDS = 12 * 60 * 60
LOGIN_TTL_SECONDS = 10 * 60
COOKIE_VERSION = "v1"

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_LEN = 16
_PASSWORD_HASH_RE = re.compile(
    r"^scrypt\$(?P<n>[0-9]+)\$(?P<r>[0-9]+)\$(?P<p>[0-9]+)"
    r"\$(?P<salt>[A-Za-z0-9_-]+)\$(?P<digest>[A-Za-z0-9_-]+)$"
)
_CSRF_RE = re.compile(r"^[0-9a-f]{64}$")
_NONCE_RE = re.compile(r"^[0-9a-f]{32}$")
_SIG_RE = re.compile(r"^[0-9a-f]{64}$")
_TOTP_RE = re.compile(r"^[0-9]{6}$")
_ROLE_STATUS_RE = re.compile(
    r"^(?P<user>[A-Za-z0-9_.-]+) (?P<role>[A-Za-z0-9_.-]+) "
    r"expires_at=(?P<expires>[A-Za-z0-9:+.-]{1,64}|never) "
    r"state=(?P<state>active|expired|inactive)$"
)
_PEER_CREDENTIAL_STRUCT = "3i"


class RootAccessError(RuntimeError):
    """A fail-closed error carrying no secret or command output."""


class BrokerError(RootAccessError):
    """A fixed-code broker failure that is safe to show to the caller."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _timestamp(now: float | datetime | None = None) -> float:
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        if now.tzinfo is None:
            return now.replace(tzinfo=UTC).timestamp()
        return now.timestamp()
    return float(now)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", text):
        raise ValueError("invalid base64url text")
    padding = "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(text + padding)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid base64url text") from exc


@dataclass(frozen=True)
class ScryptPasswordHash:
    n: int
    r: int
    p: int
    salt: bytes
    digest: bytes


def parse_password_hash(text: str) -> ScryptPasswordHash:
    """Parse the strict scrypt$n$r$p$salt$digest password hash format."""
    if not isinstance(text, str):
        raise ValueError("password hash must be text")
    value = text.strip()
    match = _PASSWORD_HASH_RE.fullmatch(value)
    if match is None:
        raise ValueError("invalid password hash format")
    n, r, p = int(match["n"]), int(match["r"]), int(match["p"])
    if (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
        raise ValueError("password hash parameters must be 16384/8/1")
    try:
        salt = _b64url_decode(match["salt"])
        digest = _b64url_decode(match["digest"])
    except ValueError as exc:
        raise ValueError("invalid password hash encoding") from exc
    if len(salt) != SCRYPT_SALT_LEN or len(digest) != SCRYPT_DKLEN:
        raise ValueError("invalid password hash salt or digest length")
    return ScryptPasswordHash(n=n, r=r, p=p, salt=salt, digest=digest)


def hash_password(
    password: str,
    *,
    salt: bytes | None = None,
    n: int = SCRYPT_N,
    r: int = SCRYPT_R,
    p: int = SCRYPT_P,
) -> str:
    """Hash a password into the scrypt$n$r$p$salt$digest format for the vault."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    if (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
        raise ValueError("unsupported scrypt parameters")
    if salt is None:
        salt = secrets.token_bytes(SCRYPT_SALT_LEN)
    if len(salt) != SCRYPT_SALT_LEN:
        raise ValueError("salt must be 16 bytes")
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${n}${r}${p}${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, password_hash: str | ScryptPasswordHash) -> bool:
    """Verify a password against a parsed or serialized scrypt hash."""
    if not isinstance(password, str) or not password:
        return False
    try:
        parsed = (
            password_hash
            if isinstance(password_hash, ScryptPasswordHash)
            else parse_password_hash(password_hash)
        )
    except ValueError:
        return False
    candidate = hashlib.scrypt(
        password.encode("utf-8"),
        salt=parsed.salt,
        n=parsed.n,
        r=parsed.r,
        p=parsed.p,
        dklen=len(parsed.digest),
    )
    return hmac.compare_digest(candidate, parsed.digest)


def parse_totp_secret(text: str) -> bytes:
    """Parse a base32 TOTP secret, tolerating spaces and a missing pad."""
    if not isinstance(text, str):
        raise ValueError("TOTP secret must be text")
    compact = "".join(text.split()).upper()
    if not compact:
        raise ValueError("TOTP secret is empty")
    if not re.fullmatch(r"[A-Z2-7]+=*", compact):
        raise ValueError("TOTP secret is not base32")
    unpadded = compact.rstrip("=")
    if len(unpadded) < 16:
        raise ValueError("TOTP secret is too short")
    padding = "=" * (-len(unpadded) % 8)
    try:
        decoded = base64.b32decode(unpadded + padding, casefold=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("TOTP secret is not valid base32") from exc
    if not decoded:
        raise ValueError("TOTP secret is empty")
    return decoded


def totp_code(secret: str | bytes, *, at: float | datetime | None = None) -> str:
    """Generate the RFC 6238 HMAC-SHA1 six-digit TOTP code for a timestamp."""
    key = parse_totp_secret(secret) if isinstance(secret, str) else secret
    if not isinstance(key, bytes) or not key:
        raise ValueError("TOTP key is empty")
    counter = int(_timestamp(at) // 30)
    if counter < 0:
        raise ValueError("TOTP timestamp is before the epoch")
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def verify_totp(
    secret: str | bytes,
    code: str,
    *,
    at: float | datetime | None = None,
    skew: int = 1,
) -> bool:
    """Accept an exactly six-digit TOTP within +/- skew 30-second steps."""
    if not isinstance(code, str):
        return False
    candidate = code.strip()
    if _TOTP_RE.fullmatch(candidate) is None:
        return False
    try:
        key = parse_totp_secret(secret) if isinstance(secret, str) else secret
        if not isinstance(key, bytes) or not key:
            return False
    except ValueError:
        return False
    timestamp = _timestamp(at)
    matched = False
    for step in range(-abs(skew), abs(skew) + 1):
        expected = totp_code(key, at=timestamp + step * 30)
        matched |= hmac.compare_digest(candidate, expected)
    return matched


def _hmac_hex(key: bytes, context: bytes) -> str:
    return hmac.new(key, context, hashlib.sha256).hexdigest()


def csrf_token(session_key: bytes, nonce: str | bytes) -> str:
    """Derive a per-session CSRF token as HMAC-SHA256(session_key, nonce)."""
    raw = nonce.encode("ascii") if isinstance(nonce, str) else nonce
    return _hmac_hex(session_key, b"csrf:" + raw)


def login_csrf_token(session_key: bytes) -> str:
    """Derive the fixed login-form CSRF token from the session key."""
    return _hmac_hex(session_key, b"csrf:login")


def login_nonce(session_key: bytes, *, now: float | datetime | None = None) -> str:
    """Create a short-lived signed nonce cookie value for the login form."""
    expires = int(_timestamp(now)) + LOGIN_TTL_SECONDS
    nonce = secrets.token_hex(16)
    payload = f"{COOKIE_VERSION}.{expires}.{nonce}"
    signature = _hmac_hex(session_key, b"login:" + payload.encode("ascii"))
    return f"{payload}.{signature}"


def parse_login_nonce(
    session_key: bytes,
    token: str,
    *,
    now: float | datetime | None = None,
) -> str | None:
    """Validate the login nonce cookie; return its nonce or None."""
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != COOKIE_VERSION:
        return None
    version, expires_text, nonce, signature = parts
    if not expires_text.isdigit() or _NONCE_RE.fullmatch(nonce) is None:
        return None
    if _SIG_RE.fullmatch(signature) is None:
        return None
    if int(expires_text) <= int(_timestamp(now)):
        return None
    payload = f"{version}.{expires_text}.{nonce}"
    expected = _hmac_hex(session_key, b"login:" + payload.encode("ascii"))
    if not hmac.compare_digest(signature, expected):
        return None
    return nonce


def login_form_csrf(session_key: bytes, nonce: str) -> str:
    """Derive the CSRF token bound to the login nonce cookie."""
    return _hmac_hex(session_key, b"csrf:login:" + nonce.encode("ascii"))


@dataclass(frozen=True)
class Session:
    expires: int
    nonce: str
    csrf: str


def create_session(
    session_key: bytes,
    *,
    now: float | datetime | None = None,
    ttl: int = SESSION_TTL_SECONDS,
    nonce: str | None = None,
) -> tuple[str, Session]:
    """Create a signed session cookie value and its server-side record."""
    expires = int(_timestamp(now)) + ttl
    chosen = nonce if nonce is not None else secrets.token_hex(16)
    if _NONCE_RE.fullmatch(chosen) is None:
        raise ValueError("session nonce must be 16 hex bytes")
    payload = f"{COOKIE_VERSION}.{expires}.{chosen}"
    signature = _hmac_hex(session_key, b"session:" + payload.encode("ascii"))
    session = Session(expires=expires, nonce=chosen, csrf=csrf_token(session_key, chosen))
    return f"{payload}.{signature}", session


def parse_session(
    session_key: bytes,
    token: str,
    *,
    now: float | datetime | None = None,
) -> Session | None:
    """Verify a session cookie's signature and expiry."""
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != COOKIE_VERSION:
        return None
    version, expires_text, nonce, signature = parts
    if not expires_text.isdigit() or _NONCE_RE.fullmatch(nonce) is None:
        return None
    if _SIG_RE.fullmatch(signature) is None:
        return None
    expires = int(expires_text)
    if expires <= int(_timestamp(now)):
        return None
    payload = f"{version}.{expires_text}.{nonce}"
    expected = _hmac_hex(session_key, b"session:" + payload.encode("ascii"))
    if not hmac.compare_digest(signature, expected):
        return None
    return Session(expires=expires, nonce=nonce, csrf=csrf_token(session_key, nonce))


def verify_csrf(session: Session, candidate: str) -> bool:
    """Constant-time CSRF check for a session-bound form token."""
    return isinstance(candidate, str) and hmac.compare_digest(candidate, session.csrf)


def cookie_header(
    name: str,
    value: str,
    *,
    max_age: int | None = None,
    expires_immediately: bool = False,
) -> str:
    """Build a strict HttpOnly Secure SameSite=Lax cookie header."""
    parts = [f"{name}={value}", "Path=/", "HttpOnly", "Secure", "SameSite=Lax"]
    if expires_immediately:
        parts.extend(("Max-Age=0", "Expires=Thu, 01 Jan 1970 00:00:00 GMT"))
    elif max_age is not None:
        parts.append(f"Max-Age={max_age}")
    return "; ".join(parts)


class LoginThrottle:
    """Bounded failed-login tracker: five failures per five-minute window."""

    def __init__(
        self,
        *,
        limit: int = 5,
        window_seconds: float = 300.0,
        max_entries: int = 1024,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if limit <= 0 or window_seconds <= 0 or max_entries <= 0:
            raise ValueError("throttle limits must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_entries = max_entries
        self.clock = clock
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _now(self, now: float | None) -> float:
        return self.clock() if now is None else float(now)

    def _prune(self, key: str, current: float) -> list[float]:
        cutoff = current - self.window_seconds
        kept = [stamp for stamp in self._failures.get(key, []) if stamp > cutoff]
        if kept:
            self._failures[key] = kept
        else:
            self._failures.pop(key, None)
        return kept

    def is_blocked(self, key: str, *, now: float | None = None) -> bool:
        with self._lock:
            current = self._now(now)
            failures = self._prune(key, current)
            if not failures:
                self._trim(current)
            return len(failures) >= self.limit

    def record_failure(self, key: str, *, now: float | None = None) -> None:
        with self._lock:
            current = self._now(now)
            failures = self._prune(key, current)
            failures.append(current)
            self._failures[key] = failures[-self.limit :]
            self._trim(current)

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def _trim(self, current: float) -> None:
        if len(self._failures) <= self.max_entries:
            return
        cutoff = current - self.window_seconds
        stale = [
            name for name, stamps in self._failures.items() if not stamps or stamps[-1] <= cutoff
        ]
        for name in stale:
            self._failures.pop(name, None)
        while len(self._failures) > self.max_entries:
            oldest_name = min(
                self._failures,
                key=lambda name: self._failures[name][-1],
            )
            self._failures.pop(oldest_name, None)


def validate_login_csrf(session_key: bytes, nonce: str, candidate: str) -> bool:
    """Verify the CSRF token tied to the login nonce cookie."""
    expected = login_form_csrf(session_key, nonce)
    return isinstance(candidate, str) and hmac.compare_digest(candidate, expected)


def _safe_read_text(path: Path, *, label: str, allow_empty: bool = False) -> str:
    if path.is_symlink() or not path.is_file():
        raise RootAccessError(f"{label} is missing or not a regular file")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RootAccessError(f"{label} cannot be read") from exc
    if not allow_empty and not text.strip():
        raise RootAccessError(f"{label} is empty")
    return text


@dataclass(frozen=True)
class WebSecrets:
    password_hash: ScryptPasswordHash
    totp_secret: bytes
    session_key: bytes


def _build_web_secrets(
    password_text: str,
    totp_text: str,
    session_key: bytes | None = None,
) -> WebSecrets:
    try:
        password_hash = parse_password_hash(password_text)
    except ValueError as exc:
        raise RootAccessError("password-hash is malformed") from exc
    try:
        totp_secret = parse_totp_secret(totp_text)
    except ValueError as exc:
        raise RootAccessError("totp-secret is malformed") from exc
    if session_key is None:
        session_key = secrets.token_bytes(32)
    elif not isinstance(session_key, bytes) or len(session_key) != 32:
        raise RootAccessError("session key must be 32 bytes")
    return WebSecrets(
        password_hash=password_hash,
        totp_secret=totp_secret,
        session_key=session_key,
    )


def load_web_secrets(runtime_dir: Path, *, session_key: bytes | None = None) -> WebSecrets:
    """Load password/TOTP files and generate a per-process session key if unset."""
    password_text = _safe_read_text(runtime_dir / "password-hash", label="password-hash")
    totp_text = _safe_read_text(runtime_dir / "totp-secret", label="totp-secret")
    return _build_web_secrets(password_text, totp_text, session_key)


class CompletedProcessLike(Protocol):
    returncode: int
    stdout: str


Runner = Callable[..., CompletedProcessLike]


def _default_runner(
    argv: list[str],
    *,
    input: str | None = None,
    capture_output: bool = True,
    text: bool = True,
    timeout: float | None = None,
    env: Mapping[str, str] | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        input=input,
        capture_output=capture_output,
        text=text,
        timeout=timeout,
        env=env,
        check=check,
    )


def _clean_child_env(source: Mapping[str, str]) -> dict[str, str]:
    """Keep test/helper knobs but strip agent and session SSH environment."""
    stripped = {
        "SSH_AUTH_SOCK",
        "SSH_AGENT_PID",
        "SSH_ASKPASS",
        "SSH_CONNECTION",
        "SSH_CLIENT",
        "SSH_TTY",
        "SSH_ORIGINAL_COMMAND",
    }
    env = {key: value for key, value in source.items() if key not in stripped}
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env["LC_ALL"] = "C"
    return env


def role_for_host(host: str) -> str:
    """Map a homelab host card to its Warpgate root role name."""
    return f"{host}{ROLE_SUFFIX}"


@dataclass(frozen=True)
class BrokerRequest:
    action: str
    host: str
    ttl: str | None = None


class Broker:
    """Fixed-command root broker over the existing Warpgate access wrapper."""

    def __init__(
        self,
        *,
        runtime_dir: Path | None = None,
        socket_path: Path | None = None,
        warpgate_access_path: str | None = None,
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
        runner: Runner | None = None,
        clock: Callable[[], float] = time.time,
        allowed_peer_uids: tuple[int, ...] = (0, WEB_USER_UID),
    ) -> None:
        self.env = os.environ if env is None else env
        self.runtime_dir = runtime_dir or Path(
            self.env.get("ROOT_ACCESS_RUNTIME_DIR", str(DEFAULT_RUNTIME_DIR))
        )
        self.socket_path = socket_path or Path(
            self.env.get("ROOT_ACCESS_SOCKET", str(self.runtime_dir / "control.sock"))
        )
        self.warpgate_access_path = warpgate_access_path or self.env.get(
            "ROOT_ACCESS_WARPGATE_ACCESS", WARPGATE_ACCESS_PATH
        )
        self.timeout = (
            timeout
            if timeout is not None
            else float(self.env.get("ROOT_ACCESS_COMMAND_TIMEOUT", str(COMMAND_TIMEOUT)))
        )
        self.runner = runner or _default_runner
        self.clock = clock
        self.allowed_peer_uids = frozenset(allowed_peer_uids)

    def _peer_allowed(self, uid: int) -> bool:
        return uid in self.allowed_peer_uids

    def validate_request(self, request: Any) -> BrokerRequest:
        if not isinstance(request, dict):
            raise BrokerError("invalid-request")
        action = request.get("action")
        host = request.get("host")
        if not isinstance(action, str) or action not in {"status", "grant", "revoke"}:
            raise BrokerError("invalid-action")
        if not isinstance(host, str) or host not in HOSTS:
            raise BrokerError("invalid-host")
        allowed_fields = {"action", "host"}
        ttl: str | None = None
        if action == "grant":
            allowed_fields.add("ttl")
            ttl = request.get("ttl")
            if not isinstance(ttl, str) or ttl not in TTL_PRESETS:
                raise BrokerError("invalid-ttl")
        if set(request) - allowed_fields:
            raise BrokerError("invalid-request")
        return BrokerRequest(action=action, host=host, ttl=ttl)

    def _run(self, argv: list[str]) -> CompletedProcessLike:
        try:
            return self.runner(
                argv,
                input=None,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                env=_clean_child_env(self.env),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise BrokerError("command-timeout") from exc
        except FileNotFoundError as exc:
            raise BrokerError("host-unavailable") from exc
        except OSError as exc:
            raise BrokerError("command-failed") from exc

    def _argv(self, action: str, host: str, ttl: str | None) -> list[str]:
        role = role_for_host(host)
        if action == "status":
            return [self.warpgate_access_path, "status", AGENT_USERNAME]
        if action == "grant":
            assert ttl is not None
            return [
                self.warpgate_access_path,
                "grant",
                AGENT_USERNAME,
                role,
                "--ttl",
                ttl,
            ]
        if action == "revoke":
            return [self.warpgate_access_path, "revoke", AGENT_USERNAME, role]
        raise BrokerError("invalid-action")

    @staticmethod
    def _require_success(result: CompletedProcessLike) -> str:
        stdout = getattr(result, "stdout", "")
        if not isinstance(stdout, str):
            stdout = ""
        if getattr(result, "returncode", 1) != 0:
            raise BrokerError("command-failed")
        return stdout

    @staticmethod
    def parse_status(stdout: str, role: str) -> dict[str, Any]:
        assignments: dict[str, tuple[str, str]] = {}
        for line in stdout.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            match = _ROLE_STATUS_RE.fullmatch(stripped)
            if match is None or match.group("user") != AGENT_USERNAME:
                raise BrokerError("command-failed")
            name = match.group("role")
            if name in assignments:
                raise BrokerError("command-failed")
            assignments[name] = (match.group("expires"), match.group("state"))
        if role not in assignments:
            return {"active": False, "state": "none", "expires": None, "role": role}
        expires, state = assignments[role]
        return {
            "active": state == "active",
            "state": state,
            "expires": None if expires == "never" else expires,
            "role": role,
        }

    def handle_request(self, request: Any) -> dict[str, Any]:
        try:
            parsed = self.validate_request(request)
            role = role_for_host(parsed.host)
            if parsed.action == "status":
                result = self._run(self._argv("status", parsed.host, None))
                stdout = self._require_success(result)
                status = self.parse_status(stdout, role)
                return {"ok": True, "host": parsed.host, **status}
            if parsed.action == "grant":
                assert parsed.ttl is not None
                result = self._run(self._argv("grant", parsed.host, parsed.ttl))
                self._require_success(result)
                return {
                    "ok": True,
                    "host": parsed.host,
                    "role": role,
                    "action": "grant",
                    "ttl": parsed.ttl,
                    "message": "role granted",
                }
            result = self._run(self._argv("revoke", parsed.host, None))
            self._require_success(result)
            return {
                "ok": True,
                "host": parsed.host,
                "role": role,
                "action": "revoke",
                "message": "role revoked",
            }
        except BrokerError as exc:
            return {"ok": False, "error": exc.code}
        except Exception:
            # Never relay arbitrary exception text; it may carry credential paths.
            return {"ok": False, "error": "command-failed"}

    def serve(
        self,
        ready: Callable[[], None] | None = None,
        stop: threading.Event | None = None,
    ) -> None:
        path = self.socket_path
        if path.is_symlink():
            raise BrokerError("invalid-socket")
        if path.exists():
            if not path.is_socket():
                raise BrokerError("invalid-socket")
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        if os.geteuid() == 0:
            os.chmod(path.parent, 0o750)
            os.chown(path.parent, 0, WEB_USER_GID)
        old_umask = os.umask(0o077)
        try:
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            listener.bind(str(path))
            os.chmod(path, 0o660)
            if os.geteuid() == 0:
                os.chown(path, 0, WEB_USER_GID)
            listener.listen(16)
            listener.settimeout(1.0)
        finally:
            os.umask(old_umask)
        if ready is not None:
            ready()
        try:
            while stop is None or not stop.is_set():
                try:
                    connection, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                threading.Thread(
                    target=self._serve_connection,
                    args=(connection,),
                    daemon=True,
                ).start()
        finally:
            listener.close()
            try:
                if path.exists() and path.is_socket() and not path.is_symlink():
                    path.unlink()
            except OSError:
                pass

    def _serve_connection(self, connection: socket.socket) -> None:
        try:
            with connection:
                connection.settimeout(5.0)
                if not self._connection_peer_allowed(connection):
                    self._send_json(connection, {"ok": False, "error": "unauthorized-peer"})
                    return
                payload = self._read_request(connection)
                if payload is None:
                    self._send_json(connection, {"ok": False, "error": "invalid-request"})
                    return
                try:
                    request = json.loads(payload.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(connection, {"ok": False, "error": "invalid-request"})
                    return
                response = self.handle_request(request)
                self._send_json(connection, response)
        except OSError:
            pass

    def _connection_peer_allowed(self, connection: socket.socket) -> bool:
        try:
            raw = connection.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize(_PEER_CREDENTIAL_STRUCT)
            )
            _pid, uid, _gid = struct.unpack(_PEER_CREDENTIAL_STRUCT, raw)
        except (AttributeError, OSError, struct.error):
            return False
        return self._peer_allowed(uid)

    @staticmethod
    def _read_request(connection: socket.socket) -> bytes | None:
        data = bytearray()
        while len(data) <= MAX_REQUEST_BYTES:
            chunk = connection.recv(1024)
            if not chunk:
                break
            data.extend(chunk)
            if b"\n" in chunk:
                break
        if len(data) > MAX_REQUEST_BYTES:
            return None
        if data.endswith(b"\n"):
            data = data[:-1]
        if not data.strip():
            return None
        return bytes(data)

    @staticmethod
    def _send_json(connection: socket.socket, response: Mapping[str, Any]) -> None:
        try:
            encoded = json.dumps(
                response, separators=(",", ":"), ensure_ascii=True, allow_nan=False
            ).encode("ascii")
        except (TypeError, ValueError):
            encoded = b'{"ok":false,"error":"command-failed"}'
        if len(encoded) > MAX_RESPONSE_BYTES:
            encoded = b'{"ok":false,"error":"command-failed"}'
        try:
            connection.sendall(encoded + b"\n")
        except OSError:
            pass


def broker_request(
    socket_path: Path,
    request: Mapping[str, Any],
    *,
    timeout: float = BROKER_TIMEOUT,
) -> dict[str, Any]:
    """Send one fixed JSON request to the root broker and read one response."""
    try:
        payload = json.dumps(
            dict(request), separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")
    except (TypeError, ValueError) as exc:
        raise BrokerError("invalid-request") from exc
    if len(payload) > MAX_REQUEST_BYTES:
        raise BrokerError("invalid-request")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(socket_path))
            client.sendall(payload + b"\n")
            try:
                client.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            data = bytearray()
            while len(data) <= MAX_RESPONSE_BYTES:
                chunk = client.recv(1024)
                if not chunk:
                    break
                data.extend(chunk)
                if b"\n" in chunk:
                    break
    except (OSError, TimeoutError) as exc:
        raise BrokerError("broker-unavailable") from exc
    if len(data) > MAX_RESPONSE_BYTES or not data.strip():
        raise BrokerError("broker-unavailable")
    try:
        response = json.loads(data.split(b"\n", 1)[0].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BrokerError("broker-unavailable") from exc
    if not isinstance(response, dict):
        raise BrokerError("broker-unavailable")
    return response


@dataclass
class WebApp:
    """Server-rendered agent access-role page and its stateless authentication."""

    secrets: WebSecrets
    assets_dir: Path
    socket_path: Path
    throttle: LoginThrottle
    broker: Callable[[Mapping[str, Any]], dict[str, Any]]
    clock: Callable[[], float] = time.time

    def now(self) -> float:
        return self.clock()

    def render_page(
        self,
        *,
        page: str = "dashboard",
        session: Session | None = None,
        flash: tuple[str, str] | None = None,
        statuses: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> str:
        head = (
            "<!doctype html>\n"
            '<html lang="en">\n'
            "  <head>\n"
            '    <meta charset="utf-8" />\n'
            '    <meta name="viewport" content="width=device-width, initial-scale=1" />\n'
            "    <title>Agent access roles</title>\n"
            '    <meta name="robots" content="noindex, nofollow" />\n'
            '    <link rel="icon" href="/favicon.ico" />\n'
            '    <link rel="stylesheet" href="/style.css" />\n'
            '    <link rel="stylesheet" href="/root-access.css" />\n'
            "  </head>\n"
            "  <body>\n"
        )
        tail = "  </body>\n</html>\n"
        if page == "login":
            body = self._render_login(session, flash)
        else:
            body = self._render_dashboard(session, flash, statuses or {})
        return head + body + tail

    def _flash_html(self, flash: tuple[str, str] | None) -> str:
        if flash is None:
            return ""
        kind, code = flash
        messages = {
            ("ok", "granted"): "Role granted.",
            ("ok", "revoked"): "Role revoked.",
            ("ok", "logged-out"): "Signed out.",
            ("error", "invalid"): "Invalid password or code.",
            ("error", "throttled"): "Too many failed attempts. Try again later.",
            ("error", "unavailable"): "Warpgate is unavailable right now.",
            ("error", "failed"): "The role change failed.",
            ("error", "csrf"): "Your form expired. Reload and try again.",
        }
        message = messages.get((kind, code))
        if message is None:
            return ""
        css = "notice error" if kind == "error" else "notice"
        return f'      <div class="{css}" role="status">{html.escape(message)}</div>\n'

    def _render_login(self, session: Session | None, flash: tuple[str, str] | None) -> str:
        csrf = login_csrf_token(self.secrets.session_key)
        notice = self._flash_html(flash)
        if session is None:
            form = (
                '      <form method="post" action="/login">\n'
                f'        <input type="hidden" name="csrf" value="{html.escape(csrf)}" />\n'
                '        <label class="field">Password\n'
                '          <input type="password" name="password" autocomplete="current-password" required />\n'
                "        </label>\n"
                '        <label class="field">Authenticator code\n'
                '          <input type="text" name="totp" inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code" required />\n'
                "        </label>\n"
                '        <button class="action" type="submit">Sign in</button>\n'
                "      </form>\n"
            )
        else:
            form = (
                '      <p class="lede">You are already signed in.</p>\n'
                '      <p><a class="action" href="/">Open the role list</a></p>\n'
            )
        return (
            '    <main class="root-access login">\n'
            '      <p class="eyebrow">Owner tools</p>\n'
            "      <h1>Agent access roles</h1>\n"
            '      <p class="lede">Warpgate root access roles for the agent user. Sign in with the owner password and authenticator code.</p>\n'
            f"{notice}"
            f"{form}"
            "    </main>\n"
        )

    def _render_dashboard(
        self,
        session: Session | None,
        flash: tuple[str, str] | None,
        statuses: Mapping[str, Mapping[str, Any]],
    ) -> str:
        if session is None:
            return self._render_login(None, flash)
        notice = self._flash_html(flash)
        cards: list[str] = []
        for host in HOSTS:
            status = statuses.get(host, {"active": False, "error": "unavailable"})
            role = str(status.get("role") or f"{host}{ROLE_SUFFIX}")
            active = bool(status.get("active"))
            failed = bool(status.get("error"))
            state = status.get("state")
            if failed:
                badge = '<span class="status error">Unavailable</span>'
                meta = f"Status for Warpgate role {role} could not be read."
                active_text = "inactive"
            elif active:
                expiry = status.get("expires")
                badge = '<span class="status active">Active</span>'
                if expiry:
                    meta = f"Warpgate role {role} is active; expires {expiry}."
                else:
                    meta = f"Warpgate role {role} is active with no expiry."
                active_text = "active"
            elif state == "expired":
                expiry = status.get("expires")
                badge = '<span class="status inactive">Inactive</span>'
                if expiry:
                    meta = f"Warpgate role {role} expired at {expiry}."
                else:
                    meta = f"Warpgate role {role} is expired."
                active_text = "inactive"
            elif state == "inactive":
                badge = '<span class="status inactive">Inactive</span>'
                meta = f"Warpgate role {role} is inactive."
                active_text = "inactive"
            else:
                badge = '<span class="status inactive">Inactive</span>'
                meta = f"Warpgate role {role} is not assigned to the agent user."
                active_text = "inactive"
            options = []
            for preset in TTL_PRESETS:
                selected = " selected" if preset == DEFAULT_TTL else ""
                options.append(
                    f'<option value="{html.escape(preset)}"{selected}>{html.escape(preset)}</option>'
                )
            select = "".join(options)
            csrf = html.escape(session.csrf)
            off_form = ""
            if state in {"active", "expired", "inactive"}:
                off_form = (
                    '          <form method="post" action="/action">\n'
                    f'            <input type="hidden" name="csrf" value="{csrf}" />\n'
                    f'            <input type="hidden" name="host" value="{html.escape(host)}" />\n'
                    '            <input type="hidden" name="action" value="revoke" />\n'
                    '            <button class="action off" type="submit">Turn off</button>\n'
                    "          </form>\n"
                )
            cards.append(
                f'      <article class="host-card" id="host-{host}" data-host-state="{active_text}">\n'
                '        <div class="host-head">\n'
                f"          <h2>{html.escape(host)}</h2>\n"
                f"          {badge}\n"
                "        </div>\n"
                f'        <p class="host-meta">{html.escape(meta)}</p>\n'
                '        <div class="host-actions">\n'
                '          <form class="on-form" method="post" action="/action">\n'
                f'            <input type="hidden" name="csrf" value="{csrf}" />\n'
                f'            <input type="hidden" name="host" value="{html.escape(host)}" />\n'
                '            <input type="hidden" name="action" value="grant" />\n'
                '            <label class="field">Session length\n'
                f'              <select name="ttl">{select}</select>\n'
                "            </label>\n"
                '            <button class="action" type="submit">Turn on</button>\n'
                "          </form>\n"
                f"{off_form}"
                "        </div>\n"
                "      </article>\n"
            )
        expires_display = datetime.fromtimestamp(session.expires, UTC).strftime(
            "%Y-%m-%d %H:%M UTC"
        )
        logout = (
            '      <form method="post" action="/logout">\n'
            f'        <input type="hidden" name="csrf" value="{html.escape(session.csrf)}" />\n'
            '        <button class="action" type="submit">Sign out</button>\n'
            "      </form>\n"
        )
        return (
            '    <main class="root-access">\n'
            '      <p class="eyebrow">Owner tools</p>\n'
            "      <h1>Agent access roles</h1>\n"
            '      <p class="lede">Warpgate root access roles for the agent user. Choose a session length and toggle each host on or off; roles expire automatically.</p>\n'
            f"{notice}"
            '      <div class="session-bar">\n'
            f"        <span>Owner session expires {html.escape(expires_display)}</span>\n"
            f"{logout}"
            "      </div>\n"
            '      <section class="hosts" aria-label="Hosts">\n'
            f"{''.join(cards)}"
            "      </section>\n"
            '      <p class="footnote">Role changes apply to the Warpgate agent user immediately; existing SSH sessions close on Warpgate\'s next sweep.</p>\n'
            "    </main>\n"
        )

    def dashboard_statuses(self) -> dict[str, dict[str, Any]]:
        statuses: dict[str, dict[str, Any]] = {}
        for host in HOSTS:
            try:
                response = self.broker({"action": "status", "host": host})
            except (BrokerError, OSError):
                statuses[host] = {"active": False, "error": "unavailable"}
                continue
            if not isinstance(response, dict) or not response.get("ok"):
                statuses[host] = {"active": False, "error": "unavailable"}
                continue
            state = response.get("state")
            statuses[host] = {
                "active": bool(response.get("active")),
                "expires": response.get("expires"),
                "state": state if isinstance(state, str) else "none",
                "role": response.get("role")
                if isinstance(response.get("role"), str)
                else f"{host}{ROLE_SUFFIX}",
            }
        return statuses


def _session_from_cookie_header(
    session_key: bytes,
    header: str | None,
    *,
    now: float,
) -> tuple[str | None, Session | None]:
    if not header:
        return None, None
    try:
        jar = http.cookies.SimpleCookie()
        jar.load(header)
    except http.cookies.CookieError:
        return None, None
    morsel = jar.get(SESSION_COOKIE)
    if morsel is None:
        return None, None
    return morsel.value, parse_session(session_key, morsel.value, now=now)


def _login_cookie_nonce(
    session_key: bytes,
    header: str | None,
    *,
    now: float,
) -> str | None:
    if not header:
        return None
    try:
        jar = http.cookies.SimpleCookie()
        jar.load(header)
    except http.cookies.CookieError:
        return None
    morsel = jar.get(LOGIN_COOKIE)
    if morsel is None:
        return None
    return parse_login_nonce(session_key, morsel.value, now=now)


def _form_values(body: bytes) -> dict[str, str] | None:
    if len(body) > MAX_FORM_BYTES:
        return None
    try:
        text = body.decode("utf-8")
        parsed = urllib.parse.parse_qs(text, keep_blank_values=True, strict_parsing=False)
    except (UnicodeDecodeError, ValueError):
        return None
    values: dict[str, str] = {}
    for key, entries in parsed.items():
        if len(entries) != 1:
            return None
        values[key] = entries[0]
    return values


def _asset_path(assets_dir: Path, relative: str) -> Path | None:
    candidates = {
        "/style.css": "style.css",
        "/root-access.css": "root-access/root-access.css",
        "/root-access/root-access.css": "root-access/root-access.css",
        "/favicon.ico": "favicon.ico",
        "/fonts/work-sans-latin.woff2": "fonts/work-sans-latin.woff2",
    }
    name = candidates.get(relative)
    if name is None:
        return None
    path = assets_dir / name
    try:
        resolved = path.resolve(strict=True)
        root = assets_dir.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    return resolved


def make_handler(app: WebApp) -> type[http.server.BaseHTTPRequestHandler]:
    """Build the request handler class bound to one app instance."""

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "root-access"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Authentication and action requests never reach logs.
            return

        def _common_headers(self, *, content_type: str, cache: str = "no-store") -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(self._body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                "font-src 'self'; base-uri 'none'; form-action 'self'; "
                "frame-ancestors 'none'; object-src 'none'",
            )
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")

        def _respond(
            self,
            status: int,
            body: bytes,
            *,
            content_type: str = "text/html; charset=utf-8",
            headers: list[tuple[str, str]] | None = None,
            cache: str = "no-store",
            head_only: bool = False,
        ) -> None:
            self._body = body
            self.send_response(status)
            self._common_headers(content_type=content_type, cache=cache)
            for name, value in headers or []:
                self.send_header(name, value)
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _html(
            self,
            status: int,
            text: str,
            *,
            headers: list[tuple[str, str]] | None = None,
            head_only: bool = False,
        ) -> None:
            self._respond(
                status,
                text.encode("utf-8"),
                content_type="text/html; charset=utf-8",
                headers=headers,
                head_only=head_only,
            )

        def _redirect(self, location: str, *, headers: list[tuple[str, str]] | None = None) -> None:
            self._respond(303, b"", headers=[("Location", location), *(headers or [])])

        def _error_page(self, status: int, message: str) -> None:
            text = (
                '<!doctype html>\n<html lang="en"><head><meta charset="utf-8" />'
                '<meta name="viewport" content="width=device-width, initial-scale=1" />'
                '<link rel="stylesheet" href="/style.css" />'
                '<link rel="stylesheet" href="/root-access.css" />'
                '<title>Agent access roles</title></head><body><main class="root-access">'
                f"<h1>Error</h1><p>{html.escape(message)}</p></main></body></html>\n"
            )
            self._html(status, text)

        def _flash_from_query(self, query: str) -> tuple[str, str] | None:
            parsed = urllib.parse.parse_qs(query, keep_blank_values=True)
            ok = parsed.get("ok")
            error = parsed.get("error")
            if ok and len(ok) == 1:
                return ("ok", ok[0])
            if error and len(error) == 1:
                return ("error", error[0])
            return None

        def _session(self, now: float) -> tuple[str | None, Session | None]:
            cookie = self.headers.get("Cookie")
            return _session_from_cookie_header(app.secrets.session_key, cookie, now=now)

        def do_GET(self) -> None:  # noqa: N802
            try:
                self._handle_get(head_only=False)
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                try:
                    self._error_page(500, "Request failed.")
                except OSError:
                    pass

        def do_HEAD(self) -> None:  # noqa: N802
            try:
                self._handle_get(head_only=True)
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                try:
                    self._error_page(500, "Request failed.")
                except OSError:
                    pass

        def _handle_get(self, *, head_only: bool) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            asset = _asset_path(app.assets_dir, path)
            if asset is not None:
                content_types = {
                    ".css": "text/css; charset=utf-8",
                    ".ico": "image/x-icon",
                    ".woff2": "font/woff2",
                }
                body = asset.read_bytes()
                self._respond(
                    200,
                    body,
                    content_type=content_types.get(asset.suffix, "application/octet-stream"),
                    cache="public, max-age=300",
                    head_only=head_only,
                )
                return
            now = app.now()
            raw_cookie, session = self._session(now)
            if path == "/login":
                flash = self._flash_from_query(parsed.query)
                self._html(
                    200,
                    app.render_page(
                        page="login",
                        session=session if raw_cookie else None,
                        flash=flash,
                    ),
                    head_only=head_only,
                )
                return
            if path != "/":
                self._error_page(404, "Not found.")
                return
            if session is None:
                flash = self._flash_from_query(parsed.query)
                text = app.render_page(
                    page="login",
                    session=None,
                    flash=flash,
                )
                self._html(200, text, head_only=head_only)
                return
            statuses = app.dashboard_statuses()
            flash = self._flash_from_query(parsed.query)
            self._html(
                200,
                app.render_page(
                    page="dashboard",
                    session=session,
                    flash=flash,
                    statuses=statuses,
                ),
                head_only=head_only,
            )

        def do_POST(self) -> None:  # noqa: N802
            try:
                self._handle_post()
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                try:
                    self._error_page(500, "Request failed.")
                except OSError:
                    pass

        def _read_body(self) -> bytes | None:
            length_header = self.headers.get("Content-Length")
            if length_header is None:
                return None
            try:
                length = int(length_header)
            except ValueError:
                return None
            if length < 0 or length > MAX_FORM_BYTES:
                return None
            return self.rfile.read(length)

        def _handle_post(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            now = app.now()
            raw_cookie, session = self._session(now)
            if path not in {"/login", "/action", "/logout"}:
                self._error_page(404, "Not found.")
                return
            body = self._read_body()
            if body is None:
                self._error_page(400, "Bad request.")
                return
            form = _form_values(body)
            if form is None:
                self._error_page(400, "Bad request.")
                return
            if path == "/login":
                self._post_login(form, now)
                return
            if path == "/action":
                self._post_action(form, session)
                return
            self._post_logout(form, session)

        def _post_login(self, form: dict[str, str], now: float) -> None:
            client = str(self.client_address[0])
            if app.throttle.is_blocked(client, now=now):
                self._html(
                    429,
                    app.render_page(
                        page="login",
                        session=None,
                        flash=("error", "throttled"),
                    ),
                    headers=[("Retry-After", "300")],
                )
                return
            csrf = form.get("csrf", "")
            expected_csrf = login_csrf_token(app.secrets.session_key)
            if not isinstance(csrf, str) or not hmac.compare_digest(csrf, expected_csrf):
                app.throttle.record_failure(client, now=now)
                self._error_page(403, "Invalid form. Reload and try again.")
                return
            password = form.get("password", "")
            totp = form.get("totp", "")
            password_ok = verify_password(password, app.secrets.password_hash)
            totp_ok = verify_totp(app.secrets.totp_secret, totp, at=now)
            if not (password_ok and totp_ok):
                app.throttle.record_failure(client, now=now)
                self._html(
                    401,
                    app.render_page(
                        page="login",
                        session=None,
                        flash=("error", "invalid"),
                    ),
                )
                return
            app.throttle.record_success(client)
            cookie_value, _ = create_session(
                app.secrets.session_key, now=now, ttl=SESSION_TTL_SECONDS
            )
            self._redirect(
                "/",
                headers=[
                    (
                        "Set-Cookie",
                        cookie_header(SESSION_COOKIE, cookie_value, max_age=SESSION_TTL_SECONDS),
                    ),
                ],
            )

        def _post_action(self, form: dict[str, str], session: Session | None) -> None:
            if session is None:
                self._redirect("/login")
                return
            csrf = form.get("csrf", "")
            if not verify_csrf(session, csrf):
                self._error_page(403, "Invalid form. Reload and try again.")
                return
            host = form.get("host", "")
            action = form.get("action", "")
            if host not in HOSTS:
                self._error_page(400, "Invalid host.")
                return
            if action in {"grant", "on"}:
                ttl = form.get("ttl") or DEFAULT_TTL
                if ttl not in TTL_PRESETS:
                    self._error_page(400, "Invalid session length.")
                    return
                request: dict[str, Any] = {
                    "action": "grant",
                    "host": host,
                    "ttl": ttl,
                }
                success_code = "granted"
            elif action in {"revoke", "off"}:
                request = {"action": "revoke", "host": host}
                success_code = "revoked"
            else:
                self._error_page(400, "Invalid action.")
                return
            try:
                response = app.broker(request)
            except (BrokerError, OSError):
                self._redirect("/?error=unavailable")
                return
            if not isinstance(response, dict) or response.get("ok") is not True:
                code = response.get("error") if isinstance(response, dict) else None
                if code == "invalid-request":
                    self._error_page(400, "Invalid request.")
                else:
                    self._redirect("/?error=failed")
                return
            self._redirect(f"/?ok={success_code}")

        def _post_logout(self, form: dict[str, str], session: Session | None) -> None:
            if session is not None and not verify_csrf(session, form.get("csrf", "")):
                self._error_page(403, "Invalid form. Reload and try again.")
                return
            self._redirect(
                "/login?ok=logged-out",
                headers=[
                    (
                        "Set-Cookie",
                        cookie_header(SESSION_COOKIE, "", expires_immediately=True),
                    )
                ],
            )

    return Handler


class WebServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32


def create_web_server(
    app: WebApp,
    *,
    host: str = DEFAULT_BIND_ADDRESS,
    port: int = DEFAULT_BIND_PORT,
) -> WebServer:
    """Create an unprivileged loopback-bound ThreadingHTTPServer."""
    if host != "127.0.0.1":
        raise RootAccessError("the web UI must bind loopback 127.0.0.1")
    return WebServer((host, port), make_handler(app))


def _env_runtime_dir(env: Mapping[str, str]) -> Path:
    return Path(env.get("ROOT_ACCESS_RUNTIME_DIR", str(DEFAULT_RUNTIME_DIR)))


def _env_socket_path(env: Mapping[str, str], runtime_dir: Path) -> Path:
    return Path(env.get("ROOT_ACCESS_SOCKET", str(runtime_dir / "control.sock")))


def _env_assets_dir(env: Mapping[str, str]) -> Path:
    return Path(env.get("ROOT_ACCESS_ASSETS_DIR", str(DEFAULT_ASSETS_DIR)))


def _env_web_secrets(runtime_dir: Path, env: Mapping[str, str]) -> WebSecrets:
    credential_dir = env.get("CREDENTIALS_DIRECTORY")
    if credential_dir:
        base = Path(credential_dir)
        if not base.is_dir():
            raise RootAccessError("credentials directory is missing")
        return _load_web_secrets_from(base)
    return load_web_secrets(runtime_dir)


def _load_web_secrets_from(directory: Path) -> WebSecrets:
    password_text = _safe_read_text(directory / "password-hash", label="password-hash")
    totp_text = _safe_read_text(directory / "totp-secret", label="totp-secret")
    return _build_web_secrets(password_text, totp_text)


def web_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="root-access-web")
    parser.add_argument("--listen", default=None, help="host:port (loopback only)")
    parser.add_argument("--runtime-dir", default=None)
    parser.add_argument("--assets-dir", default=None)
    parser.add_argument("--socket", default=None)
    args = parser.parse_args(argv)
    env = os.environ
    try:
        runtime_dir = Path(args.runtime_dir) if args.runtime_dir else _env_runtime_dir(env)
        socket_path = Path(args.socket) if args.socket else _env_socket_path(env, runtime_dir)
        assets_dir = Path(args.assets_dir) if args.assets_dir else _env_assets_dir(env)
        host, port = DEFAULT_BIND_ADDRESS, DEFAULT_BIND_PORT
        if args.listen:
            if ":" not in args.listen:
                raise RootAccessError("--listen must be host:port")
            host_text, port_text = args.listen.rsplit(":", 1)
            host = host_text
            try:
                port = int(port_text)
            except ValueError as exc:
                raise RootAccessError("--listen port must be an integer") from exc
            if host != "127.0.0.1":
                raise RootAccessError("the web UI must bind loopback 127.0.0.1")
        secrets_config = _env_web_secrets(runtime_dir, env)
        throttle = LoginThrottle()

        def broker(request: Mapping[str, Any]) -> dict[str, Any]:
            return broker_request(socket_path, request)

        app = WebApp(
            secrets=secrets_config,
            assets_dir=assets_dir,
            socket_path=socket_path,
            throttle=throttle,
            broker=broker,
        )
        server = create_web_server(app, host=host, port=port)
    except RootAccessError as exc:
        print(f"root-access-web: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(
            f"root-access-web: could not bind loopback listener ({type(exc).__name__})",
            file=sys.stderr,
        )
        return 1
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def broker_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="root-access-broker")
    parser.add_argument("--socket", default=None)
    parser.add_argument("--runtime-dir", default=None)
    parser.add_argument("--warpgate-access", default=None)
    args = parser.parse_args(argv)
    try:
        broker = Broker(
            runtime_dir=Path(args.runtime_dir) if args.runtime_dir else None,
            socket_path=Path(args.socket) if args.socket else None,
            warpgate_access_path=args.warpgate_access,
        )
        broker.serve()
    except BrokerError as exc:
        print(f"root-access-broker: {exc.code}", file=sys.stderr)
        return 1
    except OSError:
        print("root-access-broker: socket failure", file=sys.stderr)
        return 1
    return 0


COMMANDS = {
    "root-access-web": web_main,
    "root-access-broker": broker_main,
}
