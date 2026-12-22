# homelab

The machine layer of my homelab: four bootc hosts (`server`, `edge`, `laptop`,
`tang`) and everything they run headless.

The server image is one immutable uCore bootc image. It ships the boot contract,
host units, programs and configuration directly; the application workloads
(Quadlets, services, timers, component configuration and backup profiles) are
native Materia state under `units/materia/state/`, applied over Git by
`materia-update.service`; backup resources are generated from one spec and
checked in. The edge image ships its boot contract and controller;
its Caddyfile, personal site and gateway units are the `gateway` Materia
component. The laptop adds four signed `systemd-sysext` runtime layers, and the
Tang image is Fedora IoT on arm64. Data lives on ZFS recovery datasets with a
resticprofile backup plane in the components; Tailscale Serve provides
reachability, Cloudflare OpenTofu owns the zone, and the offline checks guard
all of it.

The machine is self-contained: no unit, script, image build, or check reads the
human-interactive domain. That domain is the user-scope `units/dotfiles/`
group, imported with its history from the historical `dotfiles` repository.
[`docs/conventions.md`](docs/conventions.md) is the boundary, the naming rule,
and the single ownership and layout map the domains share; unit docs point there
instead of restating it.

Agents propose machine changes by pull request; the owner merges. No PR workflow
can read a secret. Agent working rules are in [`AGENTS.md`](AGENTS.md).

## Units and documentation

