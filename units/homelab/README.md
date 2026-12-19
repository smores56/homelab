# homelab

Shared Python package for the units monorepo. The distribution is
`homelab-core`, imported from the implicit namespace package under
`src/homelab/`.

- `homelab.core.proxy_core` holds the one-upstream credential-injecting reverse
  proxy core absorbed from the legacy `apps/_shared/proxy_core.py`; the legacy
  file stays until its application units migrate.
- `homelab.testing` is the `pytest11` plugin providing the `repo_root` and
  `workspace_pyproject` fixtures for workspace tests.
- `tests/test_units_manifest.py` validates the minimal `unit.toml` manifest
  schema and that every top-level `units/*` directory has a manifest.

Run this unit's tests from the repository root with
`uv run pytest units/homelab/tests`.
