# homelab

Shared Python package for the units monorepo. The distribution is
`homelab-core`, imported from the implicit namespace package under
`src/homelab/`.

- `homelab.core.proxy_core` holds the one-upstream credential-injecting reverse
  proxy core used only by `homelab.agent_egress`; the TinyFish key is held
  directly by the assistant and coding agents.
- `homelab.testing` is the `pytest11` plugin providing the `repo_root` and
  `workspace_pyproject` fixtures for workspace tests.
- `tests/test_units_manifest.py` validates the minimal `unit.toml` manifest
  schema, mixed-depth unit discovery and the non-owning README-only group
  contract: every unit at `units/<unit>/` or `units/<group>/<unit>/` has a
  manifest and groups contain only child units plus an optional `README.md`.

Run this unit's tests from the repository root with
`uv run pytest units/homelab/tests`.
