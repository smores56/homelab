# Agent rules for homelab

## Units

Every unit lives at `units/<unit>/` (depth one) or `units/<group>/<unit>/`
(depth two) with a `unit.toml` carrying only non-inferable facts: required
`kind` (`host`, `app`, `library`, `base-image`, `image`, `materia`, `state`,
`tooling`, `profile` or `user-env`) and `scope` (`machine` or `user`), plus
optional `role`, `publish` or `hosts` metadata. The canonical slots are code
(`pyproject.toml`, `src/homelab/<module>/`, `tests/` together), optional
`mise.toml`, `state/`, `image/`, `shims/`, and `README.md`/`runbook.md`; no
other top-level entries belong in a unit.

Unit identity, groups, profile selection, the root uv workspace, ownership and
the layout map are stated once in
[`docs/conventions.md`](docs/conventions.md#groups-and-unit-identity) and
[`docs/conventions.md`](docs/conventions.md#layout). Do not restate or fork
them here or in unit docs. Shared workspace primitives and the
`homelab.testing` pytest11 plugin (`repo_root`, `workspace_pyproject`) live in
`units/homelab` as `homelab-core`; code units are `homelab-<name>` packages
under the `homelab` namespace.

`units/materia/state/` is the native Materia repository the controllers read
(`MATERIA_SOURCE_SUBPATH=units/materia/state`). Backup service units, timer
templates, `profiles.toml` and manifest backup blocks are rendered from
`units/tooling/src/homelab/tooling/backups.py` and checked in; use
`homelab-tooling backups render`/`check` rather than editing them by hand.

Unit operations belong in each unit's `README.md`/`runbook.md`; cross-cutting
operations pages live flat under `docs/` and are indexed by `docs/README.md`.
Component checks and notes are in `units/materia/README.md`, and the recovery
reader design is in `units/recovery/README.md`.

## Hard rules

- Human-merge only. Machine changes arrive as pull requests from a branch in
  this repository; a pull request receives no secret beyond the default
  `GITHUB_TOKEN` and the read-only plan credentials, and the write
  `cloudflare` environment remains on `main`. A pull request that changes the
  code deciding what CI runs -- `.github/workflows/`, `.github/actions/`, root
  `mise.toml` or `mise.lock`, any `units/.../mise.toml`, or
  `units/tooling/src/homelab/tooling/` -- fails
  `homelab-tooling check-ci-owner-guard` unless the actor is the repository
  owner; the required `check` job runs the guard over the PR diff.
- No secrets in git, in manifests, or in workflow files. Every secret is
  SOPS+age ciphertext in the one central vault at
  `units/materia/state/secrets/vault.yml`; `units/secrets/state/` holds only the
  plaintext boot-output index. CI references none.
- Every GitHub Action reference is pinned to a 40-character commit SHA. CI fails
  otherwise (`homelab-tooling check-action-pins`).
- A workflow triggered by `pull_request` must not reference `secrets.*` other
  than `secrets.GITHUB_TOKEN`. `tofu-plan-pr.yml` is the single, checked
  exception: read-only plan credentials only, with the guard markers
  `homelab-tooling check-pr-secret-boundary` requires. Never use
  `pull_request_target` (blocked by default in public repos from 2026-12-02).
- Repository rulesets/branch protection mark only the `check` job of
  `.github/workflows/check.yml` as required for `main` and merge queue; the
  split `ci.yml`/`user.yml` statuses are retired. A required workflow must not
  use a `paths:` filter, because a path-filtered required check stays pending.
- Anything an operator must do by hand goes in the runbook or unit README beside
  the code it operates (`units/hosts/<role>/runbook.md`, `units/materia/README.md`,
  `units/recovery/README.md`, and the other unit docs) with the exact commands;
  no TODO/TBD placeholders.

## Invariants

- The machine is self-contained; the boundary between machine units and the
  human-interactive `units/dotfiles/` group, including the one `bootstrap`
  exception, is stated in [`docs/conventions.md`](docs/conventions.md#the-boundary).
- Podman Quadlets are the only container control plane. `/etc` is never
  overlaid: runtime config lives under `/usr/share` via an image-shipped symlink,
  or under the component tree Materia installs into `/etc`.
- The boot contract and the files that define it are the bootc image and the
  shared module selection; a boot-contract change is an image change and a
  maintenance-window reboot. Greenboot reads
  `units/hosts/server/state/rootfs/usr/share/homelab/greenboot-units.txt`, not
  `deploy-units.txt` (deploy ordering and wait list, including non-fatal data
  units).
- The server and edge run the image's Materia controller units
  (`materia-update.service`, `gateway-update.service`); edge gateway source is
  only `units/materia/state/components/gateway/`. A fresh edge waits for
  `/var/lib/materia/first-sync.complete`.
- Every host selects `sysext-support`; layers are the named manifests under
  `units/hosts/<role>/state/sysext/layers/<layer>/`. The laptop carries four
  layers (`laptop-desktop-runtime`, `laptop-session-apps`,
  `laptop-credential-apps`, `laptop-network`); other hosts have none and stay
  no-ops. The tang host has no runtime Python or layers, so it renders and
  enables no sysext units. The full delivery rules are in
  [`docs/conventions.md`](docs/conventions.md#delivery).
- Data lives on `tank/raw`, `tank/state` and `tank/cache`; the grouped
  `backups` component's `profiles.toml` is the one native resticprofile v2
  configuration with shared `ssd`, `hdd` and `r2` mixins and targets.
- An agent's data plane is mounted, not replicated; the feed and mount contract
  is [`docs/agent-data-plane.md`](docs/agent-data-plane.md).
- Reachability is Tailscale Serve on the tailnet; nothing binds a public port.
  Cloudflare OpenTofu owns the zone in `units/tofu/state/`, and image holds live
  beside the pins in `units/tooling/src/homelab/tooling/_catalog.py`.
- Deploys are pull-only and timer-triggered: `image-update.timer` runs
  `bootc upgrade` (server and edge apply; laptop and tang stage for a person),
  `sysext-update.timer` updates each configured layer (the laptop's four; no-op
  on server and edge, and tang enables no sysext units), and the Materia timers
  sync component state. Greenboot owns the boot verdict.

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
