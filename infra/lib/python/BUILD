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
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
    ],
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
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
    ],
)

python_tests(
    name="tooling-tests",
    environment="remote_hermetic",
    sources=["tooling/tests/test_*.py"],
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_f6d6e1b9cbc4",  # infra/scripts/check/pants-target-policy.py
    ],
)
