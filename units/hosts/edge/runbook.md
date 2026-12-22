# Edge runbook

The steps for the public VPS (`smoresnet`): render its Ignition, install it from the
live ISO, bootstrap the values only a person can supply, and release a build. It
runs the repository's own signed image and terminates TLS for `sammohr.dev`,
`bootstrap`, `mta-sts`, `photos`, `opds`, `cache`, `recovery`, `resume` and
`keyboards`.

**There are no provider snapshots and no API**: a rebuild from the live ISO is the
only way back, so anything stateful that the image and `edge-bootstrap` do not
recreate must be a recovery-kit item or must not exist.

## Checks from a checkout

Run the edge unit suite and the static checker from the repository root:

```sh
uv run --locked --all-packages pytest units/hosts/edge/tests
uv run --locked --all-packages python -m homelab.edge.check
# CI's system Python runs the stdlib-only checker without uv:
PYTHONPATH=units/hosts/edge/src:units/platform/src:units/boot-helper/src:units/tooling/src python3 -m homelab.edge.check
```

Pass `--root DIR` to check a shipped rootfs and `--no-lint` to skip the optional
`bootc container lint` row.

## Render and commit the edge Ignition

Regenerate the document whenever its inputs change, and never with a placeholder:
the renderer refuses a missing or malformed reference, `--synthetic` and `--stock`.
The reference it renders is the published tag, `.../edge:latest`, because the
deployment tracks that tag from the first boot on.

```sh
gh workflow run publish.yml
gh run watch "$(gh run list --workflow publish.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
read -r EDGE_REF                     # paste the `pin: ` line: .../edge:latest
export EDGE_REF
uv run --locked --all-packages homelab-tooling render-ignition --no-account --check          # prints: butane accepted
uv run --locked --all-packages homelab-tooling render-ignition --no-account                  # writes units/hosts/edge/state/ignition/edge.json, 0644
jq -r '.passwd.users[] | has("passwordHash")' units/hosts/edge/state/ignition/edge.json   # expect: false
jq -r '.storage.files[].path' units/hosts/edge/state/ignition/edge.json         # exactly four public paths
grep -c 'homelab/edge:latest' units/hosts/edge/state/ignition/edge.json   # expect: 2, both autorebase units
sha512sum units/hosts/edge/state/ignition/edge.json
git add units/hosts/edge/state/ignition/edge.json && git commit -m 'chore(edge): name the published edge tag in Ignition'
```

**Never edit the committed JSON by hand**: a change belongs in `units/hosts/edge/state/ignition/edge.bu`,
then a re-render, so the file and its hash cannot disagree with the template.

## Install the edge from the live ISO

On the console: pick the BIOS/GRUB disk (`/dev/vda`), and give dracut the static
address as kernel arguments. The install reads the committed file from `main` and
the hash of that same file.

```sh
hash="sha512-$(sha512sum units/hosts/edge/state/ignition/edge.json | cut -d' ' -f1)"
url="https://raw.githubusercontent.com/smores56/homelab/$(git rev-parse main)/units/hosts/edge/state/ignition/edge.json"
sudo coreos-installer install /dev/vda \
  --ignition-url "$url" --ignition-hash "$hash" \
  --append-karg ip=192.236.188.99::192.236.188.65:255.255.255.192:smoresnet:eth0:none \
  --append-karg nameserver=8.8.8.8 --append-karg net.ifnames=0
```

After the install and before the bootstrap, prove every tmpfiles path the units name
exists. One missing `ReadWritePaths` target is a unit that dies in namespace setup
with `226/NAMESPACE`:

```sh
systemd-tmpfiles --cat-config | grep -E '/(var/lib/(caddy|homelab|copyparty)|var/cache/recovery)'
```

**A reinstall destroys the node identity**: mint a fresh single-use preauthorized
`tag:vps` key in the Tailscale console, and without the admin login and its 2FA
recovery codes the box never rejoins.

## Bootstrap the fresh edge

`homelab.tooling.cli edge-bootstrap` runs on the box as root, refuses a bad value before it
writes anything, and is idempotent. Have the values at hand before it: the
preauthorized `tag:vps` auth key, the `SMORTRESS_FQDN` and the ACME address, plus
Caddy's data directory from the recovery kit. The edge keeps the host key sshd made on the box, so a reinstall
presents a new one.

The first session is the only one on the public side: sshd accepts the key from the
Ignition document and nothing else, and firewalld publishes 22 until
`tailscale-up.service` has joined the tailnet.

```sh
# The CLI is stdlib-only; copy the helper and tooling packages to the fresh
# box because there is no checkout on the live ISO yet.
scp -r units/boot-helper/src root@192.236.188.99:/root/boot-helper-src     # the box's address
scp -r units/tooling/src root@192.236.188.99:/root/tooling-src
scp <kit>/ssh_host_ed25519_key <kit>/ssh_host_ed25519_key.pub \
  root@192.236.188.99:/root/kit/
ssh root@192.236.188.99
PYTHONPATH=/root/boot-helper-src:/root/tooling-src SMORTRESS_FQDN=smortress.stonecat-jazz.ts.net EDGE_ACME_EMAIL=you@example.com \
  python3 -m homelab.tooling.cli edge-bootstrap <<'EOF'
TS_AUTHKEY=tskey-auth-…
EOF
```

**The key is on stdin and never in argv**: an argument is in
`/proc/<pid>/cmdline` for every user on the box and in the shell's history, and a
here-document is in neither. `TS_AUTHKEY` is the preauthorized `tag:vps` key, typed
once; the box keeps it root-only at `/etc/homelab/tailscale-authkey`, and the join
unit re-runs on every boot until the node has enrolled.

**Stage the age identity before the first Materia sync**: the controller's SOPS
attribute lookup decrypts the central vault, so stage the unwrapped
`AGE-SECRET-KEY-PQ-…` machine identity from the recovery kit root-only and start
the controller if its first boot run already failed:

```sh
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo systemctl start gateway-update.service
```

