# recovery

The offline recovery reader carried by the edge's `recovery` container: the
encrypted secrets blob format, the core reader, snapshot path mapping and the
loopback HTTP service.

The package is installed as `homelab.recovery`; `cryptography` is the runtime
dependency and `zxcvbn` is a dev/operator dependency for generating a blob. The
unsigned runtime image `units/recovery/image/Containerfile` carries the reader,
restic, FUSE, bzip2 and copyparty in one container namespace.

## The reader on the edge

`recovery.sammohr.dev` serves the latest backed-up files themselves: one shared
login, a browsable tree, resumable per-file downloads, one-click folder
archives, and WebDAV for desktop clients. It runs on the public edge VPS beside
Caddy over a read-only R2 credential, so it answers with smortress powered off.
What runs is one container holding both loopback programs, one public ciphertext
blob delivered as a read-only Materia content resource, and the gateway
component that mounts them.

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

`units/materia/state/components/gateway/Caddyfile` serves the name from loopback
and nothing else on it:

- `forward_auth 127.0.0.1:9898` with `uri /auth` on every request, so a browser
  that bookmarks a deep path still meets the login.
- `handle /lock` to the reader; it is the only endpoint on the name that is not
  content.
- `handle` to `127.0.0.1:3923` with `header_up -Authorization`: the family
  password stops at the gate and the file server has no accounts to use it.
- `X-Robots-Tag: noindex` and `Cache-Control: private, no-store` on every
  response.

Caddy runs from the upstream Caddy image with the component config/site mounted
read-only; the route adds no environment variable and no tailnet hop.

## The login

HTTP Basic with a fixed username, `sam@sammohr.dev`, and one family password.
Stock Caddy refuses an empty username, so the username is fixed rather than
asked for; there is no per-person account, MFA or audit trail. The login is the
whole boundary: what sits behind it is a read-only tree.

The password is never stored. The reader decrypts
`units/materia/state/components/gateway/recovery.secret.json` (public ciphertext,
a native Materia content resource mounted read-only at
`/etc/homelab/recovery.secret`) with it and accepts the request only if
AES-256-GCM authenticates. The component mounts that resource into the recovery
container; no blob is image content.

- Key derivation: scrypt, `N=2^17`, `r=8`, `p=1` -- about 128 MiB and roughly a
  second of work per attempt, which makes guessing a public blob expensive.
- Cipher: AES-256-GCM over one JSON object (repository URI, R2 endpoint and
  read-only key pair, restic password, username). The KDF header, salt included,
  is authenticated as additional data.
- One KDF slot: one derivation at a time bounds memory and CPU an unauthenticated
  request can spend. After a successful derivation the SHA-256 of the
  `Authorization` header is cached until `/lock`, a restart or reboot.
- Throttle per client IP: 5 attempts a minute and 30 an hour, counted on failed
  derivations only. A throttled request is `403` (with `Retry-After: 60`) rather
  than `429`, because only `401` makes a browser show the login prompt.

Unlock is single-flight and starts on the first valid request: the reader writes
the restic password to `/run/recovery/restic-password` (0600, tmpfs), runs
`restic mount --no-lock --tag verified -o s3.connections=20 /run/recovery/mnt`,
waits for the mount with a bound, links the view, and only then answers `200`.
Unlock lasts until the service restarts, the box reboots, or an authenticated
`POST /lock`. `/lock` drops the mount, deletes the password file, clears cached
credentials and redirects to `/`. It is a reset, not a revocation: a browser
that still holds the password can unlock again. Revocation is rotating the blob;
there is no idle re-lock.

The reader answers three routes and nothing else: `GET /health`, `GET /auth`
(`401` with `WWW-Authenticate: Basic realm="Smores recovery"`, `403` when
throttled, `503` when the mount cannot be used, `200` once unlocked) and
`POST /lock`. Content is copyparty's; the reader never serves a file.

## The view

Every service has one path. A snapshot records the service's raw trees at
`/raw/<group>` and its service state at `/state/<path>`, the stable names
`units/boot-helper/src/homelab/boot_helper/storage.py` declares. The friendly
view is that namespace with no translation, so services' snapshots union without
a collision. What a raw tree may contain is `docs/datasets.md`.

