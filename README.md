# homelab

The machine layer of my homelab: four bootc hosts (`server`, `edge`, `laptop`,
`tang`) and everything they run headless.

The server image is one immutable uCore bootc image. It ships the boot contract,
host units, programs and configuration directly; the application workloads
(Quadlets, services, timers, component configuration and backup profiles) are
hand-maintained native Materia state under `apps/materia/`, applied over Git by
`materia-update.service`. The edge image ships its boot contract and controller;
its Caddyfile, personal site and gateway units are the `gateway` Materia
component. The laptop adds a signed `systemd-sysext` runtime extension, and the
Tang image is Fedora IoT on arm64. Data lives on ZFS recovery datasets with a
resticprofile backup plane in the components; Tailscale Serve provides
reachability, Cloudflare OpenTofu owns the zone, and the offline checks guard
all of it.

The machine is self-contained: no unit, script, image build, or check reads the
human-interactive domain. That domain lives under `user/`, imported with its
history from the historical `dotfiles` repository, and
[`docs/conventions.md`](docs/conventions.md) is the boundary, the naming rule
and the ownership map the domains share.

Agents propose machine changes by pull request; the owner merges. No PR workflow
can read a secret.

## Units tree (in progress)

The estate is migrating to one `units/<name>/` tree. The root uv workspace
(`pyproject.toml`, one `uv.lock`) owns the code-bearing units; new units follow
the same canonical anatomy:

- `unit.toml`: minimal manifest with only non-inferable facts -- required
  `kind` and `scope` (`machine` or `user`), plus optional `role`, `publish` or
  `hosts` metadata where a workflow needs it.
- optional Python slots: `pyproject.toml`, `src/homelab/<module>/`, `tests/`.
- `state/` for engine-native declarative resources, `image/` for Containerfile
  build contexts, and `README.md`/`runbook.md` for unit operations.

`units/homelab` is the first workspace member (`homelab-core`): shared
primitives in `homelab.core` and the `homelab.testing` pytest plugin with the
`repo_root` and `workspace_pyproject` fixtures. `units/python-base` is the
shared base-image skeleton for the pinned uv-managed Python and uv runtime.
The legacy domains (`hosts/`, `apps/`, `infra/`, `user/`, `tests/`, `secrets/`)
keep their existing layout and migrate in later tasks; meanwhile run
`uv sync --all-packages` and `uv run pytest` for the workspace tests, or
`mise run check` for affected unit tests plus the focused lint and guard tasks.

## Layout

| Domain | Contents |
| --- | --- |
| `hosts/` | The boot contract for each host: `hosts/<host>/` carries its `Containerfile`, `rootfs/`, host `units/systemd/` where it has one, `ignition/` and scripts where it has them, its check(s), tests and `runbook.md`. Hosts own host-only boot files. The server image ships no application Quadlets; edge runtime units are the `gateway` component. |
| `apps/` | `apps/materia/` is the hand-maintained native Materia repository the controllers read (`MATERIA_SOURCE_SUBPATH=apps/materia`): `MANIFEST.toml`, `components/<name>/`, `apps/materia/secrets/vault.yml` and `tests/`. Application packages (`<pkg>/`) hold source, tests and `image/` when the package builds an image. `apps/images/` holds standalone image-only build contexts (`agent-runtime`, `assistant`), and `apps/_shared/` holds shared application Python. |
| `infra/` | Shared infrastructure: `infra/lib/` is the library every host or publisher consumes (container policy and `registries.d`, cosign key, greenboot check and per-host assertions, boot unit templates and host facts, sudoers, ssh keys, shell and installable Python libraries, notify table, sysext recipe, pins); `infra/scripts/` holds CI, deploy, operator scripts and repo-wide checkers with their tests; `infra/tofu/` is the Cloudflare OpenTofu configuration and its tests; `infra/tests/` is the repo-wide lint contract. |
| `user/` | The human-interactive domain: dotfiles, mise environments and user units, imported from `dotfiles` with history and gated by its own `mise run check` (`user/README.md`). |
| `docs/` | Eight flat topic pages: conventions, datasets, apps, recovery kit, agent data plane, recovery reader, secrets and Kanbei-critical (`docs/README.md`). Live operator steps stay in each host's `runbook.md`. |
| `secrets/` | SOPS+age boot/operator ciphertext (`*.json`) and `index.json`, decrypted at boot or by the operator; CI references none. The runtime vault is `apps/materia/secrets/vault.yml`, beside its component source. |
| `tests/` | The gate harness only: skip budgets, fixtures and shared helpers. Suites live beside the package they own. |

## Where do I edit?

| Change | Edit |
| --- | --- |
| New or changed runtime Quadlet, timer, service, component config/script or backup profile | `apps/materia/components/<name>/` and its `MANIFEST.toml` (plus the root `apps/materia/MANIFEST.toml` when a component is added or assigned) |
| Boot image, host-only boot unit/config, Ignition, host check or runbook | `hosts/<host>/` |
| Application source, its tests or its package-built image | `apps/<pkg>/` (`image/` beside the source when it builds an image) |
| App-only image with no application source | `apps/images/<name>/` |
| Shared policy, boot unit template or host facts, shared library and tool pin | `infra/lib/` |
| CI, deploy or operator script, repo-wide checker | `infra/scripts/` |
| Cloudflare DNS, CAA or tailnet policy | `infra/tofu/` |
| Human dotfile, mise environment or user unit | `user/` |
| Topic document, canonical component checks and app notes | `docs/`, with app notes in `docs/apps.md` |

## Local checks

```sh
infra/scripts/install-ci-tools.sh ~/.local/bin   # legacy bats tools and helper binaries
mise install --locked --monorepo                 # pinned Python, uv and lint tools
mise run check                                   # affected unit tests, lint/format and guards
CHECK_FULL=1 mise run check                      # full unit test run
uv sync --all-packages && uv run pytest          # workspace unit tests directly
bats docs/tests/docs.bats                        # documentation references and contract
```

The root `mise.toml` + root uv workspace are the selector: `mise run --affected
test` selects only affected units and their dependents, and CI passes the diff
base/head to the same `mise run check` command. The pre-push hook installs with
`git config core.hooksPath .githooks` and runs `mise run check` against
`origin/main`.
`.github/workflows/tofu-plan-pr.yml` and `tofu-apply.yml` own the `cloudflare`
environment: `tofu-plan` is a read-only drift check on pull requests, and
`tofu-apply` is `workflow_dispatch` only and applies a reviewed plan (SDLC #622).

## Ownership

Every path is owned by `@smores56`. `*.tf`, `.github/`, `infra/lib/` and `hosts/`
are Kanbei-critical: a change there can publish a name in the zone, expose the
Cloudflare token, ship in the OS on a host, or narrow the one required check
(`check`, the job in `.github/workflows/ci.yml`) that lets all of it through.
See `CODEOWNERS` and `docs/kanbei-critical.md`.