The central vault is encrypted to the shared machine recipient, so this identity
can decrypt the whole vault.

**A fresh or reinstalled edge boots degraded until Materia's first remote sync**:
its Caddyfile, static site, `caddy-apply` program, Caddy and recovery Quadlets
and the public ciphertext blob are Materia component state, so before the
controller syncs them there are no routes and no recovery container. `gateway-update.service` runs at boot
with the published repository over HTTPS and writes
`/var/lib/materia/first-sync.complete` only after a successful sync;
`greenboot-healthcheck.service` is ordered after the controller and waits for
that marker before probing the routes and services. A failed sync pages through
`OnFailure=deploy-page@%n.service`, and `gateway-update.timer` retries at 04:30.
The image ships **no edge layer and no baseline DDI**: the shared
`sysext-support` module gives the edge the trust anchor, signed drop-in, updater
timer/service and first-boot template with an empty layer configuration, so the
unit is a harmless no-op until layers exist. The first boot does not require a
complete offline edge runtime.

**A popped edge yields no corpus access until the sync lands**: the reader and
file server run from the signed recovery/copyparty image pulled by its Quadlet,
Caddy runs from the upstream image, and the gateway component carries both
Quadlets and the public ciphertext content resource. A rebuild restores them
after the first sync with no operator step beyond staging the age identity
(`units/recovery/README.md`).

**Keys on a fresh edge arrive through Ignition; changes on a running edge are
installed by hand.** `units/hosts/edge/state/ignition/edge.bu` lists both
root authorized-key sources in `ssh_authorized_keys_local`: the operator key
(`units/platform/state/ssh/authorized-keys.d/smores`) and the shared Warpgate
client public key (`units/platform/state/ssh/authorized-keys.d/warpgate`). The
rendered public `units/hosts/edge/state/ignition/edge.json` carries both lines
in root's `sshAuthorizedKeys`, carries no secret or private key, and the image's
`05-edge-hardening.conf` keeps root login key-only (`PermitRootLogin
prohibit-password`, `PasswordAuthentication no`, `PermitEmptyPasswords no`) so
the public path closes to SSH once the tailnet join completes.

The Ignition document is read at first boot only, so it covers a fresh install
and nothing re-reads it afterwards. To add the shared Warpgate public key to an
already-running box over the tailnet, in the same reviewed change that lands
`units/platform/state/ssh/authorized-keys.d/warpgate`, install that public line
into both paths sshd reads (`/root/.ssh/authorized_keys` and
`/root/.ssh/authorized_keys.d/ignition`), preserving the existing operator key,
then open and verify a new root session before closing the old one. This never
writes a private key and is safe to re-run because it skips an existing line:

```sh
warpgate_key=$(cat units/platform/state/ssh/authorized-keys.d/warpgate)
ssh root@smoresnet.stonecat-jazz.ts.net "install -d -m 0700 /root/.ssh /root/.ssh/authorized_keys.d; for f in /root/.ssh/authorized_keys /root/.ssh/authorized_keys.d/ignition; do touch \"\$f\"; grep -qxF '$warpgate_key' \"\$f\" || printf '%s\n' '$warpgate_key' >> \"\$f\"; done"
ssh root@smoresnet.stonecat-jazz.ts.net true
```

**Rotating keys, both operator and Warpgate:** add the new public line to both
`/root/.ssh/authorized_keys` and `/root/.ssh/authorized_keys.d/ignition` over
the tailnet, open and verify a new root session, and only then remove the old
line from both paths. For the operator key, update
`units/platform/state/ssh/authorized-keys.d/smores` and the rendered Ignition in
the same reviewed change. For the Warpgate client key (a fresh bootstrap or
rebuilt Warpgate state generates a new `client-ed25519`), read the new public
line, recommit `units/platform/state/ssh/authorized-keys.d/warpgate`, and
redeploy the smortress image, edge Ignition/live keys and laptop image before
any grants; then install the new Warpgate line into both edge paths, verify the
Warpgate target connection and a new root session, remove the old line, and
re-seed or replace the edge's `known-host` entry in Warpgate as needed. The
private half stays only in Warpgate's encrypted database.

**Host-tag direct reach residual:** the coding sandbox shares `tag:smortress`,
and the tailnet policy grants `tag:smortress -> tag:vps:22` for the Warpgate
edge target. The sandbox can therefore TCP-connect to the edge's port 22
directly, but the edge accepts only Warpgate's single `client-ed25519` key and
the sandbox holds no target key: a direct
`ssh -o BatchMode=yes root@smoresnet.stonecat-jazz.ts.net` from the sandbox
fails authentication. The edge stays public TLS with tailnet-only, root-key-only
sshd; the public firewall zone still carries no `ssh` service, and `tag:vps`,
`tag:probe` and `tag:untrusted` gain no host port.

**Operating the edge target after rollout.** Grants, revokes, status and
known-host changes are controlled on smortress through the owner-only
password+TOTP Warpgate admin UI (`https://access.stonecat-jazz.ts.net/@warpgate/admin`)
or the root-only `warpgate-access.sh` wrapper invoked over `ssh -A smortress`
plus `sudo` (YubiKey touch preferred via `pam_rssh`; password and 30-minute
cached sudo ticket fallback documented). The role is `smoresnet-root`; one
grant is a time window allowing multiple sessions and reconnects, with no hard
TTL maximum, and expiry/revoke close only the proxied session—root persistence
on the edge is not undone. See `units/hosts/server/runbook.md` §5.30–§5.39 for
the exact commands, digest pin, backup/restore and upgrade procedures. Pre-seed
the edge host key with
`sudo /var/lib/materia/scripts/warpgate-access.sh known-host smoresnet.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY`
after verifying it against the edge's `/etc/ssh/ssh_host_ed25519_key.pub` or a
verified `ssh-keyscan`; `AutoReject` refuses an unknown key. On an edge
reinstall or host-key rotation, delete the old known-host entry in the admin UI
(or admin API), add the verified new line, and retry; never switch
verification to `prompt` or `ignore`. A fresh Warpgate bootstrap also generates
a new `client-ed25519` key, so replace `units/platform/state/ssh/authorized-keys.d/warpgate`,
redeploy the edge image/Ignition and live keys per the rotation procedure
above, and re-seed/replace the target host-key entry before grants.

