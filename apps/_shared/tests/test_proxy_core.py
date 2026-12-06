"""The part of the shared core both proxies rely on: target construction."""

from __future__ import annotations

from typing import Any

from apps._shared.proxy_core import UpstreamConfig

BASE: dict[str, Any] = {
    "name": "test-proxy",
    "scheme": "https",
    "host": "upstream.example",
    "port": 443,
    "routes": frozenset(),
    "forward_request_headers": (),
    "default_host": "127.0.0.1",
    "default_port": 18000,
    "default_key_file": "/run/secrets/test-key",
    "host_env": "TEST_PROXY_HOST",
    "port_env": "TEST_PROXY_PORT",
    "key_env": "TEST_PROXY_KEY_FILE",
    "max_body_env": "TEST_PROXY_MAX_BODY_BYTES",
    "error_type": "test_proxy_error",
}


def config(**overrides: Any) -> UpstreamConfig:
    return UpstreamConfig(**{**BASE, **overrides})


def test_passthrough_target_keeps_the_request_path():
    upstream = config(path_prefix="")

    assert upstream.target("/v1/models", "limit=3") == "/v1/models?limit=3"
    assert upstream.target("/v1/models", "") == "/v1/models"


def test_passthrough_target_applies_the_configured_prefix():
    upstream = config(path_prefix="/api")

    assert upstream.target("/v1/models", "") == "/api/v1/models"


def test_fixed_target_ignores_the_request_path():
    upstream = config(fixed_path="/mcp")

    assert upstream.target("/anything", "") == "/mcp"
    assert upstream.target("/anything", "session=abc") == "/mcp?session=abc"
