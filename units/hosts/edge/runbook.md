# Edge runbook

Operator steps for the public VPS (`smoresnet`): checks, Ignition, install,
bootstrap, release, routes, certificates, wallpapers and mail. The image is
built from this repository; there are no provider snapshots and no provider API,
so anything stateful that the image and `edge-bootstrap` do not recreate must be
a recovery-kit item or must not exist.

## Checks from a checkout

```sh
uv run --locked --all-packages homelab-tooling build-check edge
uv run --locked --all-packages pytest units/hosts/edge/tests
```

## Render and commit the edge Ignition

Regenerate the document whenever its inputs change; never hand-edit the JSON.
The renderer refuses a missing or malformed reference, `--synthetic` and
`--stock`. The committed document names the published tag `edge:latest`, which
the deployment tracks from first boot:

```sh
gh workflow run publish.yml
gh run watch "$(gh run list --workflow publish.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
read -r EDGE_REF                     # the `pin: ` line: .../edge:latest
export EDGE_REF
uv run --locked --all-packages homelab-tooling render-ignition --no-account --check
uv run --locked --all-packages homelab-tooling render-ignition --no-account
jq -r '.passwd.users[] | has("passwordHash")' units/hosts/edge/state/ignition/edge.json   # false
jq -r '.storage.files[].path' units/hosts/edge/state/ignition/edge.json         # public paths only
grep -c 'homelab/edge:latest' units/hosts/edge/state/ignition/edge.json   # both autorebase units
sha512sum units/hosts/edge/state/ignition/edge.json
git add units/hosts/edge/state/ignition/edge.json
```

## Install the edge from the live ISO

On the console pick the BIOS/GRUB disk (`/dev/vda`) and pass the static address
as kernel arguments. The install reads the committed file from `main` and its
hash:

```sh
hash="sha512-$(sha512sum units/hosts/edge/state/ignition/edge.json | cut -d' ' -f1)"
url="https://raw.githubusercontent.com/smores56/homelab/$(git rev-parse main)/units/hosts/edge/state/ignition/edge.json"
sudo coreos-installer install /dev/vda \
  --ignition-url "$url" --ignition-hash "$hash" \
  --append-karg ip=192.236.188.99::192.236.188.65:255.255.255.192:smoresnet:eth0:none \
  --append-karg nameserver=8.8.8.8 --append-karg net.ifnames=0
```

After install and before bootstrap, prove every tmpfiles path the units name
exists; a missing `ReadWritePaths` target dies with `226/NAMESPACE`:

```sh
systemd-tmpfiles --cat-config | grep -E '/(var/lib/(caddy|homelab|copyparty)|var/cache/recovery)'
```

A reinstall destroys the node identity: join from the console with
`sudo tailscale up --ssh=false` and approve the fresh node in the Tailscale
console.

## Bootstrap the fresh edge

`homelab.tooling.cli edge-bootstrap` runs on the box as root, refuses a bad
value before writing, and is idempotent. Have ready `SMORTRESS_FQDN` and
`EDGE_ACME_EMAIL`. The first session is the only public SSH window: sshd accepts
the key from Ignition and nothing else, and firewalld publishes 22 until the
console joins the tailnet and records enrollment. No auth key is staged or kept
on the box, and no join unit ships:

```sh
# on the edge first-boot console
sudo tailscale up --ssh=false
tailscale status
```

Copy the stdlib-only helper and tooling packages to the fresh box and run
bootstrap:

```sh
scp -r units/boot-helper/src root@192.236.188.99:/root/boot-helper-src
scp -r units/tooling/src root@192.236.188.99:/root/tooling-src
scp <kit>/ssh_host_ed25519_key <kit>/ssh_host_ed25519_key.pub root@192.236.188.99:/root/kit/
ssh root@192.236.188.99
PYTHONPATH=/root/boot-helper-src:/root/tooling-src SMORTRESS_FQDN=smortress.stonecat-jazz.ts.net EDGE_ACME_EMAIL=you@example.com \
  python3 -m homelab.tooling.cli edge-bootstrap
```

