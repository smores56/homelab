# homelab-control

Python package for machine inventory, state rendering, release tooling,
verification, operator commands and the `homelab-control` CLI. The distribution
is `homelab-control`, imported from the implicit namespace package under
`src/homelab/control/`.

- `inventory/` holds read-only parsers and models (catalog, secrets, scope,
  workspace, change impact, Materia source and tofu state).
- `render/` holds the pure state renderer and declarative backup generator.
- `release/` holds CI planning, tools, image publishing and pin refresh.
- `verify/` holds build, plane-graph, notify, action-pin, secret-boundary and
  tofu checks.
- `operate/` holds deploy, bootstrap, storage, notification and operator
  commands.
- `cli/` dispatches the subcommands exposed by `homelab-control --list`.

The `homelab.testing` pytest11 plugin (`repo_root`, `workspace_pyproject`)
lives in `packages/testing`. Run this package's tests from the repository root
with `uv run --locked --all-packages pytest packages/control/tests`.
