# Conventions

The rules the homelab repositories share. Each one is stated here once; the
other documents link to this page instead of restating it.

| Scope | Repository |
| --- | --- |
| Machine: what must run headless or be advertised by a host | `homelab` (`hosts/`, `apps/`, `infra/`) |
| Human-interactive environment | `homelab` (`user/`) |
| Archived predecessor of the human environment | `dotfiles` |
| Archived predecessor of the laptop image | `smorespro-image` |

## The boundary

Machine configuration is what must run headless or be advertised by the
machine. Human environment is what is used from an interactive terminal or
desktop session.

- Nothing in the machine domains (`hosts/`, `apps/`, `infra/`) depends on
  `user/`: no unit, script, image build, host check, or CI job reads that tree
  or a value only its bootstrap produces. A tool's own cache or install
  directory under `$HOME` is not machine configuration. A host that has never
  seen a `user/` checkout boots, serves everything it advertises, and passes its
  gate. The public `bootstrap` name is the one exception: its Caddy redirect
  points at `user/scripts/bootstrap.sh`, a path inside this repository, while
  no machine file reads the tree. The old `~/Repos/github.com/smores56/dotfiles`
  path is a compatibility redirect to `user/` where a machine still has it.
- The machine ships what it advertises. The server image ships upstream Zellij
  pinned in `infra/lib/pins.env`, checked against the binary's published sha256;
  the laptop's runtime extension carries its own Zellij release, pinned in
  `hosts/laptop/sysext/zellij.env`. Their user units are mise `dev.mise.*`
  declarations in `user/`, with the owner's linger in the image so the manager
  starts without a login. The laptop image ships a complete Umbriel session whose
  fallback config names only applications that image installs.
- `user/` layers the human environment on top: shell, editor, window manager,
  ssh-agent, fonts, wallpapers, tokens and keys produced for the user, and the
  rootless desktop Quadlets that belong to an interactive session. None of it
  is a prerequisite for a host.
- `/srv` is the machine's data plane under one `root:root 0700` root: the
  operator reaches a tree through the application that serves it, and an
  interactive account needs `sudo` for the path. `user/` never links a `/srv`
  tree into `$HOME`; the operator's clones live under `~/Repos`, which no unit
  reads.

## Naming

Snake case only where Python's import syntax requires it; kebab case for every
other file and directory.

- Importable Python packages, modules, and tests: `snake_case`
  (`infra/lib/python/<package>/`, `apps/<package>/tests/`).
- Executable programs in any language: kebab (`infra/scripts/check/doc-refs.py`).
- Directories, documents, units, Quadlet files, runbooks, and sourced shell
  libraries: kebab (`hosts/server/`, `docs/secrets.md`, `apps-lib.bash`).
- A tool-defined filename keeps the tool's spelling: `Containerfile`,
  `README.md`, Materia's `MANIFEST.toml`, and Pants's `BUILD`.
- An application's deployed name is kebab; its Python import name is snake.
  `apps/<snake>/image/` may declare the image name, and every image has an
  owner.

A name is decided by who reads it, and there are four buckets. A token from one
belongs only where that bucket says, so a reader can answer "may this appear
here?" from the list alone (`decision:names-are-nominal-only-outside-the-fleet`).

- **Identity** — `smortress`, `smoresnet`, `smorespro`, `smorespi`. Nominal, and
  used only where something outside the fleet addresses the machine: its
  hostname, tailnet node, public DNS name, SSH alias, healthchecks check name,
  ignition hostname and runbook prose. Never in an image path, a unit, a program,
  a container, a dataset or a repository.
- **Role** — `server`, `edge`, `laptop`, `tang`. Used only for the artefact that
  must differ per host: `hosts/<role>/`, the bootc image repository, the sysext
  asset and its release, the extension-release name, `infra/lib/hosts.d/<role>.env`,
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

- A unit that ships on more than one host comes from `infra/lib/systemd/units/*.in`,
  rendered by `infra/lib/systemd/render-units.py` under the template's own basename,
  with the differences in `infra/lib/hosts.d/<role>.env`. A host-only unit is an
  authored file with no template: a template with one consumer is friction, and
  one body per name is what keeps two copies from drifting.
- A unit name may not shadow an upstream unit or a `dotfiles` user unit. The
  laptop runs both layers, and which of the two a shadowed name starts is not
  something the name says.

`infra/scripts/check/names.sh` holds the four buckets over the tree. No name that
predates the rule is left, so `infra/scripts/check/names.allowlist` is gone: a missing
file is zero legacy names, and the row mechanism it held stays for a later rename
to ratchet with.

