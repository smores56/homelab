#!/usr/bin/env python3
"""OpenAI-compatible reverse proxy pinned to exactly one hosted provider.

The safety rule this configuration exists for: the general agent gateway must be
able to spend a hosted model account **without holding that account's key**, and
turning the host into that proxy must not turn it into a general-purpose egress
hop.

The handler, body cap, credential replacement, relay and signal handling are the
shared core in ``apps/_shared/proxy_core.py``. This file is the pin: the upstream
constant, the four routes, the request-header allowlist and the listen defaults.
Nothing here can be moved at runtime.

Run it with ``AGENT_PROXY_KEY_FILE`` pointing at the mounted secret; the default
listen address is loopback, and a container sets ``AGENT_PROXY_HOST=0.0.0.0`` so
the published port can reach it.
"""

from __future__ import annotations

import sys

from apps._shared import proxy_core

# The pin. A different provider is a code change, a review and a rebuild.
UPSTREAM_SCHEME = "https"
UPSTREAM_HOST = "api.neuralwatt.com"
UPSTREAM_PORT = 443
# The provider serves the OpenAI wire format at the root: /v1/... is forwarded
# unchanged, and nothing else is reachable upstream because nothing else routes.
UPSTREAM_PATH_PREFIX = ""

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18003
DEFAULT_KEY_FILE = "/run/secrets/agent-hosted-key"
DEFAULT_MAX_BODY_BYTES = 1 << 20
UPSTREAM_TIMEOUT_SECONDS = 600.0

ROUTES = frozenset(
    {
        ("GET", "/v1/models"),
        ("POST", "/v1/chat/completions"),
        ("POST", "/v1/completions"),
    }
)
HEALTH_PATH = "/healthz"

#: Headers from the client that may cross. An allowlist on purpose: a credential
#: the caller sends, a forwarding hint, or a Host override is not "filtered", it
#: was never forwarded.
FORWARD_REQUEST_HEADERS = ("Content-Type", "Accept")

CONFIG = proxy_core.UpstreamConfig(
    name="agent-proxy",
    scheme=UPSTREAM_SCHEME,
    host=UPSTREAM_HOST,
    port=UPSTREAM_PORT,
    routes=ROUTES,
    forward_request_headers=FORWARD_REQUEST_HEADERS,
    default_host=DEFAULT_HOST,
    default_port=DEFAULT_PORT,
    default_key_file=DEFAULT_KEY_FILE,
    host_env="AGENT_PROXY_HOST",
    port_env="AGENT_PROXY_PORT",
    key_env="AGENT_PROXY_KEY_FILE",
    max_body_env="AGENT_PROXY_MAX_BODY_BYTES",
    error_type="agent_proxy_error",
    path_prefix=UPSTREAM_PATH_PREFIX,
    health_path=HEALTH_PATH,
    default_max_body_bytes=DEFAULT_MAX_BODY_BYTES,
    upstream_timeout_seconds=UPSTREAM_TIMEOUT_SECONDS,
)


def load_key(path):
    return proxy_core.load_key(path)


def make_server(
    host=DEFAULT_HOST, port=DEFAULT_PORT, api_key="", max_body_bytes=DEFAULT_MAX_BODY_BYTES
):
    return proxy_core.make_server(CONFIG, host, port, api_key, max_body_bytes)


def main(argv=None):
    return proxy_core.main(CONFIG, argv)


if __name__ == "__main__":
    sys.exit(main())