Accepted edge residuals and responses: public TLS web routes remain public
while sshd is tailnet-only with no public `ssh` service; the sandbox’s shared
`tag:smortress` gives direct TCP 22 reach but no target key, so negative
direct-auth proof is required; root on smortress can read Warpgate’s DB,
encryption key, admin token and stored target keys (smortress collapse/cross-
target TTL bypass); expiry and revoke do not kill target daemons or undo root
changes; prompt injection is out of scope; a compromised admin or static token
can grant access until revoked/rotated; and the verification is
trusted-but-fallible rather than hostile-root containment.

**Proof status.** The edge rows of the three-target live acceptance matrix are
in `units/hosts/server/runbook.md` §5.39. This checkout records only static
checks and the operator commands; live grant/expiry/revoke, negative
direct-auth, public/host-path refusal and known-host observations must be
timestamped on smoresnet by the operator and are not claimed as run from a
sandbox.

What it refuses, before writing anything: an `SMORTRESS_FQDN` with no tailnet
domain, a missing `EDGE_ACME_EMAIL`, a key that is not `tskey-`-shaped, a secret
carrying whitespace, and `caddy validate` inside the pinned Caddy container on
the values about to be installed.

A re-run converges the derived files and leaves every secret already written alone;
a value for a file that holds a different one is refused, and `--force` is what
rotates it. Then prove the box from a checkout — and if this box's public IPv4 is
not the one committed in `units/tofu/state/terraform.tfvars`, update `edge_ipv4` and apply
**before** the probe, or the probe measures the old box:

```sh
uv run --locked --all-packages homelab-tooling verify-fleet
```

**Issuance needs the public name**: ACME resolves a name before it can validate it,
so while the record is proxied or points elsewhere the order fails and Caddy keeps
retrying. A new box or an `edge_ipv4` change is followed by a wait, not a config
edit. A 502 on `recovery` while `photos` works is the reader or the file server
on this box, never the tailnet: the reader and file server run in the one
`recovery.service` Quadlet container, and `systemctl status recovery.service`
or `sudo podman logs recovery` names which process stopped.

**10 TB/month is a null-route, not a throttle**: over the allowance RackNerd
suspends the service, which takes both public names down while every tailnet route
stays up — the same allowance is why this box advertises no exit node.

## The personal site on the apex

`sammohr.dev` is the personal site, and its bytes are Materia edge component
content: `units/materia/state/components/gateway/site/` holds the site assets, Materia
installs it under `/var/lib/materia/components/gateway/site/`, and the
component's Caddyfile apex block serves that directory with `file_server` and
the CSP, Referrer-Policy and X-Content-Type-Options headers the retired
personal-site image carried. There is no Service, no upstream and no runtime
config: changing the site is an edit to
`units/materia/state/components/gateway/site/` and a merge; the next
`gateway-update.service` run restarts `caddy-apply.service` through the
component's `RestartedBy` trigger, with no image rebuild and no reboot.

Two names are redirects rather than content: `resume.sammohr.dev` answers `302`
to the PDF on the resume repository's latest release, and
`keyboards.sammohr.dev` answers `301` to the keyboards repository. Both carry
`X-Robots-Tag noindex`.

The apex currently resolves at Cloudflare; ACME still needs the name to point at
this box before it can issue the certificate, exactly as for every other public
name. Prove the three names from a checkout:

```sh
curl -fsS https://sammohr.dev/ | head
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' https://resume.sammohr.dev/
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' https://keyboards.sammohr.dev/
```

## The recovery reader on this box

