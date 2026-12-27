# materia

Named Materia component sources live under `components/<name>/`: `component.toml`
carries the role hosts (`Hosts`) and component manifest inputs, `resources/`
holds the native resource files, and `specs/` holds declarative tables such as
`components/backups/specs/backups.toml`. The central SOPS vault lives at
`secrets/vault.yml`.

`homelab-control state render` is the pure renderer from those named sources
and the resolved built-image digest map to a complete native Materia repository:
root `MANIFEST.toml`, `components/<name>/MANIFEST.toml`, copied/linked native
resources, generated backup units/profiles from the declarative spec, and the
unchanged vault ciphertext at `secrets/vault.yml`. Rendering is deterministic
and has no git, network or host side effects. CI renders it on `main`, validates
the output with this native contract suite, resolves built images to digests,
and publishes the repository at the root of the `state` branch. Hosts read that
branch with `MATERIA_GIT__BRANCH=state` and no `MATERIA_SOURCE_SUBPATH`; native
files generated into the state tree are never hand-edited on `main`.

The server, edge and laptop Materia controllers run `materia server` against
the `state` branch root over Git:

```sh
MATERIA_GIT__BRANCH=state
MATERIA_SERVER__UPDATE_INTERVAL=30
MATERIA_SERVER__URL=localhost:6284
MATERIA_SERVER__UPDATE_WEBHOOK=true
MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts
MATERIA_ATTRIBUTES=sops
MATERIA_SOPS__BASE_DIR=secrets
MATERIA_SOPS__VAULTS=vault.yml
SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt
```

Each controller runs one `materia update` in `ExecStartPre` on every start and
only then starts the 30-second server loop; the edge and laptop write
`/var/lib/materia/first-sync.complete` only after that initial update exits 0.
The daily timer restarts the controller as a drift-repair backstop. Each
controller mounts `/var/lib/homelab/age` read-only at `/run/materia-age`; the
root-only machine age identity at `/var/lib/homelab/age/keys.txt` is
operator-staged from the recovery kit, never baked into an image. The laptop
(`smorespro`) syncs after `network-online.target`; its tailnet join is manual
(`sudo tailscale up --ssh=false --operator=smores`) with no auth-key file or
shipped join unit, and a failed sync leaves the local shell usable and writes
no `/var/lib/materia/first-sync.complete` marker.

This unit owns the Python helper package (`packages/control/src/homelab/control/render/`) and the
pytest native contract suite (`tests/`), which validates the rendered state.

## Component map

| Component | Host | Owns |
| --- | --- | --- |
| `opdshelf` | smortress | `opdshelf.container`, `opdshelf.network`, `MANIFEST.toml` |
| `beszel` | smortress | hub and agent containers, network, `MANIFEST.toml` |
| `navidrome` | smortress | container, network, `MANIFEST.toml` |
| `syncthing` | smortress | rootful sync container, `config.xml.gotmpl`, `syncthing-config.service`/`syncthing-config.sh`, `MANIFEST.toml` |
| `immich` | smortress | server, PostgreSQL, Valkey and machine-learning containers, shared network, `immich-dump` hook and timer, `MANIFEST.toml` |
| `owner-secrets` | smortress, smorespro | root oneshot `owner-secrets-render.service`/`owner-secrets-render.sh`, prepared to render five `0600` owner files under `/var/home/smores` owned by that home's numeric uid/gid from component-scoped Podman secrets (gh token, SSH key, shared OpenCode server password, Noctalia CalDAV password, wrapped sops age key); migration-gated, `Secrets = []` |
| `root-access` | smortress | root oneshot `root-access-render.service`/`root-access-render.sh`, root Unix-socket `root-access-broker.service` and unprivileged loopback `root-access-web.service` on `127.0.0.1:8091`; renders two `0600 root:root` files under `/run/root-access` from the declared component-scoped Podman secrets (password hash, TOTP secret) and toggles the Warpgate `agent` root roles through the existing `warpgate-access.sh` wrapper |
| `backups` | smortress | root oneshot `backup-secrets-render.service`/`backup-secrets-render.sh` extracting `hosts.server.restic.password` and `hosts.server.r2` to `/run/homelab/secrets/`; grouped profiles and 11 services × `ssd`/`hdd`/`r2` |
| `agent-config` | smortress, smorespro | shared read-only coding `agent-entrypoint.sh` and `templates/coding/` (`AGENTS.md`, pinned mise profile, `opencode.json`, one-coordinator plugin, shell wrapper) |
| `agent` | smortress | rootful numeric `967:967` assistant, model, gateway broker and egress proxy; rootful numeric `1000:1000` coding agent, browser and config containers; assistant `templates/` and server-only Warpgate `templates/coding/ssh-config.txt`, shared networks, weekly automation |
| `collectors` | smortress | upstream `mbsync`, `vdirsyncer`, `hledger` finance and `beets` containers, the tiny `ffsclient` image, `collectors-finance.sh`, `collectors.network` |
| `host-jobs` | smortress | GitHub capture and tailnet Serve reconciler |
| `zot` | smortress | pull-through registry cache container and `config.json` |
| `warpgate` | smortress | digest-pinned access broker container, first-boot bootstrap service, wrapper, steady config |
| `agent-laptop` | smorespro | rootful numeric `1000:1000` `agent-coding.container`, plus the migration-gated `agent-laptop-agentgateway` MCP broker and active secret-free `agent-laptop-agentgateway-egress` proxy on `agent-laptop-gateway.network` / `agent-laptop-egress.network` |
| `syncthing-laptop` | smorespro | rootful sync container, `config.xml.gotmpl`, `syncthing-laptop-config.service`/`syncthing-laptop-config.sh` |
| `stremio` | smorespro | upstream Stremio streaming container with `/var/lib/state/stremio` state and loopback media ports |
| `gateway` | smoresnet | `Caddyfile`, `caddy.container`, `recovery.container`, `recovery.secret.json`; serves `sammohr.dev` from the shared `websites` tree |
| `websites` | smortress, smoresnet | shared `style.css`, `favicon.ico`, `fonts/work-sans-latin.woff2`, `sammohr.dev/` assets, `root-access/root-access.css`, and binary-safe `caddy-apply.sh` + `caddy-apply.service` + `websites-cleanup.sh` with `SetupScript`/`CleanupScript` |

