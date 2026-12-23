# materia

Native Materia deployment source for the homelab estate. `state/` is the exact
native Materia source root: root `MANIFEST.toml`, `components/<name>/` with
each component's `MANIFEST.toml` and native resources, the grouped `backups`
component's `profiles.toml`, and the SOPS `secrets/vault.yml`. Nothing
non-native (`unit.toml`, tests, Python or docs) lives under `state/`. Backup
service units, the timer template, `backups/profiles.toml` and the generated
backup block in `backups/MANIFEST.toml` are rendered from the single
declarative spec in `units/tooling/src/homelab/tooling/backups.py` and checked
in under the component tree; the rest of the native tree remains
hand-maintained with no parallel runtime state model.

The server, edge and laptop Materia controllers read the source subdirectory
over Git with:

- `MATERIA_SOURCE_SUBPATH=units/materia/state`
- `MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts`
- `MATERIA_ATTRIBUTES=sops`
- `MATERIA_SOPS__BASE_DIR=secrets`
- `MATERIA_SOPS__VAULTS=vault.yml`
- `SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt`

Each controller mounts `/var/lib/homelab/age` read-only at `/run/materia-age`;
each host's root-only age identity at `/var/lib/homelab/age/keys.txt` is
operator-staged from the recovery kit, never baked into the bootc image. The
laptop (`smorespro`) syncs after `network-online.target` on a persistent daily
timer; its tailnet join is manual
(`sudo tailscale up --ssh=false --operator=smores`) with no auth-key file or
shipped join unit, and its sync failure leaves the local shell usable and writes
no `/var/lib/materia/first-sync.complete` marker.

The unit wrapper beside `state/` holds `unit.toml`, the Python helper package
(`src/homelab/materia/`) and the pytest native contract suite (`tests/`).

## Component map

| Component | Host | Owns |
| --- | --- | --- |
| `opdshelf` | smortress | `opdshelf.container`, `opdshelf.network`, component `MANIFEST.toml` |
| `beszel` | smortress | hub and agent containers, network, component `MANIFEST.toml` |
| `navidrome` | smortress | container, network, component `MANIFEST.toml` |
| `syncthing` | smortress | rootful sync container, `config.xml.gotmpl`, `syncthing-config.service`/`syncthing-config.sh`, component `MANIFEST.toml` |
| `immich` | smortress | server, PostgreSQL, Valkey and machine-learning containers, shared network, `immich-dump` hook and timer, component `MANIFEST.toml` |
| `owner-secrets` | smortress, smorespro | root oneshot `owner-secrets-render.service`/`owner-secrets-render.sh` prepared to render the five `0600` `1000:1000` owner files under `/var/home/smores` from component-scoped Podman secrets (gh token, SSH key, shared OpenCode server password, Noctalia CalDAV password, wrapped sops age key); manifest declares `Secrets = []` and leaves the service `State = "lazy"`, `Disabled = true` until the owner adds the five `components.owner-secrets.*` leaves (see `docs/secrets.md`), component `MANIFEST.toml` |
| `backups` | smortress | root oneshot `backup-secrets-render.service`/`backup-secrets-render.sh` extracting the existing `hosts.server.restic.password` and `hosts.server.r2` leaves at runtime to render `/run/homelab/secrets/restic-password.yaml` and `r2-credentials.yaml`; one shared `profiles.toml` and `backups-backup@.timer` with 11 services × `ssd`/`hdd`/`r2` concrete backup services and timer instances, component `MANIFEST.toml` |
| `agent` | smortress | rootful numeric `967:967` assistant, model, gateway broker and egress proxy, rootful numeric `1000:1000` coding agent, browser and config containers, `templates/` (`AGENTS.md`, `opencode.json`, `coding/`), shared networks, assistant updater, browser CDP socket proxy, component `MANIFEST.toml` |
| `collectors` | smortress | upstream `mbsync`, `vdirsyncer`, `hledger` finance and `beets` containers, the tiny `ffsclient` image, `collectors-finance.sh`, `collectors.network`, component `MANIFEST.toml` |
| `host-jobs` | smortress | GitHub capture and tailnet Serve reconciler, component `MANIFEST.toml` |
| `zot` | smortress | pull-through registry cache container and `config.json`, component `MANIFEST.toml` |
| `build-cache` | smortress | `mbx-cache` and PostgreSQL metadata containers, network, OIDC provider config, sweep service and timer, component `MANIFEST.toml` |
| `warpgate` | smortress | digest-pinned access broker container, first-boot bootstrap service, wrapper, steady config, component `MANIFEST.toml` |
| `agent-laptop` | smorespro | rootful numeric `1000:1000` `agent-coding.container` and `templates/coding/` (pinned mise profile, one-coordinator plugin, key-free code config and entrypoint), plus the `agent-laptop-agentgateway{,-egress}.container` MCP broker/relay and its `agent-laptop-{tools,tools-egress,egress}.network` bridges; component `MANIFEST.toml` |
| `syncthing-laptop` | smorespro | rootful sync container, `config.xml.gotmpl`, `syncthing-laptop-config.service`/`syncthing-laptop-config.sh`, component `MANIFEST.toml` |
| `stremio` | smorespro | upstream Stremio streaming container with `/var/lib/state/stremio` state and loopback media ports, component `MANIFEST.toml` |
| `gateway` | smoresnet | `Caddyfile`, site assets, `caddy-apply.sh` and service, `caddy.container`, `recovery.container`, `recovery.secret.json`, component `MANIFEST.toml` |

