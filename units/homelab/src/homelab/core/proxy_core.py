#!/usr/bin/env python3
"""Shared core for the one-upstream, credential-injecting reverse proxies.

Each ``units/<unit>/src/homelab/<module>/proxy.py`` is configuration over this module: the pinned
upstream, the routes that exist, the request headers that may cross, the listen
defaults and the environment variable names. The handler, body cap, relay,
health answer and signal handling live here once.

Every rule is structural rather than a header check a request can talk its way
past:

* The upstream comes from a frozen configuration -- scheme, host, port and
  either a path prefix or one fixed upstream path. No request field, inbound
  header or environment variable can move it.
* Only the configured routes exist. Everything else is a 404 with a JSON body.
* A request body over the cap is refused from its ``Content-Length``, before a
  byte of it is read.
* The inbound ``Authorization`` is dropped and replaced with the pinned key.
  ``Host``, hop-by-hop headers and every ``X-Forwarded-*`` are never forwarded;
  the configuration's header allowlist is the only thing that crosses.
* Redirects are not followed, and a ``Location`` header is dropped, so a client
  cannot be talked into leaving the pinned host.
* Responses are relayed unbuffered, so a stream stays a stream.
* The key is read once from a file, held in memory, and never logged, echoed,
  returned or placed in argv. Logs carry the request line and status only.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

DEFAULT_MAX_BODY_BYTES = 1 << 20
UPSTREAM_TIMEOUT_SECONDS = 600.0

#: Hop-by-hop plus the two that would move the caller somewhere else.
DROP_RESPONSE_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "content-length",
        "location",
    }
)

LOG = logging.getLogger("proxy-core")


@dataclass(frozen=True)
class UpstreamConfig:
    """Everything that differs between one proxy and the next."""

    name: str
    scheme: str
    host: str
    port: int
    routes: frozenset[tuple[str, str]]
    forward_request_headers: tuple[str, ...]
    default_host: str
    default_port: int
    default_key_file: str
    host_env: str
    port_env: str
    key_env: str
    max_body_env: str
    error_type: str
    path_prefix: str = ""
    fixed_path: str | None = None
    health_path: str = "/healthz"
    default_max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    upstream_timeout_seconds: float = UPSTREAM_TIMEOUT_SECONDS
    #: Refuse a request body before it reaches the upstream. Returns a reason
    #: or None; the proxy answers 400 and never forwards the body on a reason.
    body_filter: Callable[[bytes], str | None] | None = None

    def target(self, path: str, query: str) -> str:
        """The upstream request target: fixed for an MCP path, else passthrough."""
        target = self.fixed_path if self.fixed_path is not None else self.path_prefix + path
        return target + (f"?{query}" if query else "")

    def upstream_url(self) -> str:
        suffix = self.fixed_path if self.fixed_path is not None else self.path_prefix
        return f"{self.scheme}://{self.host}:{self.port}{suffix}"


def load_key(path: str) -> str:
    """Read the provider key. An empty file is a failure, not an empty token."""
    with open(path, encoding="utf-8") as handle:
        key = handle.read().strip()
    if not key:
        raise ValueError(f"{path} is empty")
    return key


def open_upstream(config: UpstreamConfig):
    """Open the one connection the configuration allows.

    No argument is request-derived, which is what makes "the upstream is fixed"
    checkable instead of merely intended.
    """
    factory = (
        http.client.HTTPSConnection if config.scheme == "https" else http.client.HTTPConnection
    )
    return factory(config.host, config.port, timeout=config.upstream_timeout_seconds)


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    sys_version = ""
    config: UpstreamConfig
    api_key = ""
    max_body_bytes = DEFAULT_MAX_BODY_BYTES

    # One method per verb so an unknown verb reaches the same 404 as an unknown
    # path: there is no verb whose default handler answers anything.
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_OPTIONS(self):
        self._dispatch("OPTIONS")

    def do_CONNECT(self):
        # An open proxy is exactly what this must never be, and a tunnel has no
        # path to route: same answer as any other unknown verb.
        self._dispatch("CONNECT")

    def do_TRACE(self):
        self._dispatch("TRACE")

    def _dispatch(self, method: str):
        parts = urlsplit(self.path)
        if (method, parts.path) not in self.config.routes:
            if method == "GET" and parts.path == self.config.health_path:
                self._health()
                return
            self._error(404, f"no route for {method} {parts.path}")
            return

        body = self._read_body()
        if body is None:
            return
        if self.config.body_filter is not None:
            try:
                reason = self.config.body_filter(body)
            except Exception:
                # A filter bug is a refused request, never a crash that could
                # let the body through another path.
                reason = "request body not accepted"
            if reason is not None:
                self._error(400, reason)
                return
        self._forward(method, self.config.target(parts.path, parts.query), body)

    def _read_body(self) -> bytes | None:
        """Return the request body, or None once an error has been answered."""
        if self.headers.get("Transfer-Encoding"):
            self._error(411, "a chunked request body is not accepted; send Content-Length")
            return None
        declared = self.headers.get("Content-Length", "0")
        try:
            length = int(declared)
        except ValueError:
            self._error(400, "Content-Length is not an integer")
            return None
        if length < 0:
            self._error(400, "Content-Length is negative")
            return None
        # Refused before the body is read: the cap bounds memory, so a caller
        # must not be able to make it allocate first.
        if length > self.max_body_bytes:
            self._error(413, f"request body exceeds {self.max_body_bytes} bytes")
            return None
        body = self.rfile.read(length) if length else b""
        if len(body) != length:
            self._error(400, "request body is shorter than Content-Length")
            return None
        return body

    def _forward(self, method: str, target: str, body: bytes):
        headers = {"Authorization": "Bearer " + self.api_key}
        for name in self.config.forward_request_headers:
            value = self.headers.get(name)
            if value:
                headers[name] = value
        headers["Content-Length"] = str(len(body))

        try:
            connection = open_upstream(self.config)
        except OSError as exc:
            self._error(502, f"upstream unavailable: {exc.__class__.__name__}")
            return
        try:
            connection.request(method, target, body=body, headers=headers)
            response = connection.getresponse()
            self._relay(response)
        except (OSError, http.client.HTTPException) as exc:
            self._error(502, f"upstream failed: {exc.__class__.__name__}")
        finally:
            connection.close()

    def _relay(self, response):
        """Copy the upstream response through without buffering it."""
        declared = response.getheader("Content-Length")
        chunked = declared is None or not declared.isdigit()
        self.send_response(response.status, response.reason)
        for name, value in response.getheaders():
            if name.lower() in DROP_RESPONSE_HEADERS:
                continue
            self.send_header(name, value)
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
        else:
            self.send_header("Content-Length", declared)
        self.end_headers()
        self._answered = True

        if chunked:
            while True:
                chunk = response.read1(65536)
                if not chunk:
                    break
                self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        else:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()

    def _health(self):
        body = json.dumps({"status": "ok", "upstream": self.config.host}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str):
        # Once the response has started, an error cannot replace it: the only
        # safe move is to stop talking.
        self.close_connection = True
        if getattr(self, "_answered", False):
            return
        LOG.warning("%s %s -> %d %s", self.command, self.path, status, message)
        body = json.dumps(
            {"error": {"message": message, "type": self.config.error_type, "code": status}}
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code="-", size="-"):
        # The request line and the status only: no headers, so no credential,
        # whatever a future change decides to forward.
        LOG.info("%s %s -> %s", self.command, self.path, code)


def make_server(
    config: UpstreamConfig,
    host: str | None = None,
    port: int | None = None,
    api_key: str = "",
    max_body_bytes: int | None = None,
):
    handler = type(
        "ConfiguredProxyHandler",
        (ProxyHandler,),
        {
            "config": config,
            "api_key": api_key,
            "max_body_bytes": (
                config.default_max_body_bytes if max_body_bytes is None else max_body_bytes
            ),
            "server_version": config.name,
        },
    )
    server = ThreadingHTTPServer(
        (
            config.default_host if host is None else host,
            config.default_port if port is None else port,
        ),
        handler,
    )
    server.daemon_threads = True
    return server


def main(config: UpstreamConfig, argv=None) -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format=f"{config.name}: %(message)s")
    host = os.environ.get(config.host_env, config.default_host)
    port = int(os.environ.get(config.port_env, config.default_port))
    key_file = os.environ.get(config.key_env, config.default_key_file)
    max_body_bytes = int(os.environ.get(config.max_body_env, config.default_max_body_bytes))

    try:
        api_key = load_key(key_file)
    except (OSError, ValueError) as exc:
        # Fail closed: a proxy with no credential can only produce upstream 401s.
        LOG.error("cannot read the provider key from %s: %s", key_file, exc.__class__.__name__)
        return 1

    server = make_server(config, host, port, api_key, max_body_bytes)
    LOG.info("listening on %s:%d, forwarding to %s", host, port, config.upstream_url())

    def stop(signum, _frame):
        LOG.info("signal %d: draining", signum)
        # shutdown() waits for serve_forever() to return, so it cannot run on
        # this thread.
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        LOG.info("stopped")
    return 0
