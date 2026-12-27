# Agent rules for homelab

## Sources

The repository is organized by named source kind: there is no `units/` tree, no
`unit.toml` manifest and no `hosts.toml`. Every source lives under a named
top-level tree: `hosts/<role>/` (or `hosts/shared/`), `components/<name>/`,
`images/<name>/`, `packages/<name>/`, `dotfiles/{engine,profiles,targets}/`,
plus `secrets/`, `tofu/state/` and `docs/`. Each kind carries only its own
metadata: `hosts/<role>/host.toml` (`role`, `hostname`),
`components/<name>/component.toml` (`Hosts` plus manifest inputs),
`images/catalog.toml` (the single image table), and each workspace package's
`pyproject.toml` (including `[tool.homelab.workspace] test_inputs` for its
shared-workspace test inputs). Run `mise run workspace:sync` after adding or
moving a source; `workspace sync --check` guards generated drift.

Source identity, the named layout, ownership and the workspace rules are stated
once in [`docs/conventions.md`](docs/conventions.md#named-source-layout) and
[`docs/conventions.md`](docs/conventions.md#layout). Do not restate or fork
them here or in source docs. The `homelab.testing` pytest11 plugin
(`repo_root`, `workspace_pyproject`) lives in `packages/testing`; machine
tooling is `homelab-control` in `packages/control`, split into `inventory`,
`render`, `release`, `verify`, `operate` and `cli`; the remaining distributions
are `homelab-boot`, `homelab-proxy` and `homelab-sdlc`.

The host controllers read the native Materia repository published on the `state` branch at its root (`MATERIA_GIT__BRANCH=state`, no source subpath). Component sources live under `components/<name>/` (`component.toml`, `resources/`, `specs/`, `tests/`); the pure renderer (`homelab-control state render`/`check`) emits the native manifests, resources, backup units/profiles and vault into the `state` branch. Never hand-edit generated native files on `main`.

Source operations belong in each source's `README.md`/`runbook.md`; cross-cutting
operations pages live flat under `docs/` and are indexed by `docs/README.md`.
Component checks and notes are in `packages/control/README-materia.md`, and the recovery
reader design is in `images/recovery/README.md`.

## Hard rules

- Human-merge only. Machine changes arrive as pull requests from a branch in
  this repository; a pull request receives no secret beyond the default
  `GITHUB_TOKEN` and the read-only plan credentials, and the write
  `cloudflare` environment remains on `main`. CI changes are owner-reviewed:
  `.github/workflows/tofu-plan-pr.yml` refuses a non-owner actor when a pull
  request changes CI code, and the owner merges.
- No secrets in git, in manifests, or in workflow files. Every secret is
  SOPS+age ciphertext in the one central vault at
  `secrets/vault.yml`; `secrets/index.json` holds the plaintext boot-output
  index. CI references none.
- Every GitHub Action reference is pinned to a 40-character commit SHA. CI fails
  otherwise (`homelab-control check-action-pins`).
- A workflow triggered by `pull_request` must not reference `secrets.*` other
  than `secrets.GITHUB_TOKEN`. `tofu-plan-pr.yml` is the single, checked
  exception: read-only plan credentials only, with the guard markers
  `homelab-control check-pr-secret-boundary` requires. Never use
  `pull_request_target` (blocked by default in public repos from 2026-12-02).
- Repository rulesets/branch protection mark only the `check` job of
  `.github/workflows/check.yml` as required for `main` and merge queue; the
  split `ci.yml`/`user.yml` statuses are retired. A required workflow must not
  use a `paths:` filter, because a path-filtered required check stays pending.
- Anything an operator must do by hand goes in the runbook or source README beside
  the code it operates (`hosts/<role>/runbook.md`, `packages/control/README-materia.md`,
  `images/recovery/README.md`, and the other source docs) with the exact commands;
  no TODO/TBD placeholders.

## Invariants

- The machine is self-contained; the boundary between machine sources and the
  human-interactive `dotfiles/` tree, including the one `bootstrap`
  exception, is stated in [`docs/conventions.md`](docs/conventions.md#the-boundary).
- Podman Quadlets are the only container control plane. `/etc` is never
  overlaid: runtime config lives under `/usr/share` via an image-shipped symlink,
  or under the component tree Materia installs into `/etc`.
- The boot contract and the files that define it are the committed host
  Containerfile, `hosts/<role>/boot/` and `hosts/shared/`; a boot-contract change
  is an image change and a maintenance-window reboot. Greenboot reads
  `hosts/server/boot/rootfs/usr/share/homelab/greenboot-units.txt`, not
  `deploy-units.txt` (deploy ordering and wait list, including non-fatal data
  units).
- The server and edge run the image's Materia controller units
  (`materia-update.service`, `gateway-update.service`); edge gateway source is
  only `components/gateway/resources/`. A fresh edge waits for
  `/var/lib/materia/first-sync.complete`.
- Only the laptop carries runtime extensions: the named unsigned layer
  manifests under `hosts/laptop/layers/<layer>/` are exactly
  `laptop-desktop-runtime`, `laptop-session-apps` and
  `laptop-credential-apps`; other hosts have none. The tang host is a
  Raspberry Pi OS Lite shell/config host with no bootc image or sysext units.
  The full delivery rules are in
  [`docs/conventions.md`](docs/conventions.md#delivery).
- Data lives on `tank/raw`, `tank/state` and `tank/cache`; the grouped
  `backups` component's `profiles.toml` is the one native resticprofile v2
  configuration with shared `ssd`, `hdd` and `r2` mixins and targets.
- An agent reads mounted raw datasets directly; the collector and mount contract
  is [`docs/collectors.md`](docs/collectors.md).
- Reachability is Tailscale Serve on the tailnet; nothing binds a public port.
  Cloudflare OpenTofu owns the zone in `tofu/state/`, and image holds live
  beside the pins in `images/catalog.toml`.
- Deploys are pull-only and timer-triggered: `image-update.timer` runs
  `bootc upgrade` (server and edge apply; laptop stages for a person),
  `sysext-update.timer` updates each configured layer (the laptop's three; no-op
  on server and edge), and the Materia timer backstop syncs component state.
  Greenboot owns the boot verdict.

## Before you commit

```sh
mise install --locked --monorepo   # install pinned tools from mise.lock
mise run check                     # affected workspace tests + lint/format/guards
```

`mise run check` is the one gate used locally, by `.githooks/pre-push`
(`git config core.hooksPath .githooks`), and by CI. It resolves its diff base
from an explicit/CI base, then the merge-base with `origin/main`, then
`HEAD~1`, and fails closed when none exists. It always runs the planned
format/lint/type/shell/action checks and guards and the affected scope-filtered
tests; see [`docs/conventions.md`](docs/conventions.md#enforcement) for the
guards and [`README.md`](README.md#local-checks) for task defaults, caching and
the consolidated `check.yml` wiring.