`units/materia/state/secrets/vault.yml` is the single central SOPS vault:
`components.<component>.<secret>` holds declared component-scoped runtime
secrets and the other unit-owner roots hold host boot/runtime-backup sources,
legacy `dotfiles` values, tofu and recovery credentials. The `owner-secrets` and
`collectors` additions are migration-gated: no manifest declares a leaf absent
from the tracked vault, and the `backups` renderer reads the existing
`hosts.server.restic.password` and `hosts.server.r2` leaves directly.
`docs/secrets.md` owns the credential rows, namespaces, migration gates and
rotation; live apply, upgrade and proof steps stay in
`units/hosts/server/runbook.md` and `units/hosts/edge/runbook.md`.

## Backup generator

The declarative backup spec lives in
`units/tooling/src/homelab/tooling/backups.py` and owns the component/services
table, dataset roots, `ssd`/`hdd`/`r2` targets, hooks, timer template and
retention. Render the checked-in native artifacts or fail on drift:

```sh
uv run --locked --all-packages homelab-tooling backups render
uv run --locked --all-packages homelab-tooling backups check
```

`backups render` writes the concrete backup services, component timer
templates, `profiles.toml` files and generated manifest backup blocks, and
removes stale managed backup files. `backups check` and
`units/materia/tests/test_backups.py` fail on any byte drift or stale generated
artifact; the service, profile, timer, hook and `RestartedBy` contracts stay
native in `state/` and are not duplicated in a parallel runtime plane.

## Local checks

Run the whole native tree:

```sh
uv run --locked --all-packages pytest units/materia/tests
```

The repository suite in `units/materia/tests/` checks host assignments,
component manifests, resource reverse completeness, component-scoped secrets
and the `systemd-analyze` sweep. The component suites hand the committed units
and profiles to the real parsers: `systemd-analyze verify` and `resticprofile
profiles`/`show`/`--dry-run`. A host without one of those tools skips with a
named reason; CI installs them.

