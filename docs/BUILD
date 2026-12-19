# Checked-in Pants target graph; edit alongside the files it owns.
# Checked-in non-host bats suite targets and their file owners.

# Non-host bats targets

files(
    name="f_fd1d40b775d8",
    sources=["BUILD"],
)

files(
    name="f_9f7cbce127b9",
    sources=["README.md"],
)

files(
    name="f_6e199bfcf26d",
    sources=["agent-data-plane.md"],
)

files(
    name="f_3e6e3da29387",
    sources=["apps.md"],
)

files(
    name="f_cc6ebf955975",
    sources=["conventions.md"],
)

files(
    name="f_914a225ef545",
    sources=["datasets.md"],
)

files(
    name="f_4e0f1d8bb9d0",
    sources=["kanbei-critical.md"],
)

files(
    name="f_7aecb32e85d4",
    sources=["recovery-kit.md"],
)

files(
    name="f_7593ae03e2df",
    sources=["recovery.md"],
)

files(
    name="f_fe0b2f2f514f",
    sources=["secrets.md"],
)

files(
    name="f_976333beddca",
    sources=["tests/docs.bats"],
)

# docs: docs/tests/docs.bats
test_shell_command(
    name="bats-docs",
    command="tests/bats-target.sh docs/tests/docs.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//docs:f_976333beddca",  # docs/tests/docs.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_37dd68363fc1",  # AGENTS.md
        "//:f_8ec9a00bfd09",  # README.md
        "//apps:f_21a0df7c3d92",  # apps/agent_media/README.md
        "//apps:f_be49f7e22345",  # apps/tinyfish_proxy/README.md
        "//docs:f_fd1d40b775d8",  # docs/BUILD
        "//docs:f_9f7cbce127b9",  # docs/README.md
        "//docs:f_6e199bfcf26d",  # docs/agent-data-plane.md
        "//docs:f_3e6e3da29387",  # docs/apps.md
        "//docs:f_cc6ebf955975",  # docs/conventions.md
        "//docs:f_914a225ef545",  # docs/datasets.md
        "//docs:f_4e0f1d8bb9d0",  # docs/kanbei-critical.md
        "//docs:f_7aecb32e85d4",  # docs/recovery-kit.md
        "//docs:f_7593ae03e2df",  # docs/recovery.md
        "//docs:f_fe0b2f2f514f",  # docs/secrets.md
        "//hosts:f_d94c07b25e99",  # hosts/edge/runbook.md
        "//hosts:f_f8df070fe8c2",  # hosts/laptop/README.md
        "//hosts:f_ab370ddfebee",  # hosts/laptop/runbook.md
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_f85a7432445f",  # hosts/tang/runbook.md
        "//infra:f_322d09ad9e25",  # infra/lib/README.md
        "//infra:f_867486abd24b",  # infra/lib/python/data_plane/README.md
        "//infra:f_d4761fef32f6",  # infra/lib/sysext/README.md
        "//infra:f_7b6899763ece",  # infra/scripts/check/doc-refs.py
        "//infra:f_315ca24f4106",  # infra/tofu/README.md
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_fa22b0c3a301",  # tests/helpers-git.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)
