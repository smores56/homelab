# Conventions

The rules the homelab repositories share. Each one is stated here once; the
other documents link to this page instead of restating it.

| Scope | Repository |
| --- | --- |
| Machine: what must run headless or be advertised by a host | `homelab` (`units/`) |
| Human-interactive environment | `homelab` (`units/dotfiles/`: engine and profiles) |
| Archived predecessor of the human environment | `dotfiles` |
| Archived predecessor of the laptop image | `smorespro-image` |

## The boundary

Machine configuration is what must run headless or be advertised by the
machine. Human environment is what is used from an interactive terminal or
desktop session.

- Nothing in the machine domains (`units/` outside the user-scope group)
  depends on the user-scope `units/dotfiles/` group (`units/dotfiles/engine` and
  its sibling profile units): no machine unit, script, image build, host check,
  or CI job reads that domain or a value only its bootstrap produces. A tool's
  own cache or install directory under `$HOME` is not machine configuration. A
  host that has never seen a user-scope checkout boots, serves everything it
  advertises, and passes its gate. The public `bootstrap` name is the one
  exception: its Caddy redirect points at
  `units/dotfiles/engine/state/scripts/bootstrap.sh`, a path inside this
  repository, while no machine file reads the tree. The old
  `~/Repos/github.com/smores56/dotfiles` path is a compatibility redirect to
  `units/dotfiles/engine/state/` where a machine still has it.
- The boundary is path-qualified: canonical unit IDs are repo-relative paths
  under `units/` (`units/hosts/server`, `units/agents/agent-jmap`,
  `units/dotfiles/engine`, `units/dotfiles/work`), and the checks match full
  unit paths rather than leaf basenames. A
  group is scope-homogeneous, so no group mixes machine and user children.
  Machine-unit scans cover literal repo-relative paths, resolved local relative
  references (including interior `..`), constructed paths and root machine
  configuration; bare leaf tokens such as `work/...` or shell `$work/...` are
  not user-domain references, and SOPS policy regexes or git pathspec
  exclusions are policy strings, not reads.
- The machine ships what it advertises. The server image ships no terminal
  binary: Zellij is the owner's mise-installed tool from the global Linux tool
  table, run through the owner's mise shim by the personal profile's
  `zellij-main` and `zellij-web` units. On the laptop Zellij, jq, ImageMagick,
  wl-clipboard and Syncthing are mise user tools declared and locked in the
  dotfiles global and Linux tool tables, and OpenCode desktop is the Flathub
  `ai.opencode.opencode` Flatpak. Their user units are mise `dev.mise.*`
  declarations in `units/dotfiles/engine/state/global/` and the personal profile,
  with the owner's linger in the image so the manager starts without a login.
  The laptop runtime layers ship the
  complete Umbriel session whose fallback config names only applications the
  image and layers install; Ghostty remains in `laptop-session-apps` because
  Flathub does not ship it.
- `units/dotfiles/` layers the human environment on top: the `engine` unit
  (code, CLIs, shared mise config/locks and state) and the state-only
  `common`, `personal`, `work`, `desktop-linux` and `desktop-macos` profile
  units hold the shell, editor, window manager, ssh-agent, fonts, wallpapers,
  tokens and keys produced for the user, and the rootless desktop Quadlets that
  belong to an interactive session. None of it is a prerequisite for a host.
- `/srv` is the machine's data plane under one `root:root 0700` root: the
  operator reaches a tree through the application that serves it, and an
  interactive account needs `sudo` for the path. `units/dotfiles/` never links a `/srv`
  tree into `$HOME`; the operator's clones live under `~/Repos`, which no unit
  reads.

## Naming

Snake case only where Python's import syntax requires it; kebab case for every
other file and directory.

- Importable Python packages, modules, and tests: `snake_case` (a unit's
  `src/homelab/<module>/` and `tests/`).
- Executable programs in any language: kebab (`homelab-tooling secrets-operator`).
- Directories, documents, units, Quadlet files, runbooks, and sourced shell
  libraries: kebab (`units/hosts/server/`, `docs/secrets.md`, `tsv.bash`).
- A tool-defined filename keeps the tool's spelling: `Containerfile`,
  `README.md`, and Materia's `MANIFEST.toml`.
- An application's deployed name is kebab; its Python import name is snake.
  A unit's `image/` may declare the image name.

