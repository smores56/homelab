# homelab

The machine layer of my homelab: the `smortress` server, `smoresnet` edge,
`smorespro` laptop and `smorespi` Tang host, plus the `smoreswork` Mac profile
that carries work-only dotfiles payloads. Machine workloads run as Podman
Quadlets and native Materia state; interactive tooling and desktop configuration
live in the separate user-scope `dotfiles/` tree.

Bootc host images (`server`, `edge`, `laptop`) derive directly from upstream
`ghcr.io/ublue-os/ucore-minimal:stable` and build the tiny `homelab-boot`
Python runtime inline from pinned upstream uv and Debian stages. The laptop adds
three unsigned runtime sysext layers; server and edge have none. Tang is a fresh
Raspberry Pi OS Lite shell bootstrap/config host with no bootc image. There is
no custom python-base, custom agent image, image signer or unit renderer.

The host controllers read the native Materia repository published on the `state` branch at its root (`MATERIA_GIT__BRANCH=state`, no source subpath). Component sources live under `components/<name>/` (`component.toml`, `resources/`, `specs/`, `tests/`) and the central SOPS vault lives at `secrets/vault.yml`; `homelab-control state render` emits the native repository, which CI publishes to the `state` branch. Quadlets, component services and timers, component configs, backup profiles rendered from `components/backups/specs/backups.toml`, and the vault live there. Shared container policy, boot-plane units, greenboot, shell libraries and pins live in
`hosts/shared/`; Cloudflare DNS, Caddy routes and Tailscale policy live
in `tofu/state/`.

## Named sources and documentation

Sources are named by kind: `hosts/<role>/` (`host.toml`, `boot/`, bootc
`image/Containerfile`, package/tests, runbook), `hosts/shared/`,
`components/<name>/`, `images/<name>/` with `images/catalog.toml`,
`packages/{boot,control,proxy,testing,sdlc}/`,
`dotfiles/{engine,profiles/{common,personal,work},targets/{desktop-linux,desktop-macos}}/`,
`secrets/` and `tofu/state/`. There is no `units/` tree or `unit.toml`. The
naming, boundary, layout and ownership rules are stated once in
[`docs/conventions.md`](docs/conventions.md).
Cross-cutting operation pages are indexed by [`docs/README.md`](docs/README.md);
each host's install, operate, recover and prove steps live in its own
`runbook.md`, and component checks and notes live in [`packages/control/README-materia.md`](packages/control/README-materia.md).

Agents propose machine changes by pull request; the owner merges. No PR workflow
can read a secret. Agent working rules are in [`AGENTS.md`](AGENTS.md).

## Local checks

```sh
mise install --locked --monorepo   # pinned Python, uv and lint tools
mise run workspace:sync            # regenerate workspace views after a source change
mise run check                     # tree-wide guards/statics + affected source tests
uv sync --all-packages && uv run pytest   # run workspace tests directly
```

`mise run check` is the one gate shared by local runs, `.githooks/pre-push` and
CI. It resolves its diff base from an explicit/CI base, then the merge-base with
`origin/main`, then `HEAD~1`, and fails closed when none exists. It runs the
always-on guards (`check-action-pins`, `check-pr-secret-boundary`,
`check-sops-drift`, `check-plane-graph`, `check-notify`, `build-check` for each
host, `change-impact --check`, and the workspace/task/scope pytest guards),
tree-wide format, ruff, ty, shell and actionlint checks, then the affected source
test tasks filtered by `MISE_SCOPE` (`all`, `machine` or `user`). The root uv
workspace, mise config roots and build-context lists are generated from source
metadata into `workspace.toml` and the marked sections of `pyproject.toml`,
package `pyproject.toml` files and `mise.toml`; `workspace sync --check` fails
on drift.

CI mirrors the gate in `.github/workflows/check.yml` with a plan job, parallel
statics/guard/affected-test jobs, user-scope lanes, a PR `tofu plan` job, and
one required `check` aggregator. `.github/workflows/publish.yml` plans and calls
the reusable `publish-bootc`, `publish-image` and `publish-sysext` workflows for
the images and unsigned layers this repository builds; `.github/workflows/tofu-apply.yml`
applies a reviewed Cloudflare plan from `main`.
