"""The loopback HTTP surface: the login gate and the lock switch.

copyparty serves the content behind Caddy's `forward_auth`, which asks `/auth`
whether each request may proceed: this server answers that check, reports
health, and drops the mount on `POST /lock`. Loopback only, and it never reads
the view.
"""

from __future__ import annotations

import argparse
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast
from urllib.parse import unquote, urlsplit

from homelab.recovery.core import AuthResult, Config, Reader

REALM = "Smores recovery"
CONTENT_TYPE = "text/plain; charset=utf-8"
SECURITY_HEADERS = (
    ("Cache-Control", "no-store"),
    ("X-Robots-Tag", "noindex"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
)
CHALLENGE = (("WWW-Authenticate", f'Basic realm="{REALM}", charset="UTF-8"'),)
RETRY_AFTER = (("Retry-After", "60"),)


def _client_ip(handler: BaseHTTPRequestHandler) -> str:
    forwarded = handler.headers.get("X-Real-IP") or handler.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or handler.client_address[0]


def _send(
    handler: BaseHTTPRequestHandler,
    status: int,
    body: str,
    headers: tuple[tuple[str, str], ...] = (),
) -> None:
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", CONTENT_TYPE)
    handler.send_header("Content-Length", str(len(data)))
    for name, value in (*SECURITY_HEADERS, *headers):
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(data)


def _gate(handler: BaseHTTPRequestHandler, reader: Reader, *, unlock: bool = True) -> bool:
    """Ask the reader and answer the client itself when the answer is no."""
    # Caddy copies this answer to the client, so a throttle is a 403 rather than
    # a 429: only 401 makes a browser show the login prompt.
    result = reader.authenticate(
        handler.headers.get("Authorization"), _client_ip(handler), unlock=unlock
    )
    if result is AuthResult.OK:
        return True
    if result is AuthResult.LIMITED:
        _send(handler, HTTPStatus.FORBIDDEN, "Too many attempts; wait a minute.", RETRY_AFTER)
    elif result is AuthResult.UNAVAILABLE:
        _send(handler, HTTPStatus.SERVICE_UNAVAILABLE, "The reader is unavailable.")
    else:
        _send(handler, HTTPStatus.UNAUTHORIZED, "Authentication required.", CHALLENGE)
    return False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "recovery"
    sys_version = ""

    @property
    def reader(self) -> Reader:
        return cast("RecoveryServer", self.server).reader

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        sys.stderr.write(f"recovery {self.command} {code} {size} {_client_ip(self)}\n")

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        try:
            self._get()
        except Exception as exc:  # noqa: BLE001 - one bad request must not kill the unit
            sys.stderr.write(f"recovery request failed: {type(exc).__name__}\n")
            self.close_connection = True

    def do_POST(self) -> None:
        try:
            self._post()
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"recovery request failed: {type(exc).__name__}\n")
            self.close_connection = True

    def _get(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/health":
            _send(self, HTTPStatus.OK, "ok")
            return
        if path == "/auth":
            if _gate(self, self.reader):
                _send(self, HTTPStatus.OK, "ok")
            return
        _send(self, HTTPStatus.NOT_FOUND, "not found")

    def _post(self) -> None:
        if unquote(urlsplit(self.path).path) != "/lock":
            _send(self, HTTPStatus.NOT_FOUND, "not found")
            return
        # unlock=False: an authenticated /lock is how the family drops a live
        # mount, and a lock against an already-locked reader must not mount first.
        if _gate(self, self.reader, unlock=False):
            self.reader.lock()
            _send(self, HTTPStatus.SEE_OTHER, "", (("Location", "/"),))


class RecoveryServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], reader: Reader) -> None:
        self.reader = reader
        super().__init__(address, Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the recovery reader on loopback.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9898)
    args = parser.parse_args(argv)
    server = RecoveryServer((args.host, args.port), Reader(Config()))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
