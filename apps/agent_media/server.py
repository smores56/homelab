#!/usr/bin/env python3
"""The sidecar's scaffold: one listener and a health probe.

Two routes exist:

* ``GET /healthz`` names no credential and no tool, so a probe cannot become a
  way to learn what the sidecar holds.
* ``POST /mcp`` is the MCP streamable-HTTP transport, answered with JSON. It
  serves the handshake and the enabled tools; a tool is not reachable by
  guessing at a path.

Everything else is a 404 with a JSON body.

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

from . import caldav, mail, mcp, sieve, tools
from .audit import Audit
from .immich import Immich
from .mirror import Mirror

LOG = logging.getLogger("agent-media")

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 18010
HEALTH_PATH = "/healthz"
MCP_PATH = "/mcp"
MAX_BODY_BYTES = 1 << 20
DEFAULT_IMMICH_URL = "http://smortress-immich-server:2283"
DEFAULT_IMMICH_KEY_FILE = "/run/secrets/agent-immich-api-key"
DEFAULT_STATE_DIR = "/var/lib/agent/media"
DEFAULT_MAIL_HOST = mail.DEFAULT_HOST
DEFAULT_MAIL_PORT = mail.DEFAULT_PORT
DEFAULT_MAIL_USER = mail.DEFAULT_USER
DEFAULT_MAIL_KEY_FILE = mail.DEFAULT_KEY_FILE
DEFAULT_SIEVE_HOST = sieve.DEFAULT_HOST
DEFAULT_SIEVE_PORT = sieve.DEFAULT_PORT
DEFAULT_SIEVE_USER = sieve.DEFAULT_USER
DEFAULT_SIEVE_KEY_FILE = sieve.DEFAULT_KEY_FILE
DEFAULT_CALDAV_URL = caldav.DEFAULT_URL
DEFAULT_CALDAV_USER = caldav.DEFAULT_USER
DEFAULT_CALDAV_KEY_FILE = caldav.DEFAULT_KEY_FILE


@dataclass(frozen=True)
class Settings:
    """Where the sidecar listens and which tools it may serve.

    The credential paths are settings, not values: the secrets arrive as mounts,
    and the key file is read per call so a rotation needs no restart.
    """

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    immich_url: str = DEFAULT_IMMICH_URL
    immich_key_file: str = DEFAULT_IMMICH_KEY_FILE
    state_dir: str = DEFAULT_STATE_DIR
    mail_host: str = DEFAULT_MAIL_HOST
    mail_port: int = DEFAULT_MAIL_PORT
    mail_user: str = DEFAULT_MAIL_USER
    mail_key_file: str = DEFAULT_MAIL_KEY_FILE
    sieve_host: str = DEFAULT_SIEVE_HOST
    sieve_port: int = DEFAULT_SIEVE_PORT
    sieve_user: str = DEFAULT_SIEVE_USER
    sieve_key_file: str = DEFAULT_SIEVE_KEY_FILE
    caldav_url: str = DEFAULT_CALDAV_URL
    caldav_user: str = DEFAULT_CALDAV_USER
    caldav_key_file: str = DEFAULT_CALDAV_KEY_FILE
    enabled_tools: tuple = ()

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
        raw_mail_port = source.get("AGENT_MEDIA_MAIL_PORT", str(DEFAULT_MAIL_PORT))
        try:
            mail_port = int(raw_mail_port)
        except ValueError:
            raise ValueError(
                f"AGENT_MEDIA_MAIL_PORT is not an integer: {raw_mail_port!r}"
            ) from None
        if not 0 < mail_port < 65536:
            raise ValueError(f"AGENT_MEDIA_MAIL_PORT is not a TCP port: {raw_mail_port!r}")
        raw_sieve_port = source.get("AGENT_MEDIA_SIEVE_PORT", str(DEFAULT_SIEVE_PORT))
        try:
            sieve_port = int(raw_sieve_port)
        except ValueError:
            raise ValueError(
                f"AGENT_MEDIA_SIEVE_PORT is not an integer: {raw_sieve_port!r}"
            ) from None
        if not 0 < sieve_port < 65536:
            raise ValueError(f"AGENT_MEDIA_SIEVE_PORT is not a TCP port: {raw_sieve_port!r}")
        enabled = tuple(
            name.strip()
            for name in source.get("AGENT_MEDIA_ENABLED_TOOLS", "").split(",")
            if name.strip()
        )
        return cls(
            host=source.get("AGENT_MEDIA_HOST", DEFAULT_HOST),
            port=port,
            immich_url=source.get("AGENT_MEDIA_IMMICH_URL", DEFAULT_IMMICH_URL),
            immich_key_file=source.get("AGENT_MEDIA_IMMICH_KEY_FILE", DEFAULT_IMMICH_KEY_FILE),
            state_dir=source.get("AGENT_MEDIA_STATE_DIR", DEFAULT_STATE_DIR),
            mail_host=source.get("AGENT_MEDIA_MAIL_HOST", DEFAULT_MAIL_HOST),
            mail_port=mail_port,
            mail_user=source.get("AGENT_MEDIA_MAIL_USER", DEFAULT_MAIL_USER),
            mail_key_file=source.get("AGENT_MEDIA_MAIL_KEY_FILE", DEFAULT_MAIL_KEY_FILE),
            sieve_host=source.get("AGENT_MEDIA_SIEVE_HOST", DEFAULT_SIEVE_HOST),
            sieve_port=sieve_port,
            sieve_user=source.get("AGENT_MEDIA_SIEVE_USER", DEFAULT_SIEVE_USER),
            sieve_key_file=source.get("AGENT_MEDIA_SIEVE_KEY_FILE", DEFAULT_SIEVE_KEY_FILE),
            caldav_url=source.get("AGENT_MEDIA_CALDAV_URL", DEFAULT_CALDAV_URL),
            caldav_user=source.get("AGENT_MEDIA_CALDAV_USER", DEFAULT_CALDAV_USER),
            caldav_key_file=source.get("AGENT_MEDIA_CALDAV_KEY_FILE", DEFAULT_CALDAV_KEY_FILE),
            enabled_tools=enabled,
        )


class Handler(BaseHTTPRequestHandler):
    server_version = "agent-media/0.1"
    registry = None

    def do_GET(self):
        self._respond()

    def do_HEAD(self):
        self._respond()

    def do_POST(self):
        if self.path == MCP_PATH:
            self._mcp()
            return
        self._respond()

    def do_PUT(self):
        self._respond()

    def do_DELETE(self):
        self._respond()

    def do_PATCH(self):
        self._respond()

    def _respond(self):
        if self.path == HEALTH_PATH:
            if self.command not in ("GET", "HEAD"):
                self._json(405, _error(405, "method not allowed"), headers=(("Allow", "GET"),))
                return
            self._json(200, {"status": "ok"})
            return
        if self.path == MCP_PATH:
            # The stream half of streamable HTTP is not offered: the sidecar never
            # sends a server-initiated message, so there is nothing to stream.
            self._json(405, _error(405, "method not allowed"), headers=(("Allow", "POST"),))
            return
        self._json(404, _error(404, "not found"))

    def _mcp(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            self._json(413, _error(413, "request body too large"))
            return
        data = self.rfile.read(length) if length else b""
        status, payload = mcp.handle(data, self.registry)
        self._send(status, payload)

    def _json(self, status, body, headers=()):
        self._send(status, json.dumps(body).encode("utf-8"), headers)

    def _send(self, status, payload, headers=()):
        payload = b"" if payload is None else payload
        self.send_response(status)
        if payload:
            self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if payload and self.command != "HEAD":
            self.wfile.write(payload)

    def log_request(self, code="-", size="-"):
        LOG.info("%s %s -> %s", self.command, self.path, code)


def _error(code, message):
    return {"error": {"message": message, "type": "agent_media_error", "code": code}}


def build_clients(settings):
    return tools.Clients(
        immich=Immich(settings.immich_url, settings.immich_key_file),
        mail=mail.Mail(
            host=settings.mail_host,
            port=settings.mail_port,
            user=settings.mail_user,
            key_file=settings.mail_key_file,
        ),
        sieve=sieve.Sieve(
            host=settings.sieve_host,
            port=settings.sieve_port,
            user=settings.sieve_user,
            key_file=settings.sieve_key_file,
        ),
        mirror=Mirror(settings.state_dir),
        caldav=caldav.CalDAV(
            settings.caldav_url,
            settings.caldav_user,
            settings.caldav_key_file,
        ),
    )


def make_server(settings=None, clients=None):
    """A bound server, so a caller can learn the port before it serves."""
    settings = Settings() if settings is None else settings
    clients = build_clients(settings) if clients is None else clients
    registry = tools.build_registry(settings.enabled_tools, clients, Audit(settings.state_dir))
    handler = type("ConfiguredHandler", (Handler,), {"registry": registry})
    httpd = ThreadingHTTPServer((settings.host, settings.port), handler)
    httpd.daemon_threads = True
    return httpd


def main():
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="agent-media: %(message)s")
    try:
        settings = Settings.from_env()
        httpd = make_server(settings)
    except ValueError as exc:
        LOG.error("%s", exc)
        return 2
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
