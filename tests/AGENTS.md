# Tests workspace guidance

The checked-in Pants `BUILD` graph is the selector. A new suite needs a
`test_shell_command` target, its file owner, and declared `execution_dependencies`
beside the suite it tests; a new Python test belongs in a `python_tests` target.

Most bats suites read the checkout and `.git`, so they run in the explicit
`workspace` environment with `environment = "workspace"` and
`cache_scope = "session"` (the session-only exception to the sandbox contract).
Hermetic test targets use the default sandbox environment (omit `environment`,
or use `remote_hermetic`, which is valid only while the root `//:remote_hermetic`
target is a `remote_environment` with `fallback_environment = "__local__"`).
Do not use an arbitrary custom environment or a session scope outside the
workspace exception.

Hermetic targets set `workdir = "/"`, an explicit timeout well above the 30s
default, every input file and harness dependency in `execution_dependencies`,
the managed vendored assertion libraries under `tests/vendor/bats` when they
load bats libraries, and an explicit `tools` list for every executable they run.
Workspace targets keep `tests/skips.*` and the harness inputs so skip accounting
cannot be reused from stale configuration.

`infra/scripts/check/pants-target-policy.py` enforces the boundary.