Two shapes are deliberately outside the rules:

- **A runbook's migration step is history.** The commands an operator runs to move
  a host off the previous image quote the names that image used, and those are
  instructions about old state rather than a live name. A line
  `<!-- names:legacy -->` exempts the fenced block that follows it, and only that
  block: a step written as prose outside one is still judged. Mark the block,
  never the file.
- **The role bucket owns the sysext asset.** `<role>.sysext.raw`, the
  `<role>.sysext.raw.prev` copy the updater keeps as its rollback and the
  `sysext-<role>-latest` release it downloads from are the artefact that must
  differ per host, so their role prefix is the bucket and not a name inside an
  image.

## Layout

One shared-library root, one root per host, one native Materia repository, and
one root for real application source. Each resource has one owner:

| Resource | Owner |
| --- | --- |
| Runtime application workloads: Quadlets, component services and timers, component configs and scripts, backup services and `profiles.toml` | `apps/materia/components/<name>/`, declared by its `MANIFEST.toml` and the root `apps/materia/MANIFEST.toml` |
| Boot contract: image, host-only boot units and configs, Ignition, host scripts, checks, tests and runbook | `hosts/<host>/` |
| Shared policy, boot unit templates and host facts, shell and installable Python libraries, keys, pins and sysext recipe | `infra/lib/` |
| Application source, its tests and its package-built image | `apps/<pkg>/` (image in `apps/<pkg>/image/`) |
| Standalone image build context with no application source | `apps/images/<name>/` |
| Human-interactive dotfiles, mise environments and user units | `user/` |
| Flat topic pages and the canonical component notes | `docs/` |
| Boot/operator SOPS ciphertext and index | `secrets/` |
| Gate harness: Pants gate runner, skip budgets, fixtures and helpers | `tests/` |
| Runtime component secrets | `apps/materia/secrets/vault.yml` |

```
hosts/
  <host>/
    Containerfile  rootfs/  ignition/  units/systemd/ (where present)
    check.sh  check/  scripts/ (where present)  tests/  runbook.md
apps/
  materia/      hand-maintained native Materia repository:
                MANIFEST.toml, components/<name>/, secrets/vault.yml, tests/
  <pkg>/        application source, tests, and image/ when it builds an image
  images/       standalone image build contexts with no application source
  _shared/      shared application Python with its tests
user/           human-interactive domain imported from dotfiles, own gate
infra/
  lib/          shared policy and boot-template library:
    containers/ policy, policy.d/, registries.d/, cosign.pub,
                sysext-verity.pem, render-policy.sh
    greenboot/  required checks, per-host assertions, non-fatal wanted checks
    hosts.d/    <host>.env: what only that host decides
    notify/     the notification check table
    python/     data_plane/ and recovery/: installable, tests beside them
    shell/      shared shell libraries
    ssh/        authorized-keys.d/: the one key every host reads
    sudoers/    the sudoers gate
    sysext/     the laptop runtime extension recipe and its boundary
    systemd/    units/*.in: the boot plane's templates, and render-units.py
    pins.env    shared tool pins
    tests/      the library's own drift, renderer and plane contracts
  scripts/      shared CI, deploy, operator and checker scripts, with tests
  tofu/         the Cloudflare OpenTofu configuration and its tests
  tests/        repo-wide lint contracts
tests/          the gate harness: Pants gate runner, skip budgets, fixtures, helpers
docs/           flat topic pages, runbooks live beside each host
secrets/        SOPS ciphertext and its index
3rdparty/       Pants lock metadata
```

A suite lives beside the package it owns: `hosts/<host>/tests/`,
`infra/.../tests/`, `apps/materia/tests/`, `apps/<pkg>/tests/`, `docs/tests/`.
`tests/` holds no subject suite, only the harness every suite loads.

- `libs/`, `bootc/`, a top-level `units/`, and a top-level `ignition/` do not
  exist: each has folded into `infra/lib/` or into its host root.
- The host trees are not one template. `server/` ships its boot contract,
  controller units and image-shipped systemd units directly in
  `units/systemd/`, beside `rootfs/`, `ignition/`, `scripts/`, `check/`,
  `tests/` and `runbook.md`; its application workloads are Materia component
  state under `apps/materia/components/`, not image content. `edge/` keeps its
  image-owned controller units (`gateway-update.service` and `.timer`) in
  `units/systemd/` and the boot-plane drop-ins in
  `rootfs/usr/lib/systemd/system/`, and owns no separate Caddyfile or gateway
  unit source: `apps/materia/components/gateway/` is the sole source for those.
  `laptop/` carries `pins.env` for the versions it moves alone, `sysext/` for
  its signed runtime extension, `README.md`, `check/`, `tests/` and
  `runbook.md`. `tang/` carries its own `pins.env`, `ignition/`, `scripts/`,
  `rootfs/` (the whole delivery, because Fedora IoT ships the boot chain),
  `check/`, `tests/` and `runbook.md`.
