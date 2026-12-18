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
- The machine ships what it advertises. The terminal is upstream Zellij from
  the runtime extension, checked against its published sha256; its user units
  are mise `dev.mise.*` declarations in `user/`, with the owner's linger in the
  image so the manager starts without a login. The laptop image ships a
  complete Umbriel session whose fallback config names only applications that
  image installs.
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
  `README.md`, Materia's `MANIFEST.toml`, Pkl's `PklProject`, and Pants's
  `BUILD`.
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

One shared-library root, one root per host, one root per application.

```
infra/lib/
  containers/   policy, registries.d, cosign.pub
  greenboot/    required checks
  hosts.d/      <host>.env: what only that host decides
  systemd/      units/: the boot plane's templates, and the renderer
  ssh/          authorized-keys.d/: the one key every host reads
  sudoers/      the sudoers gate
  pins.env      shared tool pins
  python/       <package>/  installable, with tests beside it
hosts/
  <host>/
    Containerfile  ignition/  rootfs/
    check.sh  check/  runbook.md
apps/
  <name>/       source, tests, and image/ when it builds a container
apps/images/         only images with no application source
user/           human-interactive domain imported from dotfiles, own gate
infra/scripts/        shared CI, deploy, and operator scripts
infra/scripts/check/  the repo-wide checkers, one file per subject
infra/tofu/           the Cloudflare OpenTofu config
secrets/        SOPS ciphertext and its index
tests/          the gate harness: selector, skip budgets, fixtures, helpers
docs/           flat topic pages
```

A suite lives beside the package it owns: `hosts/<host>/tests/`,
`infra/.../tests/`, `apps/<name>/tests/`, `docs/tests/`. `tests/` holds no
subject suite, only the harness every suite loads.

- `libs/`, `bootc/`, a top-level `units/`, and a top-level `ignition/` do not
  exist: each has folded into `infra/lib/` or into its host root.
- The host trees are not one template. `server/` is the only host with a unit
  tree: `units/systemd/` ships beside its `Containerfile`, while `units/quadlet/`
  is the payload's (the image ships no Quadlet), with `infra/scripts/` and `check/`. `edge/` keeps its
  image-owned controller units in `units/systemd/` and the boot-plane drop-ins in
  `rootfs/usr/lib/systemd/system/`; its runtime units are generated Materia component
  state under `apps/gateway/`. `laptop/` has the same shape as the others
  and adds a `pins.env` of its own for the versions it moves alone, plus
  `README.md` and `switch.md`. `tang/` is the same shape for a Fedora IoT host:
  its `pins.env` holds the arm64 base and its one vendored tarball, and its
  `rootfs/` is the whole delivery because Fedora IoT ships the boot chain.
- `apps/materia/` is generated, not hand-written: it is the Materia repository
  the controller reads over Git. Its `MANIFEST.toml` files and
  `components/<name>/` resources are tool-shaped, and the `.service`/`.timer`
  resources are the one unit location outside `hosts/` because the controller
  installs them at runtime. The source is `apps/materia.pkl` and the component
  models beside the applications, and `apps/render.sh --check` refuses a stale
  tree.
- The boot plane is the one exception, and it is a parameterised body rather
  than a shared tree: one authored unit per role in `infra/lib/systemd/units/*.in`,
  that host's values in `infra/lib/hosts.d/<host>.env`, and
  `infra/lib/systemd/render-units.py` writing each template under its own basename
  into the image at build time. Nothing rendered is committed, and a host tree
  holding one is `infra/scripts/check/lib-drift.sh` failing. The unit name is the
  behaviour, so the runbooks, the enablement and `journalctl -u` read the same
  on every host.
