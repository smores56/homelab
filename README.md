# homelab

The machine layer of my homelab: four bootc hosts (`server`, `edge`, `laptop`,
`tang`) and everything they run headless. The server is one immutable uCore bootc
image with the Podman Quadlets and systemd units baked into it, ZFS recovery
groups backed by generated resticprofile backups, Tailscale Serve for
reachability, Cloudflare OpenTofu for the zone's DNS, and the offline checks
that guard all of it.

The machine is self-contained: no unit, script, image build, or check reads the
human-interactive domain. That domain lives under `user/`, imported with its
history from the historical `dotfiles` repository, and
[`docs/conventions.md`](docs/conventions.md) is the boundary and the naming rule
the domains share.

Agents propose machine changes by pull request; the owner merges. No PR workflow
can read a secret.

## Layout

| Path | Contents |
| --- | --- |
| `hosts/server/` | The server image: Containerfile and rootfs, built from the shared pins in `infra/lib/pins.env` (`hosts/server/runbook.md`) |
| `infra/lib/` | The artifacts every host shares, once: the containers policy with its per-host registry table, the cosign public key, `registries.d`, the sudoers gate, the greenboot required check with per-host assertions, the systemd unit templates, the per-host facts, the data-plane Python, the ssh authorized keys and the shared tool pins (`infra/scripts/check/lib-drift.sh`) |
| `hosts/server/units/systemd/` | systemd units baked into the image: the update and health timers, storage mounts, readiness probes (Quadlets are below) |
| `hosts/server/units/quadlet/` | Podman Quadlet workloads: the agents, Immich, Syncthing, the pattern container and their networks (OPDShelf and Navidrome are Materia components under `apps/`) |
| `hosts/server/ignition/` | First-boot Ignition for the server's bootc deployment |
| `hosts/edge/ignition/` | The edge's Ignition source and its committed config |
| `infra/scripts/deploy-page.sh` | The `OnFailure` target: pages the dead-man check with the unit that failed |
| `infra/lib/python/data_plane/` | The portable data-plane library the collectors run: provider bytes into one feed per source (`infra/lib/python/data_plane/README.md`) |
| `infra/lib/python/recovery/` | The recovery reader on the edge: the blob generator, the mount and the view, its HTTP surface (`docs/recovery.md`) |
| `apps/<pkg>/image/` | The Containerfile an application package builds from, beside the source it copies |
| `apps/<pkg>/` | Application packages and the Materia component models whose rendered repository the host reads (`apps/materia.pkl`) |
| `user/` | The human-interactive domain: dotfiles, mise environments and user units, imported from `dotfiles` with history and gated by its own `mise run check` (`user/README.md`) |
| `apps/images/` | Container image sources with no application source: the agent runtime and the assistant |
| `infra/tofu/` | Cloudflare OpenTofu (provider v5): the zone's DNS, the CAA pin (`hosts/edge/runbook.md`), tailnet policy |
| `hosts/edge/` | The edge image: Caddyfile and the personal-site bytes it serves, firewalld zones, sshd drop-in and deploy units (`hosts/edge/runbook.md`) |
| `hosts/laptop/` | The laptop image: Containerfile, rootfs, pins, its checker and runbook; merged in with `smorespro-image`'s history (`hosts/laptop/README.md`) |
| `hosts/tang/` | The Raspberry Pi image: Fedora IoT arm64 with Tang for smortress's LUKS `sss` share, its checker and runbook (`hosts/tang/runbook.md`) |
| `secrets/` | SOPS+age ciphertext, decrypted at boot or by the operator; CI references none |
| `hosts/<host>/tests/` | Offline checks for that host's image, units, storage and Serve routes, beside the tree they read |
| `infra/lib/tests/`, `infra/lib/*/tests/` | The drift comparison, the renderer and sysext contracts, beside the library they own |
| `infra/scripts/tests/` | The deploy, secrets, fleet, publish and CI contracts, beside the scripts they exercise |
| `infra/lib/python/data_plane/tests/` | The collectors' command contract and unit suites beside the package |
| `infra/tofu/tests/` | The zone's config shape and `tofu fmt` |
| `tests/` | The harness only: the gate, its selector, skip budgets and shared fixtures |
| `docs/tests/`, `infra/tests/` | Doc-reference and repo-wide lint contracts, beside what they check |
| `infra/scripts/` | CI helpers, shellchecked |
| `docs/` | Seven pages: the shared conventions, the datasets contract, the recovery kit, the agent data plane, the recovery reader, the secrets table and the Kanbei-critical list (`docs/README.md`) |

## Local checks

```sh
infra/scripts/install-ci-tools.sh ~/.local/bin # bats, GNU parallel, the pinned tools; also fills ~/.local/share/bats

# every suite, tracked or not
git ls-files -z --cached --others --exclude-standard '*.bats' ':!user/**' |
    xargs -0 bats --jobs "$(nproc)" --no-parallelize-within-files
# only the suites this branch touches (the pre-push hook runs these)
tests/tags.sh --changed

bats infra/tofu/tests/check.bats         # Cloudflare config shape, no credentials
bats hosts/server/tests/                 # Quadlets, storage, the resticprofile backup plane and Serve routes
bats hosts/edge/tests/                   # the daily update, greenboot, the apps apply and the edge
```

`tests/tags.sh` selects suites from `tests/tags.tsv`; `AGENTS.md` states the
rule and the checks that hold it to the tree. The pre-push hook
(`git config core.hooksPath .githooks`) runs the selected suites.
`.github/workflows/tofu-plan-pr.yml` and `tofu-apply.yml` own the `cloudflare`
environment: `tofu-plan` is a read-only drift check on `main`, and `tofu-apply`
is `workflow_dispatch` only and applies a reviewed plan (SDLC #622).

## Ownership

Every path is owned by `@smores56`. `*.tf`, `.github/`, `infra/lib/` and `hosts/` are
Kanbei-critical: a change there can publish a name in the zone, expose the
Cloudflare token, ship in the OS on a host, or narrow the one required check
(`check`, the job in `.github/workflows/ci.yml`) that lets all of it through.
See `CODEOWNERS` and `docs/kanbei-critical.md`.