`edge-bootstrap` verifies `tailscale status --json` is `Running`, pins the node
ID at `/var/lib/homelab/tailnet-node-id` and writes the `tailscale-enrolled`
marker that `firewall-tailscale.service` requires to bind `tailscale0`. It
refuses a non-root caller, a missing or malformed `SMORTRESS_FQDN`, a missing
`EDGE_ACME_EMAIL`, a malformed `--commit`, a stopped tailnet and invalid Caddy
config before writing derived site environment (`/etc/caddy/site.env`).

Stage the unwrapped `AGE-SECRET-KEY-PQ-…` machine age identity from the recovery
kit root-only before the first Materia sync:

```sh
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo systemctl start gateway-update.service
```

A fresh or reinstalled edge boots degraded until the first successful Materia
sync: `gateway-update.service` pulls the published repository over HTTPS and
writes `/var/lib/materia/first-sync.complete` only after a successful apply;
greenboot waits for that marker before asserting the Web routes and services.
A failed sync pages through `OnFailure=deploy-page@%n.service`, and
`gateway-update.timer` retries at 04:30 `America/New_York` with a 300 s
randomized delay. The gateway component carries the Caddyfile, Caddy and
recovery Quadlets and the public ciphertext blob; the websites component
carries the shared static site assets and `caddy-apply` program/service; there
is no edge sysext or baseline copy.

### Keys on the fresh edge

`units/hosts/edge/state/ignition/edge.bu` lists both root authorized-key
sources in `ssh_authorized_keys_local`: the operator key
(`units/platform/state/ssh/authorized-keys.d/smores`) and the shared Warpgate
client public key (`units/platform/state/ssh/authorized-keys.d/warpgate`). The
rendered public `units/hosts/edge/state/ignition/edge.json` carries both lines
in root's `sshAuthorizedKeys`, carries no secret or private key, and
`05-edge-hardening.conf` keeps root login key-only (`PermitRootLogin
prohibit-password`, `PasswordAuthentication no`, `PermitEmptyPasswords no`) so
the public path closes to SSH once the tailnet join completes.

Ignition is read at first boot only. To add the shared Warpgate public key to a
running box over the tailnet, install that public line into both paths sshd
reads (`/root/.ssh/authorized_keys` and
`/root/.ssh/authorized_keys.d/ignition`), preserving the existing operator key,
then verify a new root session. Never write a private key; re-running skips an
existing line:

```sh
warpgate_key=$(cat units/platform/state/ssh/authorized-keys.d/warpgate)
ssh root@smoresnet.stonecat-jazz.ts.net "install -d -m 0700 /root/.ssh /root/.ssh/authorized_keys.d; for f in /root/.ssh/authorized_keys /root/.ssh/authorized_keys.d/ignition; do touch \"\$f\"; grep -qxF '$warpgate_key' \"\$f\" || printf '%s\n' '$warpgate_key' >> \"\$f\"; done"
ssh root@smoresnet.stonecat-jazz.ts.net true
```

**Rotating keys, both operator and Warpgate.** Add the new public line to both
`/root/.ssh/authorized_keys` and `/root/.ssh/authorized_keys.d/ignition` over
the tailnet, verify a new root session, then remove the old line from both.
For the operator key, update `units/platform/state/ssh/authorized-keys.d/smores`
and the rendered Ignition in the same reviewed change. For the Warpgate client
key, a fresh bootstrap generates a new `client-ed25519`: read the new public
line, recommend `units/platform/state/ssh/authorized-keys.d/warpgate`, redeploy
the smortress image, edge Ignition/live keys and laptop image before any grants,
verify the Warpgate target connection and a new root session, remove the old
line, and re-seed or replace the edge `known-host` entry as needed. The private
half stays only in Warpgate's encrypted database.

**Host-tag direct reach residual.** The coding sandbox shares `tag:smortress`,
and the tailnet policy grants `tag:smortress -> tag:vps:22` for the Warpgate
edge target. The sandbox can TCP-connect to the edge port 22, but the edge
accepts only Warpgate's single `client-ed25519` key and the sandbox holds no
target key: a direct `ssh -o BatchMode=yes root@smoresnet.stonecat-jazz.ts.net`
fails authentication. The edge stays public TLS with tailnet-only, root-key-only
sshd; the public firewall zone carries no `ssh` service, and `tag:vps` and
`tag:untrusted` gain no host port.

