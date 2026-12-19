# Checked-in Pants target graph; edit alongside the files it owns.
# Checked-in host suite targets and their file owners.

# Host bats targets

files(
    name="f_c68735089ed3",
    sources=["BUILD"],
)

files(
    name="f_db04bdf1c9af",
    sources=["edge-boot-counter.bats"],
)

files(
    name="f_08d0bfdf7ee6",
    sources=["edge-bootstrap.bats"],
)

files(
    name="f_619c0ce0e8c0",
    sources=["edge-caddy-apply.bats"],
)

files(
    name="f_9d922e437bf1",
    sources=["edge-health.bats"],
)

files(
    name="f_8eab63b726a3",
    sources=["edge-image.bats"],
)

files(
    name="f_c49b7628abef",
    sources=["edge-triggers.bats"],
)

# deploy/edge-bootstrap: hosts/edge/tests/edge-bootstrap.bats
test_shell_command(
    name="bats-deploy-edge-bootstrap",
    command="tests/bats-target.sh hosts/edge/tests/edge-bootstrap.bats",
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
        "//hosts/edge/tests:f_08d0bfdf7ee6",  # hosts/edge/tests/edge-bootstrap.bats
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
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//infra:f_9588108f6843",  # infra/scripts/edge-bootstrap.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/edge-caddy-apply: hosts/edge/tests/edge-caddy-apply.bats
test_shell_command(
    name="bats-deploy-edge-caddy-apply",
    command="tests/bats-target.sh hosts/edge/tests/edge-caddy-apply.bats",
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
        "//hosts/edge/tests:f_619c0ce0e8c0",  # hosts/edge/tests/edge-caddy-apply.bats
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
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/edge-boot-counter: hosts/edge/tests/edge-boot-counter.bats
test_shell_command(
    name="bats-deploy-edge-boot-counter",
    command="tests/bats-target.sh hosts/edge/tests/edge-boot-counter.bats",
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
        "//hosts/edge/tests:f_db04bdf1c9af",  # hosts/edge/tests/edge-boot-counter.bats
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
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_ab1b49860b7f",  # infra/lib/systemd/units/boot-counter-arm.service.in
        "//infra:f_0263a870c59e",  # infra/lib/systemd/units/boot-counter.service.in
        "//infra:f_410851901a4a",  # infra/lib/systemd/units/boot-rw.service.in
        "//infra:f_08c50d449fbc",  # infra/scripts/boot-counter-install.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/edge-health: hosts/edge/tests/edge-health.bats
test_shell_command(
    name="bats-deploy-edge-health",
    command="tests/bats-target.sh hosts/edge/tests/edge-health.bats",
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
        "//hosts/edge/tests:f_9d922e437bf1",  # hosts/edge/tests/edge-health.bats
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
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_f590a068d9de",  # hosts/edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//hosts:f_011f87695cf8",  # hosts/edge/units/systemd/gateway-update.service
        "//hosts:f_aa9339b00614",  # hosts/edge/units/systemd/gateway-update.timer
        "//infra:f_28c5be62ea0e",  # infra/lib/greenboot/assertions.d/edge/10-health.sh
        "//infra:f_18bdf1886938",  # infra/lib/greenboot/assertions.d/server/10-health.sh
        "//infra:f_ca9b24f17dd9",  # infra/lib/greenboot/assertions.d/tang/10-health.sh
        "//infra:f_0676854a03b7",  # infra/lib/greenboot/required.d/10-health.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/edge-triggers: hosts/edge/tests/edge-triggers.bats
test_shell_command(
    name="bats-deploy-edge-triggers",
    command="tests/bats-target.sh hosts/edge/tests/edge-triggers.bats",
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
        "//hosts/edge/tests:f_c49b7628abef",  # hosts/edge/tests/edge-triggers.bats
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
        "//:f_899ce9c202bf",  # .github/workflows/ci.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_a0cba390acf0",  # hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//hosts:f_011f87695cf8",  # hosts/edge/units/systemd/gateway-update.service
        "//hosts:f_aa9339b00614",  # hosts/edge/units/systemd/gateway-update.timer
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_5e6e8cd2ca58",  # infra/lib/systemd/units/image-update.service.in
        "//infra:f_169caf934d3e",  # infra/lib/systemd/units/image-update.timer.in
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/edge-image: hosts/edge/tests/edge-image.bats
test_shell_command(
    name="bats-image-edge-image",
    command="tests/bats-target.sh hosts/edge/tests/edge-image.bats",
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
        "//hosts/edge/tests:f_8eab63b726a3",  # hosts/edge/tests/edge-image.bats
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
        "//:f_899ce9c202bf",  # .github/workflows/ci.yml
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//hosts:f_8d9a3e5111f4",  # hosts/edge/Containerfile
        "//hosts:f_3d4a83735d4d",  # hosts/edge/check.sh
        "//hosts:f_f8c8febb7f38",  # hosts/edge/check/unit-paths.sh
        "//hosts:f_9e9d3199fc79",  # hosts/edge/ignition/edge.bu
        "//hosts:f_3e9bb8d7567e",  # hosts/edge/ignition/edge.json
        "//hosts:f_0d6fb3b6cba1",  # hosts/edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf
        "//hosts:f_a0cba390acf0",  # hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_c49e5943252e",  # hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf
        "//hosts:f_c7fa29bed433",  # hosts/edge/rootfs/usr/lib/systemd/system/firewall-prejoin.service
        "//hosts:f_e3005edd8dbd",  # hosts/edge/rootfs/usr/lib/systemd/system/firewall-public.service
        "//hosts:f_f590a068d9de",  # hosts/edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf
        "//hosts:f_b21b153124f8",  # hosts/edge/rootfs/usr/libexec/firewall-bind
        "//hosts:f_124a98e094cb",  # hosts/edge/rootfs/usr/libexec/firewall-prejoin
        "//hosts:f_c01f7f1f1c02",  # hosts/edge/rootfs/usr/libexec/firewall-zones
        "//hosts:f_98ee9fefdbc6",  # hosts/edge/rootfs/usr/libexec/recovery
        "//hosts:f_a568cfe6dacf",  # hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml
        "//hosts:f_2a4a0f47d331",  # hosts/edge/rootfs/usr/share/homelab/firewalld/zones/tailscale.xml
        "//hosts:f_eaead61b10d5",  # hosts/edge/rootfs/usr/share/homelab/recovery.secret
        "//hosts:f_d94c07b25e99",  # hosts/edge/runbook.md
        "//hosts/edge/tests:f_c68735089ed3",  # hosts/edge/tests/BUILD
        "//hosts:f_7de4cbd25f49",  # hosts/edge/unit-paths.tsv
        "//hosts:f_011f87695cf8",  # hosts/edge/units/systemd/gateway-update.service
        "//hosts:f_aa9339b00614",  # hosts/edge/units/systemd/gateway-update.timer
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_e21bb69866f1",  # infra/lib/systemd/render-units.py
        "//infra:f_ab1b49860b7f",  # infra/lib/systemd/units/boot-counter-arm.service.in
        "//infra:f_0263a870c59e",  # infra/lib/systemd/units/boot-counter.service.in
        "//infra:f_410851901a4a",  # infra/lib/systemd/units/boot-rw.service.in
        "//infra:f_80946045f299",  # infra/lib/systemd/units/deploy-page@.service.in
        "//infra:f_3e4ea3a291a0",  # infra/lib/systemd/units/firewall-tailscale.service.in
        "//infra:f_c9453d95f3f5",  # infra/lib/systemd/units/firewall-zones.service.in
        "//infra:f_5e6e8cd2ca58",  # infra/lib/systemd/units/image-update.service.in
        "//infra:f_169caf934d3e",  # infra/lib/systemd/units/image-update.timer.in
        "//infra:f_f76f4892470a",  # infra/lib/systemd/units/sysext-boot.service.in
        "//infra:f_7b730e8b8fce",  # infra/lib/systemd/units/sysext-first-boot.service.in
        "//infra:f_3e9f0813ab4c",  # infra/lib/systemd/units/sysext-update.service.in
        "//infra:f_5f86cb21c968",  # infra/lib/systemd/units/sysext-update.timer.in
        "//infra:f_15c23d84fa04",  # infra/lib/systemd/units/tailscale-up.service.in
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)
