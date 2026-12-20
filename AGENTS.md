# Agent rules for homelab

## Units tree (in progress)

The estate is migrating to one `units/<name>/` tree. Every unit has the same
canonical anatomy: `unit.toml` with only non-inferable facts (required `kind`
and `scope` of `machine` or `user`, optional `role`, `publish` or `hosts`
metadata), optional `pyproject.toml` + `src/homelab/<module>/` + `tests/`,
`state/` for engine-native declarative resources, `image/` for Containerfile
build contexts, and `README.md`/`runbook.md` where operations exist.
Engine-native trees keep their own layout inside `state/`.

The root uv workspace (`pyproject.toml`, one `uv.lock`) owns the code-bearing
units and pins Python `3.14` to match `.python-version`; shared primitives and
the `homelab.testing` pytest plugin live in `units/homelab`, and
`units/python-base` owns the pinned uv-managed Python/uv runtime shared by
Python-bearing images. Root `mise.toml` carries the monorepo task defaults and
tool pins; `mise run check` remains the gate entry point. Workspace tests run
with `uv sync --all-packages` then `uv run pytest`. The legacy domains and
their ownership notes below remain until their migration tasks move them; do
not add a second ownership table for the new units.

## Hard rules

- This repository is human-merge only. Machine changes arrive as pull requests
  from a branch in this repository; a pull request receives no secret beyond the
  default `GITHUB_TOKEN` and the read-only plan credentials, and the write
  `cloudflare` environment remains on `main`. A pull request that changes
  `.github/` or `infra/scripts/` plans only when the actor is the owner; that review
  is the gate.
- No secrets in git, in manifests, or in workflow files. Boot and operator
  secrets are SOPS+age ciphertext under `units/secrets/state/`, decrypted at boot or by the
  operator; runtime component secrets are the SOPS YAML vault at
  `units/materia/state/secrets/vault.yml`. CI references none.
- Every GitHub Action reference is pinned to a 40-character commit SHA. CI fails
  otherwise (`homelab-tooling check-action-pins`).
- A workflow triggered by `pull_request` must not reference `secrets.*` other
  than `secrets.GITHUB_TOKEN`. `tofu-plan-pr.yml` is the single, checked
  exception: read-only plan credentials only, with the guard markers
  `homelab-tooling check-pr-secret-boundary` requires. Never use
  `pull_request_target` (blocked by default in public repos from 2026-12-02).
- Anything an operator must do by hand goes in the runbook beside the code it
  operates (`units/server/runbook.md`, `units/edge/runbook.md`,
  `units/laptop/runbook.md`, `units/tang/runbook.md`) with the exact commands;
  no TODO/TBD placeholders.

## Ownership and invariants

- The machine is self-contained ([`docs/conventions.md`](docs/conventions.md)):
  no unit, script, image build, or check reads the `units/user/` domain or a
  `$HOME` path. `units/user/` is the human-interactive environment layered on
  top, imported from `dotfiles` with history, never a build or boot prerequisite. The
  boundary, the naming rule, the layout, the owner table and the secrets rule
  are written once there; the public `bootstrap` name's redirect is the one
  documented exception.
- One owner per resource:
  - `units/materia/state/` is the hand-maintained native Materia source the controllers
    read over Git with `MATERIA_SOURCE_SUBPATH=units/materia/state`: root
    `MANIFEST.toml`, `components/<name>/` (static Quadlets, services, timers,
    component configs and scripts, `profiles.toml`, and each component's
    `MANIFEST.toml`), `units/materia/state/secrets/vault.yml` and `tests/`. There is no renderer,
    generator or committed mirror beside the tree; runtime components are edited
    there directly.
  - `units/<host>/` owns the boot contract: the image under `image/`, host-only
    boot units and configs under `state/`, Ignition, host scripts, the check
    module under `src/homelab/<host>/`, tests and runbook. The server image
    ships its boot contract, host units, programs and configs directly; its
    application workloads are native Materia components, not image content.
  - `units/<app>/` owns application source (`src/homelab/<module>/`), its
    tests and `image/` when the unit builds an image; image-only build contexts
    live under `units/<image>/` (`agent-runtime`, `assistant`) with their
    `image/`, `unit.toml` and README; `units/platform/` owns
    genuinely shared policy, boot unit templates and host facts, shared
    libraries, keys and pins; the remaining `infra/lib/sysext/` tree migrates
    in a later task; `docs/` owns flat topic pages; `tests/` holds shared test
    fixtures only. Every suite lives beside the package it owns.
- Podman Quadlets are the only container control plane. `/etc` is never
  overlaid: runtime config lives under `/usr/share` via an image-shipped symlink,
  or under the component tree Materia installs into `/etc`.
- The boot contract is what must exist before `/var`, the decrypted secrets and
  the network. Greenboot's required check reads
  `units/server/state/rootfs/usr/share/homelab/greenboot-units.txt` (the image-owned
  subset that must stay active for a green boot), not
  `units/server/state/rootfs/usr/share/homelab/deploy-units.txt`; the latter is the
  deploy ordering and wait list and also names data units, whose faults are
  non-fatal and never spend the boot counter. A boot-contract change is an image
  change and a maintenance-window reboot (`units/server/image/Containerfile`).
- The server and edge run the image's Materia controller units
  (`materia-update.service` on smortress, `gateway-update.service` on
  smoresnet). Edge owns no separate Caddyfile or gateway unit source:
  `units/materia/state/components/gateway/` is the sole source for the Caddyfile,
  personal site, `caddy-apply` program, `copyparty.service` and
  `recovery.service`. A fresh or reinstalled edge boots degraded until the first
  controller sync writes `/var/lib/materia/first-sync.complete`; greenboot waits
  for that marker, and `gateway-update.timer` retries at 04:30.
- The laptop is the one host with a signed `systemd-sysext` runtime extension
  (`units/laptop/state/sysext/payload.tsv`), fetched, verified and merged by
  `sysext-update.timer` and paged on failure. Neither the server nor the edge
  carries a runtime extension.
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
  repository's own signed image (`units/edge/`). The signature policy is checked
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

`mise run check` is the one gate used locally, by pre-push and by CI. Root
`mise.toml` carries the monorepo task defaults, the locked
`uv run --locked --all-packages pytest tests` test task and tools pinned in
`mise.lock`; the root uv workspace (`pyproject.toml`, `uv.lock`) owns the
code-bearing units under `units/*`. Shared test sources cover the canonical
unit-local slots and the upstream `^glob` inputs, excluding unit docs and
upstream test modules; root `README.md`, `AGENTS.md` and `docs/**` are in
`affected_ignore`, while `.github/**` stays selectable for guard tests. The
gate always runs affected selection: its diff base is an explicit/CI base, then
the merge-base with `origin/main`, then `HEAD~1`, and it fails closed when none
exists. There is no full or scheduled mode. The check also runs
`ruff format --check`, `ruff check`, `ty check`, `actionlint`, shfmt/shellcheck
for the shell tree, and the retained security/drift guards under
`infra/scripts/check/`.

`git config core.hooksPath .githooks` installs the pre-push hook, which calls
`mise run check` for every push that updates a ref; a push that only deletes
refs runs nothing. The same affected-only check runs in CI.

The legacy `.bats` suites remain until their migration/prune tasks; they are
not selected by the new gate. New tests are pytest suites under
`units/*/tests/`, run by `uv run pytest` from the root after
`uv sync --all-packages`. `homelab-tooling install-ci-tools` still installs
the legacy bats tooling and helper binaries for those ports; the Python tools
(`pytest`, `ruff`, `ty`) come from `uv.lock` and mise.