**Operating the edge target after rollout.** Grants, revokes, status and
known-host changes run on smortress through the owner-only password+TOTP
Warpgate admin UI (`https://access.stonecat-jazz.ts.net/@warpgate/admin`) or the
root-only `warpgate-access.sh` wrapper over `ssh -A smortress` plus `sudo`
(YubiKey touch preferred via `pam_rssh`, password and 30-minute cached sudo
ticket fallback). The role is `smoresnet-root`; one grant is a time window
allowing multiple sessions and reconnects, with no hard TTL maximum, and
expiry/revoke closes only the proxied session; target-side root persistence is
not undone. Exact commands, digest pin, backup/restore, upgrade and accepted
residuals are in `units/hosts/server/runbook.md` §5.30–§5.39. Pre-seed the edge
host key with
`sudo /var/lib/materia/scripts/warpgate-access.sh known-host smoresnet.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY`
after verifying it against the edge's
`/etc/ssh/ssh_host_ed25519_key.pub` or a verified `ssh-keyscan`;
`AutoReject` refuses an unknown key. On a reinstall or host-key rotation, delete
the old known-host entry in the admin UI (or admin API), add the verified new
line and retry; never switch verification to prompt or ignore. A fresh
Warpgate bootstrap generates a new `client-ed25519`, so replace
`units/platform/state/ssh/authorized-keys.d/warpgate`, redeploy the edge
image/Ignition and live keys per the rotation procedure, and re-seed or replace
the target host-key entry before grants.

Accepted edge residuals and responses: public TLS Web routes stay public while
sshd is tailnet-only with no public `ssh` service; the sandbox's shared
`tag:smortress` gives direct TCP 22 reach but no target key, so negative
direct-auth proof is required; root on smortress can read Warpgate's DB,
encryption key, admin token and stored target keys (smortress collapse/cross-
target TTL bypass); expiry and revoke do not kill target daemons or undo root
changes; prompt injection is out of scope; a compromised admin or static token
can grant access until revoked/rotated; verification is trusted-but-fallible
rather than hostile-root containment.

**Proof status.** The edge rows of the three-target live acceptance matrix are
in `units/hosts/server/runbook.md` §5.39. This checkout records static checks
and operator commands; live grant/expiry/revoke, negative direct-auth,
public/host-path refusal and known-host observations must be timestamped on
smoresnet by the operator.

After bootstrap, prove the box from a checkout; if the box's public IPv4 differs
from `units/tofu/state/terraform.tfvars`, update `edge_ipv4` and apply before
the probe:

```sh
for name in photos opds wallpapers; do
  curl -sS -o /dev/null -w "$name %{http_code}\n" "https://$name.sammohr.dev/"
done
for name in sammohr recovery; do
  curl -sS -o /dev/null -w "$name %{http_code}\n" "https://$name.sammohr.dev/"
done
uv run --locked --all-packages homelab-tooling verify-caa
```

Issuance needs the public name: while a record is proxied or points elsewhere
the order fails and Caddy retries. A 502 on `recovery` while `photos` works is
the reader or file server on this box, never the tailnet; check
`systemctl status recovery.service` or `sudo podman logs recovery`. 10 TB/month
is a null-route, not a throttle: over allowance RackNerd suspends the service
and takes public names down while tailnet routes stay up; this box advertises
no exit node.

## The recovery reader on this box

`recovery.sammohr.dev` runs entirely from this host: Caddy terminates TLS, asks
the reader about every request, sends `/lock` to the reader, and proxies the
rest to the file server. No request crosses the tailnet, so a family member can
read R2 backups with smortress powered off. The design and at-rest guarantees
are in `units/recovery/README.md`.

| Unit | Port | Job |
| --- | --- | --- |
| `recovery.service` | `127.0.0.1:9898`, `127.0.0.1:3923` | `recovery.container`: reader decrypts the blob, unlocks the view and answers `GET /auth`, `GET /health`, `POST /lock`; copyparty lists, streams, archives and speaks WebDAV over `/run/recovery/view`, read-only |

