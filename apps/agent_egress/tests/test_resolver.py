"""The resolver: answers an allowed name, refuses everything else.

No packet leaves the process. `handle` is called with a socket stand-in and an
injected upstream lookup, so the response bytes and the fact that an unlisted name
was never looked up are both assertions.
"""

from __future__ import annotations

import socket
import unittest
from unittest import mock

import agent_egress_fixtures as fixtures

from apps.agent_egress import resolver as resolver_module
from apps.agent_egress.resolver import Resolver


class ResolveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver, self.log, self.asked, self.sock = fixtures.resolver_of(
            fixtures.waterfox_policy(),
            "waterfox",
            ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"],
        )
        self.peer = ("127.0.0.1", 5353)

    def ask(self, qname: str, qtype: int = 1) -> bytes:
        self.resolver.handle(self.sock, fixtures.dns_query(qname, qtype), self.peer)
        return self.sock.sent[-1]

    def test_an_allowed_name_is_answered(self) -> None:
        answer = self.ask("sync.services.mozilla.com")
        self.assertEqual(fixtures.dns_rcode(answer), 0)
        self.assertEqual(fixtures.dns_answer_count(answer), 1)
        self.assertIn(bytes([93, 184, 216, 34]), answer)
        self.assertEqual(self.asked, ["sync.services.mozilla.com"])

    def test_an_allowed_name_answers_aaaa(self) -> None:
        answer = self.ask("sync.services.mozilla.com", qtype=28)
        self.assertEqual(fixtures.dns_rcode(answer), 0)
        self.assertEqual(fixtures.dns_answer_count(answer), 1)

    def test_the_upstream_lookup_asks_for_one_family(self) -> None:
        """A dual-family lookup costs five seconds when the netns has no IPv6
        route: glibc waits the AAAA query out before answering from A, and the
        responder is then too slow for the browser it exists to serve. The
        listener is AF_INET only, so the lookup is too."""
        resolver = Resolver(fixtures.waterfox_policy(), "waterfox", emit=fixtures.Recorder())
        sock = fixtures.FakeSock()
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        with mock.patch.object(
            resolver_module.socket, "getaddrinfo", return_value=answer
        ) as getaddrinfo:
            resolver.handle(
                sock, fixtures.dns_query("sync.services.mozilla.com"), ("127.0.0.1", 5353)
            )
        self.assertEqual(getaddrinfo.call_args.kwargs.get("family"), socket.AF_INET)
        self.assertEqual(fixtures.dns_answer_count(sock.sent[-1]), 1)

    def test_an_unlisted_name_is_refused_without_resolving_it(self) -> None:
        answer = self.ask("evil.example.com")
        self.assertEqual(fixtures.dns_rcode(answer), 5)
        self.assertEqual(fixtures.dns_answer_count(answer), 0)
        self.assertEqual(self.asked, [])
        self.assertIn("not_allowlisted", self.log.text())

    def test_an_unsupported_qtype_is_refused(self) -> None:
        answer = self.ask("sync.services.mozilla.com", qtype=16)  # TXT
        self.assertEqual(fixtures.dns_rcode(answer), 5)
        self.assertEqual(self.asked, [])
        self.assertIn("unsupported_type", self.log.text())

    def test_a_non_public_answer_is_dropped(self) -> None:
        resolver, _log, _asked, sock = fixtures.resolver_of(
            fixtures.waterfox_policy(), "waterfox", ["127.0.0.1"]
        )
        resolver.handle(sock, fixtures.dns_query("sync.services.mozilla.com"), self.peer)
        self.assertEqual(fixtures.dns_answer_count(sock.sent[-1]), 0)

    def test_a_malformed_query_is_dropped(self) -> None:
        self.resolver.handle(self.sock, b"\x00\x01", self.peer)
        self.assertEqual(self.sock.sent, [])
        self.assertIn("drop", self.log.events())

    def test_one_label_does_not_answer_another_labels_names(self) -> None:
        resolver, _log, asked, sock = fixtures.resolver_of(
            fixtures.policy_of(
                {
                    "version": 1,
                    "sources": {
                        "waterfox": {"allow": ["sync.services.mozilla.com:443"]},
                        "search": {"allow": ["api.search.example.com:443"]},
                    },
                }
            ),
            "search",
            ["198.51.100.7"],
        )
        resolver.handle(sock, fixtures.dns_query("sync.services.mozilla.com"), self.peer)
        self.assertEqual(fixtures.dns_rcode(sock.sent[-1]), 5)
        resolver.handle(sock, fixtures.dns_query("api.search.example.com"), self.peer)
        self.assertEqual(fixtures.dns_rcode(sock.sent[-1]), 0)
        self.assertEqual(asked, ["api.search.example.com"])

    def test_a_reviewed_suffix_answers_its_subdomains_only(self) -> None:
        resolver, _log, asked, sock = fixtures.resolver_of(
            fixtures.policy_of(
                {
                    "version": 1,
                    "sources": {"waterfox": {"allow": ["*.sync.services.mozilla.com:443"]}},
                }
            ),
            "waterfox",
            ["198.51.100.9"],
        )
        resolver.handle(sock, fixtures.dns_query("db42.sync.services.mozilla.com"), self.peer)
        self.assertEqual(fixtures.dns_rcode(sock.sent[-1]), 0)
        resolver.handle(sock, fixtures.dns_query("sync.services.mozilla.com"), self.peer)
        self.assertEqual(fixtures.dns_rcode(sock.sent[-1]), 5)
        self.assertEqual(asked, ["db42.sync.services.mozilla.com"])

    def test_the_log_never_carries_a_path_or_a_query(self) -> None:
        self.ask("sync.services.mozilla.com")
        self.ask("evil.example.com")
        text = self.log.text()
        for forbidden in ("/", "?", "&"):
            self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
