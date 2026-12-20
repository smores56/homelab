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
human-interactive domain. That domain lives under `units/user/`, imported with
its history from the historical `dotfiles` repository, and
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

`units/homelab` is the shared core workspace member (`homelab-core`): shared
primitives in `homelab.core` and the `homelab.testing` pytest plugin with the
`repo_root` and `workspace_pyproject` fixtures. `units/platform` is the shared
cross-host policy and boot-plane unit (`homelab-platform`): container policy,
greenboot, host facts, notify table, SSH keys, sudoers, systemd templates,
shared pins, the shared shell table readers and the boot-plane renderer.
`units/python-base` is the shared base image for the pinned uv-managed Python
and uv runtime, published as `ghcr.io/smores56/homelab/python-base:latest`. `units/tofu` owns the Cloudflare OpenTofu
configuration under `state/` and its pytest suite under `tests/`, and
`units/secrets` carries the machine SOPS+age ciphertext and index state under
`units/secrets/state/`. Application packages live under `units/<app>/`, and
image-only units (`units/agent-runtime/`, `units/assistant/`) carry just
`image/`, `unit.toml` and `README.md`; `units/user/` owns the human-interactive
state; the legacy domain `infra/lib/sysext/` keeps its existing layout and
migrates in a later task;
meanwhile run `uv sync --all-packages` and `uv run pytest` for the workspace
tests, or `mise run check` for affected unit tests plus the focused lint and
guard tasks.

## Layout

| Domain | Contents |
| --- | --- |
| `units/<host>/` | The boot contract for each host: `units/<host>/` carries its `image/Containerfile`, `state/` (`rootfs/`, host `systemd/` where it has one, `ignition/`, `scripts/`, `pins.env` and `sysext/` where they exist), its check module under `src/homelab/<host>/`, `tests/` and `runbook.md`. Hosts own host-only boot files. The server image ships no application Quadlets; edge runtime units are the `gateway` component. |
| `units/materia/` | `units/materia/state/` is the hand-maintained native Materia repository the controllers read (`MATERIA_SOURCE_SUBPATH=units/materia/state`): `MANIFEST.toml`, `components/<name>/`, `secrets/vault.yml`; `units/materia/tests/` holds its suites. |
| `units/<app>/` | Application units (`agent-egress`, `agent-media`, `data-plane`, `recovery`, `tinyfish-proxy`) hold `src/homelab/<module>/`, `tests/`, `unit.toml`, `pyproject.toml`, and `image/` where the unit builds an image. |
| `units/<image>/` | Image-only build contexts (`agent-runtime`, `assistant`) hold `image/`, `unit.toml` and `README.md`, with no application source. |
| `infra/` | Legacy shared infrastructure still migrating into units: `infra/lib/sysext/` holds the laptop sysext recipe and `infra/tests/` is the remaining lint contract until later tasks. |
| `units/user/` | The human-interactive domain: dotfiles, mise environments, user secrets and Python CLIs in `state/` and `src/homelab/user/`, imported from `dotfiles` with history (`units/user/README.md`). |
| `docs/` | Seven flat topic pages: conventions, datasets, apps, recovery kit, agent data plane, recovery reader and secrets (`docs/README.md`). Live operator steps stay in each host's `runbook.md`. |
| `units/secrets/state/` | SOPS+age boot/operator ciphertext (`*.json`) and `index.json`, decrypted at boot or by the operator; CI references none. The runtime vault is `units/materia/state/secrets/vault.yml`, beside its component source. |
| `tests/` | Shared test fixtures only. Suites live beside the package they own. |

## Where do I edit?

| Change | Edit |
| --- | --- |
| New or changed runtime Quadlet, timer, service, component config/script or backup profile | `units/materia/state/components/<name>/` and its `MANIFEST.toml` (plus the root `units/materia/state/MANIFEST.toml` when a component is added or assigned) |
| Boot image, host-only boot unit/config, Ignition, host check or runbook | `units/<host>/` (`image/`, `state/`, `src/`, `tests/`, `runbook.md`) |
| Application source, its tests or its package-built image | `units/<app>/` (`src/homelab/<module>/`, `tests/`, `image/` when it builds an image) |
| Image-only unit with no application source | `units/<image>/` (`image/`, `unit.toml`, `README.md`) |
| Shared policy, boot unit template or host facts, shared library and tool pin | `units/platform/` |
| CI, deploy or operator script, repo-wide checker | `infra/scripts/` |
| Cloudflare DNS, CAA or tailnet policy | `units/tofu/state/` |
| Human dotfile, mise environment or user unit | `units/user/` (`units/user/state/` for dotfiles and mise configs) |
| Topic document, canonical component checks and app notes | `docs/`, with app notes in `docs/apps.md` |

## Local checks

```sh
uv run --locked --all-packages homelab-tooling install-ci-tools ~/.local/bin   # legacy bats tools and helper binaries
mise install --locked --monorepo                 # pinned Python, uv and lint tools
mise run check                                   # affected unit tests, lint/format and guards
uv sync --all-packages && uv run pytest          # workspace unit tests directly
```

The root `mise.toml` + root uv workspace are the selector: `mise run check`
always runs affected selection, with canonical unit-local and upstream `^glob`
sources, unit docs opt-in and root cross-cutting docs in `affected_ignore`
(`.github/**` stays selectable). The diff base resolves as an explicit/CI base,
then merge-base `origin/main`, then `HEAD~1`, failing closed when none exists;
there is no full or scheduled mode. The pre-push hook installs with
`git config core.hooksPath .githooks` and runs the same `mise run check`; CI
passes its computed base/head to it.
`.github/workflows/tofu-plan-pr.yml` and `tofu-apply.yml` own the `cloudflare`
environment: `tofu-plan` is a read-only drift check on pull requests, and
`tofu-apply` is `workflow_dispatch` only and applies a reviewed plan (SDLC #622).
