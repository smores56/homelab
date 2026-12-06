"""The hosted-model proxy: its pin, and the shared behavior contract.

The handler itself is tested once in ``apps/_shared/tests/proxy_contract.py``
against both proxies; this file names the configuration and keeps the few
assertions that are about *this* upstream.
"""

from __future__ import annotations

import unittest

from apps._shared.tests.proxy_contract import ProxyContract
from apps.agent_proxy import proxy


class ProxyTest(ProxyContract, unittest.TestCase):
    proxy = proxy
    pinned_key = "pinned-hosted-key-value"
    response_body = b'{"object":"list","data":[]}'
    allowed_cases = (
        ("GET", "/v1/models", None),
        ("POST", "/v1/chat/completions", {"model": "hosted", "messages": []}),
        ("POST", "/v1/completions", {"model": "hosted", "prompt": "hi"}),
    )
    post_case = ("POST", "/v1/chat/completions", {"model": "hosted"})
    query_case = ("GET", "/v1/models?limit=3", None)
    unknown_cases = (
        ("GET", "/v1/embeddings"),
        ("POST", "/v1/models"),
        ("GET", "/"),
        ("POST", "/v1/chat/completions/../../admin"),
        ("DELETE", "/v1/models"),
        ("OPTIONS", "/v1/completions"),
    )

    def test_upstream_is_pinned_as_a_constant(self):
        self.assertEqual(proxy.UPSTREAM_SCHEME, "https")
        self.assertEqual(proxy.UPSTREAM_HOST, "api.neuralwatt.com")
        self.assertEqual(proxy.UPSTREAM_PORT, 443)
        self.assertEqual(proxy.CONFIG.path_prefix, "")

    def test_routes_are_exactly_the_openai_surface(self):
        self.assertEqual(
            proxy.CONFIG.routes,
            frozenset(
                {
                    ("GET", "/v1/models"),
                    ("POST", "/v1/chat/completions"),
                    ("POST", "/v1/completions"),
                }
            ),
        )

    def test_forward_allowlist_is_content_type_and_accept(self):
        self.assertEqual(proxy.CONFIG.forward_request_headers, ("Content-Type", "Accept"))


if __name__ == "__main__":
    unittest.main()
