# Conventions

The rules the homelab repositories share. Each one is stated here once; the
other documents link to this page instead of restating it.

| Scope | Repository |
| --- | --- |
| Machine: what must run headless or be advertised by a host | `homelab` (`units/`) |
| Human-interactive environment | `homelab` (`units/user/`) |
| Archived predecessor of the human environment | `dotfiles` |
| Archived predecessor of the laptop image | `smorespro-image` |

## The boundary

Machine configuration is what must run headless or be advertised by the
machine. Human environment is what is used from an interactive terminal or
desktop session.

- Nothing in the machine domains (`units/`) depends on the
  user-scope unit (`units/user/`): no machine
  unit, script, image build, host check, or CI job reads that domain or a value
  only its bootstrap produces. A tool's own cache or install directory under
  `$HOME` is not machine configuration. A host that has never seen a user-scope
  checkout boots, serves everything it advertises, and passes its gate. The
  public `bootstrap` name is the one exception: its Caddy redirect points at
  `units/user/state/scripts/bootstrap.sh`, a path inside this repository, while
  no machine file reads the tree. The old `~/Repos/github.com/smores56/dotfiles`
  path is a compatibility redirect to `units/user/state/` where a machine still
  has it.
- The machine ships what it advertises. The server image ships upstream Zellij
  pinned in `units/platform/state/pins.env`, checked against the binary's published sha256;
  the laptop's runtime extension carries its own Zellij release, pinned in
  `units/laptop/state/sysext/zellij.env`. Their user units are mise `dev.mise.*`
  declarations in `units/user/state/global/`, with the owner's linger in the image so the manager
  starts without a login. The laptop image ships a complete Umbriel session whose
  fallback config names only applications that image installs.
- `units/user/` layers the human environment on top: shell, editor, window
  manager, ssh-agent, fonts, wallpapers, tokens and keys produced for the user,
  and the rootless desktop Quadlets that belong to an interactive session. None
  of it is a prerequisite for a host.
- `/srv` is the machine's data plane under one `root:root 0700` root: the
  operator reaches a tree through the application that serves it, and an
  interactive account needs `sudo` for the path. `units/user/` never links a `/srv`
  tree into `$HOME`; the operator's clones live under `~/Repos`, which no unit
  reads.

## Naming

Snake case only where Python's import syntax requires it; kebab case for every
other file and directory.

- Importable Python packages, modules, and tests: `snake_case`
  (`units/<unit>/src/homelab/<module>/`, `units/<unit>/tests/`).
- Executable programs in any language: kebab (`homelab-tooling cloudflare-derive`).
- Directories, documents, units, Quadlet files, runbooks, and sourced shell
  libraries: kebab (`units/server/`, `docs/secrets.md`, `tsv.bash`).
- A tool-defined filename keeps the tool's spelling: `Containerfile`,
  `README.md`, and Materia's `MANIFEST.toml`.
- An application's deployed name is kebab; its Python import name is snake.
  `units/<app>/image/` may declare the image name.

A name is decided by who reads it, and there are four buckets. A token from one
belongs only where that bucket says, so a reader can answer "may this appear
here?" from the list alone (`decision:names-are-nominal-only-outside-the-fleet`).

- **Identity** — `smortress`, `smoresnet`, `smorespro`, `smorespi`. Nominal, and
  used only where something outside the fleet addresses the machine: its
  hostname, tailnet node, public DNS name, SSH alias, healthchecks check name,
  ignition hostname and runbook prose. Never in an image path, a unit, a program,
  a container, a dataset or a repository.
- **Role** — `server`, `edge`, `laptop`, `tang`. Used only for the artefact that
  must differ per host: `units/<role>/`, the bootc image repository, the sysext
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

**The role bucket owns the sysext asset.** `<role>.sysext.raw`, the
`<role>.sysext.raw.prev` copy the updater keeps as its rollback and the
`sysext-<role>-latest` release it downloads from are the artefact that must
differ per host, so their role prefix is the bucket and not a name inside an
image.

## Layout

One shared-library root, one root per host, one native Materia repository, and
one root for real application source. Each resource has one owner:

