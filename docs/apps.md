# Applications: local checks and operator notes

The runtime applications are native Materia components in
`apps/materia/components/<name>/`. The root `apps/materia/MANIFEST.toml` assigns
each component to `smortress` or `smoresnet`, and each component's
`MANIFEST.toml` declares its secrets, scripts, services and restart triggers.
The server and edge controllers read that tree over Git with
`MATERIA_SOURCE_SUBPATH=apps/materia`; a component change lands by merging it and
letting `materia-update.service` or `gateway-update.service` apply it. There is
no renderer or generator beside the tree.

`apps/materia/tests/` holds the native contract and component suites. `apps/`
also holds real application packages with their source, tests and `image/`
directories where the package builds an image. This page is the canonical home
for local component checks and per-application state, backup and network notes.
Live apply, upgrade and proof steps stay in `hosts/server/runbook.md` and
`hosts/edge/runbook.md`.

## Component map

| Component | Host | Owns |
| --- | --- | --- |
| `opdshelf` | smortress | `opdshelf.container`, `opdshelf.network`, `books-backup-{ssd,hdd,r2}.service`, `opdshelf-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `beszel` | smortress | hub and agent containers, network, `beszel-backup-{ssd,hdd,r2}.service`, `beszel-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `navidrome` | smortress | container, network, `music-backup-{ssd,hdd,r2}.service`, `navidrome-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `syncthing` | smortress | sync and host-check containers, GUI proxy service, `files-backup-{ssd,hdd,r2}.service`, `syncthing-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `immich` | smortress | server, PostgreSQL, Valkey and machine-learning containers, shared network, `immich-dump` hook and timer, `photos-backup-{ssd,hdd,r2}.service`, `immich-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `agent` | smortress | assistant, model, media, egress-proxy, browser, config and source-watch containers, shared networks, collectors, mail stream, assistant updater, agent/feeds/media backup services and `profiles.toml`, component `MANIFEST.toml` |
| `host-jobs` | smortress | GitHub capture, state and home snapshots, wallpapers backup profile, tailnet Serve reconciler, component `MANIFEST.toml` |
| `zot` | smortress | pull-through registry cache container and `config.json`, component `MANIFEST.toml` |
| `nativelink` | smortress | CAS, scheduler and worker containers, network and JSON5 configs, component `MANIFEST.toml` |
| `builder` | smortress | two stateless step-ca containers, network, CA configs and claim templates, component `MANIFEST.toml` |
| `gateway` | smoresnet | `Caddyfile`, site assets, `caddy-apply.sh` and service, `copyparty.service`, `recovery.service`, component `MANIFEST.toml` |

`apps/materia/secrets/vault.yml` is the component-scoped SOPS vault; its
per-secret rotation rows are in `docs/secrets.md`.

## Local checks

Run one component suite or the whole native tree:

```sh
bats apps/materia/tests/opdshelf-materia.bats
bats apps/materia/tests/
```

`repository.bats` checks host assignments, component manifests, resource reverse
completeness, component-scoped secrets and the `systemd-analyze` sweep. The
component suites hand the committed units and profiles to the real parsers:
`systemd-analyze verify`, `resticprofile profiles`/`show`/`--dry-run` and
`nativelink --check`. A host without one of those tools skips with a named
reason; CI installs them.

The component checks below compose and parse the committed files without
contacting a repository. Live backup, restore, ZFS snapshot-hook and timer proofs
belong to `task:operator-runtime-validation` and the runbook's proof steps.

### opdshelf

```sh
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/opdshelf/*.service \
  apps/materia/components/opdshelf/*.timer
resticprofile --config apps/materia/components/opdshelf/profiles.toml \
  --name books-ssd show
resticprofile --dry-run --config apps/materia/components/opdshelf/profiles.toml \
  --name books-ssd backup
```

### beszel

```sh
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/beszel/*.service \
  apps/materia/components/beszel/*.timer
resticprofile --config apps/materia/components/beszel/profiles.toml \
  --name beszel-ssd show
resticprofile --dry-run --config apps/materia/components/beszel/profiles.toml \
  --name beszel-ssd backup
```

### navidrome

```sh
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/navidrome/*.service \
  apps/materia/components/navidrome/*.timer
resticprofile --config apps/materia/components/navidrome/profiles.toml \
  --name music-ssd show
resticprofile --dry-run --config apps/materia/components/navidrome/profiles.toml \
  --name music-ssd backup
```

### syncthing and immich

```sh
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/syncthing/*.service \
  apps/materia/components/syncthing/*.timer
resticprofile --config apps/materia/components/syncthing/profiles.toml \
  --name files-ssd show
resticprofile --dry-run --config apps/materia/components/syncthing/profiles.toml \
  --name files-ssd backup
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/immich/photos-backup-*.service \
  apps/materia/components/immich/*.timer
resticprofile --config apps/materia/components/immich/profiles.toml \
  --name photos-ssd show
resticprofile --dry-run --config apps/materia/components/immich/profiles.toml \
  --name photos-ssd backup
```

### nativelink

```sh
for config in apps/materia/components/nativelink/*.json5; do
  nativelink --check "$config"
done
bats infra/scripts/tests/remote-pants.bats
```

### Remaining components and packages

- `gateway`: `bats apps/materia/tests/gateway-materia.bats` and
  `bats hosts/edge/tests/` cover the Caddyfile, apply program and edge units.
- `builder`: `bats apps/materia/tests/builder-materia.bats` covers the CA
  configs, claim templates and NativeLink listener parser checks.
- `agent` and `host-jobs`: `bats apps/materia/tests/agent-materia.bats` and
  `bats apps/materia/tests/host-jobs-materia.bats`; the agent runtime drill and
  data-plane checks remain in the server tests.
- `zot`: `bats apps/materia/tests/zot-materia.bats` covers the pull-through
  cache config.
- Application packages: `apps/agent_media/README.md` and
  `apps/tinyfish_proxy/README.md` document their run commands, state and
  configuration. Their tests are:

  ```sh
  python -m pytest apps/agent_media/tests
  python -m pytest apps/tinyfish_proxy/tests
  python -m pytest apps/agent_egress/tests
  python -m pytest apps/_shared/tests
  ```

## Component notes

### opdshelf

The `books-backup-{ssd,hdd,r2}` services and their `opdshelf-backup@` timer
instances are active component resources; each takes its own ZFS snapshot around
one resticprofile run. The `books-{ssd,hdd,r2}` profiles name `/raw/books` and `/state/opdshelf` with the
`unit:books` and `verified` tags. The one-time cutover and live apply steps are
in `hosts/server/runbook.md` §5.21.

### beszel

The hub runs as root with every capability dropped, so `/var/lib/state/beszel`
is `root:root 0750`. A uid-1000 directory makes PocketBase's SQLite open fail
(`unable to open database file (14)`) and leaves the unit in `start-limit-hit`
after the restart burst.

The hub's PocketBase data is `/var/lib/state/beszel`, exposed in backups at
`/state/beszel`; the `beszel-{ssd,hdd,r2}` profiles name only that stable path
and carry the `unit:beszel` and `verified` tags. The `beszel-backup-{ssd,hdd,r2}`
services and their `beszel-backup@` timer instances are active component
resources; each takes its own ZFS snapshot around one resticprofile run. The
agent's fingerprint and unix socket live on the cache root (`/var/lib/cache/beszel-agent`,
`/var/lib/cache/beszel-socket`), which is rebuildable and excluded from every
backup and snapshot.

The agent is rootful because its measurements need it: the Alpine image carries
`smartctl` and the ZFS tools, host networking gives the interface counters, the
rootful Podman socket gives the container stats, and `/dev/zfs` plus the NVMe
controller and namespace give the pool and SMART data. It mounts the host's
system D-Bus socket with `SERVICE_PATTERNS=*.service` and
`/var/lib/restic/ssd/nativelink` at `/extra-filesystems/nativelink`, so the
dashboard reports systemd unit health and NativeLink's cache filesystem usage
and I/O. Live setup and proofs are `hosts/server/runbook.md` §5.22–§5.25.

### navidrome

The container runs as `1000:1000` with `ND_ENFORCENONROOTUSER=true`: the image
would otherwise run as root, and a dropped `User=` must fail instead of writing
root-owned files into a uid-1000 dataset. The library at `/srv/music` is mounted
read-only; the database and plugins live at `/var/lib/state/navidrome`. The
`music-{ssd,hdd,r2}` profiles name `/raw/music` and `/state/navidrome` with the
`unit:music` and `verified` tags; the transcode and artwork caches are tmpfs, so
a snapshot holds only the database and its plugins. The
`music-backup-{ssd,hdd,r2}` services and their `navidrome-backup@` timer
instances are active component resources; each takes its own ZFS snapshot around
one resticprofile run. The server talks to no other container, so it gets its own bridge with
`NetworkDeleteOnStop=true`, and Tailscale Serve fronts `127.0.0.1:4533` as
`svc:navidrome`. Live cutover and proofs are in `hosts/server/runbook.md`
§5.26.

### immich

The Immich library is `/srv/photos`; PostgreSQL data is
`/var/lib/state/immich/postgres`; the logical dump is under
`/var/lib/state/immich/dumps`; the Valkey and model caches under
`/var/lib/cache/immich` are never recovery points. The `photos-{ssd,hdd,r2}`
profiles name `/raw/photos` and `/state/immich` with the `unit:photos` and
`verified` tags, and each `photos-backup-{ssd,hdd,r2}` service runs
`immich-dump.sh` first, takes its own ZFS snapshot and runs resticprofile. All
four containers join `immich.network`; the network deliberately sets no
`NetworkName`, so the bridge stays `systemd-immich`, and `agent-media` is a
second consumer, so never add `NetworkDeleteOnStop` without a multi-consumer
audit. Live station proofs are in `hosts/server/runbook.md` §5.27.

### syncthing

The Syncthing vault is `/srv/files`; identity and configuration are
`/var/lib/state/syncthing/config`, and version history is
`/var/lib/state/syncthing/versions`. Syncthing runs on the host network because
sync is not HTTP; the GUI listens only on `127.0.0.1:8384` and is fronted by the
component-owned proxy and Tailscale Serve as `svc:sync`. The component installs
and starts the proxy beside the host-check so a host-check restart cannot leave
the route disabled. The `files-{ssd,hdd,r2}` profiles name `/raw/files` and
`/state/syncthing` with the `unit:files` and `verified` tags, and the
`files-backup-{ssd,hdd,r2}` services and their `syncthing-backup@` timer
instances are active component resources that take their own ZFS snapshot around
one resticprofile run. A restored identity must not be started as a second live Syncthing: restore it to a scratch
path, pause the peers, and designate a primary first (`hosts/server/runbook.md`
§6.1). Live station proofs are in `hosts/server/runbook.md` §5.27.

### agent and host-jobs

The `agent` component carries the personal assistant, local model, MCP sidecars
and proxy, collectors, mail stream, assistant updater and the agent, feeds and
media backup profiles; the `host-jobs` component carries the GitHub capture,
state and home snapshots, wallpapers backup profile and the tailnet Serve
reconciler. Live sign-in, WebUI, model, runtime drill, data-plane, backup and
home-restore steps stay in `hosts/server/runbook.md` (§5.4–§5.14, §6.3, §6.5,
§7.1); the agent's read paths are in `docs/agent-data-plane.md`.

### zot

`zot` is the local pull-through cache for upstream images. Its config is
`apps/materia/components/zot/config.json`, its storage is `/var/lib/cache/zot`,
and its listener is loopback only. It is a cache, not a registry of record: a
failed Zot makes the next pull fall back to the primary registry, and losing the
cache costs a slower pull, never a boot. It has no backup profile.

### nativelink

The cache directories are `root:root 0750` on the ext4 SSD; the CAS store is
bounded to 50 GiB and the Action Cache to 5 GiB, and the worker scratch is
bounded to 50 GiB beside them. The Beszel agent reports the three NativeLink
services (`nativelink-cas.service`, `nativelink-scheduler.service` and
`nativelink-worker.service`) over systemd and the cache filesystem as
`/extra-filesystems/nativelink`. Live warm hit, cold-cache local fallback,
worker execution, stress limits, sensitive-path isolation and dashboard proofs,
and the public builder's OIDC/mTLS/build and reachability proofs, are in
`task:operator-runtime-validation`; worker, admin and health APIs stay private
and are never routed through `builder.sammohr.dev`.

There is no resticprofile profile or backup unit for this component: CAS loss
is a cold rebuild, the scheduler holds no state, the worker scratch is
disposable, and cache data is excluded from backup. Apply and probe steps are in
`hosts/server/runbook.md` §5.29; shared-network recovery is §5.28.

### builder

The `builder` component runs two stateless step-ca containers (`step-ca-pr` and
`step-ca-main`) on `builder.network` with their CA configs and claim templates.
Their root, intermediate, password and serving/bridge certificate state is
operator-only under `/var/lib/step-ca/{pr,main}` (not SOPS and not in the
vault); the offline kit copy is its only backup, described in
`docs/secrets.md`. There is no resticprofile profile. Initialization, edge
staging, OIDC/static certificate fallback and proofs are in
`hosts/server/runbook.md` §5.30.

### gateway

`gateway` is the edge's only component: the `Caddyfile`, personal-site assets,
`caddy-apply.sh` and its lazy service, `copyparty.service` and `recovery.service`.
The edge image keeps the boot contract and the controller; `gateway-update.service`
syncs the component at boot and `gateway-update.timer` at 04:30. The live edge
procedure is `hosts/edge/runbook.md`, and the reader's design, at-rest
guarantees and drill are `docs/recovery.md`.