| service | snapshot paths | live paths |
| --- | --- | --- |
| `files` | `/raw/files`, `/state/syncthing` | `/var/srv/files`, `/var/lib/state/syncthing` |
| `photos` | `/raw/photos`, `/state/immich` | `/var/srv/photos`, `/var/lib/state/immich` |
| `books` | `/raw/books`, `/state/opdshelf` | `/var/srv/books`, `/var/lib/state/opdshelf` |
| `beszel` | `/state/beszel` | `/var/lib/state/beszel` |
| `music` | `/raw/music`, `/state/navidrome` | `/var/srv/music`, `/var/lib/state/navidrome` |
| `wallpapers` | `/raw/wallpapers` | `/var/srv/wallpapers` |
| `github` | `/raw/github` | `/var/srv/github` |
| `feeds` | `/raw/email`, `/raw/calendar`, `/raw/finance`, `/raw/history`, `/raw/sdlc`, `/state/collectors` | `/var/srv/email`, `/var/srv/calendar`, `/var/srv/finance`, `/var/srv/history`, `/var/srv/sdlc`, `/var/lib/state/collectors` |
| `agent-local` | `/state/agent/local` | `/var/lib/state/agent/local` |
| `agent-coding` | `/state/agent/coding` | `/var/lib/state/agent/coding` |
| `zot` | `/state/zot` | `/var/lib/state/zot` |

For each service the reader takes the newest snapshot tagged `unit:<service>`
and `verified` off the one repository-wide mount and symlinks every snapshot
path to `/run/recovery/view/... -> /run/recovery/mnt/ids/<short_id>/...`.
Intermediate directories are real and mode 0700 because `/state` is shared by
services whose snapshots differ; only the leaves are symlinks. Any snapshot path
outside the `/raw` or `/state` namespace is dropped with the whole snapshot, so
a service never appears with a partial view and no host path or legacy stage path
is linked or translated.

The view being symlinks that resolve outside the served volume root is
load-bearing and measured against the shipped copyparty (v1.20.26): a volume
whose only entry is such a symlink lists, serves, answers `206` on `Range`,
`207` on `PROPFIND Depth: 1`, `206` on a DAV `GET` with a range, and includes
the linked files in a folder zip. The unsigned recovery image build re-proves
the listing, `206`, `207`, folder zip and zero-write property against the
packaged copyparty in `units/recovery/image/Containerfile`; `caddy-apply`
checks the Caddy routes and `units/hosts/edge/tests/` holds the checker to
mutations.

## The file server

`copyparty` is installed in the recovery image and run by
`units/recovery/image/entrypoint.py` in the same container as the reader, as
uid `1000`:

```sh
/usr/bin/copyparty -i 127.0.0.1 -p 3923 --http-only --no-bauth --no-robots \
  --no-thumb --no-html --no-readme --no-logues --no-del --no-mv --unpost 0 \
  --hist /var/lib/copyparty/hist -v /run/recovery/view::r
```

- `-v ...::r` grants read only; no `w`, `m`, `d` or `a`, and no account exists.
- `--http-only` keeps TLS at Caddy; `--no-bauth` stops copyparty reading the
  forwarded `Authorization` header.
- `--no-thumb`, no indexer and `--hist` outside the view keep the server from
  writing into the FUSE mount.
- `--no-html` serves `text/html` as `text/plain` with `nosniff`;
  `--no-readme`/`--no-logues` keep corpus files out of the page; `--no-robots`,
  `--unpost 0`, `--no-del` and `--no-mv` restate the read-only volume.

The Quadlet keeps the container read-only, mounts only the cache, copyparty
state and public ciphertext blob, and places the decrypted view in a `/run`
tmpfs. It has no volume root until the first unlock; `/lock` removes it, so the
root answers `404` until someone logs in.

## What resumes, and what does not

| Transfer | Resumes | Why |
| --- | --- | --- |
| one file, browser or plain `GET` | yes, by `Range` | copyparty answers a byte range with `206` |
| a tree, over WebDAV | yes, per file | the client re-requests the file it was on |
| one folder, downloaded as a zip | **no** | the archive is one stream from the first byte |

For anything large, download files or use WebDAV rather than the folder button.

## Safety at rest, and how to check it

| What | Holds | Check |
| --- | --- | --- |
| the image | no blob, no plaintext, no password; public ciphertext is a read-only content resource | `units/hosts/edge/tests/` and the image build assert the ciphertext fields and absence of secrets |
| the decrypted tree | only the FUSE mount under `/run` (tmpfs); gone at reboot | `findmnt /run/recovery/mnt`; `sudo podman exec recovery ls /run/recovery/view` |
| restic's cache | `/var/cache/recovery`: encrypted pack and index copies | `sudo ls -R /var/cache/recovery` |
| the file server's state | `/var/lib/copyparty`: salts under `.config` and `hist/<volume>/owner.txt`; no corpus data | `sudo find /var/lib/copyparty -type f` |
| the reader's journal | method, status, size and client IP per request; no URI or filename | `journalctl -u recovery.service -n 20` |
| the view | symlinks out of the served volume, never a writable path in it | `sudo podman exec recovery find /run/recovery/view -maxdepth 3 -type l` |

While unlocked, the reader holds the blob's plaintext (restic password, R2 key
pair) in memory and restic holds decrypted objects there while it serves them;
both end with `/lock`, a reader restart or a reboot.

## Deploy, verify, rollback

