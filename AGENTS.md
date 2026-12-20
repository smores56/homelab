# Agent rules for homelab

## Units

Every unit lives at `units/<unit>/` (depth one) or `units/<group>/<unit>/`
(depth two) with a `unit.toml` carrying only non-inferable facts: required
`kind` (`host`, `app`, `library`, `base-image`, `image`, `materia`, `state`,
`tooling`, `profile` or `user-env`) and `scope` (`machine` or `user`), plus optional
`role`, `publish` or `hosts` metadata. The canonical slots are code
(`pyproject.toml`, `src/homelab/<module>/`, `tests/` together), optional
`mise.toml`, `state/` for engine-native declarative resources, `image/` for
Containerfile build contexts, `shims/` for thin command entry points, and
`README.md`/`runbook.md` for operations. Engine-native trees keep their own
layout inside `state/`, and no stray top-level entries belong in a unit. Owned
resources, directory layout and the host trees are mapped once in
[`docs/conventions.md`](docs/conventions.md#layout); do not add a second
ownership table.

A group directory is a non-owning, scope-homogeneous container: it holds only
child units and an optional `README.md` (`units/hosts/README.md`,
`units/agents/README.md`), never a manifest, config, state tree or task. The
canonical unit ID is the repo-relative path under `units/` (for example
`units/hosts/server`) and task IDs are path-based (`//units/hosts/server:test`).
Host boot contracts live at `units/hosts/{server,edge,laptop,tang}`, the
first-party agent stack at
`units/agents/{agent-egress,agent-jmap,agent-runtime,assistant,data-plane}`,
and the human-interactive user-scope group lives at `units/dotfiles/`:
`units/dotfiles/engine` is the code-bearing `user-env` unit (`homelab-dotfiles`,
`homelab.dotfiles`, `homelab-dotfiles-*`), while `common`, `personal`, `work`,
`desktop-linux` and `desktop-macos` are state-only `kind = "profile"` sibling
units holding `state/home/**` payloads and `state/mise.<profile>.toml` outside
the payload. `~/.config/mise` links to engine `state/global` (native env-gated
`conf.d/<profile>/mise.<profile>.toml` fragments, engine-owned `[dotfiles]`
tracking/locks, and the gitignored `miserc.local.toml` top-level `env`
selection seeded once from `global/presets.toml`: `smorespro` →
`desktop-linux,personal`, `smoreswork` → `desktop-macos,work`, `smortress` →
`personal`, `smoresnet` → `personal`; unknown host common only; `smoresnet`
stays root-only with no dotfiles bootstrap target and existing local selection
is never overwritten). Cross-cutting units (`homelab`, `platform`,
`python-base`, `materia`, `secrets`, `tofu`, `recovery`, `tooling`) stay flat
under `units/`; the workspace, source and guard rules are stated once in
[`docs/conventions.md`](docs/conventions.md#groups-and-unit-identity).

The root uv workspace (`pyproject.toml`, one `uv.lock`) owns the code-bearing
units and pins Python `3.14` to match `.python-version`. Shared primitives and
the `homelab.testing` pytest11 plugin (`repo_root`, `workspace_pyproject`
fixtures) live in `units/homelab` as `homelab-core`; code units are
`homelab-<name>` packages under the `homelab` namespace with pytest suites beside
their unit (for example `units/hosts/server/tests/`). The workspace declares the
flat and grouped member globs and excludes group directories and image-only
units; see the root `pyproject.toml`. `units/python-base` is the shared
Python/uv base image consumed by every Python-bearing image;
`units/agents/agent-runtime` derives from it and `units/agents/assistant`
derives from `agent-runtime`, so both consume it.

`units/materia/state/` is the hand-maintained native Materia repository the
controllers read (`MATERIA_SOURCE_SUBPATH=units/materia/state`): root
`MANIFEST.toml`, `components/<name>/`, and `secrets/vault.yml`. The laptop's
runtime extension recipe lives under `units/hosts/laptop/state/sysext/`. Documentation
is reduced to cross-cutting operations pages under `docs/` with per-unit
`README.md`/`runbook.md` owning unit operations and local checks; component checks
and notes are in `units/materia/README.md` and the reader design in
`units/recovery/README.md`.

## Hard rules

- This repository is human-merge only. Machine changes arrive as pull requests
  from a branch in this repository; a pull request receives no secret beyond the
  default `GITHUB_TOKEN` and the read-only plan credentials, and the write
  `cloudflare` environment remains on `main`. A pull request that changes the
  code deciding what CI runs -- `.github/workflows/`, `.github/actions/`, root
  `mise.toml` or `mise.lock`, any `units/.../mise.toml` at either depth, or
  `units/tooling/src/homelab/tooling/` -- fails
  `homelab-tooling check-ci-owner-guard` unless the actor is the repository
  owner; that review is the gate, and the required `check` job runs the guard
  over the PR diff before `mise run check`. The workflow guards use the same
  path-based rules: `tofu-plan-pr.yml` matches nested `units/.+/mise\.toml$`
  paths, and `user.yml` matches grouped user unit paths while machine workflows
  name no user path.
- No secrets in git, in manifests, or in workflow files. Every secret is
  SOPS+age ciphertext in the one central vault at
  `units/materia/state/secrets/vault.yml`, organized by unit-owner roots
  (`components`, `hosts`, `dotfiles`, `tofu`, `recovery`, plus SOPS metadata)
  and extracted by the operator, boot or unit consumer; `units/secrets/state/`
  holds only the plaintext boot-output index. CI references none.
- Every GitHub Action reference is pinned to a 40-character commit SHA. CI fails
  otherwise (`homelab-tooling check-action-pins`).
- A workflow triggered by `pull_request` must not reference `secrets.*` other
  than `secrets.GITHUB_TOKEN`. `tofu-plan-pr.yml` is the single, checked
  exception: read-only plan credentials only, with the guard markers
  `homelab-tooling check-pr-secret-boundary` requires. Never use
  `pull_request_target` (blocked by default in public repos from 2026-12-02).
- Anything an operator must do by hand goes in the runbook or unit README beside
  the code it operates (`units/hosts/<role>/runbook.md`, `units/materia/README.md`,
  `units/recovery/README.md`, and the other unit docs) with the exact commands;
  no TODO/TBD placeholders.

## Invariants

- The machine is self-contained ([`docs/conventions.md`](docs/conventions.md)):
  no unit, script, image build, or check reads the user-scope `units/dotfiles/`
  group (`units/dotfiles/engine` or a sibling profile) or a `$HOME` path.
  `units/dotfiles/` is the human-interactive environment layered on top,
  imported from `dotfiles` with history, never a build or boot prerequisite.
  The boundary, the naming rule and the ownership map are written once there; the
  public `bootstrap` name's redirect is the one documented exception. Boundary
  checks match full repo-relative user-scope unit paths plus the retired
  `units/user` alias, never bare leaf basenames, and groups never mix scopes.
- Podman Quadlets are the only container control plane. `/etc` is never
  overlaid: runtime config lives under `/usr/share` via an image-shipped symlink,
  or under the component tree Materia installs into `/etc`.
- The boot contract is what must exist before `/var`, the decrypted secrets and
  the network. Greenboot's required check reads
  `units/hosts/server/state/rootfs/usr/share/homelab/greenboot-units.txt` (the image-owned
  subset that must stay active for a green boot), not
  `units/hosts/server/state/rootfs/usr/share/homelab/deploy-units.txt`; the latter is the
  deploy ordering and wait list and also names data units, whose faults are
  non-fatal and never spend the boot counter. A boot-contract change is an image
  change and a maintenance-window reboot (`units/hosts/server/image/Containerfile`).
- The server and edge run the image's Materia controller units
  (`materia-update.service` on smortress, `gateway-update.service` on
  smoresnet). Edge owns no separate Caddyfile or gateway unit source:
  `units/materia/state/components/gateway/` is the sole source for the Caddyfile,
  personal site, `caddy-apply` program, `copyparty.service` and
  `recovery.service`. A fresh or reinstalled edge boots degraded until the first
  controller sync writes `/var/lib/materia/first-sync.complete`; greenboot waits
  for that marker, and `gateway-update.timer` retries at 04:30.
- The laptop is the one host with a signed `systemd-sysext` runtime extension
  (`units/hosts/laptop/state/sysext/payload.tsv`, with the recipe scripts beside it),
  fetched, verified and merged by `sysext-update.timer` and paged on failure.
  Neither the server nor the edge carries a runtime extension.
- Data lives on `tank/raw`, `tank/state` and `tank/cache` under `/var/srv`,
  `/var/lib/state` and `/var/lib/cache`; each backup service's profile is the
  native resticprofile v2 configuration in its component's `profiles.toml` with
  three independent destinations (`ssd`, `hdd`, `r2`). There is no rendered
  backup plane beside the component profiles.
- An agent's data plane is mounted, not replicated: the libraries at their own
  paths and the four API sources as feeds under `/opt/data/feeds` in the personal
  deployment. Which tree an agent reads, what a feed's `state.json` says to a
  reader and how a folder name is encoded on disk are written once in
  [`docs/agent-data-plane.md`](docs/agent-data-plane.md).
- Reachability is Tailscale Serve on the tailnet; nothing binds a public port.
  Cloudflare OpenTofu (`units/tofu/state/`) owns the zone, and the edge runs this
  repository's own signed image (`units/hosts/edge/`). The signature policy is checked
  on every bootc pull, and a hold in the image catalog in `units/tooling/src/homelab/tooling/_catalog.py` names its
  reason beside the pin it keeps; everything else floats on `:latest` behind the
  pre-update snapshot.
- Deploys are pull-only and timer-triggered: `image-update.timer` runs
  `bootc upgrade` (server and edge apply, the laptop and tang stage for a
  person), `sysext-update.timer` merges the laptop extension, and the Materia
  timers sync component state. Greenboot owns the boot verdict.

## Before you commit

```sh
mise install --locked --monorepo   # install pinned tools from mise.lock
mise run check                     # affected workspace tests + lint/format/guards
```

`mise run check` is the one gate used locally, by `.githooks/pre-push` and by CI;
there is no full or scheduled mode. Root `mise.toml` carries the monorepo task
defaults, `affected_ignore = ["README.md", "AGENTS.md", "docs/**"]`, and tools
pinned in `mise.lock`; `config_roots` covers `units/*` plus the explicit group
globs `units/hosts/*`, `units/agents/*` and the user-scope `units/dotfiles/*`
group. The default test
task runs the locked `uv run --locked --all-packages pytest tests` inside each
unit; its source defaults are depth-one only (`../../uv.lock`,
`../../pyproject.toml`), so depth-two code units declare explicit
depth-correct sources (`../../../uv.lock`, `../../../pyproject.toml`, the
canonical local and upstream `^glob` entries). The canonical unit-local sources
and upstream `^glob` sources expand from the workspace task graph; unit docs are
included only by an explicit unit opt-in, and a unit that replaces its test
task sources adds only explicit non-upstream paths it reads. No unit lists its
upstream sources. The gate always
runs affected selection: its diff base is an explicit/CI base, then the
merge-base with `origin/main`, then `HEAD~1`, and it fails closed when none
exists. `git config core.hooksPath .githooks` installs the pre-push hook, which
calls the same command for every push that updates a ref; a push that only
deletes refs runs nothing. CI and the user workflow pass their computed base and
head to the same affected-only check.

The thin check command resolves `MISE_SCOPE` (`all`, `machine` or `user`), runs
`format`, `lint:ruff`, `ty`, `lint:shell`, `lint:actions` and `guards`, then runs
the affected unit `test` tasks. The always-run `[tasks.guards]` task runs the
real-risk CLI guards `homelab-tooling check-action-pins`,
`check-pr-secret-boundary`, `check-sops-drift` and `check-plane-graph`, plus the
pytest guards `units/homelab/tests/test_workspace_dependencies.py`,
`units/homelab/tests/test_task_sources.py`, `test_scope_boundary.py` and
`test_build_cache.py`. Real-risk pytest suites live in the owning unit's
`tests/` and run when affected.

The root test task defaults and the root `format`, `lint:ruff`, `ty`,
`lint:actions`, `lint:shell` and `guards` tasks enable the local task-result
cache (`cache = { enabled = true }`, `outputs = []`); `[settings]` enables
`env_cache = true` and `[settings.task]` bounds the cache with
`cache_max_size = "2GiB"` and `cache_max_age = "14d"`. The tree-wide lint and
guard tasks watch `**/*` minus `.git` and `@gitignore`. The remote cache is the
native `build-cache` Materia component at `https://cache.sammohr.dev`
(`mbx-cache` with a PostgreSQL metadata store, local filesystem blobs on
`tank/cache`, GitHub OIDC, Tailscale Serve and the edge Caddy site). `remote_url`
stays unset so local runs without a GitHub OIDC identity use the local cache
without a warning; `ci.yml` and `user.yml` grant `id-token: write` to `check` and
export `MISE_TASK_CACHE_REMOTE_URL=https://cache.sammohr.dev`,
`MISE_TASK_CACHE_REMOTE_NAMESPACE=smores56/homelab` and
`MISE_TASK_CACHE_REMOTE_OIDC_AUDIENCE=https://cache.sammohr.dev` only on the
`mise run check` step. mise uploads only from protected-branch pushes even in
read-write mode, and `--task-cache local-only` or `read-only` disables remote
access for one run. CI caches mise's checksummed download store at
`$MISE_CACHE_DIR/downloads-cas` with `actions/cache` keyed by `mise.lock` and
sets `jdx/mise-action` `cache: false`; Containerfiles use
`RUN --mount=type=cache` for uv, apt and dnf downloads with no uv `--no-cache`,
`publish-image.yml` uses buildx `type=gha` caches, and `publish-bootc.yml`
passes `build-image --cache-repo` for Buildah's
`ghcr.io/smores56/homelab/<image>-build-cache` layers. The Python tools
(`pytest`, `ruff`, `ty`) come from `uv.lock` and mise.
