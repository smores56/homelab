# homelab-platform

Human-owned platform for `smortress`: one immutable uCore bootc server image, the
Podman Quadlets and systemd units baked into it, ZFS recovery groups backed by the
host Restic plane, Tailscale Serve for reachability, Cloudflare OpenTofu for the
zone's DNS, and the offline checks that guard all of it.

The machine is self-contained: no unit, script, image build, or check reads a
`dotfiles` checkout. The human-interactive environment lives in `dotfiles`, and
[`docs/conventions.md`](docs/conventions.md) is the boundary and the naming rule
the four repositories share.

Agents never push here. They work in
[`homelab-apps`](https://github.com/smores56/homelab-apps) and propose platform
changes by pull request from a fork, so no PR workflow can read a secret.

## Layout

| Path | Contents |
| --- | --- |
| `hosts/server/` | The server image: Containerfile and rootfs, built from the shared pins in `lib/pins.env` (`hosts/server/runbook.md`) |
| `lib/` | The artifacts every host shares, once: the containers policy with its per-host registry table, the cosign public key, `registries.d`, the sudoers gate, the greenboot required check with per-host assertions, the shared tool pins and the pre-switch hooks the daily update runs (`scripts/check/lib-drift.sh`, `lib/deploy/pre-switch.d/`) |
| `hosts/server/units/systemd/` | systemd units baked into the image: the update timers, the boot counter, backup timers, mounts (Quadlets are below) |
| `hosts/server/units/quadlet/` | Podman Quadlet workloads: the agents, Immich, OPDShelf, Syncthing and their networks |
| `hosts/server/ignition/` | First-boot Ignition for the server's bootc deployment |
| `hosts/edge/ignition/` | The edge's Ignition source and its committed config |
| `scripts/deploy-update.sh` | The daily pull-only deploy the update timer runs: pre-switch hooks, then `bootc switch --apply`; greenboot owns the boot verdict |
| `scripts/deploy-apps.sh` | The `homelab-apps` tenant deploy path: schemas in, rootless Quadlets out (`docs/apps-tenant.md`) |
| `lib/python/data_plane/` | The portable replica library the collectors run: provider bytes into one transactional state per source (`lib/python/data_plane/README.md`) |
| `backrest/` | The Backrest reader Worker: source, TypeScript typecheck and static tests (`docs/backrest.md`) |
| `apps/<pkg>/image/` | The Containerfile an application package builds from, beside the source it copies |
| `images/` | Container image sources with no application source: agent mail, agent runtime, agent WebUI |
| `tofu/` | Cloudflare OpenTofu (provider v5): the zone's DNS, the CAA pin (`hosts/edge/runbook.md`), tailnet policy |
| `hosts/edge/` | The edge image: Caddyfile, firewalld zones, sshd drop-in and deploy units (`hosts/edge/runbook.md`) |
| `hosts/laptop/` | The laptop image: Containerfile, rootfs, pins, its checker and runbook; merged in with `smorespro-image`'s history (`hosts/laptop/README.md`) |
| `secrets/` | SOPS+age ciphertext, decrypted at boot or by the operator; CI references none |
| `tests/core/` | Offline checks for the core gate: Quadlets, storage layout, the Restic plane, operator access and the Serve routes |
| `tests/deploy/` | Offline checks for the deploy plane and the boot health check: the daily update, greenboot's check, the apps apply, the edge |
| `tests/apps/`, `tests/secrets/`, `tests/image/` | The apps-tenant schema and ingress, the ciphertext corpus, the images' checkers and `lib/` drift |
| `tests/python/` | The raw collectors' command contract; the unit suites live beside the code (`lib/python/data_plane/tests/`, `apps/<package>/tests/`) |
| `tests/tofu/`, `tests/fleet/`, `tests/backrest/`, `tests/brave/`, `tests/calendar/`, `tests/finance/`, `tests/mail/`, `tests/source-watch/`, `tests/stream/` | One suite per subject outside the core gate: the zone's config, the fleet probe, the reader, and the collectors |
| `tests/*.bats` | The repo-wide contracts: the gate, its selector, doc refs, lint, actionlint, `tofu fmt` and the CI gate |
| `scripts/` | CI helpers, shellchecked |
| `docs/` | Six pages: the shared conventions, the recovery kit, the apps tenant, the hosted reader, the secrets table and the Kanbei-critical list (`docs/README.md`) |

## Local checks

```sh
scripts/install-ci-tools.sh ~/.local/bin # bats, GNU parallel, the pinned tools; also fills ~/.local/share/bats

# every suite, tracked or not
git ls-files -z --cached --others --exclude-standard \
    'tests/*.bats' 'tests/*/*.bats' |
    xargs -0 bats --jobs "$(nproc)" --no-parallelize-within-files
# only the suites this branch touches (the pre-push hook runs these)
tests/tags.sh --changed

bats tests/tofu/check.bats               # Cloudflare config shape, no credentials
bats tests/core/                         # core gate, apps tenant, Restic plane, Quadlets
bats tests/deploy/                       # the daily update, greenboot's check, the apps apply, the edge
```

`tests/tags.tsv` is the selector: one row per suite maps changed paths to the
suite that covers them, and a path no row claims selects every suite.
`tests/tags.bats` holds the table to the tree, and CI's single `check` job asks
`tests/tags.sh` which suites a diff selects and runs exactly those. The pre-push
hook (`git config core.hooksPath .githooks`) runs the selected suites.
`.github/workflows/tofu-plan-pr.yml` and `tofu-apply.yml` own the `cloudflare`
environment: `tofu-plan` is a read-only drift check on `main`, and `tofu-apply`
is `workflow_dispatch` only and applies a reviewed plan (SDLC #622).

## Ownership

Every path is owned by `@smores56`. `*.tf`, `.github/`, `lib/` and `hosts/` are
Kanbei-critical: a change there can publish a name in the zone, expose the
Cloudflare token, ship in the OS on a host, or narrow the one required check
(`check`, the job in `.github/workflows/ci.yml`) that lets all of it through.
See `CODEOWNERS` and `docs/kanbei-critical.md`.
