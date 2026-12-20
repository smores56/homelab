"""The Immich client: one HTTP call per tool, keyed by the mounted credential.

The key is a file, read per call: the sidecar holds it as a Podman secret, and a
rotation reaches the next tool call without restarting the container. A missing
or empty file is an ``ImmichError`` the MCP layer reports as a tool error, so
the listener keeps serving while the credential is provisioned.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

DEFAULT_TIMEOUT_SECONDS = 30.0


class ImmichError(Exception):
    """A provider or transport failure, reported to the client as a tool error."""


class Immich:
    def __init__(self, base_url, key_file, timeout=DEFAULT_TIMEOUT_SECONDS):
        self.base_url = base_url.rstrip("/")
        self.key_file = key_file
        self.timeout = timeout

    def _key(self):
        try:
            with open(self.key_file, encoding="utf-8") as handle:
                key = handle.read().strip()
        except OSError:
            raise ImmichError(f"the Immich credential is missing at {self.key_file}") from None
        if not key:
            raise ImmichError(f"the Immich credential at {self.key_file} is empty")
        return key

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Accept": "application/json", "x-api-key": self._key()}
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            raise ImmichError(f"{method} {path} -> {exc.code}") from None
        except OSError as exc:
            raise ImmichError(f"{method} {path} failed: {exc}") from None
        if not payload:
            return None
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            raise ImmichError(f"{method} {path} returned a body that is not JSON") from None