`recovery.sammohr.dev` is served entirely from this host (SDLC #1134): Caddy
terminates TLS, asks the reader about every request, sends `/lock` to the reader,
and proxies the rest to the file server. Nothing on this name crosses the tailnet,
so a family member reads the R2 backups with smortress powered off. The whole
design, including why the pieces are shaped this way, is
`units/recovery/README.md`; this section is the part an operator does at the console.

| Unit | Port | Job |
| --- | --- | --- |
| `recovery.service` | `127.0.0.1:9898` and `127.0.0.1:3923` | `recovery.container`: reader decrypts the blob, unlocks the view and answers `GET /auth`, `GET /health`, `POST /lock`; copyparty lists, streams, archives and speaks WebDAV over `/run/recovery/view`, read-only |

Both processes run as uid/gid `1000` in the single `recovery.container`
namespace, so the non-root FUSE mount is visible to copyparty without
`allow_other` and without the bootc-frozen `/etc/fuse.conf`. The container rootfs
is read-only and mounts only `/var/cache/recovery`, `/var/lib/copyparty`, the
public ciphertext blob read-only at `/etc/homelab/recovery.secret`, and a
`/run/recovery` tmpfs; `/dev/fuse`, `CAP_SYS_ADMIN`, `SecurityLabelDisable=true`
and `LimitCore=0` complete the contract. `Restart=always` and the cached signed
image keep the reader serving when smortress is off, and `python3 -m
homelab.edge.check` refuses a unit that adds a private host mount namespace or
host secrets.

The reader's only credential is the public ciphertext content resource
`/var/lib/materia/components/gateway/recovery.secret.json`, mounted read-only
at `/etc/homelab/recovery.secret`; no image carries a blob and there is no
override path. No file on this box holds the family password: it arrives with
each request and is used to derive the blob's key, and only a hash of the
request header is kept. `/var/cache/recovery` is restic's cache and holds the
repository's encrypted pack and index copies only.

Prove the reader locally before blaming the network:

```sh
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9898/health   # 200
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3923/   # 404 until the first unlock builds the view
curl -sI https://recovery.sammohr.dev | head -3
# HTTP/2 401 and WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"
systemctl status recovery.service
journalctl -b -u recovery.service -n 30 --no-pager
```

After a login, the view exists inside the recovery container and the operator
can read it without a browser:

```sh
sudo podman exec recovery findmnt /run/recovery/mnt   # the restic FUSE mount, in-container
sudo podman exec recovery ls /run/recovery/view       # /raw, /state, ... one per service path
sudo podman exec recovery ls /run/recovery/view/raw | head
```

`/lock` is how the mount is dropped without a reboot -- authenticated, so it is
also a check that the login still works:

```sh
curl -sX POST -u 'sam@sammohr.dev' -D - https://recovery.sammohr.dev/lock -o /dev/null
# 303, Location: /; the next request is 401 and the mount is gone
```

An unlock lasts until reboot, a reader restart or `/lock`: there is no idle
re-lock, because a disaster spans days. The first request after a boot pays the
scrypt and the mount start, so a first page that takes seconds is the reader
working, not hanging.

## Release and deploy the edge

A push to `main` that touches the image's inputs builds, signs and publishes the
edge, and stops there: the box with the least rollback is deployed by a dispatch and
never by a merge. Review the digest the publish run printed, then release it:

```sh
gh workflow run publish.yml --repo smores56/homelab --ref main
gh run watch "$(gh run list --workflow publish.yml --limit 1 \
  --json databaseId --jq '.[0].databaseId')"
```

**The box pulls it at 03:30, not at the dispatch.**
`image-update.timer` fires at 03:30 and starts `image-update.service`, whose
whole `ExecStart` is `bootc upgrade --apply --soft-reboot=auto`: the deployment
tracks the published tag (`edge:latest`), so the pull follows it, stages what it
finds, and `--apply` takes the restart only when the run staged something -- a
soft reboot when the new deployment allows one, a full reboot when it does not
(§Soft reboot, below). The image path does not poll a release feed:
`bootc` resolves the published tag when the timer runs. The gateway component
has its own `gateway-update.timer` at 04:30 for its Materia sync (§The Caddy
runtime comes from Materia), separate from the image window. 03:30 is when the
image moves, and greenboot judges that boot.

**The controller reads the native source at `units/materia/state`.** The
image's `gateway-update.service` sets
`MATERIA_SOURCE_SUBPATH=units/materia/state`, keeps
`MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts`, sets
`MATERIA_ATTRIBUTES=sops`, `MATERIA_SOPS__BASE_DIR=secrets`,
`MATERIA_SOPS__VAULTS=vault.yml` and
`SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt`, and mounts
`/var/lib/homelab/age` read-only at `/run/materia-age`. The machine age identity
must be the unwrapped `AGE-SECRET-KEY-…` line staged root-only at
`/var/lib/homelab/age/keys.txt` (`## Bootstrap the fresh edge`). Because
`:stable` is Materia v0.8.3, which
validates `source_subpath` against the cache before it clones, an
`ExecStartPre` in `gateway-update.service` seeds `/var/lib/materia/source` when
`units/materia/state` is missing; the controller pulls that clone on every run.
The image itself is built from the shared `units/python-base` runtime and
workspace venv layer in the selected `boot-helper-runtime` module fragment under `units/platform/state/modules/`. After the rebuilt
image applies, verify the persisted controller checkout at
`/var/lib/materia/source` refreshed and the gateway component synced:

```sh
systemctl cat gateway-update.service | grep MATERIA_SOURCE_SUBPATH  # expect units/materia/state
sudo systemctl start gateway-update.service
sudo journalctl -b -u gateway-update.service --no-pager -n 80
ls -l /var/lib/materia/first-sync.complete
sudo podman run --rm --network=none --security-opt label=disable --volume /var/lib/materia:/var/lib/materia --entrypoint /usr/bin/git ghcr.io/stryan/materia:stable -C /var/lib/materia/source rev-parse HEAD
sudo test -f /var/lib/materia/components/gateway/MANIFEST.toml && echo synced
```

To move the box before its window, start that unit; it is the only lever:

```sh
sudo systemctl start image-update.service
```

`bootc upgrade --check` is the read-only probe: it pulls metadata, changes no
deployment, and answers whether the tag has moved.

```sh
sudo bootc upgrade --check      # "No update available" until the tag moves
systemctl list-timers image-update.timer
journalctl -u image-update.service --no-pager -n 50
sudo bootc status               # the booted image names a tag, not a digest
sudo grub2-editenv /boot/grub2/grubenv list
# boot_success=1, boot_counter=3, no default — the counter at rest
```

A dispatch that published nothing new leaves the same tag in place, so the window
is a no-op: the pull finds the deployment it already runs and stages nothing.
There is no queue, no deferral and no per-request verdict — the boot after the
update is the record, `bootc status` reads it back, and greenboot's verdict is what
makes it permanent.

**The signature is checked on that pull, every time.** bootc pulls through
`/etc/containers/policy.json`, whose default rule is `reject`, so an image the
repository's cosign key did not sign fails the run instead of booting. Nothing
passes a policy flag: the policy is the check.

The edge image renders that policy from the shared contract at build time and
also ships the cosign public key and `registries.d` entry. A box installed before
the image carried them keeps its older Ignition copy in `/etc`; after the first
boot of an image that does, reconcile the default once:

```sh
sudo cmp -s /usr/etc/containers/policy.json /etc/containers/policy.json ||
  sudo install -m 0644 /usr/etc/containers/policy.json /etc/containers/policy.json
```

**An update that fails pages.** The unit carries
`OnFailure=deploy-page@%n.service`, which runs `/usr/libexec/deploy-page`: the
page names the failed unit and carries the tail of its status. The page unit is
rendered into the image from `units/platform/state/systemd/units/deploy-page@.service.in`, the same body
the server runs, with this host's values from `units/platform/state/hosts.d/edge.env`. Its
dead-man URL is the operator's, staged on the box once and read from
`/etc/homelab/notifications.yaml`:

```sh
sudo install -d /etc/homelab
sudo install -d -m 0700 /etc/homelab
sudo sh -c 'umask 077; grep -q "^smoresnet-boot:" /etc/homelab/notifications.yaml ||
  printf "smoresnet-boot: %s\n" "<ping url>" >>/etc/homelab/notifications.yaml'
sudo grep -q '^smoresnet-boot:' /etc/homelab/notifications.yaml && echo staged
```

Without that file the page is a journal line instead of a page, which is the
failure mode to know before trusting the box to shout.

A successful window ends with the restart it asked bootc for, and systemd sends
that restart as `SIGTERM` to `image-update.service`. The unit names the signal
in `SuccessExitStatus=SIGTERM` because `Type=oneshot` is the one service type
systemd does not already read `SIGTERM` as a clean exit for: a staged update that
restarts is `success`, not `failed`, and `OnFailure=` is never requested on that
path. A real failure -- a nonzero exit before staging, `TimeoutStartSec=8000`, or
an abnormal `SIGKILL`/`SIGSEGV` -- still fails the unit and pages exactly once. An
operator's `systemctl stop` or a maintenance reboot during the window sends the
same `SIGTERM`, so it is success and does not page: the operator asked for it,
and the next window retries.

**greenboot owns the boot counter and re-arms it at rest**: the image ships
greenboot and `boot-counter.service` puts its snippet at
`/boot/grub2/custom.cfg` — the hook `grub.cfg` actually reads. On a boot that
passes its healthcheck greenboot unsets `boot_counter` and sets `boot_success=1`;
`boot-counter-arm.service` then puts `boot_success=1 boot_counter=3`
back, so a boot whose PID1 never reaches userspace still has an attempt to spend.
On a boot that fails its check, greenboot records the verdict and reboots, and
GRUB's snippet in `custom.cfg` spends one attempt per boot and selects the
rollback entry when they run out.

**A green verdict** is `greenboot-healthcheck.service` exiting 0, with the arm
unit active in the same boot; the edge's check is
`/etc/greenboot/check/required.d/10-health.sh` over this box's assertions
(`/etc/greenboot/assertions.d/10-health.sh`). The healthcheck drop-in
`/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf` orders
it after `gateway-update.service` and raises its start timeout to 600 s; the
assertions wait inside their 120 s budget for
`/var/lib/materia/first-sync.complete`, then require `bootstrap.sammohr.dev`
answering `302`, `sammohr.dev` answering `200`, `resume.sammohr.dev` answering
`302`, `keyboards.sammohr.dev` answering `301`, `mta-sts.sammohr.dev` answering
`200` for its policy path, `caddy` and `recovery` active, and the tailnet
joined. The names Caddy proxies to smortress (`photos.sammohr.dev`,
`opds.sammohr.dev`, `recovery.sammohr.dev`) are probed once and printed as
advisory lines; their status is the upstream's, so it never fails the boot. **A
red verdict** is that unit exiting non-zero with the check's own report lines
(`10-edge-health: materia: first sync not complete within 120s`,
`10-edge-health: sammohr.dev: answered <code>, expected 200`,
`10-edge-health: caddy: not active`, `10-edge-health: tailscale: not joined
within 120s`, then `10-edge-health: this deployment is not serving; greenboot
will roll it back`), no arm in that boot, and the counter left to be spent.

Prove it on a host that has just booted:

```sh
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service   # success / 0
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service
sudo grub2-editenv /boot/grub2/grubenv list     # boot_success=1, boot_counter=3
```

Greenboot's verdict is the only one, and a refused image is fixed by publishing a
new one: there is nothing to unblock on the box.

### The Caddy runtime comes from Materia

The Caddy configuration, static site, `caddy-apply` program, the Caddy and
recovery Quadlets and the public ciphertext content resource are Materia
component state, not image content and not a sysext.
`units/materia/state/components/gateway/` is the `gateway` component, and
`gateway-update.service` installs that repository tree from
`https://github.com/smores56/homelab` at subpath `units/materia/state` for `smoresnet`.
The image keeps the boot contract: firewalld, the tailnet join, the boot
counter, sshd, the Materia controller and the greenboot ordering drop-in; it
carries no Caddy, recovery or copyparty program or blob. A route, site,
apply-program or unit change is a Materia sync, not an image rebuild and no
reboot.

**The first boot is network-first.** With no edge layer and no baseline DDI,
the controller's first successful run is what puts the component files under
`/var/lib/materia/components/gateway/`, installs `caddy-apply.sh` under
`/var/lib/materia/scripts/` and makes the `caddy.service` and `recovery.service`
Quadlets available to Podman's systemd generator. It writes
`/var/lib/materia/first-sync.complete` only after that run exits 0; until then
the edge may boot degraded, and greenboot waits for the marker instead of
requiring a complete offline runtime. `gateway-update.timer` runs the same
controller at 04:30 `America/New_York` (with a 300 s randomized delay) for
steady-state changes. `caddy.service` is skipped until `edge-bootstrap` stages
`/etc/caddy/site.env`; the signed `recovery.container` image is pulled once and
then runs from the local Podman cache with `Restart=always`.

**A resource change restarts the lazy apply unit.** The component manifest
declares `caddy-apply.service` as a disabled lazy oneshot and lists the Caddyfile,
the site files, the script and the unit in its `RestartedBy` trigger, so Materia
restarts it only when one of those resources changes. The apply program:

1. exits 0 without starting Caddy while `/etc/caddy/site.env` is absent (a fresh
   sync before `edge-bootstrap` is a step not taken yet, not a fault);
2. validates the installed Caddyfile and `site.env` with `caddy validate` inside
   a one-shot upstream Caddy container from the same image, pulling that image
   when it is not cached yet (`--network=none` for the container, read-only
   mounts), so a parse error leaves the running configuration in service and
   fails the run into `OnFailure=deploy-page@%n.service`;
3. restarts `caddy.service`, the Quadlet generated from `caddy.container` (the
   file sets `admin off`, so a restart is the only load); and
4. asks every owned name for the status and redirect target it owns, failing if
   one is wrong: `cache.sammohr.dev` is an owned name that must answer `200` on
   mbx-cache's unauthenticated `/v1/status` readiness endpoint, while `photos`,
   `opds` and `recovery` are probed once as advisory lines because their status
   is smortress's.

Prove the controller and its component state from the box:

```sh
systemctl status gateway-update.service gateway-update.timer
systemctl list-timers gateway-update.timer
journalctl -b -u gateway-update.service --no-pager -n 60
ls -l /var/lib/materia/first-sync.complete
sudo cat /var/lib/materia/components/gateway/MANIFEST.toml
systemctl cat caddy-apply.service
sudo /var/lib/materia/scripts/caddy-apply.sh        # the same four steps, by hand
```

A failed sync leaves the marker and pages through `OnFailure`; re-run the
controller once the network, repository or component problem is fixed:

```sh
sudo systemctl start gateway-update.service
journalctl -b -u gateway-update.service --no-pager -n 80
```

The component's `caddy.service` and `recovery.service` are generated from
`caddy.container` and `recovery.container`; `caddy-apply.service` is lazy and
disabled. A unit change is verified with `systemctl status`, not by hand-enabling
it. The component's install is under `/var/lib/materia/components/gateway/`, and
the Quadlets mount its `Caddyfile`, `site/` and `recovery.secret.json` read-only;
an old host Caddy drop-in, `/usr/share/homelab/Caddyfile`, `/usr/share/homelab/recovery.secret`
or `/usr/libexec/caddy-apply` is not part of the current deployment.

### Daily deploy and greenboot rollback drill (edge)

The server's drill (`units/hosts/server/runbook.md`, "4.10 Daily deploy and greenboot
rollback drill") is the long form; this is the part that differs, and it needs a
maintenance window rather than a spare box — there is one edge.

**Observation, safe, every deploy** — what the last window did and whether the
last boot was judged green:

```sh
systemctl list-timers image-update.timer      # NEXT 03:30, LAST the last run
journalctl -b -u image-update.service --no-pager
# one `bootc switch` per window, no `Failed with result 'exit-code'`
sudo bootc status                                          # booted: what runs now
sudo grub2-editenv /boot/grub2/grubenv list                # boot_success=1, boot_counter=3
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service   # success / 0
```

**Rollback rehearsal — maintenance window only.** The mechanism is the same as
the server's: the healthcheck fails → `boot_success` is not 1 and
`boot-counter-arm.service` never runs → greenboot records the verdict
and reboots → GRUB spends one `boot_counter` per boot → when they are gone the
rollback entry boots. Force it with a second assertion file, which the shared
check refuses (`/etc/greenboot/assertions.d/` must hold exactly one):

```sh
sudo install -m 0644 /dev/null /etc/greenboot/assertions.d/99-drill.sh
sudo /etc/greenboot/check/required.d/10-health.sh; echo "exit $?"   # 1: 2 assertion files
sudo rm /etc/greenboot/assertions.d/99-drill.sh             # BEFORE the reboot
```

The script is the check and nothing else; do not restart the healthcheck unit to
try it, because the unit's failure path is greenboot's own.

A rollback reverts `/usr` and leaves `/etc`, so a drill file left behind fails
every later boot. Removing it before the reboot rehearses the userspace half
only; on the box that can afford a reboot, leave it, reboot, and read the three
commands above — the counter spent, `bootc status` showing the previous
deployment, and then a green boot after the removal that puts
`boot_success=1 boot_counter=3` back. A slower equivalent without a drill file is
`systemctl mask caddy.service` followed by a reboot, unmasked afterwards.

### Soft reboot, and forcing a full one

`image-update.service` runs `bootc upgrade --apply --soft-reboot=auto`: a
deployment that can take a soft reboot -- same kernel, initramfs, kargs and
bootloader, and an SELinux store that matches the incoming image's -- restarts
userspace instead of the box, and one that cannot takes the full reboot as
before. `capable` is decided at staging by comparing the booted `/etc/selinux`
store with the incoming image's, not by tree identity: the same tree with a
different store is not capable, and that store forces the full boot even with an
identical kernel.

Every process ends either way: the units, Caddy, the containers and the outbound
mail queue restart. The kernel, its modules, sysctls
and firmware survive a soft reboot and are not reset by it.

`systemctl soft-reboot` on its own does nothing: PID 1 re-execs from the root
already booted, `SoftRebootsCount` stays 0, the boot id does not move and no
`/run/nextroot` appears. Only `bootc upgrade --apply` or `bootc switch --apply`
prepares `/run/nextroot` and takes the userspace restart.

`required` is not a guard. Against an unchanged spec, `bootc switch --apply
--soft-reboot required` prints `Image specification is unchanged.` and takes the
ordinary full reboot; `required` governs only the fallback once a deployment is
staged. To prove the capability deliberately, stage the digest the host already
booted as a digest-only reference -- the same commit under a different spec --
and apply it:

```sh
digest=$(sudo bootc status --json | jq -r '.status.booted.image.imageDigest')
sudo bootc switch --apply --soft-reboot required \
  "ghcr.io/smores56/homelab/edge@$digest"
```

That run prints `Staged deployment is soft-reboot capable, preparing for
soft-reboot...`, `SoftRebootsCount` moves and the boot id does not.

The window records which happened in `/var/lib/homelab/update/restarts.tsv`
(`soft`, `full` or `none`, one window behind; `systemctl show -p
SoftRebootsCount` and `/proc/sys/kernel/random/boot_id` are the evidence), and
the weekly report reads the same file when it is given it
(`uv run --locked --all-packages homelab-tooling reboot-report --host edge --restarts <dump>`); CI cannot reach the
box, so an issue with no dump says `unknown`.

To force a full reboot once bootc has staged `/run/nextroot`:

```sh
sudo SYSTEMCTL_SKIP_AUTO_SOFT_REBOOT=1 systemctl reboot
```

If units are stuck, `systemctl list-jobs` names the queue and the same command is
the way out. `bootc rollback` is unchanged.

All of this is the OSTree backend's (`bootc status`: `store: ostreeContainer`);
on composefs `auto` stages without restarting, so that switch is a runbook
change, not a flag change.

## The zone, when it changes

Applied from the smortress checkout; what a wrong apply takes down is on this box.

- **`prevent_destroy` is read from configuration, not from state**: deleting a
  resource block plans a destroy, with no `tofu state rm` first and no dashboard
  deletion before the apply.
- **A plan that says replace on a record is wrong**: a replacement is a window in
  which the name publishes nothing. Stop and compare.
- **Never `init` against an empty or partial state**: the first plan then proposes
  creating every object that already exists. A leftover `/var/lib/cloudflare-tofu`
  plans a whole-zone create the API rejects object by object, and a stale
  `units/tofu/state/terraform.tfstate` in a checkout is an orphan a later `init` offers to copy
  back.
- The zone allows exactly one `http_ratelimit` rule, and a second fails the apply.
- **Do not pin the ACME account in `CAA`**: a rebuild registers a new account, so an
  `accounturi` pin turns it into an outage that surfaces at renewal. Turning on
  Advanced Certificate Manager stops Cloudflare appending its own CAA set, so add
  the new CA to the records first and move the certificate afterwards — otherwise
  renewal stops weeks before anyone notices.
- `recovery.sammohr.dev` is password-only and has no Access gate: write denial is
  the control. If that denial weakens, add an Access application back as a reviewed
  change, never as a dashboard edit.

## The public certificates

Every public name requests a P-384 leaf (`key_type p384`) and a TLS 1.2/1.3
floor. Caddy keeps an existing certificate until it renews, so a merge that
changes the key type does not reissue immediately. Force it once:

```sh
for name in bootstrap photos opds cache recovery mta-sts resume keyboards sammohr; do
  sudo rm -rf /var/lib/caddy/.local/share/caddy/certificates/*/"$name.sammohr.dev"
done
sudo systemctl restart caddy.service
```

Prove the leaf is P-384 and the handshake is TLS 1.3:

```sh
for name in bootstrap photos opds cache recovery mta-sts resume keyboards sammohr; do
  echo | openssl s_client -connect "$name.sammohr.dev:443" -servername "$name.sammohr.dev" 2>/dev/null \
    | openssl x509 -noout -text | grep -E 'Public-Key|Signature Algorithm' | head -2
done
```

`caddy-apply` validates the installed Caddyfile before it restarts, so a parse
error keeps the previous certificate and configuration in service.

## The remote build cache on this box

`cache.sammohr.dev` is the public HTTPS endpoint in front of the mise remote
build cache (`mbx-cache` on smortress). Caddy uses the normal public ACME P-384
certificate for the name and proxies every path, method and body unchanged to
the `svc:cache` Service on smortress, whose `/etc/caddy/site.env` upstream is
`https://cache.<tailnet>.ts.net`. mbx-cache enforces GitHub OIDC bearer
authentication and the protected-branch write rule itself, so the edge adds no
auth gate, client certificate, Authorization stripping or compression layer;
blob uploads and downloads stream byte-exact. The server's `/v1/status`
readiness endpoint is unauthenticated and answers `200`. The protected cache API
requires `Mbx-Cache-Protocol: 1` and `Mbx-Cache-Namespace: smores56/homelab`
before authorization: a bare request answers `426`, protocol without a namespace
`400`, and both headers without a bearer token `401`. The build-cache component
on smortress, its storage age/quota policy and its GitHub OIDC configuration are
recorded in the smortress runbook and the component docs.

Prove the public half once the Caddyfile and `site.env` are installed:

```sh
curl -fsS https://cache.sammohr.dev/v1/status
curl -sS -o /dev/null -w '%{http_code}\n' -X GET \
  -H 'Mbx-Cache-Protocol: 1' \
  -H 'Mbx-Cache-Namespace: smores56/homelab' \
  https://cache.sammohr.dev/v1/blobs/blake3/0000000000000000000000000000000000000000000000000000000000000000/0   # 401 without a bearer token
```

## The bootstrap installer name

`bootstrap.sammohr.dev` is the stable URL a fresh personal machine reads:
`curl -fsSL https://bootstrap.sammohr.dev | sh`. Like the other public names it
is a grey-cloud A record at this box (`units/tofu/state/cluster.tf`, `edge_hosts`), and Caddy
answers it with a 302 to
`https://raw.githubusercontent.com/smores56/homelab/main/units/dotfiles/engine/state/scripts/bootstrap.sh`.
The script lives in this repository's `units/dotfiles/engine/state/` tree, so this name redirects
rather than carrying a copy that would drift; the redirect target is the one
place a machine file names the human-interactive domain, the documented
exception (`docs/conventions.md`, "The boundary"). The edge itself (`smoresnet`)
has only a root account and no dotfiles bootstrap target; its `personal` preset
entry is documented for a future owner account, not applied here.

**A push to `main` that touches `units/dotfiles/engine/state/scripts/bootstrap.sh` is privileged code
delivery**: the installer runs with the invoking user's `sudo`, and this name
always serves what `main` holds. Review such a change as you would a change to a
sudoers file. The redirect is deliberately not pinned: a fresh machine should
get the fix, not a tag that can rot.

**The redirect is a 302, not a permanent one**, so a client re-reads the URL on
each install. GitHub still caches the file itself (`cache-control: max-age=300`),
so a change can take up to five minutes to reach the name. Apply the tofu record
before deploying the Caddyfile: TLS-ALPN-01 needs the name to resolve here, or
the certificate order fails and the name answers nothing until Caddy retries.

Prove the name before pointing a machine at it:

```sh
dig +short bootstrap.sammohr.dev                 # 192.236.188.99
curl -sSIL https://bootstrap.sammohr.dev | grep -iE '^(HTTP|location)'
```

Expected: the edge's IPv4, then `HTTP/2 302` and a `location:` pointing at the
`units/dotfiles/engine/state/scripts/bootstrap.sh` in this repository.

`curl -fsSL ... | sh` exits 0 even when `curl` fails, because `sh` reads an empty
stream and succeeds; a failed install then looks like a successful no-op. Run it
under `set -o pipefail` (or `curl -fsSO` first) when the exit status matters.

## Mail for the apex and subdomains

`sammohr.dev` takes its mail from Fastmail, and `units/tofu/state/mail.tf` is the whole
delivery path: the apex and `*.sammohr.dev` MX pairs, SPF, DKIM selectors, TLS
reports, DMARC and the SRV autoconfig set. The wildcard pair is what makes
Fastmail's subdomain addressing turn `anything@sam.sammohr.dev` into
`sam+anything@sammohr.dev`. The old Thundermail records are replaced by the same
apply; Cloudflare answers a duplicate MX at the same name and priority or a
second SPF or DMARC TXT at a name it already has, so a record this misses does
not fail the apply: it splits inbound mail and voids SPF and DMARC while the
plan is green. Apply, then read the zone back.

1. The old Thundermail records are declared in the same file, so the apply
   replaces them; there is nothing to delete by hand.
2. Merge the PR. `tofu-apply` plans and applies unattended.
3. Read the zone back. Each MX name gets two answers (priority 10 and 20) —
   apex and wildcard; each TXT name must have one answer, because a second
   v=spf1 or v=DMARC1 is a permerror:
   ```sh
   dig +short -t MX sammohr.dev @1.1.1.1
   dig +short -t MX sam.sammohr.dev @1.1.1.1
   dig +short -t TXT sammohr.dev @1.1.1.1
   dig +short -t TXT _dmarc.sammohr.dev @1.1.1.1
   dig +short -t TXT _mta-sts.sammohr.dev @1.1.1.1
   dig +short -t TXT _smtp._tls.sammohr.dev @1.1.1.1
   dig +short -t CNAME fm1._domainkey.sammohr.dev @1.1.1.1
   dig +short -t SRV _imaps._tcp.sammohr.dev @1.1.1.1
   dig +short -t SRV _caldavs._tcp.sammohr.dev @1.1.1.1
   ```
   Expected for both MX queries: `10 us1-smtp.messagingengine.com.`, `20
   us2-smtp.messagingengine.com.` Then `v=spf1
   include:spf.messagingengine.com ?all`, `v=DMARC1; p=none;
   rua=mailto:postmaster@sammohr.dev`, `v=STSv1; id=2026121201`,
   `v=TLSRPTv1; rua=mailto:postmaster@sammohr.dev`,
   `fm1.sammohr.dev.dkim.fmhosted.com.`, `0 1 993 imap.fastmail.com.`
   and `0 1 443 caldav.fastmail.com.`
4. MTA-STS is served by this box. Fastmail's setup flow asks for MX, DKIM and
   SPF and does not publish a custom-domain MTA-STS policy, so
   `mta-sts.sammohr.dev` is an edge name
   (`units/materia/state/components/gateway/Caddyfile`) answering a policy that names both
   Fastmail MX hosts, and `_mta-sts` is the pointer at it. Prove both,
   in this order — the TXT was published only after the document answered,
   because a pointer with nothing behind it is a fetch failure on every message
   (RFC 8461 §6, §8.1):
   ```sh
   curl -fsS https://mta-sts.sammohr.dev/.well-known/mta-sts.txt
   dig +short -t TXT _mta-sts.sammohr.dev @1.1.1.1
   ```
   The body must name `mx: us1-smtp.messagingengine.com` and
   `mx: us2-smtp.messagingengine.com` over a certificate a sender accepts. A
   certificate error means the edge has not synced the Materia component that
   carries this file: the 04:30 Materia timer does it, or `sudo systemctl start
   gateway-update.service` then `sudo systemctl start caddy-apply.service` closes
   the gap by hand.
5. Bump `mail_mta_sts_id` whenever the document changes, in the same commit: the
   id is what makes a cached sender re-fetch, and one that does not move leaves
   every sender on the old policy for its `max_age`. It starts at `2026121201`
   as the first Fastmail policy; the value is ours to move from the first edit.
   `mode: testing` reports and never rejects; move it to `enforce` once a week of
   `_smtp._tls` reports shows nothing legitimate failing.
6. Wait for the DKIM keys, which Fastmail publishes for the domain after it is
   added — until then the selector CNAME points at a name that does not resolve:
   ```sh
   dig +short -t CNAME fm1._domainkey.sammohr.dev @1.1.1.1
   dig +short -t TXT fm1._domainkey.sammohr.dev @1.1.1.1
   ```
   A `v=DKIM1;…` answer is the key; an empty one means signing is not live yet.
7. Send a message from another account and read the receiving headers: `spf=pass
   dkim=pass dmarc=pass`. Delivery alone proves nothing — `p=none` lets a
   DKIM-less message through.

DMARC is `p=none` for the first week. The `rua` in `units/tofu/state/mail.tf` is what makes
that checkable: once the aggregate reports and the `_smtp._tls` reports show no
legitimate sender failing, change the content to `v=DMARC1; p=quarantine;
adkim=s` and merge — the plan is an in-place update.

A rollback is the same file edited back to its previous values; the content
edits and a record type change (a replacement) apply unattended. There is no old
provider to revert to — the apex is Fastmail and its records are gone — so
reverting the commit destroys the records on the next apply and leaves the names
empty, with mail down.

Removing MTA-STS still takes three steps, not one (RFC 8461 §8.3): publish
`mode: none` with a small `max_age` and bump the id, let the previously served
policies expire, then delete the `_mta-sts` TXT and the site block — a destroy
that lands on merge like any other apply, but only after that sequence, or a
sender holding `enforce` has no policy to fall back to.
