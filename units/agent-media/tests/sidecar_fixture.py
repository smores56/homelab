"""The real sidecar on a random loopback port, shared by the unit suites.

The HTTP server is real and the client is a real ``http.client`` connection, so
every assertion is about what the shipped handler answers rather than about a
helper called in isolation.
"""

from __future__ import annotations

import http.client
import json
import threading

from homelab.agent_media import server


class Sidecar:
    """The real server on a random loopback port, stopped after one test."""

    def __init__(self, settings=None, clients=None):
        self.settings = settings or server.Settings(host="127.0.0.1", port=0)
        self.httpd = server.make_server(self.settings, clients)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.httpd.server_address[1]

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def raw(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def request(self, method, path, body=None, headers=None):
        status, response_headers, payload = self.raw(method, path, body, headers)
        return status, response_headers, json.loads(payload or b"{}")