Both processes run as uid/gid `1000` in the single container namespace. The
rootfs is read-only and mounts only `/var/cache/recovery`, `/var/lib/copyparty`,
the public ciphertext blob read-only at `/etc/homelab/recovery.secret`, and a
`/run/recovery` tmpfs; `/dev/fuse`, `CAP_SYS_ADMIN`, `SecurityLabelDisable=true`
and `LimitCore=0` complete the contract. `Restart=always` keeps the reader
serving when smortress is off. The only credential is the public ciphertext
content resource `/var/lib/materia/components/gateway/recovery.secret.json`;
the family password arrives with each request and is never stored, and only a
hash of the request header is cached. `/var/cache/recovery` holds restic's
encrypted pack and index copies only.

```sh
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9898/health   # 200
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3923/   # 404 until first unlock
curl -sI https://recovery.sammohr.dev | head -3
# HTTP/2 401 and WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"
systemctl status recovery.service
journalctl -b -u recovery.service -n 30 --no-pager
```

After login, inspect the view inside the container; `/lock` drops the mount and
clears cached credentials without a reboot:

```sh
sudo podman exec recovery findmnt /run/recovery/mnt
sudo podman exec recovery ls /run/recovery/view
sudo podman exec recovery ls /run/recovery/view/raw | head
curl -sX POST -u 'sam@sammohr.dev' -D - https://recovery.sammohr.dev/lock -o /dev/null
# 303, Location: /; the next request is 401 and the mount is gone
```

An unlock lasts until reboot, a reader restart or `/lock`; there is no idle
re-lock. The first request after boot pays scrypt and mount start.

## Release and deploy the edge

A push to `main` touching image inputs publishes the edge; the box deploys by
the scheduled window or a dispatch. Review the published digest, then release:

```sh
gh workflow run publish.yml --repo smores56/homelab --ref main
gh run watch "$(gh run list --workflow publish.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

`image-update.timer` fires at 03:30 local and runs
`bootc upgrade --apply --soft-reboot=auto`: the deployment tracks
`edge:latest`, stages what it finds, and restarts only when something staged —
userspace for a soft-reboot-capable deployment, full boot when the kernel or
boot contract changed. `gateway-update.timer` runs the Materia sync at 04:30.
The gateway component reads `units/materia/state` over Git with the machine age
identity; the controller seeds `/var/lib/materia/source` when missing and
writes `/var/lib/materia/first-sync.complete` after success:

```sh
systemctl cat gateway-update.service | grep MATERIA_SOURCE_SUBPATH
sudo systemctl start gateway-update.service
sudo journalctl -b -u gateway-update.service --no-pager -n 80
ls -l /var/lib/materia/first-sync.complete
sudo podman run --rm --network=none --security-opt label=disable \
  --volume /var/lib/materia:/var/lib/materia --entrypoint /usr/bin/git \
  ghcr.io/stryan/materia:stable -C /var/lib/materia/source rev-parse HEAD
sudo test -f /var/lib/materia/components/gateway/MANIFEST.toml && echo synced
```

To move the box before its window:

```sh
sudo systemctl start image-update.service
sudo bootc upgrade --check      # "No update available" until the tag moves
systemctl list-timers image-update.timer
journalctl -u image-update.service --no-pager -n 50
sudo bootc status
sudo grub2-editenv /boot/grub2/grubenv list
# boot_success=1, boot_counter=3, no default — the counter at rest
```

Pulling through `/etc/containers/policy.json` allows the upstream uCore stream
and repository-built images via the single static minimal policy; no signing
key or cosign policy is required. An update failure pages through
`OnFailure=deploy-page@%n.service`, which reads its dead-man URL from the
operator-staged `/etc/homelab/notifications.yaml`:

```sh
sudo install -d -m 0700 /etc/homelab
sudo sh -c 'umask 077; grep -q "^smoresnet-boot:" /etc/homelab/notifications.yaml ||
  printf "smoresnet-boot: %s\n" "<ping url>" >>/etc/homelab/notifications.yaml'
