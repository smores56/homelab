# Conventions

The rules the homelab repositories share. Each is stated here once; other
documents link here instead of restating it.

| Scope | Repository |
| --- | --- |
| Machine: what must run headless or be advertised by a host | `homelab` (named machine roots outside `dotfiles/`) |
| Human-interactive environment | `homelab` (`dotfiles/`: engine, profiles and targets) |
| Archived predecessor of the human environment | `dotfiles` |
| Archived predecessor of the laptop image | `smorespro-image` |

## The boundary

Machine configuration is what must run headless or be advertised by the
machine. Human environment is what is used from an interactive terminal or
desktop session.

- No machine source, script, image build, host check or CI job reads the
  user-scope `dotfiles/` tree or a value only its bootstrap produces. A
  tool's own cache or install directory under `$HOME` is not machine
  configuration. A host that has never seen a user-scope checkout boots, serves
  everything it advertises, and passes its gate. The public `bootstrap` name is
  the one exception: its Caddy redirect points at
  `dotfiles/engine/state/scripts/bootstrap.sh` inside this repository,
  while no machine file reads the tree.
- The boundary is path-qualified: canonical source IDs are repo-relative paths
  (`hosts/server`, `components/backups`, `images/recovery`,
  `dotfiles/engine`), and checks match full paths rather than leaf
  basenames. Machine scans cover `hosts/`, `components/`, `images/`,
  `packages/`, `secrets/`, `tofu/` and root machine configuration; `dotfiles/`
  is the only user-scope tree. SOPS policy regexes, git pathspec exclusions and
  prose shells are not reads.
- The machine ships what it advertises. Zellij, jq, ImageMagick, wl-clipboard
  and OpenCode CLI are owner mise tools from the dotfiles global/Linux tables;
  OpenCode desktop is the official self-updating Linux install seeded by the
  dotfiles `desktop-linux` target. Syncthing and Stremio are Materia system
  components. The server image ships no terminal binary. The laptop runtime
  layers ship the complete Umbriel session whose fallback config names only
  applications the image and layers install.
- `dotfiles/` layers the human environment: `engine` holds code, CLIs,
  shared mise config/locks and state; `profiles/{common,personal,work}/` and
  `targets/{desktop-linux,desktop-macos}/` hold `home/**` payloads and
  `mise.<name>.toml`. None of it is a prerequisite for a host.
- `/srv` is the machine's data plane under one `root:root 0700` root: the
  operator reaches a tree through the application that serves it, and an
  interactive account needs `sudo` for the path. `dotfiles/` never links
  a `/srv` tree into `$HOME`; the operator's clones live under `~/Repos`, which
  no source reads.

## Naming

Snake case only where Python's import syntax requires it; kebab case for every
other file and directory.

- Importable Python packages, modules and tests: `snake_case` (a source's
  `src/homelab/<module>/` and `tests/`).
- Executable programs: kebab (`homelab-control secrets-operator`).
- Directories, documents, sources, Quadlet files, runbooks and sourced shell
  libraries: kebab (`hosts/server/`, `docs/secrets.md`, `tsv.bash`).
- Tool-defined filenames keep tool spelling: `Containerfile`, `README.md`,
  `MANIFEST.toml`.

A name is decided by who reads it:

- **Identity** -- `smortress`, `smoresnet`, `smorespro`, `smorespi`: only where
  something outside the fleet addresses the machine (hostname, tailnet node,
  public DNS name, SSH alias, notification check, Ignition hostname, runbook
  prose). Never in an image path, unit, program, container, dataset or
  repository.
- **Role** -- `server`, `edge`, `laptop`, `tang`: only for artifacts that differ
  per host: `hosts/<role>/`, its committed `image/Containerfile`, the
  bootc image repository, sysext asset/release, extension-release name,
  greenboot assertion directory and per-host OpenTofu values.
- **Type** -- everything inside an image (units, programs, Quadlet filenames,
  container names, datasets, checks, documents): kebab, carrying no fleet token.
- **`homelab`** -- state and trust anchors shared by every host
  (`/usr/share/homelab`, `/run/homelab`, `/var/lib/homelab`, `/etc/homelab`).

Two rules keep bare unit names safe: a boot unit shipped on more than one host
is committed once under `hosts/shared/systemd/` and copied byte for byte,
with per-host differences as drop-ins under `hosts/<role>/boot/systemd/`;
and a unit name may not shadow an upstream unit or a dotfiles user unit.

Each laptop layer manifest at
`hosts/laptop/layers/<layer>/manifest.toml` declares a
host-qualified name `<role>-<layer>`. Its asset is
`<role>-<layer>.sysext.raw`, its rollback copy `...raw.prev`, release stream
`sysext-<role>-<layer>-latest`, and release file
`extension-release.<role>-<layer>`. Each layer has an independent digest and
stream.