The unsigned recovery image and the edge bootc image move through the publish
workflow and daily image update (03:30): `bootc upgrade --apply
--soft-reboot=auto` stages what the tag names and restarts into it only when the
run staged something. The gateway component -- `Caddyfile`, site,
`caddy-apply.sh`, `caddy.container`, `recovery.container` and
`recovery.secret.json` -- is native Materia state under
`units/materia/state/components/gateway/`; `gateway-update.service` syncs it at
boot and `gateway-update.timer` at 04:30, and greenboot waits for
`/var/lib/materia/first-sync.complete`.

```sh
sudo systemctl start image-update.service   # one image window, now
journalctl -u image-update.service -n 50 --no-pager
sudo systemctl restart gateway-update.service # one Materia sync, now
journalctl -b -u gateway-update.service --no-pager -n 50
sudo bootc status
sudo bootc rollback --apply                 # back to the previous deployment
```

Verify the reader, cheapest first:

```sh
curl -sI https://recovery.sammohr.dev | head -3
# HTTP/2 401, WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"
systemctl status recovery.service
journalctl -b -u recovery.service -n 30 --no-pager
sudo podman exec recovery findmnt /run/recovery/mnt
sudo podman exec recovery ls /run/recovery/view
sudo podman exec recovery ls /run/recovery/view/raw | head
```

`401` unauthenticated is the gate working; `502` means the reader or file
server, not the network; `200` before login means the gate is missing. The
external probe is `curl -sI https://recovery.sammohr.dev` from any machine.

## Rotation

The blob is produced by `python3 -m homelab.recovery.blob` from the repository
root with the central vault present: it prompts for the family password twice,
reads `hosts.server.restic.password`,
`recovery.cloudflare.r2_access_keys.restic_backup_ro.access_key_id` and
`.secret_access_key` through `sops`, and writes
`units/materia/state/components/gateway/recovery.secret.json`. It refuses a
weak password and never writes the password or plaintext anywhere. Run it with
`uv run --locked --all-packages python -m homelab.recovery.blob`; `sops` must
be on `PATH`. `--password-file` is for tests only.

Because the blob is a Materia content resource, the emergency rotation path is
replacing the component resource and restarting the container:

```sh
scp units/materia/state/components/gateway/recovery.secret.json smoresnet:/tmp/recovery.secret.json
ssh smoresnet 'sudo install -m 0644 /tmp/recovery.secret.json \
  /var/lib/materia/components/gateway/recovery.secret.json \
  && rm -f /tmp/recovery.secret.json \
  && sudo systemctl restart recovery.service'
```

Rotating the family password, restic password or R2 read-only token all mean
regenerating the same blob.

## Accepted residuals

- A folder zip cannot resume; files resume with `Range` and WebDAV clients
  resume per file.
- A prune racing a download can remove objects the mounted snapshot references
  because the reader is read-only and uses `--no-lock`; pause forget/prune
  during a long session.
- No WAF: unauthenticated requests can spend scrypt CPU, bounded by per-IP
  throttling and one KDF slot.
- One shared password and no per-person account; revocation is rotating the blob.
- A single `restic mount` is a single point of failure; the unit restarts and
  the next authenticated request unlocks again.

## The drill: smortress powered off

Run after a rotation and as the drill that keeps the kit's reader rows honest:

```sh
ssh smortress 'sudo systemctl poweroff'
curl -sI https://recovery.sammohr.dev | head -3     # 401 + the Basic challenge
```

From another machine in a browser: open `https://recovery.sammohr.dev`, enter
`sam@sammohr.dev` and the family password; confirm the first page is the
complete tree; download one file from a large raw tree, cancel halfway and
resume it; download one folder and confirm its archive; mount the site over
WebDAV and copy one file; record the date in `docs/recovery-kit.md`. Power
smortress back on and confirm the gate still answers `401`, then lock:

```sh
curl -sI https://recovery.sammohr.dev
curl -sX POST -u 'sam@sammohr.dev' -D - https://recovery.sammohr.dev/lock -o /dev/null
# 303 Location: /, and the next request is 401 again
```

## Where the pieces live

| Path | What it is |
| --- | --- |
| `units/recovery/` | `homelab.recovery` package (`src/homelab/recovery/`): blob, core, snapshots, HTTP surface, tests |
| `units/materia/state/components/gateway/recovery.secret.json` | public ciphertext blob content resource |
| `units/materia/state/components/gateway/recovery.container` | reader and copyparty Quadlet |
| `units/recovery/image/Containerfile` and `entrypoint.py` | recovery/copyparty image |
| `units/materia/state/components/gateway/Caddyfile` | gate, `/lock`, file server route |
| `units/hosts/edge/runbook.md` | operator steps on the box: verify, `/lock`, greenboot verdict |

The R2 credential is read-only and cannot delete offsite data. If that ever
weakens, re-add a Cloudflare Access application as a reviewed change, never as a
dashboard edit.

## Tests

```sh
uv run --locked --all-packages pytest units/recovery/tests
```
