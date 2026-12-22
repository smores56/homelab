# recovery

The offline recovery reader carried by the edge's signed recovery/copyparty
container: the encrypted secrets blob format, the core reader, snapshot path
mapping and the loopback HTTP service.

The package is installed as `homelab.recovery`; `cryptography` is the runtime
dependency and `zxcvbn` is a dev/operator dependency for generating a blob. The
signed runtime image is built from `units/recovery/image/Containerfile` and
carries the reader, restic, FUSE, bzip2 and copyparty in one container namespace.

## The reader on the edge

`recovery.sammohr.dev` serves the latest backed-up files themselves: one shared
login, a browsable tree, per-file downloads that resume, one-click folder
archives, and WebDAV for desktop clients. It runs on the public edge VPS beside
Caddy, over a read-only R2 credential, so it answers with smortress powered off.
What runs is one signed container holding both loopback programs, one public
ciphertext blob delivered as a read-only Materia content resource, and the
gateway component that mounts them.

**At rest the edge holds ciphertext.** The gateway component carries the
encrypted blob as the read-only Materia content resource
`units/materia/state/components/gateway/recovery.secret.json`; neither the edge
bootc image nor the recovery image carries a blob. The decrypted tree exists
only in a FUSE mount under `/run` (tmpfs), and restic's cache holds the
repository's encrypted pack and index copies. Nothing on that box re-encrypts,
indexes or mirrors the corpus.

```
family browser / Cyberduck / Android file manager
  -- HTTPS, HTTP Basic -- Caddy on the edge (TLS-ALPN-01, port 443 only)
       | forward_auth 127.0.0.1:9898  uri /auth     one login, every request
       | handle /lock                 -> reader
       | handle                       -> copyparty 127.0.0.1:3923
  -- loopback only, one container namespace --
   reader    9898  decrypt, unlock, /lock, /health   (never reads the view)
   copyparty 3923  listings, Range, folder zip, WebDAV over /run/recovery/view
                      \-- restic mount, --no-lock --tag verified -- R2 (read only)
```

## Caddy

`units/materia/state/components/gateway/Caddyfile` serves the name from loopback and
nothing else on it:

- `forward_auth 127.0.0.1:9898` with `uri /auth` on **every** request, so a
  browser that bookmarks a deep path still meets the login.
- `handle /lock` to the reader. It is the only endpoint on the name that is not
  content.
- `handle` to `127.0.0.1:3923` with `header_up -Authorization`: the family
  password stops at the gate, and the file server has no accounts to use it.
- `X-Robots-Tag: noindex` and `Cache-Control: private, no-store` on every
  response. A password-gated name is still a name a crawler or a proxy can keep.

TLS-ALPN-01, port 443 only, `admin off` and the Materia-installed Caddyfile are
unchanged from the rest of the edge. Caddy runs from the upstream Caddy image
with the component config/site mounted read-only; the route adds no environment
variable and no tailnet hop.

## The login

HTTP Basic with a fixed username, `sam@sammohr.dev`, and one family password.
Stock Caddy refuses an empty username, so the username is fixed rather than
asked for; there is no per-person account, MFA or audit trail, which is the
stated requirement. Identity gate aside, the login is the whole boundary: what
sits behind it is a read-only tree.

The password is never stored. The reader decrypts
`units/materia/state/components/gateway/recovery.secret.json` (public ciphertext,
a native Materia content resource mounted read-only at
`/etc/homelab/recovery.secret`) with it and accepts the request only if
AES-256-GCM authenticates. The component mounts that resource into the recovery
container; no blob is image content.

- Key derivation: scrypt, `N=2^17`, `r=8`, `p=1` -- about 128 MiB and roughly a
  second of work per attempt, which is what makes a public blob's offline
  guessing expensive.
- Cipher: AES-256-GCM over one JSON object (repository URI, R2 endpoint and
  read-only key pair, restic password, username). The KDF header, salt included,
  is authenticated as additional data, so a tampered parameter fails the tag
  instead of buying a cheaper key.
