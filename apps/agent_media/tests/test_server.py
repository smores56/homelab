"""In-process tests for the agent-media sidecar's scaffold.

The HTTP server is real, bound to a random loopback port, and the client is a
real ``http.client`` connection, so every assertion is about what the shipped
handler answers rather than about a helper called in isolation. The scaffold has
one route, the health probe; a tool that is not wired yet must not be reachable
by guessing at its path.
"""

from __future__ import annotations

import http.client
import json
import threading
import unittest

from apps.agent_media import server


class Sidecar:
    """The real server on a random loopback port, stopped after one test."""

    def __init__(self, settings=None):
        self.settings = settings or server.Settings(host="127.0.0.1", port=0)
        self.httpd = server.make_server(self.settings)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.httpd.server_address[1]

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body)
            response = conn.getresponse()
            payload = response.read()
            return response.status, dict(response.getheaders()), json.loads(payload or b"{}")
        finally:
            conn.close()


class HealthTest(unittest.TestCase):
    def setUp(self):
        sidecar = Sidecar()
        self.addCleanup(sidecar.close)
        self.sidecar = sidecar

    def test_health_reports_ok(self):
        status, headers, body = self.sidecar.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok"})
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_health_is_the_only_route(self):
        for path in ("/", "/mcp", "/tools", "/healthz/"):
            with self.subTest(path=path):
                status, _headers, body = self.sidecar.request("GET", path)
                self.assertEqual(status, 404)
                self.assertEqual(body["error"]["code"], 404)

    def test_health_refuses_a_method_it_does_not_serve(self):
        status, headers, _body = self.sidecar.request("POST", "/healthz", body=b"{}")
        self.assertEqual(status, 405)
        self.assertEqual(headers["Allow"], "GET")


class SettingsTest(unittest.TestCase):
    def test_defaults_listen_on_the_container_wildcard(self):
        settings = server.Settings.from_env({})
        self.assertEqual((settings.host, settings.port), ("0.0.0.0", 18010))

    def test_the_environment_names_the_listener(self):
        settings = server.Settings.from_env(
            {"AGENT_MEDIA_HOST": "127.0.0.1", "AGENT_MEDIA_PORT": "18011"}
        )
        self.assertEqual((settings.host, settings.port), ("127.0.0.1", 18011))

    def test_a_bad_port_is_refused(self):
        for raw in ("", "http", "0", "70000"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                server.Settings.from_env({"AGENT_MEDIA_PORT": raw})
