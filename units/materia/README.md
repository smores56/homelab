# materia

Native Materia deployment source for the homelab estate. `state/` is the exact
hand-maintained Materia source root: root `MANIFEST.toml`, `components/<name>/`
with each component's `MANIFEST.toml`, native resources and `profiles.toml`,
and the SOPS `secrets/vault.yml`. Nothing non-native (`unit.toml`, tests,
Python or docs) lives under `state/`; components are edited directly with no
renderer or parallel state model.

The server and edge Materia controllers read the source subdirectory over Git
with:

- `MATERIA_SOURCE_SUBPATH=units/materia/state`
- `MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts`
- `MATERIA_ATTRIBUTES=sops`
- `MATERIA_SOPS__BASE_DIR=secrets`
- `MATERIA_SOPS__VAULTS=vault.yml`

The unit wrapper beside `state/` holds `unit.toml`, the Python helper package
(`src/homelab/materia/`) and the pytest native contract suite (`tests/`).

## Tests

From the repository root:

```sh
uv run --locked --all-packages pytest units/materia/tests -q
uv run --locked --all-packages ruff format --check units/materia
uv run --locked --all-packages ruff check units/materia
uv run --locked --all-packages ty check units/materia
mise run check
```

The suite validates the root manifest and host assignments, component manifest
schema and relative resource references, resource classification and ownership,
backup timer templates, SOPS vault metadata and component secret scoping,
plaintext-env guards, image catalog and host policy membership, and runs real
`systemd-analyze verify`, Podman Quadlet generator, resticprofile and optional
`materia validate` checks with explicit skips when a tool is absent.