- One KDF slot: one derivation at a time bounds the memory and CPU an
  unauthenticated request can spend.
- After a successful derivation the SHA-256 of the `Authorization` header is
  cached until `/lock`, a restart or a reboot, so ordinary requests pay no KDF
  cost.
- Throttle per client IP: 5 attempts a minute and 30 an hour, counted on
  failed derivations only. A throttled request is `403` (with `Retry-After: 60`)
  rather than `429`, because only `401` makes a browser show the login prompt.

Unlock is single-flight and starts on the first valid request: the reader writes
the restic password to `/run/recovery/restic-password` (0600, tmpfs), runs
`restic mount --no-lock --tag verified -o s3.connections=20 /run/recovery/mnt`,
waits for the mount with a bound, links the view, and only then answers `200`.
The first page a family member sees is therefore already complete, and concurrent
first requests wait for that one mount.

Unlock lasts until the service restarts, the box reboots, or an authenticated
`POST /lock`. `/lock` drops the mount, deletes the password file, clears the
cached credentials and redirects to `/`. It is a reset, not a revocation: a browser that
still holds the password can unlock again. Revocation is rotating the blob. There
is no idle re-lock -- a disaster spans days.

The reader answers three routes and nothing else: `GET /health`,
`GET /auth` (Caddy's `forward_auth` target: `401` with
`WWW-Authenticate: Basic realm="Smores recovery"`, `403` when throttled, `503`
when the mount cannot be used, `200` once unlocked) and `POST /lock`. Content is
copyparty's; the reader never serves a file.

## The view

Every service has one path. A snapshot records the service's raw trees at
`/raw/<group>` (`/raw/photos`, `/raw/books`) and its service state at
`/state/<path>` (`/state/opdshelf`, `/state/immich`), the stable names
`units/boot-helper/src/homelab/boot_helper/storage.py` declares. The friendly view *is* that
namespace and nothing is translated, so the services' snapshots union without a
collision. What a raw tree may contain, and what must live in a state tree
instead, is `docs/datasets.md`.

| service | snapshot paths | live paths |
| --- | --- | --- |
| `files` | `/raw/files`, `/state/syncthing` | `/var/srv/files`, `/var/lib/state/syncthing` |
| `photos` | `/raw/photos`, `/state/immich` | `/var/srv/photos`, `/var/lib/state/immich` |
| `books` | `/raw/books`, `/state/opdshelf` | `/var/srv/books`, `/var/lib/state/opdshelf` |
| `beszel` | `/state/beszel` | `/var/lib/state/beszel` |
| `music` | `/raw/music`, `/state/navidrome` | `/var/srv/music`, `/var/lib/state/navidrome` |
| `wallpapers` | `/raw/wallpapers` | `/var/srv/wallpapers` |
| `github` | `/raw/github` | `/var/srv/github` |
| `feeds` | `/raw/email`, `/raw/calendar`, `/state/agent/feeds` | `/var/srv/email`, `/var/srv/calendar`, `/var/lib/state/agent/feeds` |
| `agent-local` | `/state/agent/local` | `/var/lib/state/agent/local` |
| `home` | `/state/home` | `/var/lib/state/home` |
| `warpgate` | `/state/warpgate` | `/var/lib/state/warpgate` |

For each service the reader takes the newest snapshot tagged `unit:<service>`
and `verified` off the one repository-wide mount and symlinks every snapshot
path of it to `/run/recovery/view/... -> /run/recovery/mnt/ids/<short_id>/...`.
Intermediate directories are real and mode 0700 because `/state` is shared by
services whose snapshots differ; only the leaves are symlinks.

A pre-migration snapshot records the old namespace. The reader maps it before
linking, so a service with only a pre-migration snapshot is still present and
served at the same paths:

| legacy snapshot path | view path |
| --- | --- |
| `/photos` | `/raw/photos` |
| `/books` | `/raw/books` |
| `/files` | `/raw/files` |
| `/music` | `/raw/music` |
| `/wallpapers` | `/raw/wallpapers` |
| `/email` | `/raw/email` |
| `/calendar` | `/raw/calendar` |
| `/repo-archive` | `/raw/github` |
| `/lib/immich/postgres` | `/state/immich/postgres` |
| `/lib/immich/dumps` | `/state/immich/dumps` |
| `/lib/syncthing/config` | `/state/syncthing/config` |
| `/lib/opdshelf` | `/state/opdshelf` |
| `/lib/navidrome` | `/state/navidrome` |
| `/lib/agent/local` | `/state/agent/local` |
| `/lib/agent/feeds` | `/state/agent/feeds` |
| `/lib/state/immich/postgres` | `/state/immich/postgres` |
| `/lib/state/immich/dumps` | `/state/immich/dumps` |
| `/lib/state/syncthing/config` | `/state/syncthing/config` |
| `/lib/state/opdshelf` | `/state/opdshelf` |
| `/lib/state/navidrome` | `/state/navidrome` |
| `/lib/state/agent/local` | `/state/agent/local` |
| `/lib/state/agent/feeds` | `/state/agent/feeds` |

The `/lib/state/...` rows cover snapshots taken between the state move and the
service plane: they record the new `/var/lib/state` tree with `/var/lib`
dropped, so `/lib/state/opdshelf` is the same tree as `/state/opdshelf`.

The mapped paths are the service paths above: `/state/immich/postgres` is one
tree inside the `photos` service's `/state/immich`, and `/state/syncthing/config`
one tree inside `files`' `/state/syncthing`. A live path the table does not
name has no row, so it is never mapped.

The retired media state at `/var/lib/state/agent/media` has no restore unit and
no restore path; its live directory is removed only after the gateway proof in
`units/hosts/server/runbook.md` §5.5–§5.6 and §6.1. Surviving backup profiles retain
only their own unit tags, so scheduled retention does not forget snapshots
tagged `unit:agent-media`: §6.1 forgets and prunes every snapshot carrying that
tag—including any without `verified`—from the `ssd`, `hdd` and `r2`
repositories after the proof and verifies none remain, and no restore procedure
restores them into a runtime.

Before 2026-11-30 a snapshot recorded `<mountpoint>/.zfs/snapshot/<backend>`.
The reader strips that suffix to the mountpoint and applies the same table, so
the content lands at the stable path. A host path the table does not name --
cache, for example -- drops the whole snapshot, so a service with no mappable
snapshot is absent rather than exposing host paths or a second copy of its
data.

The view being symlinks that resolve outside the served volume root is
load-bearing, and it is measured against the shipped copyparty (v1.20.26): a
volume whose only entry is such a symlink lists, serves, answers `206` on
`Range`, answers `207` on `PROPFIND Depth: 1`, answers `206` on a DAV `GET` with a
range, and includes the linked files in a folder zip. The signed recovery image
build re-proves the listing, the `206`, the `207`, the folder zip and the
zero-write property against the packaged copyparty in
`units/recovery/image/Containerfile`, over a scratch volume whose only entry is
a symlink outside it; `python3 -m homelab.edge.check` holds the step's flags and
the `units/hosts/edge/tests/` pytest suite holds the checker to mutations, so a
version that stopped following the symlinks fails the build rather than serving
empty folders.

## The file server

`copyparty` is installed in the signed recovery image and run by
`units/recovery/image/entrypoint.py` in the same container as the reader, as the
same uid `1000` that mounted the view. A non-root FUSE mount is visible only to
its mounting user, so sharing one container namespace avoids `allow_other` and
the bootc-frozen `/etc/fuse.conf`. One container, one command line, no config
file:

```sh
/usr/bin/copyparty -i 127.0.0.1 -p 3923 --http-only --no-bauth --no-robots \
  --no-thumb --no-html --no-readme --no-logues --no-del --no-mv --unpost 0 \
  --hist /var/lib/copyparty/hist -v /run/recovery/view::r
```

