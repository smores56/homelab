# Python source and test targets for the shared library tree. The tests import
# data_plane/recovery through the infra/lib/python source root and the bare
# CalDAV fixture through the data_plane/tests source root.
python_sources(
    name="data-plane",
    sources=["data_plane/**/*.py", "!data_plane/tests/**"],
)
python_test_utils(
    name="data-plane-conftest",
    sources=["data_plane/tests/conftest.py"],
)
python_test_utils(
    name="data-plane-caldav-fake",
    sources=["data_plane/tests/caldav_fake.py"],
)
python_tests(
    name="data-plane-tests",
    environment="remote_hermetic",
    sources=["data_plane/tests/test_*.py"],
    overrides={
        "data_plane/tests/test_imap_corpus.py": {
            "dependencies": ["//tests/fixtures/imap:imap-corpus"],
        },
    },
)

python_sources(
    name="recovery",
    sources=["recovery/**/*.py", "!recovery/tests/**"],
)
python_tests(
    name="recovery-tests",
    environment="remote_hermetic",
    sources=["recovery/tests/test_*.py"],
)
