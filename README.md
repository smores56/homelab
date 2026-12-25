# homelab

The machine layer of my homelab: the `smortress` server, `smoresnet` edge,
`smorespro` laptop and `smorespi` Tang host, plus the `smoreswork` Mac profile
that carries work-only dotfiles payloads. Machine workloads run as Podman
Quadlets and native Materia state; interactive tooling and desktop configuration
live in the separate user-scope dotfiles units.

Bootc host images (`server`, `edge`, `laptop`) derive directly from upstream
`ghcr.io/ublue-os/ucore-minimal:stable` and build the tiny boot-helper Python
runtime inline from pinned upstream uv and Debian stages. The laptop adds three
unsigned runtime sysext layers; server and edge have none. Tang is a fresh
Raspberry Pi OS Lite shell bootstrap/config host with no bootc image. There is
no custom python-base, custom agent image, image signer or unit renderer.

The host controllers read the native Materia repository published on the `state` branch at its root (`MATERIA_GIT__BRANCH=state`, no source subpath). Component sources live under `components/<name>/` (`component.toml`, `resources/`, `specs/`) and the central SOPS vault lives at `secrets/vault.yml`; `homelab-tooling state render` emits the native repository, which CI publishes to the `state` branch. Quadlets, component services and timers, component configs, backup profiles rendered from `components/backups/specs/backups.toml`, and the vault live there. Shared container policy, boot-plane units, greenboot and pins live in
`units/platform/state/`; Cloudflare DNS, Caddy routes and Tailscale policy live
in `units/tofu/state/`.

## Units and documentation

Every unit lives at `units/<unit>/` or `units/<group>/<unit>/` and carries a
`unit.toml` with only non-inferable facts. The naming, boundary, layout and
ownership rules are stated once in [`docs/conventions.md`](docs/conventions.md).
Cross-cutting operation pages are indexed by [`docs/README.md`](docs/README.md);
each host's install, operate, recover and prove steps live in its own
`runbook.md`, and component checks and notes live in [`units/materia/README.md`](units/materia/README.md).

Agents propose machine changes by pull request; the owner merges. No PR workflow
can read a secret. Agent working rules are in [`AGENTS.md`](AGENTS.md).

## Local checks

```sh
mise install --locked --monorepo   # pinned Python, uv and lint tools
mise run check                     # tree-wide guards/statics + affected unit tests
uv sync --all-packages && uv run pytest   # run workspace tests directly
```

`mise run check` is the one gate shared by local runs, `.githooks/pre-push` and
CI. It resolves its diff base from an explicit/CI base, then the merge-base with
`origin/main`, then `HEAD~1`, and fails closed when none exists. It runs the
always-on guards (`check-action-pins`, `check-pr-secret-boundary`,
`check-sops-drift`, `check-plane-graph`, `check-notify`, `build-check` for each
host, `change-impact --check`, and the workspace/task/scope pytest guards),
tree-wide format, ruff, ty, shell and actionlint checks, then the affected unit
test tasks filtered by `MISE_SCOPE` (`all`, `machine` or `user`). The root uv
workspace and mise config cover `units/*`, `units/hosts/*` and
`units/dotfiles/*`; group directories and image-only units are excluded.

CI mirrors the gate in `.github/workflows/check.yml` with a plan job, parallel
statics/guard/affected-test jobs, user-scope lanes, a PR `tofu plan` job, and
one required `check` aggregator. `.github/workflows/publish.yml` plans and calls
the reusable `publish-bootc`, `publish-image` and `publish-sysext` workflows for
the images and unsigned layers this repository builds; `.github/workflows/tofu-apply.yml`
applies a reviewed Cloudflare plan from `main`.