Each flag has one job:

- `-v /run/recovery/view::r` is the whole authorisation. No `w`, `m`, `d` or `a`
  is granted and no account exists to grant them, so uploads, moves, deletes and
  admin are denied by permission rather than by a check.
- `--http-only` because TLS ends at Caddy; the plaintext loopback socket also
  keeps large files on copyparty's zero-copy `sendfile` path.
- `--no-bauth` stops copyparty reading the `Authorization` header Caddy forwards
  as one of its own passwords.
- `--no-thumb`, no `-e2*` indexer and `--hist` outside the view are what keep the
  server from writing into the FUSE mount.
- `--no-html` serves `text/html` as `text/plain` with `nosniff`: the corpus holds
  the family's own HTML, and rendered inline and same-origin it could run script
  against every other file the login reaches.
- `--no-readme`/`--no-logues` keep files from the corpus out of the rendered
  page; `--no-robots`, `--unpost 0`, `--no-del` and `--no-mv` restate the
  read-only volume where the next editor of the line looks for it.

The Quadlet keeps the container read-only, mounts only the cache, copyparty
state and public ciphertext blob, and places the decrypted view in a `/run`
tmpfs. It has no volume root until the first unlock: the view directory is
created while unlocking and removed again by `/lock`, so the root answers `404`
until someone logs in.

## What resumes, and what does not

| Transfer | Resumes | Why |
| --- | --- | --- |
| one file, from the browser or a plain `GET` | yes, by `Range` | copyparty answers a byte range with `206`, so an interrupted download continues |
| a tree, over WebDAV | yes, per file | the client re-requests the file it was on; no archive is built |
| one folder, downloaded as a zip | **no** | the archive is one stream from the first byte, so a dropped 30 GB zip restarts from zero |

That last row is the only place the design asks the family to change behaviour:
for anything large, download the files or use WebDAV rather than the folder
button. A resumable archive needs nginx `mod_zip` or an equivalent source build,
which is not worth a second server on this box.

## One container namespace

The reader and copyparty run as two processes in the single `recovery.container`
namespace, both as uid 1000. A non-root FUSE mount is visible only to the
mounting user inside that namespace, so the file server sees the view's symlinks
and their targets without `allow_other` or `/etc/fuse.conf`. The container is
read-only, has no host mount namespace, and mounts only the declared cache,
copyparty state, public ciphertext content resource and a `/run` tmpfs.
`/dev/fuse` and `CAP_SYS_ADMIN` let `fusermount3` mount inside the container;
`NoNewPrivileges` is absent because `fusermount3` is setuid. `umask 0077` and
`LimitCORE=0` keep a crash from writing the decrypted plaintext or R2 token.

## Safety at rest, and how to check it

| What | Holds | Check |
| --- | --- | --- |
| the image | no blob, no plaintext, no password; the public ciphertext is a read-only content resource | `python3 -m homelab.edge.check` asserts the component blob has exactly the ciphertext fields |
| the decrypted tree | only the FUSE mount under `/run` (tmpfs); gone at reboot | `findmnt /run/recovery/mnt`; `sudo ls /run/recovery/view` |
| restic's cache | `/var/cache/recovery`: encrypted pack and index copies of the repository, measured | `sudo ls -R /var/cache/recovery` |
| the file server's state | `/var/lib/copyparty`: four random salt files under `.config` on first start and `hist/<volume>/owner.txt`; no corpus data | `sudo find /var/lib/copyparty -type f` |
| the reader's journal | method, status, size and client IP per request; no URI and no filename (measured) | `journalctl -u recovery.service -n 20` |
| the view | symlinks out of the served volume, never a writable path in it | `sudo podman exec recovery find /run/recovery/view -maxdepth 3 -type l` |