The grouped backup checks compose and parse the committed files without
contacting a repository:

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/backups/*.service \
  units/materia/state/components/backups/*.timer
resticprofile --config units/materia/state/components/backups/profiles.toml \
  --name books-ssd show
resticprofile --dry-run --config units/materia/state/components/backups/profiles.toml \
  --name books-ssd backup
```

Live backup, restore, ZFS snapshot-hook and timer proofs stay in
`units/hosts/server/runbook.md`.

### build-cache

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/build-cache/*.service \
  units/materia/state/components/build-cache/*.timer
systemd-analyze calendar '*-*-* 04:30:00'
uv run --locked --all-packages pytest units/materia/tests -k build_cache
```

### warpgate

`warpgate` is the smortress access broker component: the digest-pinned
`warpgate.container` (deliberate hold, no `AutoUpdate=registry`), the
completion-marker `warpgate-bootstrap.service` with artifact verification and
retry, the enabled one-shot `warpgate-gitops.service` applying committed
non-default `smortress-root`/`smoresnet-root`/`smorespro-root` roles and
`smortress`/`smoresnet`/`smorespro` public-key targets, the enabled one-shot
`warpgate-agent-key.service` registering the coding agent's broker public key
after broker boot, the read-only steady `warpgate.yaml`, and the root-only
`warpgate-access.sh` wrapper for `grant`/`revoke`/`status`/`known-host`/
`sync-agent-key` over the loopback admin API. Its SQLite
database, TLS pair, generated SSH keys, bootstrap marker and recordings live
under `/var/lib/state/warpgate`; the three runtime secrets
(`warpgate-encryption-key`, `warpgate-admin-password`,
`warpgate-admin-token`) are declared in the component manifest and installed
as `materia-warpgate-*` Podman secrets. Warpgate state is not in the grouped
`backups` component: there are no Warpgate backup profiles, services or timer
instances. Live deployment, admin TOTP/password rotation and recovery, operator
grant/revoke/known-host steps,
pinned-release upgrade, accepted residuals and the three-target proof matrix
are in `units/hosts/server/runbook.md` §5.30–§5.39; secret custody, rotation
and restore notes are in `docs/secrets.md`.

### Remaining components and packages

- `gateway`: the Materia tests, `python3 -m homelab.edge.check` and
  `uv run --locked --all-packages pytest units/hosts/edge/tests` cover the Caddyfile,
  apply program, caddy/recovery Quadlets and edge units.
- `agent`, `collectors` and `host-jobs`: the Materia tests cover them; the
  agent runtime drill and collector checks remain in the server tests.
- `agent-laptop`: the Materia tests cover the manifest, native networks and
  gateway configs; `uv run --locked --all-packages pytest units/hosts/laptop/tests`
  covers the laptop manifest, controller and staged-key contract.
- `zot`: the Materia tests cover the pull-through cache config.
- Application packages: `units/recovery/README.md` covers the reader library and
  `units/ffsclient/README.md` the tiny history-collector image. Their tests are:

  ```sh
  uv run --locked --all-packages pytest units/recovery/tests
  uv run --locked --all-packages pytest units/homelab/tests
  ```

## Component notes

### opdshelf

The grouped `backups` component owns `books-backup-{ssd,hdd,r2}.service` and
`backups-backup@books-backup-{ssd,hdd,r2}.timer`; its `books-{ssd,hdd,r2}`
profiles name `/raw/books` and `/state/opdshelf` with the `unit:books` and
`verified` tags. Live apply and proof steps are in
`units/hosts/server/runbook.md` §5.21.

### beszel

The hub runs as root with every capability dropped, so `/var/lib/state/beszel`
is `root:root 0750`. A uid-1000 directory makes PocketBase's SQLite open fail
(`unable to open database file (14)`) and leaves the unit in `start-limit-hit`
after the restart burst.

The hub's PocketBase data is `/var/lib/state/beszel`, exposed in backups at
`/state/beszel`; the grouped `backups` component's `beszel-{ssd,hdd,r2}`
profiles name only that stable path and carry the `unit:beszel` and `verified`
tags; `beszel-backup-{ssd,hdd,r2}.service` and its matching
`backups-backup@` timer instances are in that component. The
agent's fingerprint and unix socket live on the cache root (`/var/lib/cache/beszel-agent`,
`/var/lib/cache/beszel-socket`), which is rebuildable and excluded from every
backup and snapshot.

The agent is rootful because its measurements need it: the Alpine image carries
`smartctl` and the ZFS tools, host networking gives the interface counters, the
rootful Podman socket gives the container stats, and `/dev/zfs` plus the NVMe
controller and namespace give the pool and SMART data. It mounts the host's
system D-Bus socket with `SERVICE_PATTERNS=*.service` so the dashboard reports
systemd unit health. Live setup and proofs are `units/hosts/server/runbook.md`
§5.22–§5.25.

### navidrome

The container runs as `1000:1000` with `ND_ENFORCENONROOTUSER=true`: the image
would otherwise run as root, and a dropped `User=` must fail instead of writing
root-owned files into a uid-1000 dataset. The library at `/srv/music` is mounted
read-only; the database and plugins live at `/var/lib/state/navidrome`. The
`music-{ssd,hdd,r2}` profiles name `/raw/music` and `/state/navidrome` with the
`unit:music` and `verified` tags; the transcode and artwork caches are tmpfs, so
a snapshot holds only the database and its plugins. The grouped `backups` component owns
`music-backup-{ssd,hdd,r2}.service` and matching `backups-backup@` timer
instances for those profiles. The server talks to no other container, so it gets its own bridge with
`NetworkDeleteOnStop=true`, and Tailscale Serve fronts `127.0.0.1:4533` as
`svc:navidrome`. Live proofs are in `units/hosts/server/runbook.md` §5.26.

### immich

The Immich library is `/srv/photos`; PostgreSQL data is
`/var/lib/state/immich/postgres`; the logical dump is under
`/var/lib/state/immich/dumps`; the Valkey and model caches under
`/var/lib/cache/immich` are never recovery points. The `photos-{ssd,hdd,r2}`
profiles name `/raw/photos` and `/state/immich` with the `unit:photos` and
`verified` tags, and each grouped `backups`-component
`photos-backup-{ssd,hdd,r2}.service` runs `immich-dump.sh` first, takes its own
ZFS snapshot and runs resticprofile. All
four containers join `immich.network`; the network deliberately sets no
`NetworkName`, so the bridge stays `systemd-immich`, and `NetworkDeleteOnStop=true`
deletes it on stop while each container's manifest `RestartedBy` row restarts it
on recreation. `immich-server` also joins `agent-immich.network` at fixed
`10.89.76.3` for the gateway broker. Live station proofs are in
`units/hosts/server/runbook.md` §5.4 and §5.12.

### syncthing and syncthing-laptop

Both hosts run Syncthing as rootful system Podman containers managed by Materia:
`syncthing` on smortress serves `/srv/files`, and `syncthing-laptop` on
smorespro serves `~/Sync` (`/var/home/smores/Sync` in the container). Both
run on the host network because sync is not HTTP, both GUIs listen only on
`127.0.0.1:8384`, and neither is published on Tailscale or through a proxy. Open
a GUI through `ssh -N -L 8384:127.0.0.1:8384 smores@smortress` (or
`smores@smorespro`) and pair the two devices by device ID or invitation.

Each component renders `config.xml.gotmpl` with the `files` Send & Receive folder
and staggered versioning under `/var/lib/state/syncthing/versions`. Its config
service seeds `/var/lib/state/syncthing/config/config.xml` once, only while the
live file is absent; later applies preserve the device identity, certificates
and paired peers. On smortress the `files-{ssd,hdd,r2}` profiles name
`/raw/files` and `/state/syncthing` with the `unit:files` and `verified` tags;
its `files-backup-{ssd,hdd,r2}.service` and matching `backups-backup@` timer
instances take their own ZFS snapshot around one resticprofile run. A restored
identity must not be started as a second live Syncthing: restore it to a scratch
path, pause the peers, and designate a primary first
(`units/hosts/server/runbook.md` §6.1). Live station proofs are in
`units/hosts/server/runbook.md` §5.4 and §5.12.

### stremio

The `stremio` component runs on smorespro only. It uses the upstream
`docker.io/stremio/server:latest` image with `AutoUpdate=registry`, binds
`127.0.0.1:11470` and `127.0.0.1:12470`, passes `/dev/dri` for VAAPI, and mounts
`/var/lib/state/stremio` at `/root/.stremio-server`; there is no custom image
build in the dotfiles.

### agent and host-jobs

Both agent workloads start directly from the upstream
`cgr.dev/chainguard/wolfi-base:latest` image as rootful numeric Quadlets with no
OS agent or assistant accounts, no principals component, no linger/subuid
management and no named ACLs. The personal assistant runs as `967:967` in
`agent-local` with state at `/var/lib/state/agent/local`; its shared
`opencode.json`, `AGENTS.md`, mise profile, shell wrapper and todo config are
mounted read-only from the component templates, and the password is injected as
the `OPENCODE_SERVER_PASSWORD` environment Podman secret from
`agent-assistant-password`. The entrypoint links the read-only config into the
per-agent state tree, installs the pinned mise/OpenCode/agent-browser tools and
todo CLI through the egress proxy, and execs OpenCode `serve`. It never mounts
the owner's `Documents`. The coding agent runs as `1000:1000` in `agent-coding`
on smortress and the laptop, with state at `/var/lib/state/agent/coding`,
read-only shared config from the `templates/coding/` tree, and the owner's
`Documents` bind-mounted read-write; its entrypoint uses the
`agent-coding-password`/`agent-laptop-coding-password` environment secret the
same way and installs mise into the per-agent state tree under
`/var/lib/state/agent/coding/.local`. The laptop coding server binds only
`127.0.0.1:49374`; the server coding server binds `127.0.0.1:49374` behind
`svc:agent` and the assistant publishes `127.0.0.1:49376` behind
`svc:assistant`.

The `owner-secrets` component is assigned to smortress and the laptop only and
its renderer is written for the owner's five files under `/var/home/smores`
(`~/.config/gh/token`, `~/.ssh/id_smortress`,
`~/.config/opencode/server-password`,
`~/.config/noctalia/fastmail-caldav-password`, `~/.config/sops/keys.age`) mode
`0600` owned by `1000:1000`; the work Mac stays manual in 1Password. Those five
`components.owner-secrets.*` leaves are not in the tracked vault yet, so the
manifest declares `Secrets = []`, leaves the service `State = "lazy"` /
`Disabled = true`, and the renderer fails closed until the owner migration in
`docs/secrets.md` adds them. The `backups` component extracts the
existing `hosts.server.restic.password` and `hosts.server.r2` leaves from the
central vault with `/usr/bin/sops` and the machine age identity, rendering
`/run/homelab/secrets/restic-password.yaml` and
`/run/homelab/secrets/r2-credentials.yaml` for the backup containers.

The `agent` component carries the personal assistant, local model, browser,
the single credential-injecting `agentgateway` MCP broker and secret-free
`agentgateway-egress` proxy, and the weekly `assistant-automation` service and
timer; the grouped `backups` component owns the feeds, agent-local and
agent-coding backup profiles. The `collectors` component owns the upstream
mbsync, vdirsyncer, finance, ffsclient and beets workloads on its own
`collectors` bridge; `mbsync.service` dials `imap.fastmail.com:993` with the
Mail-only `collectors-fastmail-mail-password`, `vdirsyncer.service` dials
`https://caldav.fastmail.com/dav/` with the separate Calendars-scoped
`collectors-fastmail-calendar-password` shared with vdirsyncer/Noctalia, and
`finance.service` reads `collectors-simplefin-access-url`. All three collector
leaves are pending the owner/operator SOPS migration: the `collectors` manifest
declares `Secrets = []` until they exist in the tracked vault, and the services
fail closed for the missing Podman secrets. There is no JMAP token, JMAP
adapter or mailbox tool surface. The `host-jobs` component carries the GitHub
capture (using the tiny `github-capture` image) and the tailnet Serve
reconciler. The server gateway broker is the only holder of the Immich API key,
coding GitHub token and TinyFish key; it serves `/assistant/mcp` (Immich +
TinyFish `search`) and `/coding/mcp` (GitHub + TinyFish `search`) at fixed
`10.89.75.2:18011` on the no-default-route `agent-gateway.network`
(`10.89.75.0/24`). It also joins the internal `agent-immich.network`
(`10.89.76.0/24`, peer `immich-server` `10.89.76.3`). The secret-free egress
proxy binds `10.89.75.4:18012`/`:18016`/`:18017` on that same bridge and joins
`agent-egress.network` as its only public default route; it carries the
TLS-SNI-pinned CONNECT allowlist and exact `/mcp` upstream forwarders for
GitHub and TinyFish. The assistant joins `agent-local.network` and
`agent-gateway.network:ip=10.89.75.3`, and the coding agent uses host
networking to reach the loopback server and the fixed bridge proxy/broker
addresses. The sealed bridges (`agent-local`, `agent-gateway`, `agent-immich`)
set `Options=no_default_route=true`, `IPv6=false` and
`NetworkDeleteOnStop=true`; no host-port is published for a gateway. The laptop
`agent-laptop` component mirrors the coding server plus its own
`agent-laptop-agentgateway` broker and `agent-laptop-agentgateway-egress` proxy
on `agent-laptop-gateway.network` (`10.89.75.0/24`) and
`agent-laptop-egress.network`; its two broker credentials are owner-migration
gates in `OWNER_MIGRATION_SECRETS` until the vault adds
`components.agent-laptop.*`. See the runbook §5.28 recovery matrix for network
`RestartedBy` consumers. Live sign-in, WebUI, model, collector, backup and
home-restore steps stay in `units/hosts/server/runbook.md` (§5.4–§5.13, §6.3,
§6.5, §7.1); gateway and search proofs are §5.5–§5.6, and the agent's read
paths are §5.13.


### zot

`zot` is the local pull-through cache for upstream images. Its config is
`units/materia/state/components/zot/config.json`, its storage is `/var/lib/cache/zot`,
and its listener is loopback only. It is a cache, not a registry of record: a
failed Zot makes the next pull fall back to the primary registry, and losing the
cache costs a slower pull, never a boot. Its `/state/zot` directory is a
grouped-backup service; the cache itself is excluded from backups.

### build-cache

The `build-cache` component is the local mise remote task cache on `smortress`.
`mbx-cache` and its PostgreSQL metadata container run as nonroot `65532:65532`
(matching the cache mount owner) on `build-cache.network`; the server listens on
`0.0.0.0:8080`, and publishes only loopback `127.0.0.1:18080`; Tailscale Serve
advertises `svc:cache` and the edge Caddy site terminates public HTTPS at
`https://cache.sammohr.dev`, which is also the GitHub OIDC audience. The
component's `oidc-providers.json` trusts GitHub Actions
(`https://token.actions.githubusercontent.com`) for repository
`smores56/homelab` and owner id `22140449`: PR/read tokens can read namespace
`smores56/homelab`, and writes require `event_name=push`, `ref_type=branch` and
`ref=refs/heads/main`. Server-side authorization is deny-by-default: no static
token grants and no anonymous access are configured. The upstream image is
distroless and consumes the provider JSON only through
`MBX_CACHE_OIDC_PROVIDERS_JSON`, so the same document is mounted read-only and
carried in the unit environment; the component test keeps them equal.

Image pins are
`ghcr.io/jdx/mbx-cache@sha256:752475a5f46a9f15c56b11c376b1a78907f5daaaf8d202cc5ccaf7f090ba81f7`
(upstream publishes no release tag; the digest is deliberate and the Quadlet
omits `AutoUpdate=registry`) and `docker.io/library/postgres:17` for the
dedicated metadata container (the major tag is the database-format hold and the
minor updates float). The cache stores filesystem blobs at `/var/lib/mbx-cache`
backed by `/var/lib/cache/mbx-cache` on `tank/cache`; PostgreSQL metadata lives
in `pgdata` under the same cache tree. Host storage declares
`/var/lib/cache/mbx-cache` owned `65532:65532` mode `0750`, `atime=on` for
`tank/cache`, a hard `50G` ZFS project quota (project id `7003`) with no
reservation, and 30d blob atime cleanup in tmpfiles for
`/var/lib/cache/mbx-cache/blobs` (`aA:30d` last-access aging) that also removes
stale empty hash directories. The
daily `build-cache-sweep.timer` runs at 04:30 with persistence and a 15m
randomized delay; `build-cache-sweep.service` first runs
`systemd-tmpfiles --clean --prefix=/var/lib/cache/mbx-cache` and then the same
digest-pinned image via `podman run --rm --network=build-cache` with
`--sweep-metadata-older-than-days 35` (N+5 after 30-day blob expiry).

The upstream sweep ages `namespace_blobs` rows by `created_at`, not last
access: blob culling is last-access-based at 30 days while metadata keeps the
longer 35-day creation-age bound. A hot metadata row older than 35 days is
still dropped and rebuilds on the next lookup; a missing blob whose row remains
is a cache miss that self-heals. All of `/var/lib/cache/mbx-cache` is
rebuildable and has no resticprofile backup profile. The host storage, cleanup,
quota and HTTPS/OIDC checks are in `units/hosts/server/runbook.md` §5.29 and
`units/hosts/edge/runbook.md`.

### gateway

`gateway` is the edge's only component: the `Caddyfile`, personal-site assets,
`caddy-apply.sh` and its lazy service, the upstream Caddy Quadlet
(`caddy.container`), the signed recovery/copyparty Quadlet
(`recovery.container`) and the public ciphertext blob content resource
(`recovery.secret.json`). The edge image keeps the boot contract and the
controller; `gateway-update.service` syncs the component at boot and
`gateway-update.timer` at 04:30. The live edge procedure is
`units/hosts/edge/runbook.md`, and the reader's design, at-rest guarantees and
drill are in [`units/recovery/README.md`](../recovery/README.md).

## Tests

From the repository root:

```sh
uv run --locked --all-packages pytest units/materia/tests -q
uv run --locked --all-packages ruff format --check units/materia
uv run --locked --all-packages ruff check units/materia
uv run --locked --all-packages ty check units/materia
mise run check
```

The suite validates the root manifest and host assignments, component manifest
schema and relative resource references, resource classification and ownership,
backup timer templates, SOPS vault metadata and component secret scoping,
plaintext-env guards, image catalog and host policy membership, and runs real
`systemd-analyze verify`, Podman Quadlet generator, resticprofile and optional
`materia validate` checks with explicit skips when a tool is absent.
