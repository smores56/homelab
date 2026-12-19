# The hermetic bats spike: hosts/server/tests/state-snapshot.bats runs in the
# `remote_hermetic` environment, whose `__local__` fallback is Pants's default
# sandbox (not experimental_workspace_environment) so Pants can cache a local
# run and send the same target to NativeLink when CI enables remote execution.
# The target owns the suite file, declares every file the suite reads and the
# skip check needs as execution_dependencies, and exposes only the declared
# tools on PATH. The check-in replaces the generated root target for this suite
# while the old tags.tsv selector remains authoritative;
# infra/scripts/pants-build.py maps this target for parity.
#
# Contract reused by the full bats migration:
#   workdir="/" puts the process at the sandbox root; CHROOT={chroot} tells
#   tests/helpers.bash that root; BATS_LIB_DEST={chroot}/tests/vendor/bats
#   points at the declared vendored assertion libraries instead of
#   $HOME/.local/share/bats; timeout=300 is well above Pants's 30 s default;
#   tests/bats-target.sh runs bats and tests/skips.sh against the JUnit report
#   so a cached success only reuses a passing skip budget.
files(
    name="state-snapshot-suite",
    sources=["state-snapshot.bats"],
)

test_shell_command(
    name="state-snapshot",
    command="tests/bats-target.sh hosts/server/tests/state-snapshot.bats",
    environment="remote_hermetic",
    workdir="/",
    timeout=300,
    output_files=["gate-artifact.json"],
    tools=[
        "awk",
        "bash",
        "basename",
        "bats",
        "cat",
        "chmod",
        "cut",
        "date",
        "dirname",
        "env",
        "find",
        "grep",
        "head",
        "install",
        "ln",
        "mkdir",
        "mktemp",
        "mv",
        "nl",
        "paste",
        "rm",
        "sed",
        "sleep",
        "sort",
        "tee",
        "touch",
        "tr",
        "uniq",
        "wc",
    ],
    extra_env_vars=[
        "CHROOT={chroot}",
        "BATS_LIB_DEST={chroot}/tests/vendor/bats",
        "TMPDIR={chroot}",
    ],
    execution_dependencies=[
        ":state-snapshot-suite",
        "//tests/vendor:bats-libs",
        # tests/tags.tsv all row: the harness and Pants configuration.
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_548f9d78f916",  # pants.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        # tests/tags.tsv core/state-snapshot row.
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
    ],
)

# Host bats targets

files(
    name="f_9b055ca199d0",
    sources=["BUILD"],
)

files(
    name="f_2dca1935c432",
    sources=["access-guards.bats"],
)

files(
    name="f_505acf60a375",
    sources=["agent-egress.bats"],
)

files(
    name="f_997a17c1a28e",
    sources=["agent-pages-migration.bats"],
)

files(
    name="f_2d757012828b",
    sources=["agent-recovery.bats"],
)

shell_source(
    name="f_626c3173be02",
    source="app-quadlets-agents-lib.bash",
)

files(
    name="f_c2e41f8173e9",
    sources=["app-quadlets-agents.bats"],
)

shell_source(
    name="f_ae6424d7088c",
    source="app-quadlets-checks-lib.bash",
)

files(
    name="f_141132817165",
    sources=["app-quadlets-collections.bats"],
)

files(
    name="f_949e38190607",
    sources=["app-quadlets-collectors.bats"],
)

files(
    name="f_1dc636749fef",
    sources=["app-quadlets-datasets.bats"],
)

files(
    name="f_121c23854a40",
    sources=["app-quadlets-egress.bats"],
)

files(
    name="f_69acbf938cc8",
    sources=["app-quadlets-generator.bats"],
)

files(
    name="f_aaac139b9958",
    sources=["app-quadlets-host.bats"],
)

shell_source(
    name="f_ffed5a800547",
    source="app-quadlets-images-lib.bash",
    dependencies=[
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
    ],
)

files(
    name="f_4b9a7cd325df",
    sources=["app-quadlets-images.bats"],
)

