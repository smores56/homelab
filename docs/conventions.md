# Conventions

The rules the homelab repositories share. Each is stated here once; other
documents link here instead of restating it.

| Scope | Repository |
| --- | --- |
| Machine: what must run headless or be advertised by a host | `homelab` (`units/` outside the user-scope dotfiles group) |
| Human-interactive environment | `homelab` (`units/dotfiles/`: engine and profiles) |
| Archived predecessor of the human environment | `dotfiles` |
| Archived predecessor of the laptop image | `smorespro-image` |

## The boundary

Machine configuration is what must run headless or be advertised by the
machine. Human environment is what is used from an interactive terminal or
desktop session.

- No machine unit, script, image build, host check or CI job reads the
  user-scope `units/dotfiles/` group or a value only its bootstrap produces. A
  tool's own cache or install directory under `$HOME` is not machine
  configuration. A host that has never seen a user-scope checkout boots, serves
  everything it advertises, and passes its gate. The public `bootstrap` name is
  the one exception: its Caddy redirect points at
  `units/dotfiles/engine/state/scripts/bootstrap.sh` inside this repository,
  while no machine file reads the tree.
- The boundary is path-qualified: canonical unit IDs are repo-relative paths
  under `units/` (`units/hosts/server`, `units/recovery`,
  `units/dotfiles/engine`), and checks match full paths rather than leaf
  basenames. A group is scope-homogeneous, so no group mixes machine and user
  children. Machine-unit scans cover literal repo-relative paths, resolved
  relative references, constructed paths and root machine configuration; SOPS
  policy regexes, git pathspec exclusions and prose shells are not reads.
- The machine ships what it advertises. Zellij, jq, ImageMagick, wl-clipboard
  and OpenCode CLI are owner mise tools from the dotfiles global/Linux tables;
  OpenCode desktop is the official self-updating Linux install seeded by the
  dotfiles `desktop-linux` profile. Syncthing and Stremio are Materia system
  components. The server image ships no terminal binary. The laptop runtime
  layers ship the complete Umbriel session whose fallback config names only
  applications the image and layers install.
- `units/dotfiles/` layers the human environment: `engine` holds code, CLIs,
  shared mise config/locks and state; `common` and `personal` are state-only
  profile units. Host-specific payloads live with their host unit:
  `units/hosts/laptop/state/dotfiles/desktop-linux/` and
  `units/hosts/work/state/dotfiles/{desktop-macos,work}/`. None of it is a
  prerequisite for a host.
- `/srv` is the machine's data plane under one `root:root 0700` root: the
  operator reaches a tree through the application that serves it, and an
  interactive account needs `sudo` for the path. `units/dotfiles/` never links
  a `/srv` tree into `$HOME`; the operator's clones live under `~/Repos`, which
  no unit reads.

## Naming

Snake case only where Python's import syntax requires it; kebab case for every
other file and directory.

- Importable Python packages, modules and tests: `snake_case` (a unit's
  `src/homelab/<module>/` and `tests/`).
- Executable programs: kebab (`homelab-tooling secrets-operator`).
- Directories, documents, units, Quadlet files, runbooks and sourced shell
  libraries: kebab (`units/hosts/server/`, `docs/secrets.md`, `tsv.bash`).
- Tool-defined filenames keep tool spelling: `Containerfile`, `README.md`,
  `MANIFEST.toml`.

A name is decided by who reads it:

- **Identity** -- `smortress`, `smoresnet`, `smorespro`, `smorespi`: only where
  something outside the fleet addresses the machine (hostname, tailnet node,
  public DNS name, SSH alias, notification check, Ignition hostname, runbook
  prose). Never in an image path, unit, program, container, dataset or
  repository.
- **Role** -- `server`, `edge`, `laptop`, `tang`: only for artifacts that differ
  per host: `units/hosts/<role>/`, its committed `image/Containerfile`, the
  bootc image repository, sysext asset/release, extension-release name,
  greenboot assertion directory and per-host OpenTofu values.
- **Type** -- everything inside an image (units, programs, Quadlet filenames,
  container names, datasets, checks, documents): kebab, carrying no fleet token.