| Resource | Owner |
| --- | --- |
| Runtime application workloads: Quadlets, component services and timers, component configs and scripts, backup services and `profiles.toml` | `units/materia/state/components/<name>/`, declared by its `MANIFEST.toml` and the root `units/materia/state/MANIFEST.toml` |
| Boot contract: image, host-only boot units and configs, Ignition, host scripts, checks, tests and runbook | `units/<host>/` (`image/`, `state/`, `src/homelab/<host>/`, `tests/`, `runbook.md`) |
| Shared policy, boot unit templates and host facts, shell table readers, keys and pins | `units/platform/` |
| Laptop runtime extension recipe: payload manifest, package/env pins, recipe scripts and authored files | `units/laptop/state/sysext/` (`units/laptop/README.md`) |
| Cloudflare zone, DNS and tailnet policy | `units/tofu/state/` (`units/tofu/README.md`) |
| Application source, its tests and its package-built image | `units/<app>/` (`src/`, `tests/`, image in `units/<app>/image/`) |
| Image-only unit build context with no application source | `units/<image>/` (`image/`, `unit.toml`, `README.md`) |
| Shared workspace core and pytest plugin | `units/homelab/` (`homelab-core`) |
| Shared Python/uv runtime base image | `units/python-base/` (`ghcr.io/smores56/homelab/python-base:latest`) |
| Unit operations, local checks and component notes | each unit's `README.md`/`runbook.md`; `units/materia/README.md` for component checks and notes, `units/recovery/README.md` for the reader |
| Human-interactive dotfiles, mise environments, user secrets and CLIs | `units/user/` (`state/`, `src/homelab/user/`, `tests/`) |
| Cross-cutting topic pages | `docs/` (`docs/README.md`) |
| Boot/operator SOPS ciphertext and index | `units/secrets/state/` |
| Runtime component secrets | `units/materia/state/secrets/vault.yml` |
| Unit-local test fixtures | `units/<unit>/tests/fixtures/` |

```
units/
  <unit>/       one unit: unit.toml; optional mise.toml, pyproject.toml,
                src/homelab/<module>/, tests/, state/, image/, shims/,
                README.md, runbook.md
  <host>/       per-host boot contract (server, edge, laptop, tang):
    image/Containerfile
    state/      rootfs/  ignition/  systemd/ (where present)
                scripts/  pins.env  sysext/ (laptop only)
    src/homelab/<host>/  host check/runtime module
    tests/      pytest suite
    README.md, runbook.md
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
  secrets/state/  SOPS ciphertext and its index
  tofu/         Cloudflare OpenTofu configuration under state/
  tooling/      shared CI, publish, deploy, operator and checker Python modules;
                shims/ thin command entry points
  python-base/  shared Python/uv runtime base image
  agent-egress/  agent-jmap/  data-plane/  recovery/
                application source, tests, and image/ for image-building apps
  agent-runtime/ assistant/
                image-only build contexts: image/, unit.toml, README.md
  user/         human-interactive environment: state/ dotfiles/mise/secrets,
                src/homelab/user/ CLIs, tests/, README.md
docs/           cross-cutting topic pages indexed by docs/README.md
```

A suite lives beside the package it owns: `units/<host>/tests/`,
`units/<app>/tests/`, `units/materia/tests/`. Unit-local fixtures live under
`units/<unit>/tests/fixtures/`; there is no root test tree.

- Every top-level entry in a unit is one of the canonical slots checked by
  `units/homelab/tests/test_units_manifest.py`: `unit.toml`, optional
  `mise.toml`, `pyproject.toml` + `src/` + `tests/` as one code-unit set,
  `state/` for engine-native declarative resources, `image/` for Containerfile
  build contexts, `shims/` for thin command entry points, and `README.md` /
  `runbook.md` where operations exist. Engine-native trees keep their own layout
  inside `state/`.
- The host trees are not one template. `server/` ships its boot contract,
  controller units and image-shipped systemd units directly in
  `units/server/state/systemd/`, beside `state/rootfs/`, `state/ignition/`,
  `state/scripts/`, its check module under `src/homelab/server/`, `tests/` and
  `runbook.md`; its application workloads are Materia component state under
  `units/materia/state/components/`, not image content. `edge/` keeps its
  image-owned controller units (`gateway-update.service` and `.timer`) in
  `units/edge/state/systemd/` and the boot-plane drop-ins in
  `state/rootfs/usr/lib/systemd/system/`, and owns no separate Caddyfile or
  gateway unit source: `units/materia/state/components/gateway/` is the sole
  source for those. `laptop/` carries `state/pins.env` for the versions it
  moves alone, `state/sysext/` for its signed runtime extension and recipe,
  `README.md`, its check module, `tests/` and `runbook.md`. `tang/` carries its
  own `state/pins.env`, `state/ignition/`, `state/scripts/`, `state/rootfs/`
  (the whole delivery, because Fedora IoT ships the boot chain), its check
  module, `tests/` and `runbook.md`.