## Named source layout

There is no `units/` tree, `unit.toml` manifest or `hosts.toml`. Top-level
trees name their source kind, and task IDs are path-based
(`//hosts/server:test`, `//packages/control:test`):

- `hosts/{server,edge,laptop,tang}`: one machine role per directory.
  `hosts/<role>/host.toml` declares only `role` and `hostname`; `boot/` holds
  the boot contract (`rootfs/`, `systemd/`, `scripts/`, `ignition/`, `luks/`,
  `config/`, `pins.env` and `unit-paths.tsv` as applicable); bootc roles add
  `image/Containerfile`; Python support, tests, README and runbook live beside
  them. `hosts/shared/` holds cross-host policy, static boot-plane units,
  greenboot, shell table readers, shared sysext recipes, SSH/sudoers data and
  tool pins consumed by more than one host or by a published image; it has no
  `host.toml`. `hosts/laptop/layers/` holds `layers.toml` and the three layer
  directories directly under it.
- `components/<name>/`: Materia component source with `component.toml`
  (`Hosts`, services, scripts, secrets, snippets), native `resources/`,
  declarative `specs/` and component `tests/`. Rendered native files never live
  here.
- `images/<name>/`: image-only build context with `Containerfile` at the root;
  `images/catalog.toml` is the single image table. `images/recovery/` also
  carries `pyproject.toml`, `src/homelab/recovery/`, `tests/` and
  `entrypoint.py`.
- `packages/<name>/`: workspace Python distributions `boot`
  (`homelab-boot`), `control` (`homelab-control`), `proxy` (`homelab-proxy`),
  `sdlc` (`homelab-sdlc`) and `testing` (`homelab-testing`), each with
  `pyproject.toml`, `src/homelab/<name>/` and `tests/`.
- `dotfiles/`: the user-scope tree. `engine/` holds the code-bearing package,
  CLIs, mise config/state and tests; `profiles/<profile>/` (`common`,
  `personal`, `work`) and `targets/<target>/` (`desktop-linux`,
  `desktop-macos`) carry `home/**` payloads and `mise.<name>.toml`.
- `secrets/{vault.yml,index.json}`, `tofu/state/`, `docs/`.

Group directories (`packages/`, `hosts/`, `images/`, `dotfiles/`) hold only
child sources and an optional `README.md`; they have no manifest, mise file or
source of their own, and task configuration cascades from the root `mise.toml`.
State-only profile/target directories, `hosts/shared`, `images/ffsclient` and
`images/github-capture` are not uv workspace members.
`hosts/<role>/host.toml` is the sole role-to-hostname mapping: generated
native state names hosts by hostname, while source refers to roles.

Mise config: `~/.config/mise` links to engine `state/global`; `miserc.toml`
enables `env_conf_d`/`auto_env`, one-level `conf.d/<profile>/mise.<profile>.toml`
fragments include sibling profile config, and `[dotfile_groups.<profile>]` plus
`[dotfiles]` tracking/locks/sidecars and the gitignored local selection stay
engine-owned. Profile configs and payloads live under `dotfiles/profiles/` and
`dotfiles/targets/`; the work Mac uses the `work` profile and `desktop-macos`
target. Fresh machines seed selection once from `global/presets.toml`
(`smorespro` → `desktop-linux,personal`, `smoreswork` → `desktop-macos,work`,
`smortress` → `personal`, `smoresnet` → `personal`; unknown host gets `common`
only; an existing selection is never overwritten; `smoresnet` stays root-only
with no dotfiles bootstrap target).

## Workspace and guards

The workspace is one generated projection of source metadata in
`homelab.control.inventory.workspace`: every source directory with a
`pyproject.toml` (or a hand `mise.toml`) under `packages/`, `hosts/`,
`images/` and `dotfiles/` is discovered. Each package's `pyproject.toml` owns
its distribution, dependency declarations and optional
`[tool.homelab.workspace] test_inputs = [...]`; `workspace sync` writes its
generated `[tool.uv.sources]` block, the source `mise.toml` extras file, the
root uv workspace members, the root mise config roots/test inputs and the
`workspace.toml` index with per-image build-context source lists. Adding or
moving a source means running `mise run workspace:sync` (the model writes the
generated files and refreshes `uv.lock`) and committing the result;
`homelab-control workspace sync --check` fails `mise run guards` and CI on
drift. Do not hand-edit generated blocks (`# >>> workspace sync: ...`) or
source `mise.toml` files.

