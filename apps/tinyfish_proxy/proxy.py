#!/usr/bin/env python3
"""MCP reverse proxy pinned to one hosted search server.

The safety rule this module exists for: the general agent may search the web
through TinyFish **without holding the TinyFish key**, and turning the host into
that proxy must not turn it into a general-purpose egress hop.

Every rule below is structural, not a header check a future request can talk its
way past:

* The upstream is a module constant -- scheme, host, port, path and the one route
  that is forwarded. No request field, no inbound header and no environment
  variable can move it, so another host costs a source change and an image
  rebuild.
* Only ``POST /mcp``, ``GET /mcp`` (the server-to-client SSE stream),
  ``DELETE /mcp`` (session termination) and ``GET /healthz`` exist. Everything
  else is a 404 with a JSON body.
* A request body over the cap (1 MiB by default) is refused from its
  ``Content-Length``, before a byte of it is read.
* The inbound ``Authorization`` is dropped and replaced with the pinned key.
  ``Host``, hop-by-hop headers and every ``X-Forwarded-*`` are never forwarded;
  the MCP session, protocol-version and SSE resume headers are the allowlist.
* Redirects are not followed, and a ``Location`` header is dropped, so a client
  cannot be talked into leaving the pinned host either.
* Responses are relayed unbuffered, so an SSE stream stays a stream.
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

# The pin. A different upstream is a code change, a review and a rebuild.
UPSTREAM_SCHEME = "https"
UPSTREAM_HOST = "agent.tinyfish.ai"
UPSTREAM_PORT = 443
UPSTREAM_PATH = "/mcp"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18009
DEFAULT_KEY_FILE = "/run/secrets/tinyfish-api-key"
DEFAULT_MAX_BODY_BYTES = 1 << 20
UPSTREAM_TIMEOUT_SECONDS = 600.0

ROUTES = frozenset({("POST", UPSTREAM_PATH), ("GET", UPSTREAM_PATH), ("DELETE", UPSTREAM_PATH)})
HEALTH_PATH = "/healthz"

#: Headers from the client that may cross. An allowlist on purpose: a credential
#: the caller sends, a forwarding hint, or a Host override is never forwarded.
FORWARD_REQUEST_HEADERS = (
    "Content-Type",
    "Accept",
    "Mcp-Session-Id",
    "Mcp-Protocol-Version",
    "Last-Event-ID",
)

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

LOG = logging.getLogger("tinyfish-proxy")


def load_key(path):
    """Read the provider key. An empty file is a failure, not an empty token."""
    with open(path, encoding="utf-8") as handle:
        key = handle.read().strip()
    if not key:
        raise ValueError(f"{path} is empty")
    return key


def open_upstream():
    """Open the one connection this proxy is allowed to make."""
    factory = (
        http.client.HTTPSConnection if UPSTREAM_SCHEME == "https" else http.client.HTTPConnection
    )
    return factory(UPSTREAM_HOST, UPSTREAM_PORT, timeout=UPSTREAM_TIMEOUT_SECONDS)


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "tinyfish-proxy"
    sys_version = ""

    api_key = ""
    max_body_bytes = DEFAULT_MAX_BODY_BYTES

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
        self._dispatch("CONNECT")

    def do_TRACE(self):
        self._dispatch("TRACE")

    def _dispatch(self, method):
        parts = urlsplit(self.path)
        if (method, parts.path) not in ROUTES:
            if method == "GET" and parts.path == HEALTH_PATH:
                self._health()
                return
            self._error(404, f"no route for {method} {parts.path}")
            return

        body = self._read_body()
        if body is None:
            return

        target = UPSTREAM_PATH + (("?" + parts.query) if parts.query else "")
        self._forward(method, target, body)

    def _read_body(self):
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
        if length > self.max_body_bytes:
            self._error(413, f"request body exceeds {self.max_body_bytes} bytes")
            return None
        body = self.rfile.read(length) if length else b""
        if len(body) != length:
            self._error(400, "request body is shorter than Content-Length")
            return None
        return body

    def _forward(self, method, target, body):
        headers = {"Authorization": "Bearer " + self.api_key}
        for name in FORWARD_REQUEST_HEADERS:
            value = self.headers.get(name)
            if value:
                headers[name] = value
        headers["Content-Length"] = str(len(body))

        try:
            connection = open_upstream()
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
        body = json.dumps({"status": "ok", "upstream": UPSTREAM_HOST}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status, message):
        self.close_connection = True
        if getattr(self, "_answered", False):
            return
        LOG.warning("%s %s -> %d %s", self.command, self.path, status, message)
        body = json.dumps(
            {"error": {"message": message, "type": "tinyfish_proxy_error", "code": status}}
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code="-", size="-"):
        LOG.info("%s %s -> %s", self.command, self.path, code)


def make_server(
    host=DEFAULT_HOST, port=DEFAULT_PORT, api_key="", max_body_bytes=DEFAULT_MAX_BODY_BYTES
):
    handler = type(
        "ConfiguredProxyHandler",
        (ProxyHandler,),
        {"api_key": api_key, "max_body_bytes": max_body_bytes},
    )
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main(argv=None):
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="tinyfish-proxy: %(message)s")
    host = os.environ.get("TINYFISH_PROXY_HOST", DEFAULT_HOST)
    port = int(os.environ.get("TINYFISH_PROXY_PORT", DEFAULT_PORT))
    key_file = os.environ.get("TINYFISH_PROXY_KEY_FILE", DEFAULT_KEY_FILE)
    max_body_bytes = int(os.environ.get("TINYFISH_PROXY_MAX_BODY_BYTES", DEFAULT_MAX_BODY_BYTES))

    try:
        api_key = load_key(key_file)
    except (OSError, ValueError) as exc:
        LOG.error("cannot read the provider key from %s: %s", key_file, exc.__class__.__name__)
        return 1

    server = make_server(host, port, api_key, max_body_bytes)
    LOG.info(
        "listening on %s:%d, forwarding to %s://%s%s",
        host,
        port,
        UPSTREAM_SCHEME,
        UPSTREAM_HOST,
        UPSTREAM_PATH,
    )

    def stop(signum, _frame):
        LOG.info("signal %d: draining", signum)
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        LOG.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
