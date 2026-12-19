# Tests workspace guidance

The active test suites are pytest suites under `units/*/tests/`, selected by
`mise run --affected test` and run by `mise run check` from the root uv
workspace. A new test belongs in the owning unit's `tests/` directory and must
not rely on the monorepo source table; only `unit.toml`, the uv workspace and
mise task config describe the project graph.

The legacy `.bats` suites and the old harness under `tests/` remain until their
migration tasks and are not selected by the new gate; do not add new bats
suites.