Root test task defaults own every canonical source: local source slots (`src/**`,
`tests/**`, `state/**`, `image/**`, `boot/**`, `layers/**`, `host.toml`,
`pyproject.toml`, `mise.toml`), root `uv.lock` and `pyproject.toml` through the
`workspace` input group, the root and shared task configs through
`test_config`, upstream `^glob` patterns, and the final `!@gitignore`
exclusion. Root `mise.toml` cascades the single include of
`hosts/shared/mise-tasks.toml`, whose shared `[test]` table is the only source
test task definition (the root copy is hidden). Source `mise.toml` files are
generated minimal `[task_config.input_groups] extras = [...]` files; they never
define tasks, sources, or exclusions. All workspace packages share one
`uv sync --all-packages` test environment, so packages do not declare
`homelab-testing` as a per-unit dev dependency; production `src/` imports must
match `project.dependencies`, test imports may use dependency groups, and the
`homelab.control` layers keep their one-way graph. Scope filtering parses
path-based `//<source>:task` IDs (`//hosts/server:test`), selects exact source
roots and fails closed for unknown tasks. Guards:
`packages/control/tests/architecture/test_units_manifest.py`,
`test_workspace_dependencies.py`, `test_task_sources.py` and
`test_scope_boundary.py`, plus the real-risk CLI checks in
`packages/control/src/homelab/control/`.

`mise run check` is the one gate: it resolves its diff base from an
explicit/CI base, then the merge-base with `origin/main`, then `HEAD~1`
(failing closed), runs format, ruff, ty, shellcheck/shfmt, actionlint, the
guards and affected source tests filtered by `MISE_SCOPE`. CI runs the same plan
and checks in `.github/workflows/check.yml` with one required `check`
aggregator; no other job is required.

## Layout

| Resource | Owner |
| --- | --- |
| Runtime application workloads: Quadlets, component services/timers, configs/scripts, generated backup services and `profiles.toml` | `components/<name>/component.toml` + `resources/` + `specs/`; rendered to the `state` branch |
| Boot contract: committed Containerfile, host boot units/drop-ins/configs, Ignition, host scripts, tests and runbook | `hosts/<role>/` (`host.toml`, `boot/`, `image/Containerfile`, `src/`, `tests/`, `README.md`, `runbook.md`) |
| Shared container policy, static boot units, greenboot, shell table readers, SSH keys, sudoers and pins | `hosts/shared/` |
| Laptop runtime layer recipes: manifests, payloads, package/env pins, recipe scripts and authored files | `hosts/laptop/layers/` |
| Cloudflare zone, DNS and tailnet policy | `tofu/state/` |
| Shared machine Python packages and their tests | `packages/{boot,control,proxy,testing,sdlc}/` |
| Image-only build context and the image catalog | `images/<name>/`, `images/catalog.toml` |
| Recovery reader application source, tests and image | `images/recovery/` |
| Source operations and checks | source `README.md`/`runbook.md`; `packages/control/README-materia.md`; `images/recovery/README.md` |
| Interactive dotfiles, mise environments, secret-apply helper and CLIs | `dotfiles/` (`engine/` code/state, `profiles/{common,personal,work}/`, `targets/{desktop-linux,desktop-macos}/`) |
| Cross-cutting topic pages | `docs/` (`docs/README.md`) |
| Boot-output index (no ciphertext) | `secrets/index.json` |
| All SOPS ciphertext | `secrets/vault.yml` |
| Source-local test fixtures | `tests/fixtures/` inside the owning package, host, component or image |

```
components/<name>/  component.toml, resources/, specs/, tests/
hosts/
  server/ edge/ laptop/ tang/   host.toml, boot/, image/ (bootc), src/, tests/, docs
  shared/           cross-host policy, boot units, shell libraries, sysext recipes, pins
  laptop/layers/    layers.toml plus the three laptop layer directories
images/
  catalog.toml      single image table (pinned upstream rows and publish order)
  ffsclient/ github-capture/    Containerfile, README.md
  recovery/         Containerfile, entrypoint.py, package src/tests, README.md
packages/
  boot/ control/ proxy/ sdlc/ testing/   workspace distributions and tests
dotfiles/
  engine/           user-env package, CLIs, mise config/state, tests
  profiles/         common/ personal/ work/
  targets/          desktop-linux/ desktop-macos/
secrets/            vault.yml (ciphertext) + index.json (boot-output index)
tofu/state/         Cloudflare zone, DNS and tailnet policy as code
docs/               cross-cutting topic pages indexed by docs/README.md
```

Each source keeps only the named slots for its kind. Component state is rendered
from `components/` plus `secrets/vault.yml` into the `state` branch; boot-plane
files are committed static sources copied by host Containerfiles, not rendered.
Source names are the behaviour; a systemd unit whose name derives from a path
keeps that name and carries a `Description=`.

## Delivery