The salts are not derived from the corpus, and copyparty writes nothing into the
mount: measured against 1.20.26, the volume gains no file and the only write is
`hist/<volume>/owner.txt` under `/var/lib/copyparty`.

While unlocked, the reader holds the blob's plaintext (restic password, R2 key
pair) in memory and restic holds the repository's decrypted objects there for as
long as it serves them. That is the price of serving the corpus at all; both end
with `/lock`, a reader restart or a reboot.

## Deploy, verify, rollback

Two channels move the pieces. The signed recovery/copyparty image and the edge
bootc image move through the publish workflow and the daily image update
(03:30): the deployment tracks the published `edge:latest` tag, so the timer
runs `bootc upgrade --apply --soft-reboot=auto`, which stages what the tag names
and restarts into it only when the run staged something, in userspace when the
deployment allows it. The gateway component — `Caddyfile`, the site,
`caddy-apply.sh`, `caddy.container`, `recovery.container` and the recovery
secret content resource — is native Materia state in `units/materia/state/components/gateway/`;
`gateway-update.service` syncs it at boot and `gateway-update.timer` at 04:30,
and greenboot waits for `first-sync.complete`. A route, site or unit change is a
merge and a Materia sync, not an image rebuild.

```sh
sudo systemctl start image-update.service   # one image window, now
journalctl -u image-update.service -n 50 --no-pager
sudo systemctl start gateway-update.service # one Materia sync, now
journalctl -b -u gateway-update.service --no-pager -n 50
sudo bootc status
sudo bootc rollback --apply                              # back to the previous deployment
```

Verify the reader, cheapest first:

```sh
curl -sI https://recovery.sammohr.dev | head -3
# HTTP/2 401, WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"

systemctl status recovery.service
journalctl -b -u recovery.service -n 30 --no-pager

sudo podman exec recovery findmnt /run/recovery/mnt  # the restic FUSE mount, in-container
sudo podman exec recovery ls /run/recovery/view      # /raw, /state, ... one per service path
sudo podman exec recovery ls /run/recovery/view/raw | head
```

`401` unauthenticated is "the gate works", not a failure: the edge's greenboot
check reports the name as an advisory probe (it never fails the boot), and
`homelab.tooling.cli verify-fleet` asserts it with the Basic challenge from outside. A
`502` here is the reader or the file server, not the network; a `200` before
anyone logged in is the gate missing.

## Rotation

The blob is produced by one program, `python3 -m homelab.recovery.blob` from the
repository root with the central vault
`units/materia/state/secrets/vault.yml` present: it prompts for the family
password (twice), reads `hosts.server.restic.password` and
`recovery.cloudflare.r2_access_keys.restic_backup_ro.access_key_id` /
`secret_access_key` through `sops`, and writes
`units/materia/state/components/gateway/recovery.secret.json`. It refuses a weak
password and never writes the password or the plaintext anywhere.

Run it from the repository root with the workspace synced (`cryptography` is the
`homelab-recovery` runtime dependency and `zxcvbn` is in the workspace dev group;
`sops` must be on `PATH` because those vault keys are read through it):

```sh
uv run --locked --all-packages python -m homelab.recovery.blob   # prompts twice, writes the blob
git add units/materia/state/components/gateway/recovery.secret.json
git commit -m 'chore(edge): rotate the recovery blob'
# publish the edge, then let the 03:30 window switch, or start it now
```

`--password-file` is the tests' path and never an operator's: it exists so the
suite can seal a blob without a terminal, and a password written to a file is a
password on a disk.

Because the blob is a Materia content resource, the emergency path is replacing
the component resource and restarting the container, with no image rebuild:

```sh
# from the machine that generated it: there is no checkout on the edge, and the
# installed blob is the component content resource, replaced here for an
# immediate rotation until the next Materia sync carries the committed copy
scp units/materia/state/components/gateway/recovery.secret.json smoresnet:/tmp/recovery.secret.json
ssh smoresnet 'sudo install -m 0644 /tmp/recovery.secret.json \
  /var/lib/materia/components/gateway/recovery.secret.json \
  && rm -f /tmp/recovery.secret.json \
  && sudo systemctl restart recovery.service'
```

