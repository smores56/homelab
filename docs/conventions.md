# Conventions

The rules the homelab repositories share. Each one is stated here once; the
other documents link to this page instead of restating it.

| Scope | Repository |
| --- | --- |
| Machine: what must run headless or be advertised by a host | `homelab-platform` |
| Tenant: the applications and the images they build | `homelab-apps` |
| Human-interactive environment | `dotfiles` |
| Archived predecessor of the platform image | `smorespro-image` |

## The boundary

Machine configuration is what must run headless or be advertised by the
machine. Human environment is what is used from an interactive terminal or
desktop session.

- Nothing in `homelab-platform` depends on `dotfiles`: no unit, script, image
  build, host check, or CI job reads a checkout or a value only a bootstrap
  produces. A tool's own cache or install directory under `$HOME` is not
  machine configuration. A host that has never seen `dotfiles` boots, serves
  everything it advertises, and passes its gate.
- The machine ships what it advertises. The terminal is zellij from the image,
  pinned by sha256 and started by a machine-owned user unit; the laptop image
  ships a complete niri session whose fallback config names only applications
  that image installs.
- `dotfiles` layers the human environment on top: shell, editor, window manager,
  ssh-agent, fonts, wallpapers, tokens and keys produced for the user, and the
  rootless desktop Quadlets that belong to an interactive session. None of it
  is a prerequisite for a host.
- `/srv/git` on the server is the `raw/git` dataset: `hosts/server/scripts/init-zpool.sh`
  creates it, owns it, and re-applies its ACL at every boot. `dotfiles` may
  create the root on a host whose machine layer does not, and never takes
  ownership of one that already exists.

## Naming

Snake case only where Python's import syntax requires it; kebab case for every
other file and directory.

- Importable Python packages, modules, and tests: `snake_case`
  (`lib/python/<package>/`, `apps/<package>/tests/`).
- Executable programs in any language: kebab (`scripts/check/doc-refs.py`).
- Directories, documents, units, Quadlet files, runbooks, and sourced shell
  libraries: kebab (`hosts/server/`, `docs/secrets.md`, `apps-lib.bash`).
- An application's deployed name is kebab; its Python import name is snake.
  `apps/<snake>/image/` may declare the image name, and every image has an
  owner.

## Layout

One shared-library root, one root per host, one root per application.

```
lib/
  containers/   policy, registries.d, cosign.pub
  greenboot/    required checks
  hosts.d/      <host>.env: what only that host decides
  systemd/      units/: the platform plane's templates, and the renderer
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
images/         only images with no application source
scripts/        shared CI, deploy, and operator scripts
scripts/check/  the repo-wide checkers, one file per subject
tests/          bats suites for host and shell contracts
docs/           flat topic pages
```

- `libs/`, `bootc/`, a top-level `units/`, and a top-level `ignition/` do not
  exist: each has folded into `lib/` or into its host root.
- The host trees are not one template. `server/` is the only host with a unit
  tree: `units/systemd/` and `units/quadlet/` ship beside its `Containerfile`,
  `scripts/` and `check/`. `edge/` bakes its units into
  `rootfs/usr/lib/systemd/system/`. `laptop/` has the same shape as the others
  and adds a `pins.env` of its own for the versions it moves alone, plus
  `README.md` and `switch.md`.
- The platform plane is the one exception, and it is a parameterised body rather
  than a shared tree: one authored unit per role in `lib/systemd/units/*.in`,
  that host's values in `lib/hosts.d/<host>.env`, and
  `lib/systemd/render-units.py` writing the prefixed unit into the image at
  build time. Nothing rendered is committed, and a host tree holding one is
  `scripts/check/lib-drift.sh` failing. Unit names keep their host prefix, so
  the runbooks, the enablement and `journalctl -u` read what they always read.
- Every unit carries its host prefix (`smortress-`, `smoresnet-`,
  `smorespro-`), except the names systemd derives from a path, which carry a
  `Description=` instead. Quadlets are the second exception: their filenames
  stay unprefixed kebab (`agent-brave.container`) because the generator derives
  the unit name from the path, and `ContainerName=` inside the file carries the
  host prefix (`ContainerName=smortress-agent-brave`).
- Checkers have two homes by scope: repo-wide assertions under
  `scripts/check/<subject>`, and image assertions under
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
  payload manifest declares (`hosts/server/sysext/payload.tsv`). It merges live
  under `/usr` and never over `/etc`, so the boot writers keep owning `/etc`.
- `scripts/check/publish-scope.sh` derives both sets from the tree and holds the
  two publish triggers to them: a change that can affect one artifact
  republishes that artifact alone, and a change that can affect neither -- a
  CI-only script, a test, a document, a secret the image does not bake --
  publishes nothing.

## Datasets

`/srv` is the datasource tree and `/var/lib` is the service-state tree. A
`raw/<group>` dataset holds only portable content -- original files, plain text
and standard sidecars -- and every application keeps its state in a
`state/<app>` dataset, and the tenant's own tree is `state/apps`.
`hosts/server/scripts/storage-layout.sh` is the single
table; `docs/datasets.md` states the rule, each dataset's layout, and the
mutability a consumer's mount mode is checked against.

## Secrets

All SOPS ciphertext is JSON, one file per consumer domain, with one registry of
what each file holds.

- Platform: `secrets/boot.json`, `secrets/apps.json`, `secrets/agents.json`,
  `secrets/cloudflare.json`. `dotfiles` holds one file for its own domain,
  `homelab-apps` holds the tenant ciphertext, and both use the same layout.
- `secrets/index.json` is the owner and consumer registry: every output names
  its bundle, key, consumer, owner, group, mode, and output shape. The rendered
  manifest is never hand-edited.
- `.sops.yaml` and the dotfiles SOPS config are generated policy, never
  ciphertext. The platform owns the canonical policy; `dotfiles` vendors a
  byte-identical copy and drift-checks toward it, and platform CI never fetches
  `dotfiles`.
- Secret keys are `snake_case` in SOPS and hyphenated only where a runtime name
  requires it (`app-<name>-<secret>`, Podman secret names). That transform is
  declared and checked, not implicit.
- No agent holds an age identity. Ciphertext changes are an operator step; a
  script that decrypts takes an explicit config and key.

## Enforcement

[`scripts/check/doc-refs.py`](../scripts/check/doc-refs.py) holds references to
live paths, `docs/kanbei-critical.md` names the paths that need owner review,
and `tests/gate.sh` is the check every change runs. Each rule above gains a
mechanical check where the tree can express it: ruff and pytest for Python,
shellcheck and shfmt for shell, and the repo-wide convention and orphan
checkers.