One bootc image line for server, edge and laptop, plus the laptop's unsigned
runtime sysext layers. Tang is a Raspberry Pi OS Lite shell bootstrap/config
host with no bootc image.

- Bootc images derive directly from upstream
  `ghcr.io/ublue-os/ucore-minimal:stable`. Each committed Containerfile builds
  the tiny `homelab-boot` Python runtime inline from pinned upstream uv and Debian
  stages, includes a discarded validation stage running
  `homelab-control build-check <host>` and `bootc container lint`, and ships no
  control tooling, check modules or workspace venv. A change to the image is an
  image change and a maintenance-window reboot.
- Only the laptop carries sysext layers, exactly three unsigned layers:
  `laptop-desktop-runtime`, `laptop-session-apps`, `laptop-credential-apps`.
  Layer payloads merge only under `/usr` and `/opt`; `/etc` is never overlaid.
  Check-boundary rules reject payload collisions, `/etc` paths, boot-contract
  shadows and image overlaps. Hosts without layer manifests install no sysext
  state or units.
- The container policy is one static
  `hosts/shared/containers/policy.json`: `insecureAcceptAnything` for
  registry pulls, with no signing keys, verity artifacts, per-host tables or
  renderer.
- Application images: third-party Quadlets name their exact upstream reference
  (`docker.io/...` or `ghcr.io/...`) with `AutoUpdate=registry`; built images
  name `ghcr.io/smores56/homelab/<name>:latest` (rows in
  `images/catalog.toml`). `podman-auto-update.timer`
  runs every 15 minutes on server, edge and laptop. The edge Zot cache is
  pull-through with primary-registry fallback and never a boot dependency.
- Server and edge bootc images auto-apply `bootc upgrade --apply
  --soft-reboot=auto` in the 03:00 local window; kernel or boot-contract changes
  stay staged for an operator reboot. The laptop applies only in its night
  window, stages kernel/boot-contract changes and never catches up a daytime
  soft reboot after sleep. `bootc upgrade --check` is read-only. The server,
  edge and laptop Materia controllers run in server mode against the `state`
  branch root with a 30-second update interval, an initial sync before the
  server loop, and a daily timer restart as drift backstop; the edge and laptop
  write `/var/lib/materia/first-sync.complete` only after their initial sync
  succeeds.
- Tang is a fresh Raspberry Pi OS Lite host (`smorespi`, `10.0.0.193`) with a
  shell bootstrap/config, nftables allowing Tang port 80 only from the server
  and laptop, SSH only on `tailscale0`, manual tailnet join and manual reboot
  for auto-upgrades. Its Tang JWK keys and thumbprint are backed up in the kit.

## Datasets

The pool `tank` has three lifecycle roots: `tank/raw` at `/var/srv` (datasource
tree), `tank/state` at `/var/lib/state` (service state) and `tank/cache` at
`/var/lib/cache` (rebuildable data). A `raw/<group>`, `state/<service>` or
`cache/<tree>` is a directory inside its root, not a dataset of its own.
`packages/boot/src/homelab/boot/storage.py` is the single table;
`docs/datasets.md` states the rule, tree layouts and mutability a consumer's
mount mode is checked against.

## Secrets

All tracked SOPS ciphertext is one YAML vault at
`secrets/vault.yml`, owned by source-owner roots
`components`, `dotfiles`, `hosts`, `recovery`, `tofu` plus `sops` metadata.
Component secret names stay `kebab-case` because they become literal
`materia-<secret>` Podman secret names; structured namespace keys are
`snake_case`. Each component manifest's `Secrets = [...]` declares its
consumers, and `homelab-control materia-vault check` proves declarations and
Podman secret reads stay inside the owning component. `secrets/index.json`
registers boot outputs; `homelab-control boot-secrets render` projects only
`hosts.server` leaves from the central vault into an age-encrypted host-staged
bundle outside the image, and the rendered table in `docs/secrets.md` comes
from that index. `.sops.yaml` is generated by `homelab-control sops-policy` with
the canonical five age recipients and covers only the central vault;
`check-sops-drift` verifies it keylessly. No agent holds an age identity;
credential ciphertext changes are an operator step. `docs/secrets.md` owns the
per-credential rows and rotation.

## Enforcement

`mise run check` is the gate every change runs. Rules are enforced where the
tree can express them: ruff/pytest, actionlint, shellcheck/shfmt, and the
always-run guards in root `mise.toml` `[tasks.guards]` --
`check-action-pins`, `check-pr-secret-boundary`, `check-sops-drift`,
`check-plane-graph`, `check-notify`, `build-check` for each host, `state check`
and `change-impact --check`, plus the workspace/task/scope pytest guards.
Real-risk test suites live beside the code they cover and run when affected.