sudo grep -q '^smoresnet-boot:' /etc/homelab/notifications.yaml && echo staged
```

A successful window ends with the restart bootc asked for, delivered as
`SIGTERM` to `image-update.service`; `SuccessExitStatus=SIGTERM` makes that
success, so `OnFailure` is not requested. A real failure (nonzero before staging,
timeout, or abnormal signal) fails the unit and pages once. An operator stop or
maintenance reboot sends the same `SIGTERM` and does not page.

Greenboot owns the boot verdict: `greenboot-healthcheck.service` runs the edge
assertions after `gateway-update.service` (ordered by its drop-in, with a 600 s
timeout). The check waits inside its 120 s budget for
`/var/lib/materia/first-sync.complete`, then requires `bootstrap.sammohr.dev`
302, `sammohr.dev` 200, `resume.sammohr.dev` 302, `keyboards.sammohr.dev` 301,
`mta-sts.sammohr.dev` 200 for its policy path, `caddy` and `recovery` active,
and the tailnet joined. Proxied names (`photos`, `opds`, `recovery`,
`wallpapers`) are advisory once. A green boot clears the counter and
`boot-counter-arm.service` restores `boot_success=1 boot_counter=3`; a red boot
records the verdict, reboots, and GRUB spends the counter until the rollback
entry runs `bootc rollback --apply`.

```sh
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service   # success / 0
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service
sudo grub2-editenv /boot/grub2/grubenv list     # boot_success=1, boot_counter=3
```

### The Caddy runtime comes from Materia

The Caddy configuration, Caddy and recovery Quadlets and public ciphertext
resource are native gateway component state. The shared `websites` component
owns the static site assets (`sammohr.dev/`, stylesheet, font, favicon,
root-access stylesheet) plus the binary-safe `caddy-apply` program and service,
and is assigned to both smortress and smoresnet. `gateway-update.service`
installs both components under `/var/lib/materia/components/`, installs
`websites/caddy-apply.sh` under `/var/lib/materia/scripts/`, and makes the
generated `caddy.service` and `recovery.service` Quadlets available.
`caddy-apply.sh` first restores the entire websites tree byte-for-byte from
`/var/lib/materia/source/units/materia/state/components/websites` because
Materia's text diff would otherwise mangle binary images/fonts, then runs the
validation/probe flow when `/etc/caddy/site.env` exists. `caddy.service` is
skipped until `edge-bootstrap` stages that file; the recovery image is pulled
once and runs from cache. The gateway manifest triggers the external
`caddy-apply.service` when `Caddyfile` changes; the websites manifest declares
the lazy disabled oneshot with `RestartedBy` for its files, script and unit, and
`SetupScript`/`CleanupScript` hooks.

`caddy-apply` exits 0 without starting Caddy while `/etc/caddy/site.env` is
absent, validates the installed Caddyfile and environment with `caddy validate`
in a network-none one-shot Caddy container, restarts `caddy.service`, and asks
every owned name for its status and redirect target; proxied names are advisory.
A validation error leaves the running configuration in service and fails into
`OnFailure=deploy-page@%n.service`.

```sh
systemctl status gateway-update.service gateway-update.timer
systemctl list-timers gateway-update.timer
journalctl -b -u gateway-update.service --no-pager -n 60
ls -l /var/lib/materia/first-sync.complete
sudo cat /var/lib/materia/components/gateway/MANIFEST.toml
systemctl cat caddy-apply.service
sudo /bin/bash /var/lib/materia/scripts/caddy-apply.sh
```

A failed sync keeps the marker and pages through `OnFailure`; re-run the
controller after fixing the cause:

```sh
sudo systemctl start gateway-update.service
journalctl -b -u gateway-update.service --no-pager -n 80
```

The component install lives under
`/var/lib/materia/components/gateway/` for `Caddyfile` and
`recovery.secret.json`, and under `/var/lib/materia/components/websites/` for
the shared site tree; the Caddy Quadlet mounts the websites tree read-only at
the same absolute path and serves `sammohr.dev` from it (`/` rewrites to
`/sammohr.dev/index.html`). `caddy-apply` validates that installed
configuration before restarting `caddy.service`.

### Daily deploy and greenboot rollback drill (edge)

Observation after any deploy:

```sh
systemctl list-timers image-update.timer      # NEXT 03:30
journalctl -b -u image-update.service --no-pager
sudo bootc status
sudo grub2-editenv /boot/grub2/grubenv list   # boot_success=1, boot_counter=3
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service   # success / 0
```

Rollback rehearsal (maintenance window; there is one edge): the healthcheck
fails, the counter is spent on boot, and GRUB selects the rollback entry. Force
it by adding a second assertion file, which the shared check refuses because
`/etc/greenboot/assertions.d/` must hold exactly one:

```sh
sudo install -m 0644 /dev/null /etc/greenboot/assertions.d/99-drill.sh
sudo /etc/greenboot/check/required.d/10-health.sh; echo "exit $?"   # 1: 2 assertion files
sudo rm /etc/greenboot/assertions.d/99-drill.sh             # BEFORE the reboot
```

The script is the check; do not restart the healthcheck unit, whose failure
path belongs to greenboot. A rollback reverts `/usr` and leaves `/etc`, so a
drill file left behind fails every later boot. Removing it before reboot
rehearses only the userspace half. A slower equivalent without a drill file is
`sudo systemctl mask caddy.service` followed by a reboot, unmasked afterwards.

### Soft reboot, and forcing a full one

`image-update.service` runs `bootc upgrade --apply --soft-reboot=auto`: a
deployment with the same kernel, initramfs, kargs, bootloader and matching
SELinux store restarts userspace; otherwise it takes the full boot. A bare
`systemctl soft-reboot` re-execs from the booted root and creates no
`/run/nextroot`; only `bootc upgrade --apply` or `bootc switch --apply` prepares
it. `required` is a fallback policy, not a guard. To prove the capability,
stage the booted digest as a digest-only reference:

```sh
digest=$(sudo bootc status --json | jq -r '.status.booted.image.imageDigest')
sudo bootc switch --apply --soft-reboot required \
  "ghcr.io/smores56/homelab/edge@$digest"