A name is decided by who reads it, and there are four buckets. A token from one
belongs only where that bucket says, so a reader can answer "may this appear
here?" from the list alone (`decision:names-are-nominal-only-outside-the-fleet`).

- **Identity** — `smortress`, `smoresnet`, `smorespro`, `smorespi`. Nominal, and
  used only where something outside the fleet addresses the machine: its
  hostname, tailnet node, public DNS name, SSH alias, healthchecks check name,
  ignition hostname and runbook prose. Never in an image path, a unit, a program,
  a container, a dataset or a repository.
- **Role** — `server`, `edge`, `laptop`, `tang`. Used only for the artefact that
  must differ per host: `units/hosts/<role>/`, the bootc image repository, the sysext
  asset and its release, the extension-release name, `units/platform/state/hosts.d/<role>.env`,
  `hosts.d`, `policy.d/<role>.json`, the greenboot assertion directory and the
  per-host OpenTofu values.
- **Type** — everything inside an image: units, programs, Quadlet filenames,
  container names, datasets, checks, documents. Kebab, and carrying no fleet
  token, because the machine is already the namespace.
- **`homelab`** — the state and trust anchors every host shares and no host owns
  (`/usr/share/homelab`, `/run/homelab`, `/var/lib/homelab`, `/etc/homelab`, and
  the anchors named after it), so a reader sees one fleet namespace and no host
  name in an image (`decision:shared-state-and-anchors-live-under-homelab`).

Two rules make a bare unit name safe:

- A unit that ships on more than one host comes from `units/platform/state/systemd/units/*.in`,
  rendered by `units/platform/src/homelab/platform/render_units.py` under the template's own basename,
  with the differences in `units/platform/state/hosts.d/<role>.env`. A host-only unit is an
  authored file with no template: a template with one consumer is friction, and
  one body per name is what keeps two copies from drifting.
- A unit name may not shadow an upstream unit or a `dotfiles` user unit. The
  laptop runs both layers, and which of the two a shadowed name starts is not
  something the name says.

**The role bucket owns the sysext layer assets.** Each layer manifest at
`units/hosts/<role>/state/sysext/layers/<layer>/manifest.toml` declares a name
that is host-qualified (`<role>-<layer>`). Its asset is
`<role>-<layer>.sysext.raw`, its rollback copy is
`<role>-<layer>.sysext.raw.prev`, its release stream is
`sysext-<role>-<layer>-latest`, and its release file is
`extension-release.<role>-<layer>`. Each layer has an independent digest,
stream and `.prev`, so the role-qualified layer name is the bucket and a layer
change republishes only that layer.

## Groups and unit identity

A unit lives at either depth one, `units/<unit>/`, or depth two,
`units/<group>/<unit>/`, keeping the same canonical slots and `unit.toml`
schema at either depth. Its canonical unit ID is its repo-relative path under
`units/` (`units/hosts/server`, `units/agents/agent-jmap`, `units/homelab`),
and task IDs are path-based (`//units/hosts/server:test`,
`//units/agents/agent-jmap:test`). Workspace package, module and distribution
names remain globally unique even when two units share a leaf basename.

A group directory is a non-owning, scope-homogeneous container: it contains only
child units plus an optional `README.md` (for example `units/hosts/README.md`
and `units/agents/README.md`) and has no `unit.toml`, `mise.toml`,
`pyproject.toml`, `state/`, `src/`, `tests/`, `image/`, `shims/` or nested
groups. Empty groups and groups whose children mix `scope` values fail
validation; units deeper than depth two fail too. Group directories carry no
tasks or configuration of their own and are excluded from the uv workspace and
mise config roots.

Host boot contracts live at `units/hosts/{server,edge,laptop,tang}`, the
first-party agent stack lives at
`units/agents/{agent-egress,agent-jmap,agent-runtime,assistant,data-plane}`,
and the user-scope group lives at `units/dotfiles/`: `units/dotfiles/engine` is
the code-bearing `kind = "user-env"` unit with `homelab-dotfiles`/`homelab.dotfiles`
identity and `homelab-dotfiles-*` entry points, while `common`, `personal`,
`work`, `desktop-linux` and `desktop-macos` are state-only `kind = "profile"`
units holding `state/home/**` payloads and `state/mise.<profile>.toml` outside
the payload (no tests, package, image, task or deployed config inside the
payload). `~/.config/mise` links whole-directory to engine `state/global`;
`miserc.toml` enables `env_conf_d`/`auto_env`, engine one-level
`conf.d/<profile>/mise.<profile>.toml` fragments include sibling profile config
and declare `[dotfile_groups.<profile>]`, and `[dotfiles]` tracking, locks,
sidecars and the gitignored `miserc.local.toml` top-level `env` selection stay
engine-owned. Fresh machines seed selection once from
`global/presets.toml` (`smorespro` → `desktop-linux,personal`, `smoreswork` →
`desktop-macos,work`, `smortress` → `personal`, `smoresnet` → `personal`;
unknown host gets `common` only; existing local selection is never overwritten;
`smoresnet` remains root-only with no dotfiles bootstrap target). Cross-cutting
units (`homelab`, `boot-helper`, `platform`, `python-base`, `materia`, `secrets`,
`tofu`, `recovery`, `tooling`) stay flat under `units/`; Materia components stay native
under `units/materia/state/components/`.