- **`homelab`** -- state and trust anchors shared by every host
  (`/usr/share/homelab`, `/run/homelab`, `/var/lib/homelab`, `/etc/homelab`).

Two rules keep bare unit names safe: a unit shipped on more than one host is
committed once under `units/platform/state/systemd/` and copied byte for byte,
with per-host differences as drop-ins under `units/hosts/<role>/state/systemd/`;
and a unit name may not shadow an upstream unit or a dotfiles user unit.

Each laptop layer manifest at
`units/hosts/<role>/state/sysext/layers/<layer>/manifest.toml` declares a
host-qualified name `<role>-<layer>`. Its asset is
`<role>-<layer>.sysext.raw`, its rollback copy `...raw.prev`, release stream
`sysext-<role>-<layer>-latest`, and release file
`extension-release.<role>-<layer>`. Each layer has an independent digest and
stream.

## Groups and unit identity

A unit lives at depth one (`units/<unit>/`) or depth two
(`units/<group>/<unit>/`), keeping the same canonical slots and `unit.toml`
schema. Its canonical unit ID is its repo-relative path under `units/`; task IDs
are path-based (`//units/hosts/server:test`). A group directory is a
non-owning, scope-homogeneous container holding only child units and an optional
`README.md`; it has no `unit.toml`, `mise.toml`, `pyproject.toml`, `state/`,
`src/`, `tests/`, `image/` or `shims/`. Empty groups and mixed-scope groups fail
validation.

Host boot contracts live at `units/hosts/{server,edge,laptop,tang}`; the
`work` pseudo-host holds the work Mac's host-specific dotfiles payloads only.
Agent workloads live in the Materia `agent` and `agent-laptop` components.
`units/ffsclient` and `units/github-capture` are standalone image-only units.
The user-scope group lives at `units/dotfiles/`:
`engine` is the code-bearing `kind = "user-env"` unit, while `common` and
`personal` are state-only `kind = "profile"` units. Host profiles live inside
`units/hosts/laptop` and `units/hosts/work`.

Mise config: `~/.config/mise` links to engine `state/global`; `miserc.toml`
enables `env_conf_d`/`auto_env`, one-level `conf.d/<profile>/mise.<profile>.toml`
fragments include sibling profile config, and `[dotfile_groups.<profile>]` plus
`[dotfiles]` tracking/locks/sidecars and the gitignored local selection stay
engine-owned. Fresh machines seed selection once from `global/presets.toml`
(`smorespro` → `desktop-linux,personal`, `smoreswork` → `desktop-macos,work`,
`smortress` → `personal`, `smoresnet` → `personal`; unknown host gets `common`
only; an existing selection is never overwritten; `smoresnet` stays root-only
with no dotfiles bootstrap target).

## Workspace and guards

The root uv workspace declares `members = ["units/*", "units/hosts/*",
"units/dotfiles/*"]`, excluding group directories, the `work` pseudo-host,
state-only profile units and image-only units; root `mise.toml` mirrors the
globs in `[monorepo] config_roots`. Adding a group means adding its glob to
`members`, `config_roots` and the workspace `exclude` list.

