# homelab

The machine layer of my homelab: four bootc hosts (`server`, `edge`, `laptop`,
`tang`) and everything they run headless.

The server image is one immutable uCore bootc image. It ships the boot contract,
host units, programs and configuration directly; the application workloads
(Quadlets, services, timers, component configuration and backup profiles) are
hand-maintained native Materia state under `units/materia/state/`, applied over Git by
`materia-update.service`. The edge image ships its boot contract and controller;
its Caddyfile, personal site and gateway units are the `gateway` Materia
component. The laptop adds a signed `systemd-sysext` runtime extension, and the
Tang image is Fedora IoT on arm64. Data lives on ZFS recovery datasets with a
resticprofile backup plane in the components; Tailscale Serve provides
reachability, Cloudflare OpenTofu owns the zone, and the offline checks guard
all of it.

The machine is self-contained: no unit, script, image build, or check reads the
human-interactive domain. That domain is the user-scope `units/dotfiles/`
group, imported with its history from the historical `dotfiles` repository:
`units/dotfiles/engine` owns the `homelab-dotfiles`/`homelab.dotfiles` code,
CLIs, tests, shared mise configuration, locks and state, while sibling
state-only profile units (`common`, `personal`, `work`, `desktop-linux`,
`desktop-macos`) hold `state/home/**` payloads and `state/mise.<profile>.toml`
config. [`docs/conventions.md`](docs/conventions.md) is the boundary, the naming
rule and the single ownership and layout map the domains share.

Agents propose machine changes by pull request; the owner merges. No PR workflow
can read a secret.

## Units

Every unit lives at `units/<unit>/` or `units/<group>/<unit>/` and carries a
`unit.toml` with only non-inferable facts: required `kind` (`host`, `app`,
`library`, `base-image`, `image`, `materia`, `state`, `tooling`, `profile` or
`user-env`)
and `scope` (`machine` or `user`), plus optional `role`, `publish` or `hosts`
metadata where a workflow needs it. A group directory is a non-owning,
scope-homogeneous container holding only child units and an optional
`README.md` (`units/hosts/README.md`, `units/agents/README.md`) -- no manifest,
config, state or task. Canonical unit IDs are repo-relative paths under
`units/` (`units/hosts/server`, `units/agents/agent-jmap`) and task IDs are
path-based (`//units/hosts/server:test`). Host boot contracts live under
`units/hosts/{server,edge,laptop,tang}`, the first-party agent stack under
`units/agents/{agent-egress,agent-jmap,agent-runtime,assistant,data-plane}`,
the user-scope group under `units/dotfiles/{engine,common,personal,work,desktop-linux,desktop-macos}`,
and cross-cutting units (`homelab`, `platform`, `python-base`, `materia`,
`secrets`, `tofu`, `recovery`, `tooling`) stay flat. The canonical slots are:

- code units: `pyproject.toml`, `src/homelab/<module>/` and `tests/` together;
- optional `mise.toml` for unit test task metadata and source opt-ins;
- `state/` for engine-native declarative resources, which keep their own layout
  inside `state/`;
- `image/` for Containerfile build contexts and `shims/` for thin command entry
  points;
- `README.md` and `runbook.md` for unit operations and local checks.

