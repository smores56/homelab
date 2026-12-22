# materia

Native Materia deployment source for the homelab estate. `state/` is the exact
native Materia source root: root `MANIFEST.toml`, `components/<name>/` with
each component's `MANIFEST.toml`, native resources and `profiles.toml`, and the
SOPS `secrets/vault.yml`. Nothing non-native (`unit.toml`, tests, Python or
docs) lives under `state/`. Backup service units, timer templates,
`profiles.toml` files and the generated backup block in each component
`MANIFEST.toml` are rendered from the single declarative spec in
`units/tooling/src/homelab/tooling/backups.py` and checked in under the
component tree; the rest of the native tree remains hand-maintained with no
parallel runtime state model.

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
timer, with `tailscale-up.service` enrolling from operator-staged
`/etc/homelab/tailscale-authkey`; its sync failure leaves the local shell
usable and writes no `/var/lib/materia/first-sync.complete` marker.

The unit wrapper beside `state/` holds `unit.toml`, the Python helper package
(`src/homelab/materia/`) and the pytest native contract suite (`tests/`).

## Component map

| Component | Host | Owns |
| --- | --- | --- |
| `opdshelf` | smortress | `opdshelf.container`, `opdshelf.network`, `books-backup-{ssd,hdd,r2}.service`, `opdshelf-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `beszel` | smortress | hub and agent containers, network, `beszel-backup-{ssd,hdd,r2}.service`, `beszel-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `navidrome` | smortress | container, network, `music-backup-{ssd,hdd,r2}.service`, `navidrome-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `syncthing` | smortress | sync, host-check and GUI proxy Caddy containers, `Caddyfile`, `files-backup-{ssd,hdd,r2}.service`, `syncthing-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `immich` | smortress | server, PostgreSQL, Valkey and machine-learning containers, shared network, `immich-dump` hook and timer, `photos-backup-{ssd,hdd,r2}.service`, `immich-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `principals` | smortress, smorespro | shared `principals.conf` and `homes.conf` host-templated identities (`agent` on both, `assistant` on smortress), homes, linger, named ACLs, `principals-apply.service`, `principals-subuid.sh`, `principals-acl.sh` and fail-closed `principals-check.sh`, component `MANIFEST.toml` |
| `agent` | smortress | assistant, model, gateway broker and egress proxy, JMAP adapter, egress-proxy, browser, config and source-watch containers, `templates/` (`AGENTS.md`, `opencode.json`, `egress-policy.json`, `watch-roots.json`, `hledger-accounts.json`, `coding/`), shared networks, collectors, mail stream, assistant updater, `agent-home-seed.service`, browser CDP socket proxy, feeds and agent-local backup services and `profiles.toml`, component `MANIFEST.toml` |
| `host-jobs` | smortress | GitHub capture, state and home snapshots, wallpapers backup profile, tailnet Serve reconciler, component `MANIFEST.toml` |
| `zot` | smortress | pull-through registry cache container and `config.json`, component `MANIFEST.toml` |
| `build-cache` | smortress | `mbx-cache` and PostgreSQL metadata containers, network, OIDC provider config, sweep service and timer, component `MANIFEST.toml` |
| `warpgate` | smortress | digest-pinned access broker container, first-boot bootstrap service, wrapper, steady config, `warpgate-backup-{ssd,hdd,r2}.service`, `warpgate-backup@.timer`, `profiles.toml`, component `MANIFEST.toml` |
| `agent-laptop` | smorespro | `agent-laptop-setup.service` and `templates/coding/` rootless `agent-coding` Quadlet, pinned mise profile, one-coordinator plugin and code config, plus the `agent-laptop-agentgateway{,-egress}.container` MCP broker/relay and its `agent-laptop-{tools,tools-egress,egress}.network` bridges; component `MANIFEST.toml` |
| `gateway` | smoresnet | `Caddyfile`, site assets, `caddy-apply.sh` and service, `caddy.container`, `recovery.container`, `recovery.secret.json`, component `MANIFEST.toml` |

`units/materia/state/secrets/vault.yml` is the single central SOPS vault:
`components.<component>.<secret>` holds component-scoped runtime secrets and the
other unit-owner roots hold host, dotfiles, tofu and recovery credentials.
`docs/secrets.md` owns the credential rows, namespaces and rotation; live apply,
upgrade and proof steps stay in `units/hosts/server/runbook.md` and
`units/hosts/edge/runbook.md`.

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

The component checks below compose and parse the committed files without
contacting a repository. Live backup, restore, ZFS snapshot-hook and timer
proofs stay in the `units/hosts/server/runbook.md` proof steps.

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
as `materia-warpgate-*` Podman secrets. The `warpgate-{ssd,hdd,r2}` profiles
back up `/state/warpgate` with the standard mixins, `warpgate-backup-*`
services and `warpgate-backup@` timer instances; these are three of the shared
33 profiles/services across eight backup components. Live deployment, admin
TOTP/password rotation and recovery, operator grant/revoke/known-host steps,
pinned-release upgrade, accepted residuals and the three-target proof matrix
are in `units/hosts/server/runbook.md` §5.30–§5.39; secret custody, rotation
and restore notes are in `docs/secrets.md`.

### Remaining components and packages

- `gateway`: the Materia tests, `python3 -m homelab.edge.check` and
  `uv run --locked --all-packages pytest units/hosts/edge/tests` cover the Caddyfile,
  apply program, caddy/recovery Quadlets and edge units.
- `agent` and `host-jobs`: the Materia tests cover them; the agent runtime drill
  and data-plane checks remain in the server tests.
- `agent-laptop`: the Materia tests cover the manifest, native networks and
  gateway configs; `uv run --locked --all-packages pytest units/hosts/laptop/tests`
  covers the laptop manifest, controller and staged-key contract.
- `zot`: the Materia tests cover the pull-through cache config.
- Application packages: `units/agents/agent-jmap/README.md` and
  `units/agents/agent-egress/README.md` document their run commands, state and
  configuration;
  `units/agents/data-plane/README.md` covers the collectors and
  `units/recovery/README.md` the reader library. Their tests are:

  ```sh
  uv run --locked --all-packages pytest units/agents/agent-jmap/tests
  uv run --locked --all-packages pytest units/agents/agent-egress/tests
  uv run --locked --all-packages pytest units/agents/data-plane/tests
  uv run --locked --all-packages pytest units/recovery/tests
  uv run --locked --all-packages pytest units/homelab/tests
  ```

## Component notes

### opdshelf

The `books-backup-{ssd,hdd,r2}` services and their `opdshelf-backup@` timer
instances are active component resources; each takes its own ZFS snapshot around
one resticprofile run. The `books-{ssd,hdd,r2}` profiles name `/raw/books` and
`/state/opdshelf` with the `unit:books` and `verified` tags. Live apply and
proof steps are in `units/hosts/server/runbook.md` §5.21.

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
systemd unit health. Live setup and proofs are `units/hosts/server/runbook.md`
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
`svc:navidrome`. Live proofs are in `units/hosts/server/runbook.md` §5.26.

### immich

The Immich library is `/srv/photos`; PostgreSQL data is
`/var/lib/state/immich/postgres`; the logical dump is under
`/var/lib/state/immich/dumps`; the Valkey and model caches under
`/var/lib/cache/immich` are never recovery points. The `photos-{ssd,hdd,r2}`
profiles name `/raw/photos` and `/state/immich` with the `unit:photos` and
`verified` tags, and each `photos-backup-{ssd,hdd,r2}` service runs
`immich-dump.sh` first, takes its own ZFS snapshot and runs resticprofile. All
four containers join `immich.network`; the network deliberately sets no
`NetworkName`, so the bridge stays `systemd-immich`, and `NetworkDeleteOnStop=true`
deletes it on stop while each container's manifest `RestartedBy` row restarts it
on recreation. `immich-server` also joins `agent-immich.network` at fixed
`10.89.76.3` for the gateway broker. Live station proofs are in
`units/hosts/server/runbook.md` §5.4 and §5.12.

### syncthing

The Syncthing vault is `/srv/files`; identity and configuration are
`/var/lib/state/syncthing/config`, and version history is
`/var/lib/state/syncthing/versions`. Syncthing runs on the host network because
sync is not HTTP; the GUI listens only on `127.0.0.1:8384` and is fronted by the
component-owned `syncthing-gui-proxy.container` (upstream Caddy on the host
network, bound to loopback `127.0.0.1:8385`) and Tailscale Serve as `svc:sync`.
The component installs and starts the proxy beside the host-check so a
host-check restart cannot leave the route disabled. The `files-{ssd,hdd,r2}` profiles name `/raw/files` and
`/state/syncthing` with the `unit:files` and `verified` tags, and the
`files-backup-{ssd,hdd,r2}` services and their `syncthing-backup@` timer
instances are active component resources that take their own ZFS snapshot around
one resticprofile run. A restored identity must not be started as a second live Syncthing: restore it to a scratch
path, pause the peers, and designate a primary first (`units/hosts/server/runbook.md`
§6.1). Live station proofs are in `units/hosts/server/runbook.md` §5.4 and §5.12.

### agent and host-jobs

The `principals` component is the shared source for the host agent identities
and home grants. Its `principals.conf.gotmpl` renders `agent` (uid/gid 968) on
both `smortress` and `smorespro`, adding `assistant` (uid/gid 967) only on
smortress; `homes.conf.gotmpl` creates the private homes and linger file and
the owner/agent and Documents named ACLs. `principals-apply.service` runs
`systemd-sysusers`, `principals-subuid.sh` for the agent's 65536-ID subordinate
ranges, `systemd-tmpfiles --create`, `principals-acl.sh` to apply and recursively
enforce the Documents ACLs and clear inherited container-store ACLs, and
`principals-check.sh` as a fail-closed live drift check. The agent seed
services carry `Requires=`/`After=principals-apply.service`, and the apply
service is ordered before `agent-config.service`, `agent-local.service` and
the laptop setup service.

The `agent` component carries the personal assistant, local model, gateway
broker `agentgateway` and secret-free egress proxy `agentgateway-egress`, the
agent-facing MCP broker `agentgateway-agents` and its secret-free egress adapter
`agentgateway-agents-egress`, the secret-free-at-rest JMAP adapter `agent-jmap`,
collectors, mail stream, assistant updater, `agent-home-seed.service` and the
feeds and agent-local backup profiles. The `agent-mail-stream` and `agent-collect-calendar` collectors are
enabled after the cutover and dial Fastmail's `imap.fastmail.com:993` and
`https://caldav.fastmail.com/dav/` endpoints with the collectors-only Fastmail
app password; the `host-jobs` component carries the GitHub capture,
state and home snapshots, wallpapers backup profile and the tailnet Serve
reconciler. The gateway broker is the only holder of the Immich API key and
Fastmail API token, serves MCP at fixed `10.89.75.2:18011` on the
no-default-route `agent-gateway.network` (`10.89.75.0/24`), and reaches only the
internal `agent-immich.network` (`10.89.76.0/24`, peer `immich-server`
`10.89.76.3`) and `agent-jmap.network` (`10.89.77.0/24`, adapter
`10.89.77.3:18013`). The egress proxy binds `10.89.78.2:18012` on the
assistant-only `agent-proxy.network` (`10.89.78.0/24`) and reaches the public
internet only through the filtered `agent-egress.network` with a TLS-SNI-pinned
`agent.tinyfish.ai:443` allowlist. The assistant joins `agent-local.network`,
`agent-gateway.network:ip=10.89.75.3` and `agent-proxy.network:ip=10.89.78.3`,
keeps the direct `TINYFISH_API_KEY` environment secret, and has no default
route. The four assistant peer-isolation bridges (`agent-gateway`, `agent-proxy`,
`agent-immich`, `agent-jmap`) set `Options=no_default_route=true`, `IPv6=false`
and `NetworkDeleteOnStop=true`. `agent-gateway-network.service` and
`agent-proxy-network.service` load fixed-listener nftables guards in
`ExecStartPost` that drop host-originated and non-assistant routed traffic to
the broker and proxy ports. The coding-agent MCP pair uses sealed
`agent-tools.network` (`10.89.79.0/24`) and `agent-tools-egress.network`
(`10.89.80.0/24`): `agentgateway-agents` holds only the GitHub token and
TinyFish key, binds `10.89.79.2:18014` and `10.89.79.2:18015` (published
`127.0.0.1:18015` for Tailscale Serve `svc:agent-tools`), and reaches the
secret-free `agentgateway-agents-egress` at `10.89.80.3:18016`/`:18017`; the
adapter is the only new member of `agent-egress.network`. Its
`agent-tools-network.service` loads `agent_tools_guard` in `ExecStartPost`,
admitting host uid 968 to `:18014` and host root to `:18015` while dropping
other host users and routed peers. See the runbook §5.28 recovery matrix for
their `RestartedBy` consumers. Live sign-in, WebUI, model, runtime drill,
data-plane, backup and home-restore steps stay in `units/hosts/server/runbook.md`
(§5.4–§5.13, §6.3, §6.5, §7.1); the gateway and search proofs are §5.5–§5.6,
and the agent's read paths are §5.13.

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