Root test task defaults own every canonical source: local unit slots
(including each unit's `mise.toml`), root `uv.lock` and `pyproject.toml`
through the root `workspace` input group, the root and shared unit test configs
through `test_config`, upstream `^glob` patterns, and the final `!@gitignore`
exclusion. `units/mise.toml` cascades one include of `units/tasks.toml`, whose shared
`[test]` table is the only unit test task definition. Unit `mise.toml`
files are empty config-root markers or contain only
`[task_config.input_groups] extras = [...]`; they never define tasks, sources,
or exclusions. Scope filtering parses path-based `//units/<path>:task` IDs,
selects exact unit roots and fails closed for unknown `//units/...` tasks.
Guards:
`units/homelab/tests/test_workspace_dependencies.py`,
`test_task_sources.py` and `test_scope_boundary.py`, plus the real-risk CLI
checks in `units/tooling/src/homelab/tooling/`.

`mise run check` is the one gate: it resolves its diff base from an
explicit/CI base, then the merge-base with `origin/main`, then `HEAD~1`
(failing closed), runs format, ruff, ty, shellcheck/shfmt, actionlint, the
guards and affected unit tests filtered by `MISE_SCOPE`. CI runs the same plan
and checks in `.github/workflows/check.yml` with one required `check`
aggregator; no other job is required.

## Layout

| Resource | Owner |
| --- | --- |
| Runtime application workloads: Quadlets, component services/timers, configs/scripts, generated backup services and `profiles.toml` | `units/materia/state/components/<name>/`, declared by `MANIFEST.toml` |
| Boot contract: committed Containerfile, host units/drop-ins/configs, Ignition, host scripts, tests and runbook | `units/hosts/<role>/` |
| Group index | `units/hosts/README.md`; no group manifest/config/tasks |
| Shared container policy, static boot units, greenboot, shell table readers, SSH keys and pins | `units/platform/` |
| Laptop runtime layer recipes: manifests, payloads, package/env pins, recipe scripts and authored files | `units/hosts/laptop/state/sysext/` |
| Cloudflare zone, DNS and tailnet policy | `units/tofu/state/` |
| Application/library source, tests and package-built image | owning unit's `src/`, `tests/`, `image/` |
| Image-only build context | `units/ffsclient/image/`, `units/github-capture/image/`, `units/recovery/image/` |
| Shared workspace core and pytest plugin | `units/homelab/` (`homelab-core`) |
| Unit operations and checks | unit `README.md`/`runbook.md`; `units/materia/README.md`; `units/recovery/README.md` |
| Interactive dotfiles, mise environments, secret-apply helper and CLIs | `units/dotfiles/` (`engine` code/state, `common`/`personal` profiles) |
| Cross-cutting topic pages | `docs/` (`docs/README.md`) |
| Boot-output index (no ciphertext) | `units/secrets/state/index.json` |
| All SOPS ciphertext | `units/materia/state/secrets/vault.yml` |
| Unit-local test fixtures | `tests/fixtures/` inside the owning unit |

```
units/
  hosts/        server/ edge/ laptop/ tang/ work/ (host boot contracts)
  homelab/      shared workspace core homelab-core and pytest plugin
  materia/      hand-maintained native Materia repository (state/ + src/ + tests/)
  platform/     shared policy, boot-plane helpers, shell table readers, pins
  secrets/      boot-output index (ciphertext lives in the Materia vault)
  tofu/         Cloudflare OpenTofu configuration
  boot-helper/  tiny stdlib boot-contract runtime (homelab-boot-helper)
  tooling/      shared CI, publish, deploy, operator and checker Python modules
  recovery/     recovery reader application source, tests and image/
  ffsclient/    image-only pinned Firefox Sync client image
  github-capture/ image-only pinned GitHub capture image
  sdlc/         stdlib SDLC ledger CLI, tests and agent skills
  dotfiles/     engine/ + common/ + personal/ (user-scope profiles)
docs/           cross-cutting topic pages indexed by docs/README.md
```

Every unit keeps the canonical anatomy: `unit.toml`, optional `mise.toml`,
code set (`pyproject.toml`, `src/homelab/<module>/`, `tests/`), `state/`,
`image/`, `shims/`, and `README.md`/`runbook.md`. Boot-plane units are committed
static files copied by the host Containerfiles; there is no renderer. Unit names
are the behaviour; a unit whose systemd name derives from a path keeps that name
and carries a `Description=`.

## Delivery

One bootc image line for server, edge and laptop, plus the laptop's unsigned
runtime sysext layers. Tang is a Raspberry Pi OS Lite shell bootstrap/config
host with no bootc image.

- Bootc images derive directly from upstream
  `ghcr.io/ublue-os/ucore-minimal:stable`. Each committed Containerfile builds
  the tiny boot-helper Python runtime inline from pinned upstream uv and Debian
  stages, includes a discarded validation stage running
  `homelab-tooling build-check <host>` and `bootc container lint`, and ships no
  tooling, check modules or workspace venv. A change to the image is an image
  change and a maintenance-window reboot.
- Only the laptop carries sysext layers, exactly three unsigned layers:
  `laptop-desktop-runtime`, `laptop-session-apps`, `laptop-credential-apps`.
  Layer payloads merge only under `/usr` and `/opt`; `/etc` is never overlaid.
  Check-boundary rules reject payload collisions, `/etc` paths, boot-contract
  shadows and image overlaps. Hosts without layer manifests install no sysext
  state or units.
- The container policy is one static
  `units/platform/state/containers/policy.json`: `insecureAcceptAnything` for
  registry pulls, with no signing keys, verity artifacts, per-host tables or
  renderer.
- Application images: third-party Quadlets name their exact upstream reference
  (`docker.io/...` or `ghcr.io/...`) with `AutoUpdate=registry`; built images
  name `ghcr.io/smores56/homelab/<name>:latest` (rows in
  `units/tooling/src/homelab/tooling/_catalog.py`). `podman-auto-update.timer`
  runs every 15 minutes on server, edge and laptop. The edge Zot cache is
  pull-through with primary-registry fallback and never a boot dependency.
- Server and edge bootc images auto-apply `bootc upgrade --apply
  --soft-reboot=auto` in the 03:00 local window; kernel or boot-contract changes
  stay staged for an operator reboot. The laptop applies only in its night
  window, stages kernel/boot-contract changes and never catches up a daytime
  soft reboot after sleep. `bootc upgrade --check` is read-only. Materia
  controllers sync native state on project timers: server component changes
  apply on the timer/manual start, edge `gateway-update.timer` runs at 04:30,
  laptop `materia-update.timer` is persistent; a fresh edge waits for
  `/var/lib/materia/first-sync.complete`.
- Tang is a fresh Raspberry Pi OS Lite host (`smorespi`, `10.0.0.193`) with a
  shell bootstrap/config, nftables allowing Tang port 80 only from the server
  and laptop, SSH only on `tailscale0`, manual tailnet join and manual reboot
  for auto-upgrades. Its Tang JWK keys and thumbprint are backed up in the kit.

## Datasets

The pool `tank` has three lifecycle roots: `tank/raw` at `/var/srv` (datasource
tree), `tank/state` at `/var/lib/state` (service state) and `tank/cache` at
`/var/lib/cache` (rebuildable data). A `raw/<group>`, `state/<service>` or
`cache/<tree>` is a directory inside its root, not a dataset of its own.
`units/boot-helper/src/homelab/boot_helper/storage.py` is the single table;
`docs/datasets.md` states the rule, tree layouts and mutability a consumer's
mount mode is checked against.

## Secrets

All tracked SOPS ciphertext is one YAML vault at
`units/materia/state/secrets/vault.yml`, owned by unit-owner roots
`components`, `dotfiles`, `hosts`, `recovery`, `tofu` plus `sops` metadata.
Component secret names stay `kebab-case` because they become literal
`materia-<secret>` Podman secret names; structured namespace keys are
`snake_case`. Each component manifest's `Secrets = [...]` declares its
consumers, and `homelab-tooling materia-vault check` proves declarations and
Podman secret reads stay inside the owning component. `units/secrets/state/index.json`
registers boot outputs; `homelab-tooling boot-secrets render` projects only
`hosts.server` leaves from the central vault into an age-encrypted host-staged
bundle outside the image, and the rendered table in `docs/secrets.md` comes
from that index. `.sops.yaml` is generated by `homelab-tooling sops-policy` with
the canonical five age recipients and covers only the central vault;
`check-sops-drift` verifies it keylessly. No agent holds an age identity;
credential ciphertext changes are an operator step. `docs/secrets.md` owns the
per-credential rows and rotation.

## Enforcement

`mise run check` is the gate every change runs. Rules are enforced where the
tree can express them: ruff/pytest, actionlint, shellcheck/shfmt, and the
always-run guards in root `mise.toml` `[tasks.guards]` --
`check-action-pins`, `check-pr-secret-boundary`, `check-sops-drift`,
`check-plane-graph`, `check-notify`, `build-check` for each host and
`change-impact --check`, plus the workspace/task/scope pytest guards.
Real-risk test suites live beside the code they cover and run when affected.