- Units, programs and Quadlet filenames are named by type, with no fleet token
  (see [Naming](#naming)); `ContainerName=` follows the filename. A unit whose
  name systemd derives from a path keeps that name and carries a `Description=`
  instead, because a `var-lib-restic-hdd.mount` cannot be renamed.
- Checkers have two homes by scope: repo-wide assertions under
  `infra/scripts/check/<subject>`, and image assertions under
  `hosts/<host>/check.sh` plus its `check/` sections.
- Documentation is flat under `docs/`, one page per topic; runbooks live in the
  host they operate, and an application's document lives with the application.

## Delivery

Two signed artifacts, one line: the boot contract and the runtime plane.

- The bootc image is the boot contract -- what must exist before `/var`, the
  decrypted secrets and the network are usable, plus the programs that apply the
  other artifact and the updater that fetches it. A change to it is an image
  change and a maintenance-window reboot.
- The runtime system extension carries the units, Quadlets and programs a host's
  payload manifest declares (`hosts/server/sysext/payload.tsv`,
  `hosts/laptop/sysext/payload.tsv`). It merges live under `/usr` and an RPM
  payload's `/opt` tree, and never over `/etc`, so the boot writers keep owning
  `/etc`. The edge has no routine sysext:
  its Caddy configuration, static site and application units are generated
  Materia component state applied by `gateway-update.service` on first sync and
  on its timer.
- `infra/scripts/check/publish-scope.sh` derives both sets from the tree and holds the
  two publish triggers to them: a change that can affect one artifact
  republishes that artifact alone, and a change that can affect neither -- a
  CI-only script, a test, a document, a secret the image does not bake --
  publishes nothing.

The objective test is the boot verdict rather than a judgement call: a unit in
`hosts/server/rootfs/usr/share/homelab/deploy-units.txt` has to stay active for
greenboot to mark a boot good, so it stays in the image, and
`infra/lib/sysext/check-boundary.sh` refuses a payload row the image also installs or
that greenboot requires. A name in both planes is a shadowing bug -- the
extension merges above `/usr` and `/opt`, so it would silently win while the
image's `/etc` symlink outlives a rollback that removes what it points at.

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
- A runtime change is one signed DDI per host that still carries an extension,
  built by that host's `.github/workflows/publish-<host>-sysext.yml` through
  `publish-sysext.yml`, and applied by `sysext-update.timer` at 04:00: fetch,
  verify, `systemd-sysext refresh`, `daemon-reload`, then start what the
  extension's own unit list names. No reboot. No image carries a signed baseline
  DDI: the server and laptop fetch their extension at first boot
  (`sysext-first-boot.service`), and a fresh or reinstalled edge boots degraded
  until Materia completes its first remote sync, which greenboot waits for
  before marking the node healthy. The edge's runtime change is a Materia sync
  through `gateway-update.timer` at 04:30.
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

Six artifacts keep the runtime plane honest, one owner each:

- `hosts/<host>/sysext/payload.tsv` is the only list of what rides the extension
  for a host that still has one (server and laptop): `<source> <destination>` per row,
  tab-separated, assembled by `infra/lib/sysext/stage.sh`. The image stops shipping a
  row with `infra/lib/sysext/prune-image.sh`, which reads the same table, so no
  Containerfile line names a pruned unit and the boundary check keeps its meaning.
  The edge has no manifest: its runtime is generated Materia component state.
- `hosts/<host>/boot-units.list` is the other half of that decision (SDLC #1335):
  a unit under `hosts/<host>/units/systemd/` has exactly one owner, the image
  (a line here) or the extension (a payload row). A line carries the reason it
  is the image's — a boot needs it before the merge, or the task that moves it
  has not run — and the line is deleted by the move. `infra/lib/sysext/check-boundary.sh`
  and `infra/scripts/check/publish-scope.sh` refuse a unit in both files and a unit in
  neither, and `deploy-units.txt` may not name a payload unit.
- `hosts/<host>/sysext/retire.list` is the names the tree dropped and the
  image's enable list could not remove: a rename leaves the old unit's
  `/etc/systemd/system` link behind, and nothing else sweeps it. The updater
  stops, disables and unlinks each name on its next run and pages if one
  refuses; a retired name may exist nowhere in the tree.
- `/usr/share/homelab/sysext-units.txt` is the staged units read back, written
  on every stage. The image cannot `systemctl enable` a unit it no longer ships,
  so each payload unit with an `[Install]` section gets its wants symlink from a
  tmpfiles `L` line in `hosts/server/rootfs/etc/tmpfiles.d/homelab.conf`, and a
  dangling link until the first merge is a unit systemd skips, not a failed boot;
  a Quadlet's symlink is its own generator's. A user unit is not PID 1's to
  start, so the remaining machine-shipped user units are named in
  `sysext-user-units.txt` instead: the updater's user pass reloads each
  lingered manager and starts or restarts the list there. User-session units
  that belong to the owner or agent (the Zellij web terminal and its keepalive
  timer, and the agent's OpenCode updater) are mise `dev.mise.*` declarations
  in `user/` instead; `mise bootstrap` writes, enables and restarts them, and
  lingering stays host bootstrap.
- `infra/scripts/sysext-update.sh` validates and pages, and never rolls back. On the
  timer a listed unit that does not verify starts none of them; at boot every
  name is answered by `LoadState` (a Quadlet's unit has no file the analyzer can
  read) and the loadable set starts in one transaction, a name that does not
  load or verify being counted and paged rather than holding the machine back.
  A start that fails is counted, and every case exits nonzero into the
  `OnFailure=` page while `.prev` stays beside the live file. Rolling back is the
  operator's call, in the runbook.
- `infra/lib/containers/sysext-verity.pem` is the trust anchor: each image that
  carries an extension (server and laptop) installs it as
  `/usr/lib/verity.d/homelab-sysext.crt` — systemd's userspace verifier enumerates
  only `*.crt`, and nothing puts this key in the kernel keyring at runtime, so the
  name is load-bearing — and every merge runs `--image-policy=root=signed`, so an
  image the key did not sign does not land. The private half is CI's `SYSEXT_VERITY_KEY` and a recovery-kit item
  (`docs/recovery-kit.md`); rotating it is a bootc change. It is never the cosign
  key: bootc cannot verify verity and `systemd-sysext` cannot verify cosign, so
  one key per artifact class is the only single verification path.

The recipe, the SELinux labelling and the publish job are `infra/lib/sysext/README.md`'s;
this page states the line they serve.

## Datasets

`/srv` is the datasource tree and `/var/lib/state` is the service-state tree. The
one `tank/raw` dataset behind `/srv` holds only portable content -- original
files, plain text and standard sidecars -- with each `raw/<group>` a directory
inside it; every application keeps its state in a directory under the one
`state` dataset.
`hosts/server/scripts/storage-layout.sh` is the single
table; `docs/datasets.md` states the rule, each tree's layout, and the mutability
a consumer's mount mode is checked against.

## Secrets

Boot and operator SOPS ciphertext is JSON under `secrets/`; the runtime secrets
vault is component-scoped YAML under apps/materia/secrets/ (operator-created),
encrypted by the same policy. Each domain has one registry of what it holds.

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