Rotating the family password, the restic password or the R2 read-only token all
mean regenerating the same blob: the plaintext seals all three, and one blob is
the whole of the reader's credentials. There is no second place to change, which
is why a single shared password is accountable here.

## Accepted residuals

- **A folder zip cannot resume.** It is one stream, so a dropped 30 GB archive
  restarts from zero. Files resume individually by `Range`, and WebDAV clients
  resume per file, which is the documented answer.
- **A prune racing a download can remove objects the mounted snapshot still
  references**, because the reader is read-only and uses `--no-lock`. A failed
  download is retried, or the site is unlocked again. Pause forget/prune during a
  long session.
- **No WAF.** Unauthenticated requests can spend scrypt CPU; per-IP throttling and
  one KDF slot bound it, and a distributed flood is accepted for a family site.
- **One shared password, and revocation is rotating the blob.** No per-person
  account, no audit trail.
- **A single `restic mount` is a single point of failure.** The unit restarts and
  the next authenticated request unlocks again; the edge has 4 GB and the mount
  measured 391 MiB after browsing the photos tree. A reader that will not start
  at all answers `502`, which the edge's greenboot check reports as an advisory
  line rather than rolling the deployment back; the failure is caught by
  `homelab.tooling.cli verify-fleet` and the drill below, not by the boot verdict.

## The drill: smortress powered off

Run it after a rotation and as the drill that keeps the kit's reader rows honest.
It is the whole point of the design, so it is done with the server actually off:

```sh
ssh smortress 'sudo systemctl poweroff'
curl -sI https://recovery.sammohr.dev | head -3     # 401 + the Basic challenge
```

Then, from a machine that is not smortress, in a browser:

1. Open `https://recovery.sammohr.dev`, enter `sam@sammohr.dev` and the family
   password. The first page is the complete tree: every service at its own path
   under `/raw`, and each service's state under `/state`.
2. Download one file from a large raw tree, cancel it halfway, start it again and
   confirm it resumes rather than restarts.
3. Download one folder and confirm the archive contains its files.
4. Mount the site over WebDAV (Cyberduck or a file manager) and copy one file.
5. Record the date in `docs/recovery-kit.md`; the drill is what makes the kit
   rows real.

Power smortress back on, then drop the mount and confirm the gate is closed
again:

```sh
curl -sI https://recovery.sammohr.dev    # still 401: the edge never needed smortress
curl -sX POST -u 'sam@sammohr.dev' -D - https://recovery.sammohr.dev/lock -o /dev/null
# 303 Location: /, and the next request is 401 again
```

## Where the pieces live

| Path | What it is |
| --- | --- |
| `units/recovery/` | the `homelab.recovery` package (`src/homelab/recovery/`): blob, core, snapshots, HTTP surface, tests |
| `units/materia/state/components/gateway/recovery.secret.json` | the public ciphertext blob content resource |
| `units/materia/state/components/gateway/recovery.container` | the reader and copyparty Quadlet |
| `units/recovery/image/Containerfile` and `entrypoint.py` | the signed recovery/copyparty image |
| `units/materia/state/components/gateway/Caddyfile` | the name's route: gate, `/lock`, file server, in the gateway component |
| `units/hosts/edge/runbook.md` | the operator's steps on the box: verify, `/lock`, the greenboot verdict |
| `homelab.tooling.cli verify-fleet` | the outside-in probe: the name answers `401` with the challenge |

The R2 credential is read-only and cannot delete offsite data. That denial is
the control that makes an internet-facing reader with one shared login
acceptable; if it ever weakens, re-add a Cloudflare Access application as a
reviewed change, never as a dashboard edit.

## Tests

```sh
uv run --locked --all-packages pytest units/recovery/tests
```
