# Applications: local checks and operator notes

The runtime applications are native Materia components in
`units/materia/state/components/<name>/`. The root `units/materia/state/MANIFEST.toml` assigns
each component to `smortress` or `smoresnet`, and each component's
`MANIFEST.toml` declares its secrets, scripts, services and restart triggers.
The server and edge controllers read that tree over Git with
`MATERIA_SOURCE_SUBPATH=units/materia/state`; a component change lands by merging it and
letting `materia-update.service` or `gateway-update.service` apply it. There is
no renderer or generator beside the tree.

`units/materia/tests/` holds the native contract and component suites.
`units/<app>/` also holds real application packages with their source, tests
and `image/` directories where the package builds an image. The image-only
`units/agent-runtime/` and `units/assistant/` units keep their build contexts
under `image/`. This page is the canonical home
for local component checks and per-application state, backup and network notes.
Live apply, upgrade and proof steps stay in `units/server/runbook.md` and
`units/edge/runbook.md`.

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
| `build-cache` | smortress | `mbx-cache` and PostgreSQL metadata containers, network, OIDC provider config, sweep service and timer, component `MANIFEST.toml` |
| `gateway` | smoresnet | `Caddyfile`, site assets, `caddy-apply.sh` and service, `copyparty.service`, `recovery.service`, component `MANIFEST.toml` |

`units/materia/state/secrets/vault.yml` is the component-scoped SOPS vault; its
per-secret rotation rows are in `docs/secrets.md`.

## Local checks

Run the whole native tree:

```sh
uv run --locked --all-packages pytest units/materia/tests
```

The repository suite in `units/materia/tests/` checks host assignments,
component manifests, resource reverse completeness, component-scoped secrets
and the `systemd-analyze` sweep. The
component suites hand the committed units and profiles to the real parsers:
`systemd-analyze verify` and `resticprofile profiles`/`show`/`--dry-run`. A host
without one of those tools skips with a named reason; CI installs them.

The component checks below compose and parse the committed files without
contacting a repository. Live backup, restore, ZFS snapshot-hook and timer proofs
belong to `task:operator-runtime-validation` and the runbook's proof steps.