## Workspace and guards

The root uv workspace declares both depths with explicit group globs:
`members = ["units/*", "units/hosts/*", "units/agents/*", "units/dotfiles/*"]`,
excluding group directories, image-only units and `units/python-base`; root
`mise.toml` mirrors the same globs in `[monorepo] config_roots`. The
`units/dotfiles/*` glob covers the user-scope group; adding a
future group means adding its glob to `members` and `config_roots` and adding
its non-owning group directory to the uv workspace `exclude` list. Root test task
defaults cover depth-one units (`../../uv.lock`, `../../pyproject.toml`), so
every depth-two code unit replaces `[tasks.test]` with explicit depth-correct
sources (`../../../uv.lock`, `../../../pyproject.toml`, the canonical local and
`^glob` entries, and any explicit non-upstream files its tests read).

Scope filtering parses path-based `//units/<path>:task` IDs, loads unit scopes
recursively, selects exact discovered unit roots and fails closed for any
`//units/...` task whose unit path is not a known unit root; only shared tasks
outside `//units/...` bypass filtering. Boundary checks use full repo-relative
unit paths as described in [The boundary](#the-boundary), not leaf basenames.
The owner guard covers every nested `units/.../mise.toml` path and
`tofu-plan-pr.yml` uses the matching multi-segment regex; the `check.yml` planner
derives user-scope paths from the user unit manifests and filters affected tests
by scope, while every other machine workflow remains free of user paths.
`check.yml` is the single required check (`check`), and no other job name is
configured as required in the repository ruleset. Group `README.md` files are
documentation and never create phantom tasks or workspace members.

## Layout

One shared-library root, one root per host, one native Materia repository, and
one root for real application source. Each resource has one owner:

| Resource | Owner |
| --- | --- |
| Runtime application workloads: Quadlets, component services and timers, component configs and scripts, backup services and `profiles.toml` (rendered from `units/tooling/src/homelab/tooling/backups.py`, checked in) | `units/materia/state/components/<name>/`, declared by its `MANIFEST.toml` and the root `units/materia/state/MANIFEST.toml` |
| Boot contract: image, host-only boot units and configs, Ignition, host scripts, checks, tests and runbook | `units/hosts/<role>/` (`image/`, `state/`, `src/homelab/<role>/`, `tests/`, `README.md`, `runbook.md`) |
| Non-owning group READMEs | `units/hosts/README.md` (host boot contracts) and `units/agents/README.md` (first-party agent stack); no group manifest, config or tasks |
| Shared policy, boot unit templates and host facts, shell table readers, keys and pins | `units/platform/` |
| Laptop runtime layer recipes: layer manifests, payloads, package/env pins, recipe scripts and authored files | `units/hosts/laptop/state/sysext/` (`units/hosts/laptop/README.md`) |
| Cloudflare zone, DNS and tailnet policy | `units/tofu/state/` (`units/tofu/README.md`) |
| Application or library source, its tests and its package-built image | the owning unit at `units/<unit>/` or `units/<group>/<unit>/`: `src/`, `tests/`, and `image/` where it builds an image |
| Image-only unit build context with no application source | the owning image-only unit (`units/agents/agent-runtime/`, `units/agents/assistant/`): `image/`, `unit.toml`, `README.md` |
| Shared workspace core and pytest plugin | `units/homelab/` (`homelab-core`) |
| Shared Python/uv runtime base image | `units/python-base/` (`ghcr.io/smores56/homelab/python-base:latest`) |
| Unit operations, local checks and component notes | each unit's `README.md`/`runbook.md`; `units/materia/README.md` for component checks and notes, `units/recovery/README.md` for the reader |
| Human-interactive dotfiles, mise environments, user secret-apply helper and CLIs | `units/dotfiles/` user-scope group: `engine/` (`state/`, `src/homelab/dotfiles/`, `tests/`, shared mise config/locks) and state-only profile units (`common`, `personal`, `work`, `desktop-linux`, `desktop-macos`: `state/home/**` payloads, `state/mise.<profile>.toml` config); user secret ciphertext is in the central vault row below |
| Cross-cutting topic pages | `docs/` (`docs/README.md`) |
| Boot-output index (no ciphertext) | `units/secrets/state/index.json` |
| All SOPS ciphertext: unit-owner namespaces and component secrets | `units/materia/state/secrets/vault.yml` |
| Unit-local test fixtures | `tests/fixtures/` inside any unit (at either depth) |

```
units/
  hosts/        non-owning machine-scope group (README.md only):
    server/ edge/ laptop/ tang/
                  per-host boot contract (role):
                    image/modules.txt
                    image/fragments/ host deltas and inputs
                    state/ rootfs/ ignition/ systemd/ (where present)
                          scripts/ pins.env sysext/ (laptop only)
                    src/homelab/<role>/ host check/runtime module
                    tests/ pytest suite
                    README.md, runbook.md
  agents/       non-owning machine-scope group (README.md only):
    agent-egress/ agent-jmap/ data-plane/
                  application/library source, tests/, image/ for image builders
    agent-runtime/ assistant/
                  image-only build contexts: image/, unit.toml, README.md
  homelab/      shared workspace core homelab-core:
    src/homelab/core/     shared primitives
    src/homelab/testing/  pytest11 plugin (repo_root, workspace_pyproject)
    tests/
  materia/      hand-maintained native Materia repository:
    state/      MANIFEST.toml, components/<name>/, secrets/vault.yml
    src/homelab/materia/  helper package
    tests/      native contract and component suites
  platform/     shared cross-host policy and boot-plane helpers:
    state/containers/ policy, policy.d/, registries.d/, cosign.pub,
                      sysext-verity.pem, render-policy.sh
    state/greenboot/  required checks, per-host assertions, non-fatal wanted checks
    state/hosts.d/    <role>.env: what only that host decides
    state/notify/     the notification check table
    state/shell/      shared shell table readers
    state/ssh/        authorized-keys.d/: the one key every host reads
    state/sudoers/    the sudoers gate
    state/systemd/units/ units/*.in: the boot plane's templates
    state/pins.env    shared tool pins
    src/homelab/platform/render_units.py  boot-plane renderer and CLI
    tests/            renderer, graph, notify and table contracts
  secrets/state/  boot-output index (the ciphertext is the Materia vault)
  tofu/         Cloudflare OpenTofu configuration under state/
  boot-helper/  tiny stdlib boot-contract runtime (homelab-boot-helper);
                installed by bootc images without checks or full tooling
  tooling/      shared CI, publish, deploy, operator and checker Python modules;
                shims/ thin command entry points
  python-base/  shared Python/uv runtime base image
  recovery/     backup reader application source, tests and image/
  dotfiles/     non-owning user-scope group (README.md optional):
    engine/     user-env code unit: pyproject.toml, src/homelab/dotfiles/,
                tests/, state/ (global mise config/locks/fragments, scripts),
                README.md
    common/ personal/ work/ desktop-linux/ desktop-macos/
                state-only profile units: state/home/** payloads and
                state/mise.<profile>.toml config outside the payload
docs/           cross-cutting topic pages indexed by docs/README.md
```

Flat `units/<unit>/` entries hold the cross-cutting shared units; grouped
`units/<group>/<unit>/` entries hold the host boot contracts, agent stack and
user-scope dotfiles engine/profiles. Every unit at either depth keeps the canonical anatomy:
`unit.toml`; optional `mise.toml`, `pyproject.toml`, `src/homelab/<module>/`,
`tests/`, `state/`, `image/`, `shims/`, `README.md` and `runbook.md`.

A suite lives beside the package it owns, for example
`units/hosts/server/tests/`, `units/agents/agent-jmap/tests/` or
`units/materia/tests/`. Unit-local fixtures live under `tests/fixtures/` inside
the owning unit; there is no root test tree.

- Every top-level entry in a unit (at either depth) is one of the canonical slots checked by
  `units/homelab/tests/test_units_manifest.py`: `unit.toml`, optional
  `mise.toml`, `pyproject.toml` + `src/` + `tests/` as one code-unit set,
  `state/` for engine-native declarative resources, `image/` for Containerfile
  build contexts, `shims/` for thin command entry points, and `README.md` /
  `runbook.md` where operations exist. Engine-native trees keep their own layout
  inside `state/`.
- The host trees are not one template. `server/` ships its boot contract,
  controller units and image-shipped systemd units directly in
  `units/hosts/server/state/systemd/`, beside `state/rootfs/`, `state/ignition/`,
  `state/scripts/`, its check module under `src/homelab/server/`, `tests/` and
  `runbook.md`; its application workloads are Materia component state under
  `units/materia/state/components/`, not image content. `edge/` keeps its
  image-owned controller units (`gateway-update.service` and `.timer`) in
  `units/hosts/edge/state/systemd/` and the boot-plane drop-ins in
  `state/rootfs/usr/lib/systemd/system/`, and owns no separate Caddyfile or
  gateway unit source: `units/materia/state/components/gateway/` is the sole
  source for those. `laptop/` carries `state/pins.env` for the versions it
  moves alone, `state/sysext/` for its signed runtime layers and recipe,
  `README.md`, its check module, `tests/` and `runbook.md`. `tang/` carries its
  own `state/pins.env`, `state/ignition/`, `state/rootfs/` (the whole delivery,
  because Fedora IoT ships the boot chain, including the `firewall-bind` and
  `expected-thumbprint` shell helpers), its module selection and fragments, its
  check module, `tests/` and `runbook.md`.
- `units/materia/state/` is the native Materia repository the controllers read
  over Git with `MATERIA_SOURCE_SUBPATH=units/materia/state`. The root
  `MANIFEST.toml` assigns components to hosts, and each component's
  `MANIFEST.toml` and `components/<name>/` resources are tool-shaped static
  files. Backup service units, timer templates, `profiles.toml` files and the
  generated backup block in each component `MANIFEST.toml` are rendered from
  the single declarative spec in
  `units/tooling/src/homelab/tooling/backups.py` and checked in under the
  component tree; `homelab-tooling backups render` writes them and
  `homelab-tooling backups check` (with `units/materia/tests/test_backups.py`)
  fails on drift or stale generated files. The rest of the native tree remains
  hand-maintained, and there is no separate rendered backup plane read at
  runtime.
  Component `.service`/`.timer` resources are the one unit location outside a
  host's `state/rootfs/` because the controllers install them at runtime, and
  `units/materia/tests/` holds the native contract and component suites.
- The boot plane is the one parameterised body rather than a shared tree: one
  authored unit per role in `units/platform/state/systemd/units/*.in`, that host's values in
  `units/platform/state/hosts.d/<role>.env`, and `units/platform/src/homelab/platform/render_units.py` writing
  each template under its own basename into the image at build time. Nothing
  rendered is committed. The unit name is the behaviour, so the runbooks, the
  enablement and `journalctl -u` read the same on every host.
- Units, programs and Quadlet filenames are named by type, with no fleet token
  (see [Naming](#naming)); `ContainerName=` follows the filename. A unit whose
  name systemd derives from a path keeps that name and carries a `Description=`
  instead, because a `var-lib-restic-hdd.mount` cannot be renamed.
- Checkers have two homes by scope: repo-wide assertions under
  `units/tooling/src/homelab/tooling/`, and image assertions under
  `python3 -m homelab.<role>.check` plus its pytest suite in
  `units/hosts/<role>/tests/`.
- Documentation is flat under `docs/`, one page per cross-cutting topic, indexed
  by `docs/README.md`. Each unit's `README.md`/`runbook.md` owns that unit's
  operations and local checks; `units/materia/README.md` carries the native
  component checks and notes and `units/recovery/README.md` the recovery reader
  design.

## Delivery

Two signed artifacts, one line: the boot contract and the laptop's runtime plane.

- The bootc image is the boot contract -- what must exist before `/var`, the
  decrypted secrets and the network are usable. Every host image carries its
  boot contract directly: the server image ships its boot contract, host units,
  programs and configs (its application workloads are native Materia component
  state), and the edge image ships its boot contract and controller. The laptop
  image keeps the login contract and the mechanism for its runtime layers. A change to the image is an image change and a maintenance-window
  reboot.
- Runtime system extensions are named layers per host. Every host image selects
  the shared `sysext-support` module from day one: it ships the verity trust
  anchor, the signed-only `systemd-sysext` drop-in, the updater entry point and
  the image-generated layer configuration, plus the updater timer/service and
  first-boot fetch units on hosts that select the `boot-helper-runtime` module.
  A host with no layers gets an empty layer list and every rendered sysext unit
  is a harmless no-op; the tang host has no runtime Python and no layers, so it
  ships no sysext units and enables none. Layers live under
  `units/hosts/<host>/state/sysext/layers/<layer>/manifest.toml`; their payload
  manifests declare the repository-authored files under `/usr` and `/opt` staged
  by the shared `units/platform/state/sysext/stage.sh` over the package payload
  resolved at publish time, and the shared recipes add the `/opt` trees and
  binaries. Layers merge live under `/usr` and `/opt`, and never over `/etc`, so
  the boot writers keep owning `/etc`. The laptop currently carries four layers:
  `laptop-desktop-runtime` (runtime stack and shared Fedora closure),
  `laptop-session-apps` (Umbriel/portal/Noctalia/Luciole/theme and session
  terminals), `laptop-credential-apps` (1Password and Zen payloads) and
  `laptop-network` (Tailscale); the server, edge and tang run no layers yet, so
  their runtime remains image content or native Materia component state and the
  edge's Caddy configuration, static site and application units stay the
  `gateway` component applied by `gateway-update.service`.
- `homelab-tooling publish-scope` derives the image and extension sets
  from the tree and holds the publish triggers to them: a change that can affect
  one artifact republishes that artifact alone, and a change that can affect
  neither -- a CI-only script, a test, a document, a secret the image does not
  bake -- publishes nothing.

The objective test is the boot verdict rather than a judgement call: a unit in
`units/hosts/server/state/rootfs/usr/share/homelab/greenboot-units.txt` has to stay active
for greenboot to mark a boot good, so it stays in the image.
`deploy-units.txt` is the deploy ordering and wait list and also names data
units, whose faults are asserted non-fatally and cannot be fixed by a rollback.
The shared `units/platform/state/sysext/check-boundary.sh` refuses a payload
path the bootc image (its Containerfile/modules) installs or that another layer
also ships; generated file lists must be disjoint across the image and all
layers (directories may overlap), `/etc` is forbidden, a path in the host's boot
wait list is refused, and each layer is SELinux-labelled from the target policy
before packing. A collision fails CI and publish. A name in both planes is a
shadowing bug -- a layer merges above `/usr` and `/opt`, so it would silently
win while the image's `/etc` symlink outlives a rollback that removes what it
points at.

A change lands through its own artifact, never by an operator's hand:

- A boot change is a merge: the daily update timer runs `bootc upgrade` in the
  host's window, and every image tracks `<IMAGE_REPO>:latest`, so the run stages
  whatever the publisher signed last and does nothing at all when the tag has not
  moved. `--apply` restarts into what the run staged, and only then -- in
  userspace on a soft-reboot capable deployment, the full boot otherwise -- the
  server and the edge. The laptop and the tang host pass no argument: they stage,
  and the person reboots, because neither may vanish on a timer (a laptop
  mid-session, a Tang server while smortress reboots). `bootc upgrade --check` is
  the read-only probe on every host: it pulls metadata, changes no deployment,
  and answers whether the tag has moved. greenboot judges the boot that follows
  (`units/hosts/server/runbook.md` §4.5, §4.6), and the signature is checked on every
  pull: `/etc/containers/policy.json` rejects by default.
- A runtime change is one signed DDI per named layer, planned by the umbrella
  `.github/workflows/publish.yml` and built by the reusable
  `.github/workflows/publish-sysext.yml`, and applied by
  `sysext-update.timer` at 04:00: compare each layer's release tag and published
  sha256, validate and stage only changed layers, install atomically beside each
  layer's own `.prev`, run one `systemd-sysext refresh --image-policy=root=signed`,
  and probe each changed layer's merged release file. If a layer fails the probe
  only that layer's `.prev` is restored, the plane refreshed and probed again.
  Release metadata drives systemd's reload/restart lifecycle
  (`EXTENSION_RELOAD_MANAGER`, `EXTENSION_RESTART_UNITS`,
  `EXTENSION_RELOAD_OR_RESTART_UNITS`) and layered unit enablement writes
  `/etc/systemd/system/<target>.wants` symlinks, never an `/etc` payload; a
  session update needs only logout/login. No reboot. No image carries a signed
  baseline DDI: the laptop fetches its required layers at first boot
  (`sysext-first-boot.service`, bounded to five minutes with the login-shell
  fallback and timer retry), and a fresh or reinstalled edge boots degraded until
  Materia completes its first remote sync, which greenboot waits for before
  marking the node healthy. The edge's runtime change is a Materia sync through
  `gateway-update.timer` at 04:30.
- An application image is its own artifact's move. A third-party Quadlet names
  its exact upstream reference (`docker.io/...` or `ghcr.io/...`) with
  `AutoUpdate=registry`; the server's `registries.conf` routes that reference
  through the local Zot cache, with the primary registry as fallback. A built
  image names `ghcr.io/smores56/homelab/<name>:latest` and keeps the signed
  publish path; only images this repository builds are signed, while each
  third-party repository is accepted exactly and unsigned. A unit that runs
  podman itself passes `--pull=always` instead. What makes an unattended move
  safe is the restore point in front of it: `state-snapshot.timer` snapshots
  every `state/*` dataset at 02:30, holds three nights and then runs
  `podman auto-update` (`units/hosts/server/runbook.md`, "Roll back an app update"). A
  hold names its reason beside the pin it keeps in the image catalog (`units/tooling/src/homelab/tooling/_catalog.py`) --
  the Immich Postgres extension set is the hold today -- and everything else
  floats.
- `/etc` is never overlaid, by extension or by a converge.
  `systemd-confext` was rejected on evidence, not taste: an upper directory rooted
  in `/var` is `var_lib_t`, so the confined boot writers are refused
  (`chpasswd` needs `passwd_t` writing `/etc`). A runtime config path therefore
  lives under `/usr/share`, and an image-shipped symlink is how a reader that
  insists on `/etc` finds it.

Four artifacts keep the runtime plane honest, one owner each:

- Each layer's `payload.tsv` is the list of authored files that ride that layer:
  `<source> <destination>` per row, tab-separated, assembled by the shared
  `units/platform/state/sysext/stage.sh` under `/usr` and `/opt`; the package
  payload, pinned recipes and `/opt` trees come from the layer's manifest
  `source_dir` inputs at publish time. The current laptop layers are
  `units/hosts/laptop/state/sysext/layers/laptop-desktop-runtime/manifest.toml`,
  `.../laptop-session-apps/manifest.toml`,
  `.../laptop-credential-apps/manifest.toml` and
  `.../laptop-network/manifest.toml`, each with its payload, package table and
  pins it owns beside its manifest. Hosts with no layer manifests render an empty config
  and run no layers.
- `units/platform/state/sysext/check-boundary.sh` holds every layer manifest and
  generated payload file list to the image and to each other: a `/etc` path, a
  file path shipped by more than one layer or by both the image and a layer
  (directories may overlap), a boot-contract unit in a payload, or an image
  Quadlet whose unit is not the boot path is refused. There is no image payload
  pruning step and no per-host ownership list: the image owns every file it
  ships, and the layer manifests own what rides the extensions.
- `homelab.boot_helper.cli sysext-update` (`units/boot-helper/src/homelab/boot_helper/sysext_update.py`)
  iterates the image-generated layer config independently. On the timer it
  fetches each layer's release stream and published sha256, refuses a release
  whose extension-release does not match `/etc/os-release`, keeps the previous
  file at that layer's `.prev` before replacing the live one, runs one
  `systemd-sysext refresh --image-policy=root=signed`, and probes each changed
  layer's merged release file and metadata; a failing layer alone is restored
  from its `.prev`, refreshed and probed again, with the run exiting nonzero into
  the `OnFailure=` page. The boot path refreshes what is on disk under the same
  policy; the first-boot path fetches required layers and fails closed when a
  required capability is missing. A host with no layers is a no-op. Unit
  lifecycle follows the release metadata and `enable_units`/`enable_user_units`
  links; declared package scriptlet effects (`sysusers`, `tmpfiles`,
  `udev_reload`) run explicitly after a changed merge, never an ad-hoc apply
  hook.
- `units/platform/state/containers/sysext-verity.pem` is the trust anchor: every
  host image installs it as `/usr/lib/verity.d/homelab-sysext.crt` — systemd's
  userspace verifier enumerates only `*.crt`, and nothing puts this key in the
  kernel keyring at runtime, so the name is load-bearing — and every merge runs
  `--image-policy=root=signed`, so an image the key did not sign does not land.
  The private half is CI's `SYSEXT_VERITY_KEY` and a recovery-kit item
  (`docs/recovery-kit.md`); staging it is the laptop runbook's, and rotating it is
  a bootc change. It is never the cosign key: bootc cannot verify verity and
  `systemd-sysext` cannot verify cosign, so one key per artifact class is the
  only single verification path.

The recipe, the SELinux labelling and the publish job are `units/hosts/laptop/README.md`'s;
this page states the line they serve.

## Datasets

The pool `tank` has three lifecycle roots: `tank/raw` at `/var/srv` (the
datasource tree), `tank/state` at `/var/lib/state` (service state) and
`tank/cache` at `/var/lib/cache` (rebuildable data). Each `raw/<group>`,
`state/<service>` or `cache/<tree>` is a directory inside its root, not a
dataset of its own. `/srv` holds only portable content -- original files, plain
text and standard sidecars; every application keeps its state under
`/var/lib/state`, and nothing in `tank/cache` is a backup root.
`units/boot-helper/src/homelab/boot_helper/storage.py` is the single table;
`docs/datasets.md` states the rule, each tree's layout, and the mutability a
consumer's mount mode is checked against.

## Secrets

All tracked SOPS ciphertext is one YAML vault at
`units/materia/state/secrets/vault.yml`, owned by the unit named by each
top-level root: `components` (Materia component runtime secrets under
`components.<component>.<secret>`), `hosts` (`hosts.server` boot and install
outputs), `dotfiles` (`dotfiles.engine` user-machine secrets grouped by tool),
`tofu` (Cloudflare API tokens and R2 state keys for OpenTofu and CI) and
`recovery` (the read-only backup R2 key sealed into the recovery blob), followed
by the SOPS metadata root `sops`. Keys are ordered as
`components`, `dotfiles`, `hosts`, `recovery`, `tofu`, `sops`. The index and
policy metadata are plaintext and carry no credential value.

- Component secret names stay component-prefixed `kebab-case` because they
  become literal `materia-<secret>` Podman secret names; structured namespace
  keys are `snake_case`; notification keys keep the exact check identifier from
  `units/platform/state/notify/checks.tsv`. Each component manifest's
  `Secrets = [...]` declares its consumers, and `homelab-tooling materia-vault
  check` proves declarations and Podman secret reads stay inside the owning
  component; boot secrets and the machine age identity stay outside Materia.
- `units/secrets/state/index.json` is the owner and consumer registry for boot
  outputs: every output names its generated bundle (`boot-secrets`), dotted
  key, consumer, owner, group, mode, and output shape. `homelab-tooling
  boot-secrets render` projects only those `hosts.server` leaves from the
  central vault into an age-encrypted host-staged bundle outside the image;
  the rendered manifest is never hand-edited, and the generated table in
  `docs/secrets.md` renders from the same index.
- `.sops.yaml` is the one generated policy, never ciphertext: one creation rule
  is keyed to `units/materia/state/secrets/vault.yml` with the canonical five
  age recipients and is suffix-matched because SOPS sees absolute paths; the
  keyless policy check rejects any other tracked ciphertext. It is rendered
  from `homelab-tooling sops-policy` (`render --profile platform`). There is no
  user-domain policy copy; the drift guard checks the committed render and the
  tracked ciphertext keylessly.
- Secret keys are `snake_case` in structured SOPS namespaces and hyphenated
  only where a runtime name requires it (`materia-<secret>`, Podman secret
  names). That transform is declared and checked, not implicit.
- No agent holds an age identity. Ciphertext changes are an operator step; a
  script that decrypts takes an explicit config and key. `docs/secrets.md` is
  the per-credential row table and rotation source.

## Enforcement

`mise run check` is the check every change runs. Each rule above gains a
mechanical check where the tree can express it: ruff and pytest for Python,
actionlint for workflows, shellcheck and shfmt for shell, and the always-run
guards in root `mise.toml` `[tasks.guards]` -- the real-risk CLI checks
`homelab-tooling check-action-pins`, `check-pr-secret-boundary`,
`check-sops-drift`, `check-plane-graph`, `check-home-layout` and
`change-impact --check`, plus the pytest guards
`units/homelab/tests/test_workspace_dependencies.py`,
`test_task_sources.py`, `test_scope_boundary.py` and `test_build_cache.py`.
Real-risk pytest suites live in the owning unit's `tests/` and run when
affected.
