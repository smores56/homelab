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
        "//:f_5ac932a0dbf6",  # tests/tags.sh
        "//:f_c489376ec66a",  # tests/helpers.bash
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//:f_548f9d78f916",  # pants.toml
        "//:f_0c8199e85735",  # infra/scripts/pants-build.py
        "//:f_b446b58bc30c",  # tests/bats-target.sh
        # tests/tags.tsv core/state-snapshot row.
        "//:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//:f_a13a8ab1e0be",  # hosts/server/sysext/payload.tsv
        "//:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        # The target wrapper's skip budget inputs.
        "//:f_0ebf7eb47efc",  # tests/skips.sh
        "//:f_4e05d3e6a225",  # tests/skips.tsv
    ],
)
