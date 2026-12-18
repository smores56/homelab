# The bats assertion libraries loaded by tests/helpers.bash. A Pants sandbox
# has no host $XDG_DATA_HOME/bats install, so the runtime files are vendored
# (bats-support 0.3.0, bats-assert 2.2.4) and owned by a checked-in target the
# hermetic targets declare as an execution dependency. The source filenames are
# kebab-case copies of the upstream files; load.bash sources them by those names.
files(
    name="bats-libs",
    sources=[
        "bats/bats-assert/LICENSE",
        "bats/bats-assert/load.bash",
        "bats/bats-assert/src/*.bash",
        "bats/bats-support/LICENSE",
        "bats/bats-support/load.bash",
        "bats/bats-support/src/*.bash",
    ],
)