Every unit lives at `units/<unit>/` or `units/<group>/<unit>/` and carries a
`unit.toml` with only non-inferable facts. Manifest, group, workspace,
profile-selection, ownership and slot rules are enforced by
`units/homelab/tests/test_units_manifest.py` and stated once in
[`docs/conventions.md`](docs/conventions.md#groups-and-unit-identity),
[`docs/conventions.md`](docs/conventions.md#layout) and
[`docs/conventions.md`](docs/conventions.md#workspace-and-guards).

`units/python-base` is the shared Python/uv base image for every Python-bearing
image; application and service images derive from it, bootc host images copy
its runtime in a multi-stage build, and `units/agents/agent-runtime` and
`units/agents/assistant` consume it transitively.

`units/materia/state/` is the native Materia repository the server and edge
controllers read over Git with `MATERIA_SOURCE_SUBPATH=units/materia/state`.
Backup units and blocks are rendered from
`units/tooling/src/homelab/tooling/backups.py`
(`homelab-tooling backups render`/`check`) and checked in. The laptop's runtime
layer recipes -- layer manifests, payloads, package and version pins, recipe
scripts and authored files -- live under `units/hosts/laptop/state/sysext/`.

Documentation is reduced to cross-cutting operations pages under `docs/`,
indexed by [`docs/README.md`](docs/README.md). Each unit's `README.md`/`runbook.md`
owns its operations and local checks; `units/materia/README.md` holds the
component map, local component checks and notes, and
`units/recovery/README.md` holds the recovery reader's design and operator
procedure.

## Local checks

```sh
mise install --locked --monorepo   # pinned Python, uv and lint tools
mise run check                     # affected unit tests, lint/statics and guards
uv sync --all-packages && uv run pytest   # workspace unit tests directly
```

The root `mise.toml` (`monorepo_root = true`, `config_roots` covering `units/*`
plus the explicit `units/hosts/*`, `units/agents/*` and `units/dotfiles/*`
group globs) and the root uv workspace (`members` matches those globs; group
directories, image-only units and `units/python-base` are excluded) are the
selector. Root test task defaults declare the canonical depth-one unit-local
sources (`src/**`, `tests/**`, `state/**`, `image/**`, `unit.toml`,
`pyproject.toml`, `../../uv.lock`, `../../pyproject.toml`) and the upstream
`^glob` sources (`^src/**`, `^tests/fixtures/**`, `^state/**`, `^image/**`,
`^unit.toml`, `^pyproject.toml`). Depth-two code units replace `[tasks.test]`
with explicit depth-correct sources (`../../../uv.lock`,
`../../../pyproject.toml`, the same canonical local and `^glob` entries, and any
explicit non-upstream files they read). Unit docs (`README.md`, `runbook.md`)
are selected only when the owning unit opts in; root `README.md`, `AGENTS.md`
and `docs/**` are in `[monorepo] affected_ignore`, while `.github/**` stays
selectable for guard tests. Group `README.md` files never create tasks or
workspace members.

`mise run check` is the one gate entry point used locally, by `.githooks/pre-push`
(`git config core.hooksPath .githooks`) and by CI. It is always affected-only:
there is no full or scheduled mode. Its diff base resolves as an explicit/CI base,
then the merge-base with `origin/main`, then `HEAD~1`, failing closed when none
exists; CI passes its computed base and head to the same command. The thin
command resolves `MISE_SCOPE` (`all`, `machine` or `user`), runs the tree-wide
checks first -- `format`, `lint:ruff`, `ty`, `lint:shell`, `lint:actions` and
`guards` -- and then runs the affected unit `test` tasks filtered to the selected
scope.

The always-run `[tasks.guards]` task in root `mise.toml` runs the real-risk CLI
guards `homelab-tooling check-action-pins`, `check-pr-secret-boundary`,
`check-sops-drift`, `check-plane-graph`, `check-home-layout` and
`change-impact --check`, plus the pytest guards
`units/homelab/tests/test_workspace_dependencies.py`,
`units/homelab/tests/test_task_sources.py`,
`units/homelab/tests/test_scope_boundary.py` and
`units/homelab/tests/test_build_cache.py`. Real-risk pytest suites live in the
owning unit's `tests/` and run when that unit is affected.

The root test task defaults and the root `format`, `lint:ruff`, `ty`,
`lint:actions`, `lint:shell` and `guards` tasks enable the local task-result
cache (`cache = { enabled = true }`, `outputs = []`, caching task status and
logs). The tree-wide tasks watch `**/*` minus `.git` and `@gitignore`, so any
tree edit reruns them while a clean rerun replays the cached result. `[settings]`
enables `env_cache = true` for nested mise invocations, and `[settings.task]`
bounds the cache with `cache_max_size = "2GiB"` and `cache_max_age = "14d"`.

The remote cache endpoint is the native `build-cache` Materia component at
`https://cache.sammohr.dev`: `mbx-cache` with a PostgreSQL metadata store and
local filesystem blobs on `tank/cache`, fronted by Tailscale Serve and the edge
Caddy site and enforcing GitHub OIDC (repository members read, `main` pushes
write). `remote_url` stays unset so local runs without a GitHub OIDC identity use
the local cache without a warning. `.github/workflows/check.yml` runs the plan,
always-on statics/security/change-impact guards, conditional affected test
shards, user-scope lanes and tofu PR plan in parallel, then the single required
`check` aggregator job; its mise task children hold `id-token: write` and export
`MISE_TASK_CACHE_REMOTE_URL=https://cache.sammohr.dev`,
`MISE_TASK_CACHE_REMOTE_NAMESPACE=smores56/homelab` and
`MISE_TASK_CACHE_REMOTE_OIDC_AUDIENCE=https://cache.sammohr.dev`. mise reads on
pull requests and uploads only from protected-branch pushes even in read-write
mode. A local authenticated run can opt in with the same variables;
`--task-cache local-only` or `read-only` disables remote access for one run.
Branch protection/rulesets require only the `check` job of `check.yml`.

CI caches mise's checksummed download store at `$MISE_CACHE_DIR/downloads-cas`
with `actions/cache` keyed by `mise.lock` (separate keys for the user locked and
apply jobs) and sets `jdx/mise-action` `cache: false`, so reused archives are
verified against the lockfile before unpacking rather than trusting a cached
install tree. Container builds use BuildKit/Podman
`RUN --mount=type=cache` mounts for uv, apt and dnf downloads with no uv `--no-cache`;
`publish-image.yml` passes `type=gha` buildx caches scoped to the image name, and
`publish-bootc.yml` passes `homelab-tooling build-image --cache-repo` for
Buildah's `ghcr.io/smores56/homelab/<image>-build-cache` layers.

`.github/workflows/tofu-plan-pr.yml` and `tofu-apply.yml` own the `cloudflare`
environment: `tofu-plan` is a read-only drift check on pull requests, and
`tofu-apply` is `workflow_dispatch` only and applies a reviewed plan (SDLC #622).
