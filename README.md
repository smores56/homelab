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
| `lib/` | The artifacts every host shares, once: the containers policy with its per-host registry table, the cosign public key, `registries.d`, the sudoers gate, the greenboot required check with per-host assertions, the systemd unit templates, the per-host facts, the data-plane Python, the ssh authorized keys and the shared tool pins (`scripts/check/lib-drift.sh`) |
| `hosts/server/units/systemd/` | systemd units baked into the image: the update timers, the boot counter, backup timers, mounts (Quadlets are below) |
| `hosts/server/units/quadlet/` | Podman Quadlet workloads: the agents, Immich, OPDShelf, Navidrome, Syncthing, the pattern container and their networks |
| `hosts/server/ignition/` | First-boot Ignition for the server's bootc deployment |
| `hosts/edge/ignition/` | The edge's Ignition source and its committed config |
| `scripts/deploy-page.sh` | The `OnFailure` target: pages the dead-man check with the unit that failed |
| `scripts/deploy-apps.sh` | The five-minute tenant converge: validate, render, write units and secrets, start, probe (`docs/apps-tenant.md`) |
| `lib/python/data_plane/` | The portable data-plane library the collectors run: provider bytes into one feed per source (`lib/python/data_plane/README.md`) |
| `lib/python/recovery/` | The recovery reader on the edge: the blob generator, the mount and the view, its HTTP surface (`docs/recovery.md`) |
| `apps/<pkg>/image/` | The Containerfile an application package builds from, beside the source it copies |
| `images/` | Container image sources with no application source: agent mail, agent runtime, nanobot |
| `tofu/` | Cloudflare OpenTofu (provider v5): the zone's DNS, the CAA pin (`hosts/edge/runbook.md`), tailnet policy |
| `hosts/edge/` | The edge image: Caddyfile, firewalld zones, sshd drop-in and deploy units (`hosts/edge/runbook.md`) |
| `hosts/laptop/` | The laptop image: Containerfile, rootfs, pins, its checker and runbook; merged in with `smorespro-image`'s history (`hosts/laptop/README.md`) |
| `hosts/tang/` | The Raspberry Pi image: Fedora IoT arm64 with Tang for smortress's LUKS `sss` share, its checker and runbook (`hosts/tang/runbook.md`) |
| `secrets/` | SOPS+age ciphertext, decrypted at boot or by the operator; CI references none |
| `tests/core/` | Offline checks for the core gate: Quadlets, storage layout, the Restic plane, operator access and the Serve routes |
| `tests/deploy/` | Offline checks for the deploy plane and the boot health check: the daily update, greenboot's check, the apps apply, the edge |
| `tests/apps/`, `tests/secrets/`, `tests/image/` | The apps-tenant schema and ingress, the ciphertext corpus, the images' checkers and `lib/` drift |
| `tests/python/` | The raw collectors' command contract; the unit suites live beside the code (`lib/python/data_plane/tests/`, `apps/<package>/tests/`) |
| `tests/tofu/`, `tests/fleet/`, `tests/browsing/`, `tests/calendar/`, `tests/finance/`, `tests/mail/`, `tests/source-watch/`, `tests/stream/` | One suite per subject outside the core gate: the zone's config, the fleet probe and the collectors |
| `tests/*.bats` | The repo-wide contracts: the gate, its selector, doc refs, lint, actionlint, `tofu fmt` and the CI gate |
| `scripts/` | CI helpers, shellchecked |
| `docs/` | Seven pages: the shared conventions, the datasets contract, the recovery kit, the apps tenant, the recovery reader, the secrets table and the Kanbei-critical list (`docs/README.md`) |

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

`tests/tags.sh` selects suites from `tests/tags.tsv`; `AGENTS.md` states the
rule and the checks that hold it to the tree. The pre-push hook
(`git config core.hooksPath .githooks`) runs the selected suites.
`.github/workflows/tofu-plan-pr.yml` and `tofu-apply.yml` own the `cloudflare`
environment: `tofu-plan` is a read-only drift check on `main`, and `tofu-apply`
is `workflow_dispatch` only and applies a reviewed plan (SDLC #622).

## Ownership

Every path is owned by `@smores56`. `*.tf`, `.github/`, `lib/` and `hosts/` are
Kanbei-critical: a change there can publish a name in the zone, expose the
Cloudflare token, ship in the OS on a host, or narrow the one required check
(`check`, the job in `.github/workflows/ci.yml`) that lets all of it through.
See `CODEOWNERS` and `docs/kanbei-critical.md`.
