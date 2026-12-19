# Agent rules for homelab

## Hard rules

- This repository is human-merge only. Machine changes arrive as pull requests
  from a branch in this repository; a pull request receives no secret beyond the
  default `GITHUB_TOKEN` and the read-only plan credentials, and the write
  `cloudflare` environment remains on `main`. A pull request that changes
  `.github/` or `infra/scripts/` plans only when the actor is the owner; that review
  is the gate.
- No secrets in git, in manifests, or in workflow files. Secrets are SOPS+age
  ciphertext under `secrets/` and are decrypted at boot or by the operator; CI
  references none.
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
  operates (`hosts/server/runbook.md`, `hosts/laptop/runbook.md`,
  `hosts/edge/runbook.md`) with the exact commands; no TODO/TBD placeholders.

## Machine conventions

- The machine is self-contained ([`docs/conventions.md`](docs/conventions.md)):
  no unit, script, image build, or check reads the `user/` domain or a `$HOME`
  path. `user/` is the human-interactive environment layered on top, imported
  from `dotfiles` with history, never a build or boot prerequisite. The
  boundary, the naming rule, the layout, and the secrets rule are written once
  in that page; the public `bootstrap` name's redirect is its one documented
  exception.
- One immutable uCore bootc host, configured by this repository alone: `hosts/server/`
  builds it, `hosts/server/units/` and `hosts/server/rootfs/` are what boots (`hosts/server/runbook.md`).
  There is no configuration-management layer beside the image: the server, edge
  and tang images are declarative, and nothing writes a host by hand.
- Podman Quadlets are the only container control plane. The boot contract is
  what must exist before `/var`, the decrypted secrets and the network: a change
  to it is an image change and a maintenance-window reboot
  (`hosts/server/Containerfile`), and greenboot's list is the objective test
  (`hosts/server/rootfs/usr/share/homelab/deploy-units.txt`). The server image
  ships its workload units, Quadlets, user units, programs and configs directly;
  the laptop is the one host that also carries a signed `systemd-sysext` runtime
  plane for its compositor stack (`hosts/laptop/sysext/payload.tsv`), which
  `sysext-update.timer` fetches, merges, verifies and pages on failure. `/etc`
  is never overlaid, so runtime config lives under `/usr/share` and an
  image-shipped symlink is how `/etc` points at it.
  `infra/scripts/check/publish-scope.sh` decides which side a path is, and the
  publish triggers follow it. A hold names its reason beside the pin it keeps;
  everything else floats on `:latest` behind the pre-update snapshot.
- Data lives on ZFS recovery datasets under `/var/srv` and `/var/lib`, each with
  a readiness unit that proves the mount. Backup is the generated resticprofile
  plane — three independent repositories, one profile per service per
  destination (`hosts/server/runbook.md`).
- An agent's data plane is mounted, not replicated: the libraries at their own
  paths and the four API sources as feeds under `/opt/data/feeds` in the personal
  deployment. Which tree an agent reads, what a feed's
  `state.json` says to a reader and how a folder name is encoded on disk are
  written once in [`docs/agent-data-plane.md`](docs/agent-data-plane.md).
- Reachability is Tailscale Serve on the tailnet; nothing binds a public port.
  Cloudflare OpenTofu (`infra/tofu/`) owns the zone, and the VPS runs this
  repository's own signed image, `hosts/edge/` (`hosts/edge/runbook.md`).
- `apps/` holds the source and unit tests of the image packages. Deploys are
  pull-only and timer-triggered: `image-update.timer` runs `bootc upgrade` for
  the boot plane, and on the laptop `sysext-update.timer` merges its signed
  runtime extension. greenboot owns the boot verdict.

## Before you commit

```sh
tests/gate.sh plan --base origin/main   # which suites would run, and why
tests/gate.sh run --base origin/main    # run them
tests/gate.sh status                    # last run, and the slowest suites
```

`run` orders the suites longest-first from a per-machine ledger
(`${XDG_CACHE_HOME:-$HOME/.cache}/homelab-gate/<repo>/timings.json`, never
committed), executes them in one bats process with junit output in a fresh
directory, and folds the times back. Nothing is cached and nothing is skipped:
every suite the plan prints executes. `plan` also says where the selection came
from — `affected`, `full`, or `fallback` when a changed path no row claims and
the table's safety net ran everything.

`pytest -q` from the root runs the unit suites that live beside their packages
(`infra/lib/python/data_plane/tests/`, `apps/<package>/tests/`), selected by
`pyproject.toml`; CI's one `check` job runs them when the diff touches a path
pytest reads — `pyproject.toml`, anything under a `testpaths` root (`infra/lib/python/`,
`apps/`), or a pytest config file — and the local gate runs the same
`tests/pytest-dirs.sh` selection through a cached uv environment. `uv.lock`
pins the tools and the test dependencies; its dev group mirrors
`infra/lib/python/recovery/requirements.lock`, which the operator blob still reads.
A skip is not a pass: every suite that skips
needs a row in `tests/skips.tsv` (`suite<TAB>max<TAB>reason`), and
`tests/skips.sh` fails a run that skips without one or over its budget.