`secrets/vault.yml` is the single central SOPS vault.
`components.<component>.<secret>` holds declared runtime secrets; other
unit-owner roots hold host boot and backup sources, legacy `dotfiles` values,
tofu and recovery credentials. The `owner-secrets`, `collectors` and
`agent-laptop` broker leaves are migration-gated: no manifest declares a leaf
absent from the tracked vault. `docs/secrets.md` owns the credential rows,
namespaces, pending migration gates and rotation. `websites` owns no secrets.

## Backup generator

The backup spec lives in `components/backups/specs/backups.toml` and owns the
components/services table, dataset roots, `ssd`/`hdd`/`r2` targets, hooks,
timer template and retention. The state renderer emits the concrete backup
services, timer template, `profiles.toml` and backup manifest service rows into
the native state tree; source trees carry only the spec and ordinary hand
resources.

```sh
uv run --locked --all-packages homelab-control state render --output /tmp/state
uv run --locked --all-packages homelab-control state check
```

`state check` verifies deterministic rendering, source layout and native
structure; `packages/control/tests/materia/test_backups.py` and the contract suite fail on
drift. Validate rendered output with resticprofile and systemd-analyze from a
rendered temporary directory.

## Local checks

```sh
uv run --locked --all-packages pytest packages/control/tests/materia
```

The repository suite checks host assignments, component manifests, resource
reverse completeness, component-scoped secrets and the `systemd-analyze` sweep.
The component suites parse committed units and profiles with real tools:
`systemd-analyze verify`, `resticprofile profiles`, `resticprofile show` and
`resticprofile --dry-run`; a host without one skips with a named reason, and CI
installs them.

Render the state to a temporary directory and run `systemd-analyze verify` on
its `.service`/`.timer` files and `resticprofile --config
<rendered>/components/backups/profiles.toml --name books-ssd show` or
`--dry-run ... backup` against the generated profiles.

Live backup, restore, snapshot-hook and timer proofs are in
`hosts/server/runbook.md`.

## Component notes

- `opdshelf`: the grouped `backups` component owns `books-backup-{ssd,hdd,r2}`
  services and timers; profiles name `/raw/books` and `/state/opdshelf` with
  `unit:books` and `verified` tags.
- `beszel`: hub runs as root with capabilities dropped, state `/var/lib/state/beszel`
  root:root 0750 and backup `/state/beszel`; cache dirs
  `/var/lib/cache/beszel-agent` and `-socket` are excluded. The rootful agent
  reads the Podman socket, ZFS tools, NVMe/SMART data and system D-Bus socket.
- `navidrome`: runs `1000:1000` with `ND_ENFORCENONROOTUSER=true`; `/srv/music`
  read-only, state `/var/lib/state/navidrome`, profiles `/raw/music` and
  `/state/navidrome`; caches tmpfs; `svc:navidrome` fronts `127.0.0.1:4533`.
- `immich`: library `/srv/photos`, state `/var/lib/state/immich` (Postgres
  under `postgres`, dumps under `dumps`), model and Valkey caches under
  `/var/lib/cache/immich`; profiles `/raw/photos` and `/state/immich` run
  `immich-dump.sh` first. All four containers join `immich.network`;
  `immich-server` also joins `agent-immich.network` at `10.89.76.3`.
- `syncthing` and `syncthing-laptop`: rootful host-network containers for
  `/srv/files` and `~/Sync`; GUIs only on `127.0.0.1:8384`. Config services
  seed the live `config.xml` once from `config.xml.gotmpl` and never overwrite
  device identity, certificates or paired peers. `files` profiles cover
  `/raw/files` and `/state/syncthing`.
