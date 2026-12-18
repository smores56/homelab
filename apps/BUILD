# Python source and test targets for the apps tree. Pants infers imports
# between these packages and from the tests' bare fixture modules.
python_sources(
    name="agent-egress",
    sources=["agent_egress/**/*.py", "!agent_egress/tests/**"],
)
python_test_utils(
    name="agent-egress-utils",
    sources=["agent_egress/tests/agent_egress_fixtures.py"],
)
python_tests(
    name="agent-egress-tests",
    environment="remote_hermetic",
    sources=["agent_egress/tests/test_*.py"],
)

python_sources(
    name="agent-media",
    sources=["agent_media/**/*.py", "!agent_media/tests/**"],
)
python_test_utils(
    name="agent-media-utils",
    sources=["agent_media/tests/sidecar_fixture.py", "agent_media/tests/fake_immich.py"],
)
python_tests(
    name="agent-media-tests",
    environment="remote_hermetic",
    sources=["agent_media/tests/test_*.py"],
    overrides={
        "agent_media/tests/test_mail_corpus.py": {
            "dependencies": ["//tests/fixtures/imap:imap-corpus"],
        },
    },
)

python_sources(
    name="shared",
    sources=["_shared/**/*.py", "!_shared/tests/**"],
)
python_test_utils(
    name="shared-utils",
    sources=["_shared/tests/__init__.py", "_shared/tests/proxy_contract.py"],
)
python_tests(
    name="shared-tests",
    environment="remote_hermetic",
    sources=["_shared/tests/test_*.py"],
)

python_sources(
    name="tinyfish-proxy",
    sources=["tinyfish_proxy/**/*.py", "!tinyfish_proxy/tests/**"],
)
python_test_utils(
    name="tinyfish-proxy-utils",
    sources=["tinyfish_proxy/tests/__init__.py"],
)
python_tests(
    name="tinyfish-proxy-tests",
    environment="remote_hermetic",
    sources=["tinyfish_proxy/tests/test_*.py"],
)