`git config core.hooksPath .githooks` installs the pre-push hook, which runs
`tests/gate.sh run --base origin/main`. A push that updates `main` runs the
full plan, because that is the tree the next reader starts from; a feature
branch runs the suites its diff selects; a push that only deletes refs runs
nothing. `GATE_FULL=1` forces the full plan, `BATS_JOBS` sizes the bats pool,
`GATE_SLOTS` (default 2) bounds concurrent gates on this machine, and
`GATE_LOCK_TIMEOUT`/`GATE_ADMIT_TIMEOUT` bound the waits for the worktree and
a slot. A table edit that drops a row token is a deliberate coverage loss:
`tests/tags.bats` rejects it unless `tests/tags-shrink.tsv` names the vanished
`tag<TAB>pattern`; an ack added by the change must name a current drop or it
fails as stale, while an inherited ack stays durable.

`tests/tags.tsv` maps changed paths to suites and is the only selector: a path
no row claims selects every suite, so a new file cannot fall through to a green
run that tested nothing. `tests/tags.bats` holds the table to the tree, so a
suite without a row fails instead of running nowhere. CI reads the same table
through `tests/tags.sh`: one `check` job selects the suites a diff needs and
runs exactly those files, so there is no per-area job list to keep in sync.

`pants.toml` and `infra/scripts/pants-build.py` turn the same table into a Pants
target graph. The checked-in bats targets and their file owners under `apps/`,
`docs/`, `infra/`, `tests/`, `hosts/`, and `user/` are generated by
`infra/scripts/pants-bats-targets.py`: non-host file and suite targets live in
the domain `BUILD` files, host non-test file targets live in `hosts/BUILD`, and
host test file and suite targets live in
`hosts/{server,edge,laptop,tang}/tests/BUILD`; user file targets live in
`user/BUILD` and user test file and suite targets live in `user/tests/BUILD`,
generated from `user/tests/tags.tsv`. The root
`BUILD` stays generated and gitignored for the remaining root-level file
targets and out-of-domain graph. `mise run
pants -- --changed-since=origin/main --changed-dependents=transitive test` runs
what a diff selects, and `mise run pants -- test ::` runs the full suite. Machine
CI scopes its Pants invocations to `hosts:: apps:: infra:: tests:: docs::` so it
never runs or installs the user toolchain, while user selection uses `user::`.
Run the generators (`python3 infra/scripts/pants-build.py` and, after changing
the table, `python3 infra/scripts/pants-bats-targets.py`) before a direct
`pants` invocation rather than reading a stale graph. CI's `check` regenerates
the root graph and refuses a diff whose Pants targets and `tests/tags.sh`
suites disagree, so neither reader can narrow the other silently; a run with no
diff (the nightly, a dispatch) executes the full machine graph
(`test hosts:: apps:: infra:: tests:: docs::`) instead of the bats runner.
Most bats suites still read the checkout and `.git`, so they run in a Pants
workspace environment and are never cached; their checked-in targets set
`workdir="/"`, an explicit timeout, `cache_scope="session"`, declared
`execution_dependencies`, `tools`, and the managed vendored assertion libraries
under `tests/vendor/bats`. Explicit `shell_source` targets also declare the
variable-expanded source paths shell inference cannot see. Shared test helpers
are split into focused files so a change selects the suites that load them, and
each suite's own checked-in `BUILD` file is named in its `tests/tags.tsv` row
for parity. The hermetic spike
in `hosts/server/tests/BUILD` runs `state-snapshot.bats` in the default sandbox
instead: `workdir="/"`, `CHROOT={chroot}` root resolution in
`tests/helpers.bash`, explicit `execution_dependencies` and `tools` (including
the vendored assertion libraries under `tests/vendor/bats`), a real timeout,
and `tests/bats-target.sh` running `tests/skips.sh` against the JUnit report
before a success can be cached. Its row is left out of the generated host graph
while the checked-in target replaces it for selection parity. NativeLink tasks
add broader caching for hermetic build actions later.

The suites need the tools CI installs: on a fresh host run
`infra/scripts/install-ci-tools.sh ~/.local/bin` and put it on PATH. That installs
`uv`; the Python tools (`pytest`, `ruff`, `ty`) come from `uv.lock`, so run
them as `uv run --frozen <tool>`. It also fills `$XDG_DATA_HOME/bats` with the
assertion libraries the `.bats` suites load, and installs `actionlint`, so the
workflow-lint suite runs instead of skipping. `INSTALL_PANTS=1` adds Pants; only
the required check's full run needs it.

The formatters and checker are the tree's own: `uv run --frozen ruff format`
and `uv run --frozen ruff check` for Python (`pyproject.toml`),
`uv run --frozen ty check` for types, `shfmt` for shell with the style
`.editorconfig` gives it, and `tofu fmt -check -recursive infra/tofu`.
`infra/tests/lint.bats` runs them; `mise run ty` runs the type check alone, and CI's
`check` job runs both whenever a path they cover changes.

Behavioural suites are `.bats` files run by bats; a new one needs a row in
`tests/tags.tsv` (a logical tag, with the suite path as its `.bats` token),
which `tests/tags.bats` holds to the tree. Suites live beside the package they
own, not in `tests/`: that directory is the harness.
