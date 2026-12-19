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
  secrets are SOPS+age ciphertext under `secrets/`, decrypted at boot or by the
  operator; runtime component secrets are the SOPS YAML vault at
  `apps/materia/secrets/vault.yml`. CI references none.
- Every GitHub Action reference is pinned to a 40-character commit SHA. CI fails
  otherwise (`infra/scripts/check/action-pins.sh`).
- A workflow triggered by `pull_request` must not reference `secrets.*` other
  than `secrets.GITHUB_TOKEN`. `tofu-plan-pr.yml` is the single, checked
  exception: read-only plan credentials only, with the guard markers
  `infra/scripts/check/pr-secret-boundary.sh` requires. Never use
  `pull_request_target` (blocked by default in public repos from 2026-12-02).
- `*.tf`, `.github/`, `infra/lib/` and `hosts/` are Kanbei-critical
  (`docs/kanbei-critical.md`). Keep `CODEOWNERS`, that document, and
  `infra/scripts/check/codeowners.sh` in sync.
- Anything an operator must do by hand goes in the runbook beside the code it
  operates (`hosts/server/runbook.md`, `hosts/edge/runbook.md`,
  `hosts/laptop/runbook.md`, `hosts/tang/runbook.md`) with the exact commands;
  no TODO/TBD placeholders.

## Ownership and invariants

- The machine is self-contained ([`docs/conventions.md`](docs/conventions.md)):
  no unit, script, image build, or check reads the `user/` domain or a `$HOME`
  path. `user/` is the human-interactive environment layered on top, imported
  from `dotfiles` with history, never a build or boot prerequisite. The
  boundary, the naming rule, the layout, the owner table and the secrets rule
  are written once there; the public `bootstrap` name's redirect is the one
  documented exception.
- One owner per resource:
  - `apps/materia/` is the hand-maintained native Materia source the controllers
    read over Git with `MATERIA_SOURCE_SUBPATH=apps/materia`: root
    `MANIFEST.toml`, `components/<name>/` (static Quadlets, services, timers,
    component configs and scripts, `profiles.toml`, and each component's
    `MANIFEST.toml`), `apps/materia/secrets/vault.yml` and `tests/`. There is no renderer,
    generator or committed mirror beside the tree; runtime components are edited
    there directly.
  - `hosts/<host>/` owns the boot contract: the image, host-only boot units and
    configs, Ignition, host scripts, checks, tests and runbook. The server image
    ships its boot contract, host units, programs and configs directly; its
    application workloads are native Materia components, not image content.
  - `apps/<pkg>/` owns application source, its tests and `image/` when the
    package builds an image; `apps/images/` holds standalone image-only build
    contexts; `infra/lib/` owns genuinely shared policy, boot unit templates and
    host facts, shared libraries, keys and pins; `docs/` owns flat topic pages;
    `tests/` is the gate harness only. Every suite lives beside the package it
    owns.
- Podman Quadlets are the only container control plane. `/etc` is never
  overlaid: runtime config lives under `/usr/share` via an image-shipped symlink,
  or under the component tree Materia installs into `/etc`.
- The boot contract is what must exist before `/var`, the decrypted secrets and
  the network. Greenboot's required check reads
  `hosts/server/rootfs/usr/share/homelab/greenboot-units.txt` (the image-owned
  subset that must stay active for a green boot), not
  `hosts/server/rootfs/usr/share/homelab/deploy-units.txt`; the latter is the
  deploy ordering and wait list and also names data units, whose faults are
  non-fatal and never spend the boot counter. A boot-contract change is an image
  change and a maintenance-window reboot (`hosts/server/Containerfile`).
- The server and edge run the image's Materia controller units
  (`materia-update.service` on smortress, `gateway-update.service` on
  smoresnet). Edge owns no separate Caddyfile or gateway unit source:
  `apps/materia/components/gateway/` is the sole source for the Caddyfile,
  personal site, `caddy-apply` program, `copyparty.service` and
  `recovery.service`. A fresh or reinstalled edge boots degraded until the first
  controller sync writes `/var/lib/materia/first-sync.complete`; greenboot waits
  for that marker, and `gateway-update.timer` retries at 04:30.
- The laptop is the one host with a signed `systemd-sysext` runtime extension
  (`hosts/laptop/sysext/payload.tsv`), fetched, verified and merged by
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
  Cloudflare OpenTofu (`infra/tofu/`) owns the zone, and the edge runs this
  repository's own signed image (`hosts/edge/`). The signature policy is checked
  on every bootc pull, and a hold in `infra/scripts/quadlet-images.sh` names its
  reason beside the pin it keeps; everything else floats on `:latest` behind the
  pre-update snapshot.
- Deploys are pull-only and timer-triggered: `image-update.timer` runs
  `bootc upgrade` (server and edge apply, the laptop and tang stage for a
  person), `sysext-update.timer` merges the laptop extension, and the Materia
  timers sync component state. Greenboot owns the boot verdict.

## Before you commit

```sh
tests/gate.sh plan --base origin/main   # which targets would run, and why
tests/gate.sh run --base origin/main    # run them
tests/gate.sh status                    # last run, and the slowest targets
```