- `apps/materia/` is the hand-maintained native Materia repository the
  controllers read over Git with `MATERIA_SOURCE_SUBPATH=apps/materia`. The root
  `MANIFEST.toml` assigns components to hosts, and each component's
  `MANIFEST.toml` and `components/<name>/` resources are tool-shaped static
  files. There is no renderer, generator or committed mirror beside the tree.
  Component `.service`/`.timer` resources are the one unit location outside
  `hosts/` because the controllers install them at runtime, and
  `apps/materia/tests/` holds the native contract and component suites.
- The boot plane is the one parameterised body rather than a shared tree: one
  authored unit per role in `infra/lib/systemd/units/*.in`, that host's values in
  `infra/lib/hosts.d/<host>.env`, and `infra/lib/systemd/render-units.py` writing
  each template under its own basename into the image at build time. Nothing
  rendered is committed, and a host tree holding one is
  `infra/scripts/check/lib-drift.sh` failing. The unit name is the behaviour, so
  the runbooks, the enablement and `journalctl -u` read the same on every host.
- Units, programs and Quadlet filenames are named by type, with no fleet token
  (see [Naming](#naming)); `ContainerName=` follows the filename. A unit whose
  name systemd derives from a path keeps that name and carries a `Description=`
  instead, because a `var-lib-restic-hdd.mount` cannot be renamed.
- Checkers have two homes by scope: repo-wide assertions under
  `infra/scripts/check/<subject>`, and image assertions under
  `hosts/<host>/check.sh` plus its `check/` sections.
- Documentation is flat under `docs/`, one page per topic, indexed by
  `docs/README.md`; `docs/apps.md` is the canonical page for component local
  checks and per-app state/backup notes. Runbooks live in the host they operate.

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
  (`hosts/laptop/sysext/payload.tsv`) declares the repository-authored files
  under `/usr` staged by `infra/lib/sysext/stage.sh` over the package payload
  resolved at publish time; the payload's recipes add the `/opt` trees and
  binaries. It merges live under `/usr` and an RPM payload's `/opt` tree, and
  never over `/etc`, so the boot writers keep owning `/etc`. The server and edge
  carry no runtime extension: the server's runtime is image content or native
  Materia component state, and the edge's Caddy configuration, static site and
  application units are the `gateway` Materia component applied by
  `gateway-update.service` on first sync and on its timer.
- `infra/scripts/check/publish-scope.sh` derives the image and extension sets
  from the tree and holds the publish triggers to them: a change that can affect
  one artifact republishes that artifact alone, and a change that can affect
  neither -- a CI-only script, a test, a document, a secret the image does not
  bake -- publishes nothing.

The objective test is the boot verdict rather than a judgement call: a unit in
`hosts/server/rootfs/usr/share/homelab/greenboot-units.txt` has to stay active
for greenboot to mark a boot good, so it stays in the image.
`deploy-units.txt` is the deploy ordering and wait list and also names data
units, whose faults are asserted non-fatally and cannot be fixed by a rollback.
`infra/lib/sysext/check-boundary.sh` refuses a laptop payload row the laptop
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
  (`hosts/server/runbook.md` §4.5, §4.6), and the signature is checked on every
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
  `podman auto-update` (`hosts/server/runbook.md`, "Roll back an app update"). A
  hold names its reason beside the pin it keeps in `infra/scripts/quadlet-images.sh` --
  the Immich Postgres extension set is the hold today -- and everything else
  floats.
- `/etc` is never overlaid, by extension or by a converge.
  `systemd-confext` was rejected on evidence, not taste: an upper directory rooted
  in `/var` is `var_lib_t`, so the confined boot writers are refused
  (`chpasswd` needs `passwd_t` writing `/etc`). A runtime config path therefore
  lives under `/usr/share`, and an image-shipped symlink is how a reader that
  insists on `/etc` finds it.

Four artifacts keep the runtime plane honest, one owner each:

- `hosts/laptop/sysext/payload.tsv` is the only list of what rides the extension:
  `<source> <destination>` per row, tab-separated, assembled by
  `infra/lib/sysext/stage.sh` under `/usr`. The package payload, pinned recipes
  and `/opt` trees come from the laptop's `sysext/` inputs at publish time. The
  server and edge have no manifest: their runtime is image content or native
  Materia component state.
- `infra/lib/sysext/check-boundary.sh` holds the manifest to the image boundary:
  a row the laptop image also installs, a row or Quadlet unit in the host's
  deploy wait list (`deploy-units.txt`, which carries greenboot's required
  set), or an image Quadlet whose unit is not the boot path is refused. There is
  no image payload pruning step and no per-host ownership list: the image owns
  every unit it ships, and the laptop manifest owns what rides the extension.
- `infra/scripts/sysext-update.sh` validates and pages, and never rolls back. On
  the timer it fetches the release and published sha256, refuses a release whose
  extension-release does not match `/etc/os-release`, keeps the previous file at
  `.prev` before replacing the live one, merges with
  `systemd-sysext refresh --always-refresh=yes --image-policy=root=signed`, and
  probes the merged release file; the boot path merges what is on disk under the
  same policy and probes when an image is present. Every failure exits nonzero
  into the `OnFailure=` page while `.prev` stays beside the live file. Rolling
  back is the operator's call, in the runbook.
- `infra/lib/containers/sysext-verity.pem` is the trust anchor: the laptop image
  installs it as `/usr/lib/verity.d/homelab-sysext.crt` — systemd's userspace
  verifier enumerates only `*.crt`, and nothing puts this key in the kernel keyring
  at runtime, so the name is load-bearing — and every merge runs
  `--image-policy=root=signed`, so an image the key did not sign does not land.
  The private half is CI's `SYSEXT_VERITY_KEY` and a recovery-kit item
  (`docs/recovery-kit.md`); staging it is the laptop runbook's, and rotating it is
  a bootc change. It is never the cosign key: bootc cannot verify verity and
  `systemd-sysext` cannot verify cosign, so one key per artifact class is the
  only single verification path.

The recipe, the SELinux labelling and the publish job are `infra/lib/sysext/README.md`'s;
this page states the line they serve.

## Datasets

The pool `tank` has three lifecycle roots: `tank/raw` at `/var/srv` (the
datasource tree), `tank/state` at `/var/lib/state` (service state) and
`tank/cache` at `/var/lib/cache` (rebuildable data). Each `raw/<group>`,
`state/<service>` or `cache/<tree>` is a directory inside its root, not a
dataset of its own. `/srv` holds only portable content -- original files, plain
text and standard sidecars; every application keeps its state under
`/var/lib/state`, and nothing in `tank/cache` is a backup root.
`hosts/server/scripts/storage-layout.sh` is the single table;
`docs/datasets.md` states the rule, each tree's layout, and the mutability a
consumer's mount mode is checked against.

## Secrets

Boot and operator SOPS ciphertext is JSON under `secrets/`; the runtime secrets
vault is component-scoped YAML at `apps/materia/secrets/vault.yml`, tracked as
SOPS ciphertext and encrypted by the same policy. Each domain has one registry
of what it holds.

- Machine boot and operator: `secrets/boot.json`, `secrets/cloudflare.json`.
  `user/` holds one file for its own domain (`user/secrets/dotfiles.json`), and
  both use the same layout.
- Runtime secrets live under `components.<component>` in the Materia vault and
  each component manifest's `Secrets = [...]` declares its consumers.
  `infra/scripts/materia-vault.py check` proves declarations and Podman secret
  reads stay inside the owning component; boot secrets and the machine age
  identity stay outside Materia.
- `secrets/index.json` is the owner and consumer registry for boot outputs:
  every output names its bundle, key, consumer, owner, group, mode, and output
  shape. The rendered manifest is never hand-edited.
- `.sops.yaml` and the `user/` SOPS config are generated policy, never
  ciphertext. This repository owns the canonical machine policy; `user/` vendors
  a byte-identical copy and drift-checks toward it, and machine CI never reads
  `user/`.
- Secret keys are `snake_case` in SOPS and hyphenated only where a runtime name
  requires it (`app-<name>-<secret>`, Podman secret names). That transform is
  declared and checked, not implicit.
- No agent holds an age identity. Ciphertext changes are an operator step; a
  script that decrypts takes an explicit config and key.

## Enforcement

[`infra/scripts/check/doc-refs.py`](../infra/scripts/check/doc-refs.py) holds references to
live paths, `docs/kanbei-critical.md` names the paths that need owner review,
and `tests/gate.sh` is the check every change runs. Each rule above gains a
mechanical check where the tree can express it: ruff and pytest for Python,
shellcheck and shfmt for shell, and the repo-wide convention and orphan
checkers.
