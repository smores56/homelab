#!/usr/bin/env python3
"""The sidecar's scaffold: one listener and a health probe.

The scaffold exists before the tools so the Quadlet, the networks and the
secret mounts can be reviewed and deployed against a process that starts, binds
and answers. It serves exactly one route:

* ``GET /healthz`` is the only thing here. It names no credential and no tool,
  so a probe cannot become a way to learn what the sidecar holds.

Everything else is a 404 with a JSON body, and an MCP tool is not reachable by
guessing at a path: a tool arrives with the commit that registers it, in the
explicit enabled-tools list the design names.

The listener binds the container's wildcard address, not loopback: the Quadlet
publishes a loopback port and a process bound to loopback inside its own
namespace would never see the DNATed traffic that arrives on eth0. The publish
is what keeps it off the tailnet.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = logging.getLogger("agent-media")

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 18010
HEALTH_PATH = "/healthz"


@dataclass(frozen=True)
class Settings:
    """Where the sidecar listens. Credentials arrive as mounts, not as settings."""

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT

    @classmethod
    def from_env(cls, env=None):
        source = os.environ if env is None else env
        raw_port = source.get("AGENT_MEDIA_PORT", str(DEFAULT_PORT))
        try:
            port = int(raw_port)
        except ValueError:
            raise ValueError(f"AGENT_MEDIA_PORT is not an integer: {raw_port!r}") from None
        if not 0 < port < 65536:
            raise ValueError(f"AGENT_MEDIA_PORT is not a TCP port: {raw_port!r}")
        return cls(host=source.get("AGENT_MEDIA_HOST", DEFAULT_HOST), port=port)


class Handler(BaseHTTPRequestHandler):
    server_version = "agent-media/0.1"

    def do_GET(self):
        self._respond()

    def do_HEAD(self):
        self._respond()

    def do_POST(self):
        self._respond()

    def do_PUT(self):
        self._respond()

    def do_DELETE(self):
        self._respond()

    def do_PATCH(self):
        self._respond()

    def _respond(self):
        if self.path != HEALTH_PATH:
            self._json(404, _error(404, "not found"))
            return
        if self.command not in ("GET", "HEAD"):
            self._json(405, _error(405, "method not allowed"), headers=(("Allow", "GET"),))
            return
        self._json(200, {"status": "ok"})

    def _json(self, status, body, headers=()):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def log_request(self, code="-", size="-"):
        LOG.info("%s %s -> %s", self.command, self.path, code)


def _error(code, message):
    return {"error": {"message": message, "type": "agent_media_error", "code": code}}


def make_server(settings=None):
    """A bound server, so a caller can learn the port before it serves."""
    settings = Settings() if settings is None else settings
    httpd = ThreadingHTTPServer((settings.host, settings.port), Handler)
    httpd.daemon_threads = True
    return httpd


def main():
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="agent-media: %(message)s")
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        LOG.error("%s", exc)
        return 2

    httpd = make_server(settings)
    LOG.info("listening on %s:%d", *httpd.server_address)

    def stop(signum, _frame):
        LOG.info("signal %d: draining", signum)
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
        LOG.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