```

The window records `soft`, `full` or `none` in
`/var/lib/homelab/update/restarts.tsv`; inspect it with `bootc status`. To force
a full reboot once bootc staged `/run/nextroot`:

```sh
sudo SYSTEMCTL_SKIP_AUTO_SOFT_REBOOT=1 systemctl reboot
```

If units are stuck, `systemctl list-jobs` names the queue. `bootc rollback`
rolls back the deployment; `/var` and extensions are not moved.

## The zone, when it changes

Apply from the smortress checkout; a wrong apply affects the public box.

- `prevent_destroy` is read from configuration, not state: deleting a resource
  plans a destroy. Never `tofu state rm` or delete in the dashboard first.
- A plan that says replace on a record is wrong; stop and compare.
- Never `init` against an empty or partial state; both malformed state file
  injections produce a plan that tries to create the whole zone.
- The zone declares no Cloudflare `http_ratelimit`; login bounds live in the
  reader and service code.
- Do not pin the ACME account in `CAA`; a rebuild registers a new account.
  Turning on Advanced Certificate Manager stops Cloudflare appending its CAA
  set, so add the new CA first and move the certificate afterwards.
- `recovery.sammohr.dev` is password-only and has no Access gate; write denial
  is the control. If that weakens, add an Access application as a reviewed
  change, never a dashboard edit.

## The public certificates

Every public name requests a P-384 leaf (`key_type p384`) with TLS 1.2/1.3.
Caddy keeps existing certificates until renewal, so force it once after a key
type change:

```sh
for name in bootstrap photos opds wallpapers recovery mta-sts resume keyboards sammohr; do
  sudo rm -rf /var/lib/caddy/.local/share/caddy/certificates/*/"$name.sammohr.dev"
done
sudo systemctl restart caddy.service
```

Prove P-384 leaves and TLS 1.3:

```sh
for name in bootstrap photos opds wallpapers recovery mta-sts resume keyboards sammohr; do
  echo | openssl s_client -connect "$name.sammohr.dev:443" -servername "$name.sammohr.dev" 2>/dev/null \
    | openssl x509 -noout -text | grep -E 'Public-Key|Signature Algorithm' | head -2
done
```

`caddy-apply` validates the installed Caddyfile before restarting, so a parse
error keeps the previous configuration in service.

## The public wallpapers name

`wallpapers.sammohr.dev` is the public HTTPS endpoint for the wallpaper library.
Caddy uses its public ACME P-384 certificate and proxies to the `svc:wallpapers`
Service on smortress (`https://wallpapers.<tailnet>.ts.net` in
`/etc/caddy/site.env`). The Service fronts the `wallpapers` Materia component on
smortress, serving `/raw/wallpapers` read-only from the immutable `tank/raw`
dataset. Laptops mirror the public URL with rclone; no credential is involved.

```sh
curl -fsS https://wallpapers.sammohr.dev/ | head
systemctl status wallpapers.service
```

## The bootstrap installer name

`bootstrap.sammohr.dev` answers with a 302 to
`https://raw.githubusercontent.com/smores56/homelab/main/units/dotfiles/engine/state/scripts/bootstrap.sh`.
The script lives in this repository's `units/dotfiles/engine/state/` tree, so
this name redirects rather than carrying a copy. The edge itself (`smoresnet`)
has only a root account and no dotfiles bootstrap target; its `personal` preset
entry is documented for a future owner account, not applied here. A push to
`main` touching the bootstrap script is privileged code delivery: the installer
runs with the invoking user's `sudo`. The redirect is deliberately a 302, not
pinned.

```sh
dig +short bootstrap.sammohr.dev                 # 192.236.188.99
curl -sSIL https://bootstrap.sammohr.dev | grep -iE '^(HTTP|location)'
```

Expected: the edge IPv4, then `HTTP/2 302` and a `location:` pointing at the
bootstrap script. `curl -fsSL ... | sh` exits 0 even when curl fails, because
`sh` reads an empty stream; use `set -o pipefail` when exit status matters.

## Mail for the apex and subdomains

`units/tofu/state/mail.tf` owns the delivery path: MX pairs, SPF, DKIM
selectors, TLS reports, DMARC and the SRV autoconfig set. Fastmail serves
`sammohr.dev`; the wildcard MX pair makes subdomain addressing work. Cloudflare
answers a duplicate MX or second SPF/DMARC TXT at a name it already has,
splitting mail and voiding checks, so read the zone back after apply:

1. Merge the PR; `tofu-apply` plans and applies unattended.
2. Read the records back; each MX name has two answers, each TXT name one:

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

Expected MX answers: `10 us1-smtp.messagingengine.com.` and
`20 us2-smtp.messagingengine.com.` TXT: `v=spf1 include:spf.messagingengine.com ?all`,
`v=DMARC1; p=none; rua=mailto:postmaster@sammohr.dev`,
`v=STSv1; id=2026121201`, `v=TLSRPTv1; rua=mailto:postmaster@sammohr.dev`,
`fm1.sammohr.dev.dkim.fmhosted.com.`, `0 1 993 imap.fastmail.com.` and
`0 1 443 caldav.fastmail.com.`

MTA-STS is served by this box: `mta-sts.sammohr.dev` is in the gateway
Caddyfile and `_mta-sts` is the TXT pointer. Prove both, document first then
pointer:

```sh
curl -fsS https://mta-sts.sammohr.dev/.well-known/mta-sts.txt
dig +short -t TXT _mta-sts.sammohr.dev @1.1.1.1
```

The body names `mx: us1-smtp.messagingengine.com` and
`mx: us2-smtp.messagingengine.com`. A certificate error means the edge has not
synced the gateway component; wait for 04:30 or run
`sudo systemctl start gateway-update.service`, then
`sudo systemctl start caddy-apply.service`. Bump `mail_mta_sts_id` whenever the
document changes, in the same commit, so senders re-fetch. Start with
`mode: testing`; move to `enforce` after a week of clean `_smtp._tls` reports.
Wait for Fastmail DKIM selectors to resolve before trusting signing:

```sh
dig +short -t CNAME fm1._domainkey.sammohr.dev @1.1.1.1
dig +short -t TXT fm1._domainkey.sammohr.dev @1.1.1.1
```

Send a test message and read headers: `spf=pass dkim=pass dmarc=pass`. DMARC
starts `p=none`; after clean reports change to `v=DMARC1; p=quarantine; adkim=s`
in the same file and merge. Rollback is editing the previous values back; a
record-type replacement applies unattended and can leave names empty until the
next apply. Removing MTA-STS takes three steps (RFC 8461 §8.3): publish
`mode: none` with a small `max_age` and bumped id, let cached policies expire,
then delete the `_mta-sts` TXT and site block.