- `units/materia/state/` is the hand-maintained native Materia repository the
  controllers read over Git with `MATERIA_SOURCE_SUBPATH=units/materia/state`. The root
  `MANIFEST.toml` assigns components to hosts, and each component's
  `MANIFEST.toml` and `components/<name>/` resources are tool-shaped static
  files. There is no renderer, generator or committed mirror beside the tree.
  Component `.service`/`.timer` resources are the one unit location outside a
  host's `state/rootfs/` because the controllers install them at runtime, and
  `units/materia/tests/` holds the native contract and component suites.
- The boot plane is the one parameterised body rather than a shared tree: one
  authored unit per role in `units/platform/state/systemd/units/*.in`, that host's values in
  `units/platform/state/hosts.d/<host>.env`, and `units/platform/src/homelab/platform/render_units.py` writing
  each template under its own basename into the image at build time. Nothing
  rendered is committed. The unit name is the behaviour, so the runbooks, the
  enablement and `journalctl -u` read the same on every host.
- Units, programs and Quadlet filenames are named by type, with no fleet token
  (see [Naming](#naming)); `ContainerName=` follows the filename. A unit whose
  name systemd derives from a path keeps that name and carries a `Description=`
  instead, because a `var-lib-restic-hdd.mount` cannot be renamed.
- Checkers have two homes by scope: repo-wide assertions under
  `units/tooling/src/homelab/tooling/`, and image assertions under
  `python3 -m homelab.<host>.check` plus its pytest suite in
  `units/<host>/tests/`.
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
  image keeps the login contract and the mechanism for its one runtime
  extension. A change to the image is an image change and a maintenance-window
  reboot.
- The runtime system extension is the laptop's alone. Its payload manifest
  (`units/laptop/state/sysext/payload.tsv`) declares the repository-authored files
  under `/usr` staged by `units/laptop/state/sysext/stage.sh` over the package payload
  resolved at publish time; the payload's recipes add the `/opt` trees and
  binaries. It merges live under `/usr` and an RPM payload's `/opt` tree, and
  never over `/etc`, so the boot writers keep owning `/etc`. The server and edge
  carry no runtime extension: the server's runtime is image content or native
  Materia component state, and the edge's Caddy configuration, static site and
  application units are the `gateway` Materia component applied by
  `gateway-update.service` on first sync and on its timer.
- `homelab-tooling publish-scope` derives the image and extension sets
  from the tree and holds the publish triggers to them: a change that can affect
  one artifact republishes that artifact alone, and a change that can affect
  neither -- a CI-only script, a test, a document, a secret the image does not
  bake -- publishes nothing.

The objective test is the boot verdict rather than a judgement call: a unit in
`units/server/state/rootfs/usr/share/homelab/greenboot-units.txt` has to stay active
for greenboot to mark a boot good, so it stays in the image.
`deploy-units.txt` is the deploy ordering and wait list and also names data
units, whose faults are asserted non-fatally and cannot be fixed by a rollback.
`units/laptop/state/sysext/check-boundary.sh` refuses a laptop payload row the laptop
image also installs or that appears in the host's boot wait list. A name in
both planes is a shadowing bug -- the extension merges above `/usr` and `/opt`,
so it would silently win while the image's `/etc` symlink outlives a rollback
that removes what it points at.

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
  (`units/server/runbook.md` §4.5, §4.6), and the signature is checked on every
  pull: `/etc/containers/policy.json` rejects by default.
- A runtime change is one signed DDI for the laptop, built by
  `.github/workflows/publish-laptop-sysext.yml` through `publish-sysext.yml`,
  and applied by `sysext-update.timer` at 04:00: fetch, check the published
  sha256 and release file, install atomically beside `.prev`, merge with
  `systemd-sysext refresh --image-policy=root=signed`, and probe the merged
  release file. No reboot. No image carries a signed baseline DDI: the laptop
  fetches its extension at first boot (`sysext-first-boot.service`), and a fresh
  or reinstalled edge boots degraded until Materia completes its first remote
  sync, which greenboot waits for before marking the node healthy. The edge's
  runtime change is a Materia sync through `gateway-update.timer` at 04:30.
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
  `podman auto-update` (`units/server/runbook.md`, "Roll back an app update"). A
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

- `units/laptop/state/sysext/payload.tsv` is the only list of what rides the extension:
  `<source> <destination>` per row, tab-separated, assembled by
  `units/laptop/state/sysext/stage.sh` under `/usr`. The package payload, pinned recipes
  and `/opt` trees come from the laptop's `sysext/` inputs at publish time. The
  server and edge have no manifest: their runtime is image content or native
  Materia component state.
- `units/laptop/state/sysext/check-boundary.sh` holds the manifest to the image boundary:
  a row the laptop image also installs, a row or Quadlet unit in the host's
  deploy wait list (`deploy-units.txt`, which carries greenboot's required
  set), or an image Quadlet whose unit is not the boot path is refused. There is
  no image payload pruning step and no per-host ownership list: the image owns
  every unit it ships, and the laptop manifest owns what rides the extension.
- `homelab.tooling.cli sysext-update` (`units/tooling/src/homelab/tooling/sysext_update.py`) validates and pages, and never rolls back. On
  the timer it fetches the release and published sha256, refuses a release whose
  extension-release does not match `/etc/os-release`, keeps the previous file at
  `.prev` before replacing the live one, merges with
  `systemd-sysext refresh --always-refresh=yes --image-policy=root=signed`, and
  probes the merged release file; the boot path merges what is on disk under the
  same policy and probes when an image is present. Every failure exits nonzero
  into the `OnFailure=` page while `.prev` stays beside the live file. Rolling
  back is the operator's call, in the runbook.
- `units/platform/state/containers/sysext-verity.pem` is the trust anchor: the laptop image
  installs it as `/usr/lib/verity.d/homelab-sysext.crt` — systemd's userspace
  verifier enumerates only `*.crt`, and nothing puts this key in the kernel keyring
  at runtime, so the name is load-bearing — and every merge runs
  `--image-policy=root=signed`, so an image the key did not sign does not land.
  The private half is CI's `SYSEXT_VERITY_KEY` and a recovery-kit item
  (`docs/recovery-kit.md`); staging it is the laptop runbook's, and rotating it is
  a bootc change. It is never the cosign key: bootc cannot verify verity and
  `systemd-sysext` cannot verify cosign, so one key per artifact class is the
  only single verification path.

The recipe, the SELinux labelling and the publish job are `units/laptop/README.md`'s;
this page states the line they serve.

## Datasets

The pool `tank` has three lifecycle roots: `tank/raw` at `/var/srv` (the
datasource tree), `tank/state` at `/var/lib/state` (service state) and
`tank/cache` at `/var/lib/cache` (rebuildable data). Each `raw/<group>`,
`state/<service>` or `cache/<tree>` is a directory inside its root, not a
dataset of its own. `/srv` holds only portable content -- original files, plain
text and standard sidecars; every application keeps its state under
`/var/lib/state`, and nothing in `tank/cache` is a backup root.
`units/tooling/src/homelab/tooling/storage.py` is the single table;
`docs/datasets.md` states the rule, each tree's layout, and the mutability a
consumer's mount mode is checked against.

## Secrets

Boot and operator SOPS ciphertext is JSON under `units/secrets/state/`; the
runtime secrets vault is component-scoped YAML at
`units/materia/state/secrets/vault.yml`, tracked as SOPS ciphertext and encrypted by
the same policy. Each domain has one registry of what it holds.

- Machine boot and operator: `units/secrets/state/boot.json`,
  `units/secrets/state/cloudflare.json`. The user domain holds one file for its
  own domain (`units/user/state/secrets/dotfiles.json`), and both use the same
  layout.
- Runtime secrets live under `components.<component>` in the Materia vault and
  each component manifest's `Secrets = [...]` declares its consumers.
  `homelab-tooling materia-vault check` proves declarations and Podman secret
  reads stay inside the owning component; boot secrets and the machine age
  identity stay outside Materia.
- `units/secrets/state/index.json` is the owner and consumer registry for boot outputs:
  every output names its bundle, key, consumer, owner, group, mode, and output
  shape. The rendered manifest is never hand-edited.
- `.sops.yaml` and the user state SOPS config
  (`units/user/state/common/.config/sops/sops.yaml`) are generated policy, never
  ciphertext. Both render from the canonical `homelab-tooling sops-policy`
  profiles, and the drift guard checks both renders; machine CI never runs
  user-scope unit tests.
- Secret keys are `snake_case` in SOPS and hyphenated only where a runtime name
  requires it (`app-<name>-<secret>`, Podman secret names). That transform is
  declared and checked, not implicit.
- No agent holds an age identity. Ciphertext changes are an operator step; a
  script that decrypts takes an explicit config and key.

## Enforcement

`mise run check` is the check every change runs. Each rule above gains a
mechanical check where the tree can express it: ruff and pytest for Python,
shellcheck and shfmt for shell, and the always-run guards in root `mise.toml`
`[tasks.guards]` -- the real-risk CLI checks `homelab-tooling check-action-pins`,
`check-pr-secret-boundary`, `check-sops-drift` and `check-plane-graph`, plus the
pytest guards `units/homelab/tests/test_workspace_dependencies.py`,
`test_task_sources.py`, `test_scope_boundary.py` and `test_build_cache.py`.
Real-risk pytest suites live in the owning unit's `tests/` and run when
affected.
