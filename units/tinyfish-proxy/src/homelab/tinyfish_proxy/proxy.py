#!/usr/bin/env python3
"""MCP reverse proxy pinned to one hosted search server.

The safety rule this configuration exists for: the personal agent may search the
web through TinyFish **without holding the TinyFish key**, and turning the host
into that proxy must not turn it into a general-purpose egress hop.

The handler, body cap, credential replacement, relay and signal handling are the
shared core in ``homelab.core.proxy_core``. This file is the pin: the upstream
constant, the one MCP path, the request-header allowlist and the listen defaults.
Nothing here can be moved at runtime.
"""

from __future__ import annotations

import json
import re
import sys

from homelab.core import proxy_core

# The search-query guardrail. It is an accident filter, not a DLP: a short or
# encoded query can pass, and the proxy log is the review channel.
MAX_QUERY = 512
FILE_BLOB = re.compile(r"[A-Za-z0-9+/]{80,}={0,2}")
HEX_BLOB = re.compile(r"\b[0-9a-fA-F]{64,}\b")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
PHONE = re.compile(r"\+?\d{1,3}[ .-]?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}")
SECRET = re.compile(
    r"(sk-[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})"
)


LOCAL_PATH_MARKERS = (
    "/srv/",
    "/var/srv/",
    "/" + "home/",
    "/opt/data/",
    "/var/lib/state/",
    "~" + "/",
)


def query_reason(query):
    """Return why a search query is refused, or None to forward it."""
    if not isinstance(query, str) or not query.strip():
        return "search query is empty"
    if len(query) > MAX_QUERY:
        return "search query is too long"
    if "\n" in query or "\r" in query:
        return "search query contains a newline"
    if any(marker in query for marker in LOCAL_PATH_MARKERS) or "file://" in query:
        return "search query names a local path"
    if FILE_BLOB.search(query) or HEX_BLOB.search(query):
        return "search query looks like file data"
    if EMAIL.search(query):
        return "search query contains an email address"
    if PHONE.search(query):
        return "search query contains a phone number"
    if SECRET.search(query):
        return "search query contains a secret"
    return None


def filter_body(body):
    """Refuse media fetch and private or file-shaped search queries.

    A non-tools/call request passes unchanged. The query and the decision are
    logged to the proxy journal; the query itself never reaches the upstream on
    a refusal.
    """
    if not body:
        return None
    try:
        message = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "request body is not JSON"
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return None
    params = message.get("params")
    if not isinstance(params, dict):
        return None
    name = params.get("name")
    if name == "fetch_content":
        proxy_core.LOG.info("tools/call fetch_content -> refused")
        return "fetch_content is not available"
    if name != "search":
        return None
    arguments = params.get("arguments")
    query = arguments.get("query") if isinstance(arguments, dict) else None
    reason = query_reason(query)
    if reason and any(word in reason for word in ("email", "phone", "secret", "file data")):
        proxy_core.LOG.info(
            "tools/call search (%s bytes) -> %s",
            len(query) if isinstance(query, str) else 0,
            reason,
        )
    else:
        proxy_core.LOG.info("tools/call search %r -> %s", query, reason or "forwarded")
    return reason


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

CONFIG = proxy_core.UpstreamConfig(
    name="tinyfish-proxy",
    scheme=UPSTREAM_SCHEME,
    host=UPSTREAM_HOST,
    port=UPSTREAM_PORT,
    routes=ROUTES,
    forward_request_headers=FORWARD_REQUEST_HEADERS,
    default_host=DEFAULT_HOST,
    default_port=DEFAULT_PORT,
    default_key_file=DEFAULT_KEY_FILE,
    host_env="TINYFISH_PROXY_HOST",
    port_env="TINYFISH_PROXY_PORT",
    key_env="TINYFISH_PROXY_KEY_FILE",
    max_body_env="TINYFISH_PROXY_MAX_BODY_BYTES",
    error_type="tinyfish_proxy_error",
    fixed_path=UPSTREAM_PATH,
    health_path=HEALTH_PATH,
    default_max_body_bytes=DEFAULT_MAX_BODY_BYTES,
    upstream_timeout_seconds=UPSTREAM_TIMEOUT_SECONDS,
    body_filter=filter_body,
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