No other top-level entries belong in a unit at either depth; the manifest,
mixed-depth discovery, README-only group contract and slot rules are enforced by
`units/homelab/tests/test_units_manifest.py`. Owned resources, directory layout
and the host trees themselves are mapped once in
[`docs/conventions.md`](docs/conventions.md#layout), and the group/workspace
contract in [`docs/conventions.md`](docs/conventions.md#groups-and-unit-identity).

The human-interactive environment composes natively: `~/.config/mise` is a
whole-directory link to `units/dotfiles/engine/state/global`, whose `miserc.toml`
enables `env_conf_d`/`auto_env` and whose env-gated one-level
`conf.d/<profile>/mise.<profile>.toml` fragments include sibling profile config
and declare dotfile groups only for selected profiles; `[dotfiles]` tracking,
locks and the gitignored `miserc.local.toml` top-level `env` selection are
engine-owned. Fresh machines seed selection once from `global/presets.toml`
(`smorespro` → `desktop-linux,personal`, `smoreswork` → `desktop-macos,work`,
`smortress` → `personal`, `smoresnet` → `personal`; unknown host gets common
only; existing local selection is preserved), with `smoresnet` remaining
root-only and having no dotfiles bootstrap target. The hourly `git-fetch-all`
classifies grouped engine/profile paths and runs unattended `mise dot apply
--prune` fail-closed across the canonical multi-root live set. Old
`units/user/state` records are foreign rather than compatibility paths; live
machines are migrated manually with the operator's private `~/Documents`
checklist and no committed migration shim/runbook.

The root uv workspace (`pyproject.toml`, one `uv.lock`) owns the code-bearing
units and pins Python `3.14` to match `.python-version`. Code units are
`homelab-<name>` packages exposing `homelab.<module>` under the shared namespace,
run their tests as pytest suites under their unit's `tests/` (for example
`uv run --locked --all-packages pytest units/hosts/server/tests`), and use
`uv sync --locked --all-packages` (or `mise run check` for the affected
selection). Shared primitives live in `units/homelab` as `homelab-core`
(`homelab.core`), with the `homelab.testing` pytest11 plugin providing the
`repo_root` and `workspace_pyproject` fixtures; workspace units declare
`homelab-core` and any other workspace dependency through `[tool.uv.sources]`.

`units/python-base` is the shared Python/uv base image for every Python-bearing
image: it derives from a digest-pinned Debian slim base, carries the pinned uv
release and a uv-managed CPython 3.14 under `/usr/libexec/homelab/python`, and publishes
`ghcr.io/smores56/homelab/python-base:latest`. Application and service images
derive from it, bootc host images copy its runtime in a multi-stage build, and
`units/agents/agent-runtime` derives from it with `units/agents/assistant`
deriving from `agent-runtime`, so `assistant` consumes `python-base`
transitively.

`units/materia/state/` is the hand-maintained native Materia repository the
server and edge controllers read over Git with
`MATERIA_SOURCE_SUBPATH=units/materia/state`: root `MANIFEST.toml`,
`components/<name>/` with each component's `MANIFEST.toml`, native resources and
`profiles.toml`, and the SOPS `secrets/vault.yml`. There is no renderer or
committed mirror. The laptop's runtime extension recipe — payload manifest,
package and version pins, recipe scripts and authored files — lives under
`units/hosts/laptop/state/sysext/`.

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

The root `mise.toml` (`monorepo_root = true`, `config_roots = ["units/*",
"units/hosts/*", "units/agents/*", "units/dotfiles/*"]`, covering the
user-scope `units/dotfiles/*` group) and the root uv workspace
(`members` matches those globs; group directories, image-only units and
`units/python-base` are excluded) are the selector. The root test task
defaults declare the canonical depth-one unit-local sources (`src/**`,
`tests/**`, `state/**`, `image/**`, `unit.toml`, `pyproject.toml`,
`../../uv.lock`, `../../pyproject.toml`) and the upstream `^glob` sources
(`^src/**`, `^tests/fixtures/**`, `^state/**`, `^image/**`, `^unit.toml`,
`^pyproject.toml`) that expand from the task graph's workspace dependencies.
Depth-two code units replace `[tasks.test]` with explicit depth-correct sources
(`../../../uv.lock`, `../../../pyproject.toml`, the same canonical local and
`^glob` entries, and any explicit non-upstream files they read). There are no
per-unit upstream source lists: a unit that replaces `[tasks.test]` restates
the canonical local and `^glob` sources and adds only explicit non-upstream
paths for files its tests read outside the upstream graph. Unit docs
(`README.md`, `runbook.md`) are not in the root defaults and are selected only
when the owning unit opts in; root `README.md`, `AGENTS.md` and `docs/**` are in
`[monorepo] affected_ignore`, while `.github/**` stays selectable for guard
tests. Group `README.md` files are documentation and never create tasks or
workspace members.

`mise run check` is the one gate entry point used locally, by `.githooks/pre-push`
(`git config core.hooksPath .githooks`) and by CI. It is always affected-only:
there is no full or scheduled mode. Its diff base resolves as an explicit/CI base,
then the merge-base with `origin/main`, then `HEAD~1`, failing closed when none
exists; CI passes its computed base and head to the same command. The thin
command resolves `MISE_SCOPE` (`all`, `machine` or `user`), runs the
tree-wide checks first -- `format`, `lint:ruff`, `ty`, `lint:shell`,
`lint:actions` and `guards` -- and then runs the affected unit `test` tasks
(filtered to the selected scope when it is not `all`).

The always-run `[tasks.guards]` task in root `mise.toml` runs the real-risk CLI
guards `homelab-tooling check-action-pins`, `check-pr-secret-boundary`,
`check-sops-drift` and `check-plane-graph`, plus the pytest guards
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
the local cache without a warning. `.github/workflows/ci.yml` and `user.yml`
grant `id-token: write` to their `check` job and export
`MISE_TASK_CACHE_REMOTE_URL=https://cache.sammohr.dev`,
`MISE_TASK_CACHE_REMOTE_NAMESPACE=smores56/homelab` and
`MISE_TASK_CACHE_REMOTE_OIDC_AUDIENCE=https://cache.sammohr.dev` on the
`mise run check` step. mise reads on pull requests and uploads only from
protected-branch pushes even in read-write mode. A local authenticated run can
opt in with the same variables; `--task-cache local-only` or `read-only` disables
remote access for one run.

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