`tests/gate.sh` selects and executes through Pants: a diff's targets come from
`pants --changed-since=<merge-base> --changed-dependents=transitive list` scoped
to `hosts:: apps:: infra:: tests:: docs::`, and `pants test` runs them. It keeps
the worktree and machine admission locks, the per-target skip check, the
machine-local timing ledger and result folding; `plan` reports the selection
source (`affected`, `full`, or `fallback` when an unowned path falls open to
everything).

The checked-in Pants `BUILD` target graph is the only selector. A changed
existing path with no owner fails closed through
`infra/scripts/check/pants-ownership.py`; deleted, renamed-away and
Pants-invisible paths fall back to the full suite with a recorded reason. File
owners and suite targets live beside what they read: non-host file and suite
targets in the domain `BUILD` files, host non-test file targets in
`hosts/BUILD`, host test file and suite targets in
`hosts/{server,edge,laptop,tang}/tests/BUILD`, user file targets in `user/BUILD`
and user test file and suite targets in `user/tests/BUILD`. The checked-in root
`BUILD` owns the root-level file targets, workspace and remote environments.
When adding a file or suite, add its file owner and target dependencies to the
BUILD file beside it. `mise run pants -- --changed-since=origin/main
--changed-dependents=transitive test` runs what a diff selects, and
`mise run pants -- test ::` runs the full graph. CI selects the changed machine
targets through Pants and runs them through `infra/scripts/remote-pants.sh`; a
run with no diff executes the full machine graph (`hosts:: apps:: infra::
tests:: docs::`). User selection stays in `user::` and never installs the user
toolchain in machine jobs.

Most bats suites read the checkout and `.git`, so they run in a Pants workspace
environment and are never cached; their checked-in targets set `workdir="/"`, an
explicit timeout, `cache_scope="session"`, declared `execution_dependencies`,
`tools`, and the managed vendored assertion libraries under `tests/vendor/bats`.
Explicit `shell_source` targets declare variable-expanded source paths shell
inference cannot see. Shared test helpers are split into focused files so a
change selects the suites that load them. `tests/AGENTS.md` documents the workspace/sandbox target contract;
`infra/scripts/check/pants-target-policy.py` enforces it in the gate and CI,
failing a workspace target without `cache_scope="session"` or a hermetic target
that opts out of the sandbox fallback. The hermetic spike in
`hosts/server/tests/BUILD` runs `state-snapshot.bats` in the default sandbox
instead, with `CHROOT={chroot}` root resolution in `tests/helpers.bash`, explicit
dependencies and tools, a real timeout, and `tests/bats-target.sh` running
`tests/skips.sh` against the JUnit report before a success can be cached.
Checked-in Python targets live in `apps/BUILD` and `infra/lib/python/BUILD`;
remote Pants execution goes through `infra/scripts/remote-pants.sh` with local
fallback. A skip is not a pass: every suite that skips needs a row in
`tests/skips.tsv` (`suite<TAB>max<TAB>reason`), enforced by `tests/skips.sh`.

`git config core.hooksPath .githooks` installs the pre-push hook, which runs
`tests/gate.sh run --base origin/main`. A push that updates `main` runs the full
plan; a feature branch runs the suites its diff selects; a push that only
deletes refs runs nothing. `GATE_FULL=1` forces the full plan, `BATS_JOBS` sizes
the Pants process pool, `GATE_SLOTS` (default 2) bounds concurrent gates on this
machine, and `GATE_LOCK_TIMEOUT`/`GATE_ADMIT_TIMEOUT` bound the waits for the
worktree and a slot.

`pytest -q` from the root runs the Python unit suites beside their packages
(`infra/lib/python/data_plane/tests/`, `infra/lib/python/recovery/tests/`,
`apps/<pkg>/tests/`), selected by `pyproject.toml`; the checked-in Pants Python
targets own the same files, so the local gate and CI run the changed ones
through Pants. `uv.lock` pins tools and test dependencies; its dev group mirrors
`infra/lib/python/recovery/requirements.lock`, and the Python resolve's allowed
tools live in `3rdparty/python/BUILD`.

The suites need the tools CI installs: on a fresh host run
`infra/scripts/install-ci-tools.sh ~/.local/bin` and put it on PATH. That installs
`uv`; the Python tools (`pytest`, `ruff`, `ty`) come from `uv.lock`, so run them
as `uv run --frozen <tool>`. It also fills `$XDG_DATA_HOME/bats` with the
assertion libraries the `.bats` suites load, installs `actionlint`, and
`INSTALL_PANTS=1` adds Pants; `INSTALL_TOOLS=pants
infra/scripts/install-ci-tools.sh ~/.local/bin` installs only the pinned Pants
binary. The formatters and checkers are the tree's own:
`uv run --frozen ruff format`, `uv run --frozen ruff check` (`pyproject.toml`),
`uv run --frozen ty check`, `shfmt` with `.editorconfig`, and
`tofu fmt -check -recursive infra/tofu`. `infra/tests/lint.bats` runs them; CI's
`check` job runs them whenever a path they cover changes.

Behavioural suites are `.bats` files run by bats; a new one needs a checked-in
Pants `test_shell_command` target and its file owner in the BUILD file beside
the suite. Suites live beside the package they own, not in `tests/`: that
directory is the harness.