- `stremio`: upstream `docker.io/stremio/server:latest`, loopback media ports
  and `/dev/dri`, state `/var/lib/state/stremio`.
- `agent-config`, `agent` and `agent-laptop`: rootful numeric Wolfi agents with
  no OS accounts, principals or linger; the only deliberate ACL is the
  tmpfiles-provided `Documents` share for numeric uid `1000` and the owner. The
  shared `agent-config` component owns `agent-entrypoint.sh` and the common
  coding templates mounted read-only on both coding servers; `agent` keeps the
  assistant `templates/` and server-only Warpgate `ssh-config.txt`. The
  assistant is `967:967` (`/var/lib/state/agent/local`), the coding agent
  `1000:1000` (`/var/lib/state/agent/coding`, Documents read-write). Tools
  install via the egress proxy into per-agent state, and passwords arrive as
  Podman environment secrets. The server broker holds the Immich, coding GitHub
  and TinyFish keys;
  it serves `/assistant/mcp` and `/coding/mcp` on `10.89.75.2:18011` and joins
  `agent-immich.network`. The secret-free egress proxy at
  `10.89.75.4:18012/:18016/:18017` is the only public-route member
  (`agent-egress.network`); both sealed bridges set `no_default_route=true`,
  `IPv6=false` and `NetworkDeleteOnStop=true`. The laptop `agent-laptop` mirrors
  the coding server and its own broker/proxy.
- `collectors`: upstream `mbsync` (Mail-only app password, 15m),
  `vdirsyncer` (Calendars password, 15m), `collectors-finance.sh` with `hledger`
  (daily 06:30), pinned `ffsclient` (15m, operator-created session file) and
  read-only `beets` on `collectors.network`; the three secret-consuming
  services and timers are inert/disabled until the owner migration; the
  finance/beets containers use `--network none`. `ffsclient-history.service` joins `agent-gateway.network`
  at `10.89.75.5` and reaches Firefox Sync only through
  `HTTPS_PROXY=http://10.89.75.4:18012`.
- `zot`: loopback-only pull-through cache for upstream images; storage
  `/var/lib/cache/zot` is excluded from backups, profile `/state/zot` is kept.
- `gateway`: edge Caddyfile (serving `sammohr.dev` from the shared `websites`
  tree), Caddy and recovery Quadlets and the public ciphertext recovery blob.
  Its manifest restarts the external `caddy-apply.service` when the Caddyfile
  changes.
- `websites`: shared visual/content source for `sammohr.dev` and the owner
  root-access page. `caddy-apply.sh` restores the whole websites tree
  byte-for-byte from `/var/lib/materia/source/components/websites`
  before checking `/etc/caddy/site.env`, because Materia's text diff mangles
  binary assets; on smortress site.env is absent and only the restore runs.
  `SetupScript` and `CleanupScript` wire the fresh-install setup and cleanup.
- `root-access`: smortress-only owner UI for the Warpgate `agent` user's
  `smortress-root`, `smoresnet-root` and `smorespro-root` role assignments.
  The renderer declares the two `components.root-access.*` leaves (password
  hash and TOTP secret) and writes root-only files under `/run/root-access`
  for the unprivileged `65532` web process; the web service bind-mounts the
  shared websites tree at `/run/root-access/assets` for its stylesheet, favicon
  and font. The web page binds loopback `127.0.0.1:8091`, requires password+TOTP
  with a signed session cookie (generated per process), CSRF tokens and
  throttling, and calls the root-only Unix-socket broker with fixed
  status/grant/revoke commands. The broker calls the existing
  `warpgate-access.sh` wrapper with allowlisted agent/role/TTL arguments, so no
  extra SSH key or admin token leaf is added; the browser never sees the
  Warpgate token. Tailscale `svc:root-access` and Serve route it owner-only with
  no Funnel or public Caddy route. Warpgate remains in place.
- `warpgate`: permanent access broker. Its component verifies and
  bootstraps a digest-pinned image, applies committed roles/targets, registers
  the agent broker key and offers the root-only `warpgate-access.sh` wrapper
  for grant/revoke/status/known-host/sync-agent-key. Three runtime secrets are
  declared in the manifest; state is `/var/lib/state/warpgate` and is not
  backed up. Live steps are in `hosts/server/runbook.md` §5.30–§5.39.
- `owner-secrets`: assigned to smortress and smorespro only; disabled until the
  five owner leaves exist in the vault.
- `agent-config`: assigned to smortress and smorespro only; declares no
  secrets and triggers only `agent-coding.service` so the shared files never
  reference a service absent on one host.

## Tests

```sh
uv run --locked --all-packages pytest packages/control/tests/materia -q
uv run --locked --all-packages pytest hosts/server/tests -q
uv run --locked --all-packages pytest hosts/laptop/tests -q
uv run --locked --all-packages pytest images/recovery/tests images/ffsclient/tests -q
```