### opdshelf

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/opdshelf/*.service \
  units/materia/state/components/opdshelf/*.timer
resticprofile --config units/materia/state/components/opdshelf/profiles.toml \
  --name books-ssd show
resticprofile --dry-run --config units/materia/state/components/opdshelf/profiles.toml \
  --name books-ssd backup
```

### beszel

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/beszel/*.service \
  units/materia/state/components/beszel/*.timer
resticprofile --config units/materia/state/components/beszel/profiles.toml \
  --name beszel-ssd show
resticprofile --dry-run --config units/materia/state/components/beszel/profiles.toml \
  --name beszel-ssd backup
```

### navidrome

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/navidrome/*.service \
  units/materia/state/components/navidrome/*.timer
resticprofile --config units/materia/state/components/navidrome/profiles.toml \
  --name music-ssd show
resticprofile --dry-run --config units/materia/state/components/navidrome/profiles.toml \
  --name music-ssd backup
```

### syncthing and immich

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/syncthing/*.service \
  units/materia/state/components/syncthing/*.timer
resticprofile --config units/materia/state/components/syncthing/profiles.toml \
  --name files-ssd show
resticprofile --dry-run --config units/materia/state/components/syncthing/profiles.toml \
  --name files-ssd backup
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/immich/photos-backup-*.service \
  units/materia/state/components/immich/*.timer
resticprofile --config units/materia/state/components/immich/profiles.toml \
  --name photos-ssd show
resticprofile --dry-run --config units/materia/state/components/immich/profiles.toml \
  --name photos-ssd backup
```

### build-cache

```sh
systemd-analyze verify --recursive-errors=no \
  units/materia/state/components/build-cache/*.service \
  units/materia/state/components/build-cache/*.timer
systemd-analyze calendar '*-*-* 04:30:00'
uv run --locked --all-packages pytest units/materia/tests -k build_cache
```

### Remaining components and packages

- `gateway`: the Materia tests, `python3 -m homelab.edge.check` and
  `uv run --locked --all-packages pytest units/edge/tests` cover the Caddyfile,
  apply program and edge units.
- `agent` and `host-jobs`: the Materia tests cover them; the agent runtime drill
  and data-plane checks remain in the server tests.
- `zot`: the Materia tests cover the pull-through cache config.
- Application packages: `units/agent-media/README.md` and
  `units/tinyfish-proxy/README.md` document their run commands, state and
  configuration; `units/data-plane/README.md` covers the collectors and
  `units/recovery/README.md` the reader library. Their tests are:

  ```sh
  uv run --locked --all-packages pytest units/agent-media/tests
  uv run --locked --all-packages pytest units/tinyfish-proxy/tests
  uv run --locked --all-packages pytest units/agent-egress/tests
  uv run --locked --all-packages pytest units/data-plane/tests
  uv run --locked --all-packages pytest units/recovery/tests
  uv run --locked --all-packages pytest units/homelab/tests
  ```

## Component notes

### opdshelf

The `books-backup-{ssd,hdd,r2}` services and their `opdshelf-backup@` timer
instances are active component resources; each takes its own ZFS snapshot around
one resticprofile run. The `books-{ssd,hdd,r2}` profiles name `/raw/books` and `/state/opdshelf` with the
`unit:books` and `verified` tags. The one-time cutover and live apply steps are
in `units/server/runbook.md` §5.21.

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
system D-Bus socket with `SERVICE_PATTERNS=*.service` so the dashboard reports
systemd unit health. Live setup and proofs are `units/server/runbook.md`
§5.22–§5.25.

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
`svc:navidrome`. Live cutover and proofs are in `units/server/runbook.md`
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
audit. Live station proofs are in `units/server/runbook.md` §5.4 and §5.12.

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
path, pause the peers, and designate a primary first (`units/server/runbook.md`
§6.1). Live station proofs are in `units/server/runbook.md` §5.4 and §5.12.

### agent and host-jobs

The `agent` component carries the personal assistant, local model, MCP sidecars
and proxy, collectors, mail stream, assistant updater and the agent, feeds and
media backup profiles; the `host-jobs` component carries the GitHub capture,
state and home snapshots, wallpapers backup profile and the tailnet Serve
reconciler. Live sign-in, WebUI, model, runtime drill, data-plane, backup and
home-restore steps stay in `units/server/runbook.md` (§5.4–§5.13, §6.3, §6.5,
§7.1); the agent's read paths are in `docs/agent-data-plane.md`.

### zot

`zot` is the local pull-through cache for upstream images. Its config is
`units/materia/state/components/zot/config.json`, its storage is `/var/lib/cache/zot`,
and its listener is loopback only. It is a cache, not a registry of record: a
failed Zot makes the next pull fall back to the primary registry, and losing the
cache costs a slower pull, never a boot. It has no backup profile.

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
rebuildable and has no resticprofile backup profile.

Local filesystem proof on 2026-12-19 with the extracted digest-pinned `mbx-cache`
binary and a fresh PostgreSQL metadata database (mock GitHub OIDC issuer with
production-equivalent claims): `GET /v1/status` returned `200`; OIDC server
enforcement passed 14/14 (PR, `pull_request_target`, tag, non-main branch,
other-repo, expired, wrong-audience and wrong-issuer writes rejected with 401/403
and zero files or rows; protected `push`/`refs/heads/main` write accepted with
201/204; PR read 200); mise cold-run upload, warm skip and clean-checkout
read-only restore passed (restore in 58 ms with no local venv or writes); the
35-day metadata sweep passed 15/15 against backdated rows; and deleting a fresh
blob with its row still present returned 404, dropped the row and self-healed on
re-upload (6/6). The deployed `smortress` host commands in the server and edge
runbooks still confirm ZFS atime, tmpfiles cleanup, quota and HTTPS/OIDC on the
real host during rollout.

### gateway

`gateway` is the edge's only component: the `Caddyfile`, personal-site assets,
`caddy-apply.sh` and its lazy service, `copyparty.service` and `recovery.service`.
The edge image keeps the boot contract and the controller; `gateway-update.service`
syncs the component at boot and `gateway-update.timer` at 04:30. The live edge
procedure is `units/edge/runbook.md`, and the reader's design, at-rest
guarantees and drill are `docs/recovery.md`.