shell_source(
    name="f_8a33779d8f9c",
    source="app-quadlets-lib.bash",
    dependencies=[
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

shell_source(
    name="f_38ede05e5ac1",
    source="app-quadlets-list-lib.bash",
)

files(
    name="f_dba56a44e04e",
    sources=["app-quadlets-listeners.bats"],
)

shell_source(
    name="f_f7c6b121d00d",
    source="app-quadlets-paths-lib.bash",
)

files(
    name="f_cce690127dc3",
    sources=["app-quadlets-readiness.bats"],
)

shell_source(
    name="f_762996384531",
    source="app-quadlets-register-lib.bash",
)

files(
    name="f_4dd5d1d67c24",
    sources=["app-quadlets-registry.bats"],
)

files(
    name="f_a0a96a6d8b7e",
    sources=["app-quadlets-secrets.bats"],
)

files(
    name="f_b9d99ea60b48",
    sources=["apps-removal.bats"],
)

files(
    name="f_67bc8d706995",
    sources=["backup-plane-layout.bats"],
)

files(
    name="f_7c92d54dcd87",
    sources=["boot-grub-snippet.bats"],
)

files(
    name="f_6b6e169e6f7e",
    sources=["cache-migration.bats"],
)

files(
    name="f_36089f5dbec5",
    sources=["cache-quota.bats"],
)

files(
    name="f_be7e277a8598",
    sources=["check.bats"],
)

files(
    name="f_bbef91397b07",
    sources=["decrypt.bats"],
)

files(
    name="f_04114fb410a3",
    sources=["github-capture.bats"],
)

files(
    name="f_f2132604965c",
    sources=["home-state.bats"],
)

files(
    name="f_42688452261d",
    sources=["ignition-boundary.bats"],
)

files(
    name="f_ccf9e01e41db",
    sources=["immich-dump.bats"],
)

files(
    name="f_9091bd9dea4b",
    sources=["immich-media-split.bats"],
)

files(
    name="f_3445628f5bcb",
    sources=["migration.bats"],
)

files(
    name="f_64077b5970c8",
    sources=["network-recovery.bats"],
)

files(
    name="f_104907db6fea",
    sources=["raw-root-migration.bats"],
)

files(
    name="f_eed41682adf8",
    sources=["resticprofile-profiles.bats"],
)

files(
    name="f_000869d4777b",
    sources=["selinux-policy.bats"],
)

files(
    name="f_2cb133dc8306",
    sources=["server-image.bats"],
)

files(
    name="f_99cb6349ace0",
    sources=["smortress-health.bats"],
)

files(
    name="f_59709a083000",
    sources=["source-watch.bats"],
)

files(
    name="f_a125f04da3f2",
    sources=["storage-layout.bats"],
)

files(
    name="f_0d0875c98d81",
    sources=["syncthing-hostcheck.bats"],
)

files(
    name="f_89f42594c6a6",
    sources=["tailscale-cli.bats"],
)

files(
    name="f_a57c4bcd66e1",
    sources=["tailscale-serve-core-routes.bats"],
)

shell_source(
    name="f_8f2e7c423fb0",
    source="tailscale-serve-lib.bash",
    dependencies=[
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
    ],
)

files(
    name="f_3ebc1d943396",
    sources=["tailscale-serve-reconcile.bats"],
)

files(
    name="f_c5a25efae077",
    sources=["tailscale-serve-status.bats"],
)

# core/agent-pages-migration: hosts/server/tests/agent-pages-migration.bats
test_shell_command(
    name="bats-core-agent-pages-migration",
    command="tests/bats-target.sh hosts/server/tests/agent-pages-migration.bats",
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
        "//hosts/server/tests:f_997a17c1a28e",  # hosts/server/tests/agent-pages-migration.bats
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
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-images: hosts/server/tests/app-quadlets-images.bats
test_shell_command(
    name="bats-core-app-quadlets-images",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-images.bats",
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
        "//hosts/server/tests:f_4b9a7cd325df",  # hosts/server/tests/app-quadlets-images.bats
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
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_669b94e241a9",  # apps/images/agent-runtime/todo
        "//apps:f_c1c5fca4637b",  # apps/images/agent-runtime/todo.cfg
        "//apps:f_506832c20903",  # apps/images/assistant/Containerfile
        "//apps:f_5d995f58ce97",  # apps/images/assistant/entrypoint.sh
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_ffed5a800547",  # hosts/server/tests/app-quadlets-images-lib.bash
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_38ede05e5ac1",  # hosts/server/tests/app-quadlets-list-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_9f569f3ca2a6",  # infra/scripts/install-ci-tools.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-registry: hosts/server/tests/app-quadlets-registry.bats
test_shell_command(
    name="bats-core-app-quadlets-registry",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-registry.bats",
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
        "//hosts/server/tests:f_4dd5d1d67c24",  # hosts/server/tests/app-quadlets-registry.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_f7c6b121d00d",  # hosts/server/tests/app-quadlets-paths-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_5af70c9d9da4",  # infra/lib/containers/render-policy.sh
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-readiness: hosts/server/tests/app-quadlets-readiness.bats
test_shell_command(
    name="bats-core-app-quadlets-readiness",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-readiness.bats",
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
        "//hosts/server/tests:f_cce690127dc3",  # hosts/server/tests/app-quadlets-readiness.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_38ede05e5ac1",  # hosts/server/tests/app-quadlets-list-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-secrets: hosts/server/tests/app-quadlets-secrets.bats
test_shell_command(
    name="bats-core-app-quadlets-secrets",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-secrets.bats",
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
        "//hosts/server/tests:f_a0a96a6d8b7e",  # hosts/server/tests/app-quadlets-secrets.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_38ede05e5ac1",  # hosts/server/tests/app-quadlets-list-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-listeners: hosts/server/tests/app-quadlets-listeners.bats
test_shell_command(
    name="bats-core-app-quadlets-listeners",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-listeners.bats",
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
        "//hosts/server/tests:f_dba56a44e04e",  # hosts/server/tests/app-quadlets-listeners.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_38ede05e5ac1",  # hosts/server/tests/app-quadlets-list-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-datasets: hosts/server/tests/app-quadlets-datasets.bats
test_shell_command(
    name="bats-core-app-quadlets-datasets",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-datasets.bats",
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
        "//hosts/server/tests:f_1dc636749fef",  # hosts/server/tests/app-quadlets-datasets.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-host: hosts/server/tests/app-quadlets-host.bats
test_shell_command(
    name="bats-core-app-quadlets-host",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-host.bats",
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
        "//hosts/server/tests:f_aaac139b9958",  # hosts/server/tests/app-quadlets-host.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_ae6424d7088c",  # hosts/server/tests/app-quadlets-checks-lib.bash
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_38ede05e5ac1",  # hosts/server/tests/app-quadlets-list-lib.bash
        "//hosts/server/tests:f_f7c6b121d00d",  # hosts/server/tests/app-quadlets-paths-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-generator: hosts/server/tests/app-quadlets-generator.bats
test_shell_command(
    name="bats-core-app-quadlets-generator",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-generator.bats",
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
        "//hosts/server/tests:f_69acbf938cc8",  # hosts/server/tests/app-quadlets-generator.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-agents: hosts/server/tests/app-quadlets-agents.bats
test_shell_command(
    name="bats-core-app-quadlets-agents",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-agents.bats",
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
        "//hosts/server/tests:f_c2e41f8173e9",  # hosts/server/tests/app-quadlets-agents.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_626c3173be02",  # hosts/server/tests/app-quadlets-agents-lib.bash
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_f7c6b121d00d",  # hosts/server/tests/app-quadlets-paths-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/agent-egress: hosts/server/tests/agent-egress.bats
test_shell_command(
    name="bats-core-agent-egress",
    command="tests/bats-target.sh hosts/server/tests/agent-egress.bats",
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
        "//hosts/server/tests:f_505acf60a375",  # hosts/server/tests/agent-egress.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-collectors: hosts/server/tests/app-quadlets-collectors.bats
test_shell_command(
    name="bats-core-app-quadlets-collectors",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-collectors.bats",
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
        "//hosts/server/tests:f_949e38190607",  # hosts/server/tests/app-quadlets-collectors.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_ae6424d7088c",  # hosts/server/tests/app-quadlets-checks-lib.bash
        "//hosts/server/tests:f_ffed5a800547",  # hosts/server/tests/app-quadlets-images-lib.bash
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_f7c6b121d00d",  # hosts/server/tests/app-quadlets-paths-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-collections: hosts/server/tests/app-quadlets-collections.bats
test_shell_command(
    name="bats-core-app-quadlets-collections",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-collections.bats",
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
        "//hosts/server/tests:f_141132817165",  # hosts/server/tests/app-quadlets-collections.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_f7c6b121d00d",  # hosts/server/tests/app-quadlets-paths-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/app-quadlets-egress: hosts/server/tests/app-quadlets-egress.bats
test_shell_command(
    name="bats-core-app-quadlets-egress",
    command="tests/bats-target.sh hosts/server/tests/app-quadlets-egress.bats",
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
        "//hosts/server/tests:f_121c23854a40",  # hosts/server/tests/app-quadlets-egress.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_ae6424d7088c",  # hosts/server/tests/app-quadlets-checks-lib.bash
        "//hosts/server/tests:f_ffed5a800547",  # hosts/server/tests/app-quadlets-images-lib.bash
        "//hosts/server/tests:f_8a33779d8f9c",  # hosts/server/tests/app-quadlets-lib.bash
        "//hosts/server/tests:f_762996384531",  # hosts/server/tests/app-quadlets-register-lib.bash
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/apps-removal: hosts/server/tests/apps-removal.bats
test_shell_command(
    name="bats-core-apps-removal",
    command="tests/bats-target.sh hosts/server/tests/apps-removal.bats",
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
        "//hosts/server/tests:f_b9d99ea60b48",  # hosts/server/tests/apps-removal.bats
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
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/storage-layout: hosts/server/tests/storage-layout.bats
test_shell_command(
    name="bats-core-storage-layout",
    command="tests/bats-target.sh hosts/server/tests/storage-layout.bats",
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
        "//hosts/server/tests:f_a125f04da3f2",  # hosts/server/tests/storage-layout.bats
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
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/raw-root-migration: hosts/server/tests/raw-root-migration.bats
test_shell_command(
    name="bats-core-raw-root-migration",
    command="tests/bats-target.sh hosts/server/tests/raw-root-migration.bats",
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
        "//hosts/server/tests:f_104907db6fea",  # hosts/server/tests/raw-root-migration.bats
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
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/backup-plane-layout: hosts/server/tests/backup-plane-layout.bats
test_shell_command(
    name="bats-core-backup-plane-layout",
    command="tests/bats-target.sh hosts/server/tests/backup-plane-layout.bats",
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
        "//hosts/server/tests:f_67bc8d706995",  # hosts/server/tests/backup-plane-layout.bats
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
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/resticprofile-profiles: hosts/server/tests/resticprofile-profiles.bats
test_shell_command(
    name="bats-core-resticprofile-profiles",
    command="tests/bats-target.sh hosts/server/tests/resticprofile-profiles.bats",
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
        "//hosts/server/tests:f_eed41682adf8",  # hosts/server/tests/resticprofile-profiles.bats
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
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps/_shared/proxy_core.py:../shared",  # apps/_shared/proxy_core.py
        "//apps/_shared/tests/__init__.py:../../shared-utils",  # apps/_shared/tests/__init__.py
        "//apps/_shared/tests/proxy_contract.py:../../shared-utils",  # apps/_shared/tests/proxy_contract.py
        "//apps/_shared/tests/test_proxy_core.py:../../shared-tests",  # apps/_shared/tests/test_proxy_core.py
        "//apps/agent_egress/__init__.py:../agent-egress",  # apps/agent_egress/__init__.py
        "//apps/agent_egress/__main__.py:../agent-egress",  # apps/agent_egress/__main__.py
        "//apps:f_5f80b7fdd095",  # apps/agent_egress/image/Containerfile
        "//apps:f_d06d83a0aa72",  # apps/agent_egress/image/requirements.lock
        "//apps/agent_egress/policy.py:../agent-egress",  # apps/agent_egress/policy.py
        "//apps/agent_egress/proxy.py:../agent-egress",  # apps/agent_egress/proxy.py
        "//apps/agent_egress/tests/agent_egress_fixtures.py:../../agent-egress-utils",  # apps/agent_egress/tests/agent_egress_fixtures.py
        "//apps/agent_egress/tests/test_policy.py:../../agent-egress-tests",  # apps/agent_egress/tests/test_policy.py
        "//apps/agent_egress/tests/test_proxy.py:../../agent-egress-tests",  # apps/agent_egress/tests/test_proxy.py
        "//apps:f_21a0df7c3d92",  # apps/agent_media/README.md
        "//apps/agent_media/__init__.py:../agent-media",  # apps/agent_media/__init__.py
        "//apps/agent_media/__main__.py:../agent-media",  # apps/agent_media/__main__.py
        "//apps/agent_media/audit.py:../agent-media",  # apps/agent_media/audit.py
        "//apps/agent_media/caldav.py:../agent-media",  # apps/agent_media/caldav.py
        "//apps:f_ef9baffafb2c",  # apps/agent_media/image/Containerfile
        "//apps/agent_media/immich.py:../agent-media",  # apps/agent_media/immich.py
        "//apps/agent_media/mail.py:../agent-media",  # apps/agent_media/mail.py
        "//apps/agent_media/mcp.py:../agent-media",  # apps/agent_media/mcp.py
        "//apps/agent_media/mirror.py:../agent-media",  # apps/agent_media/mirror.py
        "//apps/agent_media/server.py:../agent-media",  # apps/agent_media/server.py
        "//apps/agent_media/sieve.py:../agent-media",  # apps/agent_media/sieve.py
        "//apps/agent_media/tests/fake_immich.py:../../agent-media-utils",  # apps/agent_media/tests/fake_immich.py
        "//apps/agent_media/tests/sidecar_fixture.py:../../agent-media-utils",  # apps/agent_media/tests/sidecar_fixture.py
        "//apps/agent_media/tests/test_audit.py:../../agent-media-tests",  # apps/agent_media/tests/test_audit.py
        "//apps/agent_media/tests/test_calendar_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_calendar_tools.py
        "//apps/agent_media/tests/test_immich_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_immich_tools.py
        "//apps/agent_media/tests/test_mail_corpus.py:../../agent-media-tests",  # apps/agent_media/tests/test_mail_corpus.py
        "//apps/agent_media/tests/test_mail_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_mail_tools.py
        "//apps/agent_media/tests/test_mcp.py:../../agent-media-tests",  # apps/agent_media/tests/test_mcp.py
        "//apps/agent_media/tests/test_server.py:../../agent-media-tests",  # apps/agent_media/tests/test_server.py
        "//apps/agent_media/tests/test_sieve_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_sieve_tools.py
        "//apps/agent_media/tools.py:../agent-media",  # apps/agent_media/tools.py
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_669b94e241a9",  # apps/images/agent-runtime/todo
        "//apps:f_c1c5fca4637b",  # apps/images/agent-runtime/todo.cfg
        "//apps:f_506832c20903",  # apps/images/assistant/Containerfile
        "//apps:f_5d995f58ce97",  # apps/images/assistant/entrypoint.sh
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//apps:f_4a4a27b69ac0",  # apps/materia/secrets/vault.yml
        "//apps:f_a7cb4ed3b67e",  # apps/materia/tests/agent-materia.bats
        "//apps:f_a0f68d1836fb",  # apps/materia/tests/beszel-materia.bats
        "//apps:f_ccf5b46a7e00",  # apps/materia/tests/builder-materia.bats
        "//apps:f_9e0c06f792d2",  # apps/materia/tests/gateway-materia.bats
        "//apps:f_f824e7fb3e3c",  # apps/materia/tests/host-jobs-materia.bats
        "//apps:f_f2cf12683dca",  # apps/materia/tests/immich-materia.bats
        "//apps:f_87b1c26cdad8",  # apps/materia/tests/nativelink-materia.bats
        "//apps:f_739638db729f",  # apps/materia/tests/navidrome-materia.bats
        "//apps:f_cdec8dc1dbda",  # apps/materia/tests/opdshelf-materia.bats
        "//apps:f_0115a1d2f945",  # apps/materia/tests/repository.bats
        "//apps:f_115db971568f",  # apps/materia/tests/syncthing-materia.bats
        "//apps:f_894c93fedf05",  # apps/materia/tests/zot-materia.bats
        "//apps:f_427c085cadf9",  # apps/ruff.toml
        "//apps:f_be49f7e22345",  # apps/tinyfish_proxy/README.md
        "//apps:f_ef141625ab8b",  # apps/tinyfish_proxy/image/Containerfile
        "//apps/tinyfish_proxy/proxy.py:../tinyfish-proxy",  # apps/tinyfish_proxy/proxy.py
        "//apps/tinyfish_proxy/tests/__init__.py:../../tinyfish-proxy-utils",  # apps/tinyfish_proxy/tests/__init__.py
        "//apps/tinyfish_proxy/tests/test_proxy.py:../../tinyfish-proxy-tests",  # apps/tinyfish_proxy/tests/test_proxy.py
        "//docs:f_9f7cbce127b9",  # docs/README.md
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//infra:f_b0dc6fd62ff6",  # infra/lib/notify/checks.tsv
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_9f569f3ca2a6",  # infra/scripts/install-ci-tools.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/immich-media-split: hosts/server/tests/immich-media-split.bats
test_shell_command(
    name="bats-core-immich-media-split",
    command="tests/bats-target.sh hosts/server/tests/immich-media-split.bats",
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
        "//hosts/server/tests:f_9091bd9dea4b",  # hosts/server/tests/immich-media-split.bats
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
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/cache-quota: hosts/server/tests/cache-quota.bats
test_shell_command(
    name="bats-core-cache-quota",
    command="tests/bats-target.sh hosts/server/tests/cache-quota.bats",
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
        "//hosts/server/tests:f_36089f5dbec5",  # hosts/server/tests/cache-quota.bats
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
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/cache-migration: hosts/server/tests/cache-migration.bats
test_shell_command(
    name="bats-core-cache-migration",
    command="tests/bats-target.sh hosts/server/tests/cache-migration.bats",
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
        "//hosts/server/tests:f_6b6e169e6f7e",  # hosts/server/tests/cache-migration.bats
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
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/immich-dump: hosts/server/tests/immich-dump.bats
test_shell_command(
    name="bats-core-immich-dump",
    command="tests/bats-target.sh hosts/server/tests/immich-dump.bats",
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
        "//hosts/server/tests:f_ccf9e01e41db",  # hosts/server/tests/immich-dump.bats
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
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/selinux-policy: hosts/server/tests/selinux-policy.bats
test_shell_command(
    name="bats-core-selinux-policy",
    command="tests/bats-target.sh hosts/server/tests/selinux-policy.bats",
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
        "//hosts/server/tests:f_000869d4777b",  # hosts/server/tests/selinux-policy.bats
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
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/check: hosts/server/tests/check.bats
test_shell_command(
    name="bats-core-check",
    command="tests/bats-target.sh hosts/server/tests/check.bats",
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
        "//hosts/server/tests:f_be7e277a8598",  # hosts/server/tests/check.bats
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
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/access-guards: hosts/server/tests/access-guards.bats
test_shell_command(
    name="bats-core-access-guards",
    command="tests/bats-target.sh hosts/server/tests/access-guards.bats",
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
        "//hosts/server/tests:f_2dca1935c432",  # hosts/server/tests/access-guards.bats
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
        "//docs:f_fe0b2f2f514f",  # docs/secrets.md
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//infra:f_5073e0ee15a1",  # infra/scripts/access-bootstrap.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//infra:f_410c49f4aeca",  # infra/scripts/tofu-cloudflare.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/home-state: hosts/server/tests/home-state.bats
test_shell_command(
    name="bats-core-home-state",
    command="tests/bats-target.sh hosts/server/tests/home-state.bats",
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
        "//hosts/server/tests:f_f2132604965c",  # hosts/server/tests/home-state.bats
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/github-capture: hosts/server/tests/github-capture.bats
test_shell_command(
    name="bats-core-github-capture",
    command="tests/bats-target.sh hosts/server/tests/github-capture.bats",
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
        "//hosts/server/tests:f_04114fb410a3",  # hosts/server/tests/github-capture.bats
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_cd78d32d74e5",  # tests/helpers-podman.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/tailscale-serve-reconcile: hosts/server/tests/tailscale-serve-reconcile.bats
test_shell_command(
    name="bats-core-tailscale-serve-reconcile",
    command="tests/bats-target.sh hosts/server/tests/tailscale-serve-reconcile.bats",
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
        "//hosts/server/tests:f_3ebc1d943396",  # hosts/server/tests/tailscale-serve-reconcile.bats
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
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8f2e7c423fb0",  # hosts/server/tests/tailscale-serve-lib.bash
        "//infra:f_ef86b1d73c84",  # infra/tofu/tailscale.tf
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/tailscale-serve-core-routes: hosts/server/tests/tailscale-serve-core-routes.bats
test_shell_command(
    name="bats-core-tailscale-serve-core-routes",
    command="tests/bats-target.sh hosts/server/tests/tailscale-serve-core-routes.bats",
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
        "//hosts/server/tests:f_a57c4bcd66e1",  # hosts/server/tests/tailscale-serve-core-routes.bats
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
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8f2e7c423fb0",  # hosts/server/tests/tailscale-serve-lib.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/tailscale-serve-status: hosts/server/tests/tailscale-serve-status.bats
test_shell_command(
    name="bats-core-tailscale-serve-status",
    command="tests/bats-target.sh hosts/server/tests/tailscale-serve-status.bats",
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
        "//hosts/server/tests:f_c5a25efae077",  # hosts/server/tests/tailscale-serve-status.bats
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
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts/server/tests:f_8f2e7c423fb0",  # hosts/server/tests/tailscale-serve-lib.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/tailscale-cli: hosts/server/tests/tailscale-cli.bats
test_shell_command(
    name="bats-core-tailscale-cli",
    command="tests/bats-target.sh hosts/server/tests/tailscale-cli.bats",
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
        "//hosts/server/tests:f_89f42594c6a6",  # hosts/server/tests/tailscale-cli.bats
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/smortress-health: hosts/server/tests/smortress-health.bats
test_shell_command(
    name="bats-deploy-smortress-health",
    command="tests/bats-target.sh hosts/server/tests/smortress-health.bats",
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
        "//hosts/server/tests:f_99cb6349ace0",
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
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//infra:f_28c5be62ea0e",  # infra/lib/greenboot/assertions.d/edge/10-health.sh
        "//infra:f_18bdf1886938",  # infra/lib/greenboot/assertions.d/server/10-health.sh
        "//infra:f_ca9b24f17dd9",  # infra/lib/greenboot/assertions.d/tang/10-health.sh
        "//infra:f_b1342ca1e22f",  # infra/lib/greenboot/check/wanted.d/10-data.sh
        "//infra:f_0676854a03b7",  # infra/lib/greenboot/required.d/10-health.sh
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_b0dc6fd62ff6",  # infra/lib/notify/checks.tsv
        "//infra:f_ab1b49860b7f",  # infra/lib/systemd/units/boot-counter-arm.service.in
        "//infra:f_0263a870c59e",  # infra/lib/systemd/units/boot-counter.service.in
        "//infra:f_410851901a4a",  # infra/lib/systemd/units/boot-rw.service.in
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# deploy/boot-grub-snippet: hosts/server/tests/boot-grub-snippet.bats
test_shell_command(
    name="bats-deploy-boot-grub-snippet",
    command="tests/bats-target.sh hosts/server/tests/boot-grub-snippet.bats",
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
        "//hosts/server/tests:f_7c92d54dcd87",  # hosts/server/tests/boot-grub-snippet.bats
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
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/ignition-boundary: hosts/server/tests/ignition-boundary.bats
test_shell_command(
    name="bats-image-ignition-boundary",
    command="tests/bats-target.sh hosts/server/tests/ignition-boundary.bats",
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
        "//hosts/server/tests:f_42688452261d",  # hosts/server/tests/ignition-boundary.bats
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
        "//hosts:f_9e9d3199fc79",  # hosts/edge/ignition/edge.bu
        "//hosts:f_3e9bb8d7567e",  # hosts/edge/ignition/edge.json
        "//hosts:f_3f7905da0145",
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_8284406ce94e",  # infra/lib/containers/cosign.pub
        "//infra:f_ab8742f96a7c",  # infra/lib/containers/policy.d/laptop.json
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_2b101ba9613c",  # infra/lib/containers/policy.d/tang.json
        "//infra:f_1016c0b1afa7",  # infra/lib/containers/policy.json
        "//infra:f_5719c941e9fb",  # infra/lib/containers/registries.d/ghcr.io-homelab.yaml
        "//infra:f_5af70c9d9da4",  # infra/lib/containers/render-policy.sh
        "//infra:f_3b1b37971356",  # infra/lib/containers/sysext-verity.pem
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_3f9fbba595cf",  # infra/scripts/render-ignition.sh
        "//tests:f_71e2bff43785",  # tests/helpers-register.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# image/server-image: hosts/server/tests/server-image.bats
test_shell_command(
    name="bats-image-server-image",
    command="tests/bats-target.sh hosts/server/tests/server-image.bats",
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
        "//hosts/server/tests:f_2cb133dc8306",  # hosts/server/tests/server-image.bats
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
        "//:f_05a721ebe3ba",  # .dockerignore
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_e6a916948e42",  # .github/workflows/publish-bootc.yml
        "//:f_09ac6db8997d",  # .github/workflows/publish-edge-image.yml
        "//:f_4c2352a1f616",  # .github/workflows/publish-server-image.yml
        "//apps/_shared/proxy_core.py:../shared",  # apps/_shared/proxy_core.py
        "//apps/_shared/tests/__init__.py:../../shared-utils",  # apps/_shared/tests/__init__.py
        "//apps/_shared/tests/proxy_contract.py:../../shared-utils",  # apps/_shared/tests/proxy_contract.py
        "//apps/_shared/tests/test_proxy_core.py:../../shared-tests",  # apps/_shared/tests/test_proxy_core.py
        "//apps/agent_egress/__init__.py:../agent-egress",  # apps/agent_egress/__init__.py
        "//apps/agent_egress/__main__.py:../agent-egress",  # apps/agent_egress/__main__.py
        "//apps:f_5f80b7fdd095",  # apps/agent_egress/image/Containerfile
        "//apps:f_d06d83a0aa72",  # apps/agent_egress/image/requirements.lock
        "//apps/agent_egress/policy.py:../agent-egress",  # apps/agent_egress/policy.py
        "//apps/agent_egress/proxy.py:../agent-egress",  # apps/agent_egress/proxy.py
        "//apps/agent_egress/tests/agent_egress_fixtures.py:../../agent-egress-utils",  # apps/agent_egress/tests/agent_egress_fixtures.py
        "//apps/agent_egress/tests/test_policy.py:../../agent-egress-tests",  # apps/agent_egress/tests/test_policy.py
        "//apps/agent_egress/tests/test_proxy.py:../../agent-egress-tests",  # apps/agent_egress/tests/test_proxy.py
        "//apps:f_21a0df7c3d92",  # apps/agent_media/README.md
        "//apps/agent_media/__init__.py:../agent-media",  # apps/agent_media/__init__.py
        "//apps/agent_media/__main__.py:../agent-media",  # apps/agent_media/__main__.py
        "//apps/agent_media/audit.py:../agent-media",  # apps/agent_media/audit.py
        "//apps/agent_media/caldav.py:../agent-media",  # apps/agent_media/caldav.py
        "//apps:f_ef9baffafb2c",  # apps/agent_media/image/Containerfile
        "//apps/agent_media/immich.py:../agent-media",  # apps/agent_media/immich.py
        "//apps/agent_media/mail.py:../agent-media",  # apps/agent_media/mail.py
        "//apps/agent_media/mcp.py:../agent-media",  # apps/agent_media/mcp.py
        "//apps/agent_media/mirror.py:../agent-media",  # apps/agent_media/mirror.py
        "//apps/agent_media/server.py:../agent-media",  # apps/agent_media/server.py
        "//apps/agent_media/sieve.py:../agent-media",  # apps/agent_media/sieve.py
        "//apps/agent_media/tests/fake_immich.py:../../agent-media-utils",  # apps/agent_media/tests/fake_immich.py
        "//apps/agent_media/tests/sidecar_fixture.py:../../agent-media-utils",  # apps/agent_media/tests/sidecar_fixture.py
        "//apps/agent_media/tests/test_audit.py:../../agent-media-tests",  # apps/agent_media/tests/test_audit.py
        "//apps/agent_media/tests/test_calendar_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_calendar_tools.py
        "//apps/agent_media/tests/test_immich_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_immich_tools.py
        "//apps/agent_media/tests/test_mail_corpus.py:../../agent-media-tests",  # apps/agent_media/tests/test_mail_corpus.py
        "//apps/agent_media/tests/test_mail_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_mail_tools.py
        "//apps/agent_media/tests/test_mcp.py:../../agent-media-tests",  # apps/agent_media/tests/test_mcp.py
        "//apps/agent_media/tests/test_server.py:../../agent-media-tests",  # apps/agent_media/tests/test_server.py
        "//apps/agent_media/tests/test_sieve_tools.py:../../agent-media-tests",  # apps/agent_media/tests/test_sieve_tools.py
        "//apps/agent_media/tools.py:../agent-media",  # apps/agent_media/tools.py
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_669b94e241a9",  # apps/images/agent-runtime/todo
        "//apps:f_c1c5fca4637b",  # apps/images/agent-runtime/todo.cfg
        "//apps:f_506832c20903",  # apps/images/assistant/Containerfile
        "//apps:f_5d995f58ce97",  # apps/images/assistant/entrypoint.sh
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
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
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//apps:f_be49f7e22345",  # apps/tinyfish_proxy/README.md
        "//apps:f_ef141625ab8b",  # apps/tinyfish_proxy/image/Containerfile
        "//apps/tinyfish_proxy/proxy.py:../tinyfish-proxy",  # apps/tinyfish_proxy/proxy.py
        "//apps/tinyfish_proxy/tests/__init__.py:../../tinyfish-proxy-utils",  # apps/tinyfish_proxy/tests/__init__.py
        "//apps/tinyfish_proxy/tests/test_proxy.py:../../tinyfish-proxy-tests",  # apps/tinyfish_proxy/tests/test_proxy.py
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
        "//hosts:f_7de4cbd25f49",  # hosts/edge/unit-paths.tsv
        "//hosts:f_011f87695cf8",  # hosts/edge/units/systemd/gateway-update.service
        "//hosts:f_aa9339b00614",  # hosts/edge/units/systemd/gateway-update.timer
        "//hosts:f_0811ed0ab171",  # hosts/laptop/sysext/1password.env
        "//hosts:f_707f93e97ef4",  # hosts/laptop/sysext/waterfox.env
        "//hosts:f_81cb0e4b9c54",  # hosts/laptop/sysext/zellij.env
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_383a7ef6761f",  # hosts/server/check.sh
        "//hosts:f_4f397a1253ed",  # hosts/server/check/access.sh
        "//hosts:f_6ca1fc508510",  # hosts/server/check/agent-egress.sh
        "//hosts:f_4779a2d607b9",  # hosts/server/check/agent-opencode.sh
        "//hosts:f_310298de0c0d",  # hosts/server/check/assistant-image.sh
        "//hosts:f_96938ef4996b",  # hosts/server/check/assistant-server.sh
        "//hosts:f_b2e35a56d021",  # hosts/server/check/deploy.sh
        "//hosts:f_e37426993ec4",  # hosts/server/check/image.sh
        "//hosts:f_5d5cfe6cb86a",  # hosts/server/check/registry.sh
        "//hosts:f_d24fd0adcb58",  # hosts/server/check/secrets.sh
        "//hosts:f_3f7905da0145",
        "//hosts:f_e2a0ce2031ea",  # hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
        "//hosts:f_1ea85ad0eda0",  # hosts/server/rootfs/etc/firewalld/zones/bootstrap.xml
        "//hosts:f_a0965ea22862",  # hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
        "//hosts:f_8c5b1ff496db",  # hosts/server/rootfs/etc/modules-load.d/zfs.conf
        "//hosts:f_2f0a0ad912b6",  # hosts/server/rootfs/etc/pam.d/sudo
        "//hosts:f_98a4582a4c00",  # hosts/server/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf
        "//hosts:f_1f6ba109630e",  # hosts/server/rootfs/etc/ssh/sudo_authorized_keys
        "//hosts:f_a46ae078e690",
        "//hosts:f_2126521a0697",  # hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
        "//hosts:f_d97e948144e1",  # hosts/server/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf
        "//hosts:f_41301cd961ad",  # hosts/server/rootfs/etc/sysusers.d/agent.conf
        "//hosts:f_55373d3138a3",  # hosts/server/rootfs/etc/sysusers.d/assistant.conf
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_0c7b21b53caf",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
        "//hosts:f_edceb3bce178",  # hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
        "//hosts:f_fe9caa7ba0e4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
        "//hosts:f_6302402bd7d4",  # hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
        "//hosts:f_e78bc149c624",  # hosts/server/rootfs/usr/libexec/ssh-agent-sock
        "//hosts:f_320c9e434dca",  # hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
        "//hosts:f_1374eb6ffc83",  # hosts/server/rootfs/usr/share/homelab/agent/egress-policy.json
        "//hosts:f_559d43c5ac51",  # hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
        "//hosts:f_0dc9d11e7237",  # hosts/server/rootfs/usr/share/homelab/agent/opencode.json
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_c6b83e0f79d1",  # hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts:f_8fef6a23a5f4",  # hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
        "//hosts:f_a199cdb5eddf",  # hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts:f_1f3a5dcf59b1",  # hosts/server/scripts/access-lockdown.sh
        "//hosts:f_27bc525940df",  # hosts/server/scripts/agent-config-seed.sh
        "//hosts:f_dec54ad469ec",  # hosts/server/scripts/apply-cache-quota.sh
        "//hosts:f_3eb2c10f7f49",  # hosts/server/scripts/data-health.sh
        "//hosts:f_7ea124a7dad1",  # hosts/server/scripts/fix-crypttab.sh
        "//hosts:f_d340f7cd173d",  # hosts/server/scripts/github-backup/askpass.sh
        "//hosts:f_05f1cbdc4a22",  # hosts/server/scripts/github-backup/git.sh
        "//hosts:f_bea9a595a359",  # hosts/server/scripts/immich-media-split.sh
        "//hosts:f_01a7cd9e5cdb",  # hosts/server/scripts/init-data-luks.sh
        "//hosts:f_5962a91ef86a",  # hosts/server/scripts/init-zpool.sh
        "//hosts:f_33afa5e84448",  # hosts/server/scripts/migrate-agent-home-isolation.sh
        "//hosts:f_400905b784e2",  # hosts/server/scripts/migrate-agent-pages.sh
        "//hosts:f_73430602593a",  # hosts/server/scripts/migrate-apps-removal.sh
        "//hosts:f_d09a524bb0ab",  # hosts/server/scripts/migrate-cache.sh
        "//hosts:f_a4c643d7331c",  # hosts/server/scripts/migrate-raw-root.sh
        "//hosts:f_90710605f624",  # hosts/server/scripts/open-hdd.sh
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts:f_6c40d96e80a7",  # hosts/server/scripts/selinux-policy-converge.sh
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts:f_caf98a8c6e25",  # hosts/server/scripts/user-password.sh
        "//hosts:f_43d54cce47c7",  # hosts/server/scripts/zfs-ready.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_c4c51ec0118f",  # hosts/server/units/quadlet/pattern.container
        "//hosts:f_98b7e4780288",  # hosts/server/units/systemd/access-bootstrap.service
        "//hosts:f_3b44563f41e2",  # hosts/server/units/systemd/cache-quota.service
        "//hosts:f_b51d11fef042",  # hosts/server/units/systemd/cryptsetup-hdd.service
        "//hosts:f_b359d1c17545",  # hosts/server/units/systemd/crypttab-fix.service
        "//hosts:f_a8ea61721415",  # hosts/server/units/systemd/data-health.service
        "//hosts:f_a257ae4d32c1",  # hosts/server/units/systemd/data-health.timer
        "//hosts:f_1054d2c0b2e1",  # hosts/server/units/systemd/data-init.service
        "//hosts:f_6f2bed2e1c6e",  # hosts/server/units/systemd/greenboot-healthcheck.service.d/10-timeout.conf
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//hosts:f_57cbcd6be7f0",  # hosts/server/units/systemd/nvidia-cdi.service
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//hosts:f_31788af3a446",  # hosts/server/units/systemd/selinux-nvidia-map.service
        "//hosts:f_ba14839a8dc6",  # hosts/server/units/systemd/sops-decrypt.service
        "//hosts:f_ea4ccbb36db8",  # hosts/server/units/systemd/tailscale-ssh-off.service
        "//hosts:f_40e844486ce4",  # hosts/server/units/systemd/user-password.service
        "//hosts:f_3cd3d5695371",  # hosts/server/units/systemd/var-lib-restic-hdd.mount
        "//hosts:f_0d18f455ecc6",  # hosts/server/units/systemd/var-lib-restic-ssd.mount
        "//hosts:f_797809cc89d3",  # hosts/server/units/systemd/zfs-ready@.service
        "//hosts:f_6cb5a8cef7ad",  # hosts/server/units/systemd/zpool.service
        "//infra:f_322d09ad9e25",  # infra/lib/README.md
        "//infra:f_8284406ce94e",  # infra/lib/containers/cosign.pub
        "//infra:f_ab8742f96a7c",  # infra/lib/containers/policy.d/laptop.json
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_2b101ba9613c",  # infra/lib/containers/policy.d/tang.json
        "//infra:f_1016c0b1afa7",  # infra/lib/containers/policy.json
        "//infra:f_5719c941e9fb",  # infra/lib/containers/registries.d/ghcr.io-homelab.yaml
        "//infra:f_5af70c9d9da4",  # infra/lib/containers/render-policy.sh
        "//infra:f_3b1b37971356",  # infra/lib/containers/sysext-verity.pem
        "//infra:f_28c5be62ea0e",  # infra/lib/greenboot/assertions.d/edge/10-health.sh
        "//infra:f_18bdf1886938",  # infra/lib/greenboot/assertions.d/server/10-health.sh
        "//infra:f_ca9b24f17dd9",  # infra/lib/greenboot/assertions.d/tang/10-health.sh
        "//infra:f_b1342ca1e22f",  # infra/lib/greenboot/check/wanted.d/10-data.sh
        "//infra:f_0676854a03b7",  # infra/lib/greenboot/required.d/10-health.sh
        "//infra:f_caee24c40f90",  # infra/lib/hosts.d/edge.env
        "//infra:f_4d74210b3d5f",  # infra/lib/hosts.d/laptop.env
        "//infra:f_50674c280e81",  # infra/lib/hosts.d/server.env
        "//infra:f_370a136606ac",  # infra/lib/hosts.d/tang.env
        "//infra:f_b0dc6fd62ff6",  # infra/lib/notify/checks.tsv
        "//infra:f_6e39de821e52",  # infra/lib/notify/tests/notify.bats
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//:f_2478158a831c",  # infra/lib/python/BUILD
        "//infra:f_867486abd24b",  # infra/lib/python/data_plane/README.md
        "//infra/lib/python/data_plane/__init__.py:../data-plane",  # infra/lib/python/data_plane/__init__.py
        "//infra/lib/python/data_plane/collectors/__init__.py:../../data-plane",  # infra/lib/python/data_plane/collectors/__init__.py
        "//infra/lib/python/data_plane/collectors/raw/__init__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/__init__.py
        "//infra/lib/python/data_plane/collectors/raw/__main__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/__main__.py
        "//infra/lib/python/data_plane/collectors/raw/browsing_sync.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/browsing_sync.py
        "//infra/lib/python/data_plane/collectors/raw/caldav.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/caldav.py
        "//infra/lib/python/data_plane/collectors/raw/cli.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/cli.py
        "//infra/lib/python/data_plane/collectors/raw/feed.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/feed.py
        "//infra/lib/python/data_plane/collectors/raw/finance.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/finance.py
        "//infra/lib/python/data_plane/collectors/raw/history.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/history.py
        "//infra/lib/python/data_plane/collectors/raw/simplefin.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/simplefin.py
        "//infra/lib/python/data_plane/collectors/raw/thundermail.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/raw/thundermail.py
        "//infra/lib/python/data_plane/collectors/state.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state.py
        "//infra/lib/python/data_plane/collectors/state_io.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state_io.py
        "//infra/lib/python/data_plane/collectors/state_ledger.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state_ledger.py
        "//infra/lib/python/data_plane/collectors/state_read.py:../../data-plane",  # infra/lib/python/data_plane/collectors/state_read.py
        "//infra/lib/python/data_plane/collectors/stream/__init__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/__init__.py
        "//infra/lib/python/data_plane/collectors/stream/__main__.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/__main__.py
        "//infra/lib/python/data_plane/collectors/stream/imap.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap.py
        "//infra/lib/python/data_plane/collectors/stream/imap_collect.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_collect.py
        "//infra/lib/python/data_plane/collectors/stream/imap_daemon.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_daemon.py
        "//infra/lib/python/data_plane/collectors/stream/imap_wire.py:../../../data-plane",  # infra/lib/python/data_plane/collectors/stream/imap_wire.py
        "//infra/lib/python/data_plane/derived/__init__.py:../../data-plane",  # infra/lib/python/data_plane/derived/__init__.py
        "//infra/lib/python/data_plane/derived/hledger.py:../../data-plane",  # infra/lib/python/data_plane/derived/hledger.py
        "//infra/lib/python/data_plane/errors.py:../data-plane",  # infra/lib/python/data_plane/errors.py
        "//infra/lib/python/data_plane/model.py:../data-plane",  # infra/lib/python/data_plane/model.py
        "//infra/lib/python/data_plane/tests/caldav_fake.py:../../data-plane-caldav-fake",  # infra/lib/python/data_plane/tests/caldav_fake.py
        "//infra/lib/python/data_plane/tests/conftest.py:../../data-plane-conftest",  # infra/lib/python/data_plane/tests/conftest.py
        "//infra:f_0da543ada27a",  # infra/lib/python/data_plane/tests/finance-publish.bats
        "//infra:f_7dd8b8546624",  # infra/lib/python/data_plane/tests/mail-publish.bats
        "//infra:f_93190c6ef281",  # infra/lib/python/data_plane/tests/python-raw-collectors.bats
        "//infra:f_ea0393e84c2a",  # infra/lib/python/data_plane/tests/stream-imap.bats
        "//infra/lib/python/data_plane/tests/test_browsing_sync.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_browsing_sync.py
        "//infra/lib/python/data_plane/tests/test_caldav.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_caldav.py
        "//infra/lib/python/data_plane/tests/test_derived_hledger.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_derived_hledger.py
        "//infra/lib/python/data_plane/tests/test_feed.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed.py
        "//infra/lib/python/data_plane/tests/test_feed_address.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed_address.py
        "//infra/lib/python/data_plane/tests/test_feed_reclaim.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed_reclaim.py
        "//infra/lib/python/data_plane/tests/test_feed_state.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_feed_state.py
        "//infra/lib/python/data_plane/tests/test_imap_corpus.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_corpus.py
        "//infra/lib/python/data_plane/tests/test_imap_idle.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_idle.py
        "//infra/lib/python/data_plane/tests/test_imap_stream.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_stream.py
        "//infra/lib/python/data_plane/tests/test_imap_tls.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_tls.py
        "//infra/lib/python/data_plane/tests/test_imap_wire.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_imap_wire.py
        "//infra/lib/python/data_plane/tests/test_thundermail.py:../../data-plane-tests",  # infra/lib/python/data_plane/tests/test_thundermail.py
        "//infra/lib/python/recovery/__init__.py:../recovery",  # infra/lib/python/recovery/__init__.py
        "//infra/lib/python/recovery/blob.py:../recovery",  # infra/lib/python/recovery/blob.py
        "//infra/lib/python/recovery/core.py:../recovery",  # infra/lib/python/recovery/core.py
        "//infra/lib/python/recovery/server.py:../recovery",  # infra/lib/python/recovery/server.py
        "//infra/lib/python/recovery/snapshots.py:../recovery",  # infra/lib/python/recovery/snapshots.py
        "//infra:f_2f428c163191",  # infra/lib/python/recovery/tests/recovery-paths.bats
        "//infra/lib/python/recovery/tests/test_blob.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_blob.py
        "//infra/lib/python/recovery/tests/test_core.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_core.py
        "//infra/lib/python/recovery/tests/test_server.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_server.py
        "//infra/lib/python/recovery/tests/test_snapshots.py:../../recovery-tests",  # infra/lib/python/recovery/tests/test_snapshots.py
        "//infra:f_9a0e81379435",  # infra/lib/shell/payload.bash
        "//infra:f_9feaa8df3450",  # infra/lib/shell/tests/payload.bats
        "//infra:f_75536e773c25",  # infra/lib/shell/tests/tsv.bats
        "//infra:f_41ff565b9eb2",  # infra/lib/shell/tsv.bash
        "//infra:f_4a6a13dcf388",  # infra/lib/ssh/authorized-keys.d/smores
        "//infra:f_d4d3379a9f7b",  # infra/lib/sudoers/10-human-gate
        "//infra:f_5b1ca2b909a6",  # infra/lib/sudoers/11-agent-socket
        "//infra:f_1c5f825d155a",  # infra/lib/sudoers/20-sops-env
        "//infra:f_d4761fef32f6",  # infra/lib/sysext/README.md
        "//infra:f_eb10bc2ac220",  # infra/lib/sysext/build.sh
        "//infra:f_ec026ec8f4d2",  # infra/lib/sysext/check-boundary.sh
        "//infra:f_d091bd535eea",  # infra/lib/sysext/label.sh
        "//infra:f_737a4fd1f6c8",  # infra/lib/sysext/onepassword-payload.sh
        "//infra:f_02593c6f45ea",  # infra/lib/sysext/payload-inputs.sh
        "//infra:f_226df30c1136",  # infra/lib/sysext/rpm-payload.sh
        "//infra:f_41a2db01ae35",  # infra/lib/sysext/stage.sh
        "//infra:f_8186ef6b239b",  # infra/lib/sysext/terra-pair.sh
        "//infra:f_ed1ac3d01816",  # infra/lib/sysext/tests/publish-sysext.bats
        "//infra:f_c2e05b0bf0cd",  # infra/lib/sysext/tests/sysext-boundary.bats
        "//infra:f_31a89e9e73bb",  # infra/lib/sysext/tests/sysext-build.bats
        "//infra:f_8daea3ae1452",  # infra/lib/sysext/tests/sysext-labels.bats
        "//infra:f_2e189642256d",  # infra/lib/sysext/tests/sysext-onepassword.bats
        "//infra:f_cbeed975c30b",  # infra/lib/sysext/tests/sysext-rpm-payload.bats
        "//infra:f_3f6639f3bd73",  # infra/lib/sysext/waterfox-payload.sh
        "//infra:f_b0ad6e19f455",  # infra/lib/sysext/zellij-payload.sh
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
        "//infra:f_334fdcb7d0ac",  # infra/lib/tests/lib-drift.bats
        "//infra:f_733809b7f623",  # infra/lib/tests/plane-graph.bats
        "//infra:f_54004c1d5167",  # infra/lib/tests/plane-render.bats
        "//infra:f_5146509a962f",  # infra/scripts/check/lib.sh
        "//infra:f_05991260ed14",  # infra/scripts/check/publish-scope.sh
        "//infra:f_f2d6efdaa523",  # infra/scripts/lib/log.sh
        "//infra:f_983e923523de",  # infra/scripts/lib/notify.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//infra:f_3f9fbba595cf",  # infra/scripts/render-ignition.sh
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/decrypt: hosts/server/tests/decrypt.bats
test_shell_command(
    name="bats-secrets-decrypt",
    command="tests/bats-target.sh hosts/server/tests/decrypt.bats",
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
        "//hosts/server/tests:f_bbef91397b07",  # hosts/server/tests/decrypt.bats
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
        "//hosts:f_86c24e5b2f79",  # hosts/server/scripts/sops-decrypt.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# secrets/migration: hosts/server/tests/migration.bats
test_shell_command(
    name="bats-secrets-migration",
    command="tests/bats-target.sh hosts/server/tests/migration.bats",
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
        "//hosts/server/tests:f_3445628f5bcb",  # hosts/server/tests/migration.bats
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
        "//hosts:f_0061479f62ce",  # hosts/server/scripts/secrets-seed.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//infra:f_80f20d96fc46",  # infra/scripts/secrets-index.py
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/agent-recovery: hosts/server/tests/agent-recovery.bats
test_shell_command(
    name="bats-core-agent-recovery",
    command="tests/bats-target.sh hosts/server/tests/agent-recovery.bats",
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
        "//hosts/server/tests:f_2d757012828b",  # hosts/server/tests/agent-recovery.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/network-recovery: hosts/server/tests/network-recovery.bats
test_shell_command(
    name="bats-core-network-recovery",
    command="tests/bats-target.sh hosts/server/tests/network-recovery.bats",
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
        "//hosts/server/tests:f_64077b5970c8",  # hosts/server/tests/network-recovery.bats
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
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# source-watch/source-watch: hosts/server/tests/source-watch.bats
test_shell_command(
    name="bats-source-watch-source-watch",
    command="tests/bats-target.sh hosts/server/tests/source-watch.bats",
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
        "//hosts/server/tests:f_59709a083000",  # hosts/server/tests/source-watch.bats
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
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_d56ce32618c8",  # hosts/server/rootfs/usr/share/homelab/agent/watch-roots.json
        "//hosts:f_19dbc471d6b3",  # hosts/server/scripts/source-watch.py
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# core/syncthing-hostcheck: hosts/server/tests/syncthing-hostcheck.bats
test_shell_command(
    name="bats-core-syncthing-hostcheck",
    command="tests/bats-target.sh hosts/server/tests/syncthing-hostcheck.bats",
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
        "//hosts/server/tests:f_0d0875c98d81",  # hosts/server/tests/syncthing-hostcheck.bats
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
        "//apps:f_bf41d455bf04",  # apps/images/agent-runtime/Containerfile
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_32932d26fe93",  # hosts/server/scripts/syncthing-hostcheck.sh
        "//hosts/server/tests:f_9b055ca199d0",  # hosts/server/tests/BUILD
        "//hosts:f_4d325d4b427c",  # hosts/server/units/systemd/selinux-caddy-proxy.service
        "//infra:f_ef86b1d73c84",  # infra/tofu/tailscale.tf
        "//tests:f_812c692316ed",  # tests/helpers-assert.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)
