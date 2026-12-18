# Edge runbook

The steps for the public VPS (`smoresnet`): render its Ignition, install it from the
live ISO, bootstrap the values only a person can supply, and release a build. It
runs the repository's own signed image and terminates TLS for `sammohr.dev`,
`bootstrap`, `mta-sts`, `photos`, `opds`, `recovery`, `builder`, `resume` and
`keyboards`.

**There are no provider snapshots and no API**: a rebuild from the live ISO is the
only way back, so anything stateful that the image and `edge-bootstrap.sh` do not
recreate must be a recovery-kit item or must not exist.

## Render and commit the edge Ignition

Regenerate the document whenever its inputs change, and never with a placeholder:
the renderer refuses a missing or malformed reference, `--synthetic` and `--stock`.
The reference it renders is the published tag, `.../edge:latest`, because the
deployment tracks that tag from the first boot on.

```sh
gh workflow run publish-edge-image.yml
gh run watch "$(gh run list --workflow publish-edge-image.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
read -r EDGE_REF                     # paste the `pin: ` line: .../edge:latest
export EDGE_REF
infra/scripts/render-ignition.sh --no-account --check          # prints: butane accepted
infra/scripts/render-ignition.sh --no-account                  # writes hosts/edge/ignition/edge.json, 0644
jq -r '.passwd.users[] | has("passwordHash")' hosts/edge/ignition/edge.json   # expect: false
jq -r '.storage.files[].path' hosts/edge/ignition/edge.json         # exactly four public paths
grep -c 'homelab/edge:latest' hosts/edge/ignition/edge.json   # expect: 2, both autorebase units
sha512sum hosts/edge/ignition/edge.json
git add hosts/edge/ignition/edge.json && git commit -m 'chore(edge): name the published edge tag in Ignition'
```

**Never edit the committed JSON by hand**: a change belongs in `hosts/edge/ignition/edge.bu`,
then a re-render, so the file and its hash cannot disagree with the template.

## Install the edge from the live ISO

On the console: pick the BIOS/GRUB disk (`/dev/vda`), and give dracut the static
address as kernel arguments. The install reads the committed file from `main` and
the hash of that same file.

```sh
hash="sha512-$(sha512sum hosts/edge/ignition/edge.json | cut -d' ' -f1)"
url="https://raw.githubusercontent.com/smores56/homelab/$(git rev-parse main)/hosts/edge/ignition/edge.json"
sudo coreos-installer install /dev/vda \
  --ignition-url "$url" --ignition-hash "$hash" \
  --append-karg ip=192.236.188.99::192.236.188.65:255.255.255.192:smoresnet:eth0:none \
  --append-karg nameserver=8.8.8.8 --append-karg net.ifnames=0
```

After the install and before the bootstrap, prove every tmpfiles path the units name
exists. One missing `ReadWritePaths` target is a unit that dies in namespace setup
with `226/NAMESPACE`:

```sh
systemd-tmpfiles --cat-config | grep -E '/var/lib/(caddy|homelab)'
```

**A reinstall destroys the node identity**: mint a fresh single-use preauthorized
`tag:vps` key in the Tailscale console, and without the admin login and its 2FA
recovery codes the box never rejoins.

## Bootstrap the fresh edge

`infra/scripts/edge-bootstrap.sh` runs on the box as root, refuses a bad value before it
writes anything, and is idempotent. Have the values at hand before it: the
preauthorized `tag:vps` auth key, the `SMORTRESS_FQDN` and the ACME address, plus
Caddy's data directory from the recovery kit. The edge keeps the host key sshd made on the box, so a reinstall
presents a new one.

Before the builder-aware Caddyfile is installed, stage the public builder's two
trust roots and two bridge client certificates under `/etc/caddy/builder`. They
come from the step-ca operator state on smortress (`hosts/server/runbook.md`,
"5.30 Deploy the public builder and step-ca"): copy the six files in
`/root/edge-builder/` to `/root/edge-builder/` on this box, then install them
`root:caddy 0640` in the directory Caddy reads:

```sh
sudo install -d -m 0750 -o root -g caddy /etc/caddy/builder
sudo install -m 0640 -o root -g caddy /root/edge-builder/pr-root.crt /etc/caddy/builder/pr-root.crt
sudo install -m 0640 -o root -g caddy /root/edge-builder/main-root.crt /etc/caddy/builder/main-root.crt
sudo install -m 0640 -o root -g caddy /root/edge-builder/pr-bridge.crt /etc/caddy/builder/pr-bridge.crt
sudo install -m 0640 -o root -g caddy /root/edge-builder/pr-bridge.key /etc/caddy/builder/pr-bridge.key
sudo install -m 0640 -o root -g caddy /root/edge-builder/main-bridge.crt /etc/caddy/builder/main-bridge.crt
sudo install -m 0640 -o root -g caddy /root/edge-builder/main-bridge.key /etc/caddy/builder/main-bridge.key
sudo rm -rf /root/edge-builder
```

The roots and bridge certificates are what make `builder.sammohr.dev` verify a
PR or main client certificate, strip `/ca/pr/` or `/ca/main/` to the matching
step-ca API, and re-originate mTLS to NativeLink's separate PR/main loopback
listeners; without them `caddy validate` refuses the config. On an existing
edge, stage the files and re-run `edge-bootstrap.sh` (with empty stdin, keeping
the stored auth key) **before** the builder Caddyfile is merged, so
`/etc/caddy/site.env` gains the six builder Service upstreams first. On a fresh
edge, stage them before the bootstrap below.

The first session is the only one on the public side: sshd accepts the key from the
Ignition document and nothing else, and firewalld publishes 22 until
`tailscale-up.service` has joined the tailnet.

```sh
# The script needs no sibling file: the libraries it sources are the image's own,
# at the paths the image's programs use.
scp infra/scripts/edge-bootstrap.sh root@192.236.188.99:/root/          # the box's address
scp <kit>/ssh_host_ed25519_key <kit>/ssh_host_ed25519_key.pub \
  root@192.236.188.99:/root/kit/
ssh root@192.236.188.99
SMORTRESS_FQDN=smortress.stonecat-jazz.ts.net EDGE_ACME_EMAIL=you@example.com \
  /root/edge-bootstrap.sh <<'EOF'
TS_AUTHKEY=tskey-auth-…
EOF
```

**The key is on stdin and never in argv**: an argument is in
`/proc/<pid>/cmdline` for every user on the box and in the shell's history, and a
here-document is in neither. `TS_AUTHKEY` is the preauthorized `tag:vps` key, typed
once; the box keeps it root-only at `/etc/homelab/tailscale-authkey`, and the join
unit re-runs on every boot until the node has enrolled.

**A fresh or reinstalled edge boots degraded until Materia's first remote sync**:
its Caddyfile, static site, `caddy-apply` program and copyparty/recovery units
are generated Materia component state, so before the controller syncs them there
are no routes and no recovery services. `gateway-update.service` runs at boot
with the published repository over HTTPS and writes
`/var/lib/materia/first-sync.complete` only after a successful sync;
`greenboot-healthcheck.service` is ordered after the controller and waits for
that marker before probing the routes and services. A failed sync pages through
`OnFailure=deploy-page@%n.service`, and `gateway-update.timer` retries at 04:30.
The image ships **no edge sysext and no baseline DDI**: the first boot no longer
requires a complete offline edge runtime.

**A popped edge yields no corpus access until the sync lands**: the reader's
program and the encrypted R2 credential are image content, the reader and file
server units are the component's, and the blob is the image's, so a rebuild
restores them with no operator step beyond the image's own blob after the first
sync (`docs/recovery.md`).

**A rotated operator key reaches a running edge only by hand**: the Ignition
document is read at first boot, so `hosts/edge/ignition/edge.json` covers a fresh
install and nothing re-reads it afterwards. To rotate the login key on a live box,
replace it in both paths sshd reads (`/root/.ssh/authorized_keys` and
`/root/.ssh/authorized_keys.d/ignition`) over the tailnet in the same change that
lands the new key in Ignition, then verify a new session before dropping the old
line.

What it refuses, before writing anything: an `SMORTRESS_FQDN` with no tailnet
domain, a missing `EDGE_ACME_EMAIL`, a key that is not `tskey-`-shaped, a secret
carrying whitespace, and `caddy validate` on the values about to be installed.

A re-run converges the derived files and leaves every secret already written alone;
a value for a file that holds a different one is refused, and `--force` is what
rotates it. Then prove the box from a checkout — and if this box's public IPv4 is
not the one committed in `infra/tofu/terraform.tfvars`, update `edge_ipv4` and apply
**before** the probe, or the probe measures the old box:

```sh
infra/scripts/verify-fleet.sh
```

**Issuance needs the public name**: ACME resolves a name before it can validate it,
so while the record is proxied or points elsewhere the order fails and Caddy keeps
retrying. A new box or an `edge_ipv4` change is followed by a wait, not a config
edit. A 502 on `recovery` while `photos` works is the reader or the file server
on this box, never the tailnet: both are loopback services on this host, and
`systemctl status recovery.service copyparty.service` names
which one stopped.

**10 TB/month is a null-route, not a throttle**: over the allowance RackNerd
suspends the service, which takes both public names down while every tailnet route
stays up — the same allowance is why this box advertises no exit node.

## The personal site on the apex

`sammohr.dev` is the personal site, and its bytes are generated Materia edge
component content: `apps/gateway/gateway.pkl` reads `apps/gateway/site/` into
`apps/materia/components/gateway/site/`, Materia installs it under
`/var/lib/materia/components/gateway/site/`, and the component's Caddyfile apex
block serves that directory with `file_server` and the CSP, Referrer-Policy and
X-Content-Type-Options headers the retired personal-site image carried. There is
no Service, no upstream and no runtime config: changing the site is an edit to
`apps/gateway/site/`, `mise run materia-render`, and a merge; the next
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
`docs/recovery.md`; this section is the part an operator does at the console.

| Unit | Port | Job |
| --- | --- | --- |
| `recovery.service` | `127.0.0.1:9898` | decrypt the blob, unlock, `GET /auth`, `GET /health`, `POST /lock` |
| `copyparty.service` | `127.0.0.1:3923` | list, stream, archive and speak WebDAV over the view, read-only |

Both run as `User=caddy`, because a non-root FUSE mount is visible only to the
mounting user: the same user is what makes the view readable without
`allow_other` and without the bootc-frozen `/etc/fuse.conf`. The reader carries
**no** `ProtectSystem`, `PrivateTmp` or `ReadWritePaths` -- each of those gives
the unit a private mount namespace, and a restic mount inside one is invisible to
the file server -- and `hosts/edge/check.sh` refuses a unit that regains one.
The file server keeps its full sandbox: it mounts nothing.

The reader's only credential is
`/usr/share/homelab/recovery.secret`, the public ciphertext blob in the image;
`/etc/homelab/recovery.secret` overrides it when an operator has put one there.
No file on this box holds the family password: it arrives with each request and
is used to derive the blob's key, and only a hash of the request header is kept. `/var/cache/recovery`
is restic's cache and holds the repository's encrypted pack and index copies only.

Prove the reader locally before blaming the network:

```sh
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9898/health   # 200
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3923/   # 404 until the first unlock builds the view
curl -sI https://recovery.sammohr.dev | head -3
# HTTP/2 401 and WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"
systemctl status recovery.service copyparty.service
journalctl -b -u recovery.service -u copyparty.service -n 30 --no-pager
```

After a login, the view exists on this host and the operator can read it without
a browser:

```sh
findmnt /run/recovery/mnt          # the restic FUSE mount, mounted on the host
sudo ls /run/recovery/view         # /raw, /state, ... one per service path
sudo ls /run/recovery/view/raw | head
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
gh workflow run publish-edge-image.yml --repo smores56/homelab --ref main
gh run watch "$(gh run list --workflow publish-edge-image.yml --limit 1 \
  --json databaseId --jq '.[0].databaseId')"
```

**The box pulls it at 03:30, not at the dispatch.**
`image-update.timer` fires at 03:30 and starts `image-update.service`, whose
whole `ExecStart` is `bootc upgrade --apply --soft-reboot=auto`: the deployment
tracks the published tag (`edge:latest`), so the pull follows it, stages what it
finds, and `--apply` takes the restart only when the run staged something -- a
soft reboot when the new deployment allows one, a full reboot when it does not
(§Soft reboot, below). Nothing on the box polls GitHub
or a release feed; the timer is the only trigger, and the published tag is the
reference. 03:30 is when the box moves, and greenboot judges that boot.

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

### One-time: move the box from a digest-pinned deployment to the tag

A box installed before this rule runs `edge@sha256:…`, and `bootc upgrade` against
a digest re-resolves the same digest forever. Move it once, by hand:

```sh
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/edge:latest
sudo bootc status               # the deployment now names edge:latest
```

`bootc switch` uses the running host's policy, and this image ships the one that
trusts the repository, so the switch verifies the signature it pulls.

- [ ] **Not yet proved on this host (spike):** `bootc upgrade --check` follows
      `edge:latest` and reports an update after a publish, and an unsigned build
      of the repository is refused by the policy on the same pull. Until that
      line is ticked, the fallback is the digest-resolved switch this runbook used
      to describe.

**An update that fails pages.** The unit carries
`OnFailure=deploy-page@%n.service`, which runs `/usr/libexec/deploy-page`: the
page names the failed unit and carries the tail of its status. The page unit is
rendered into the image from `infra/lib/systemd/units/deploy-page@.service.in`, the same body
the server runs, with this host's values from `infra/lib/hosts.d/edge.env`. Its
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
`200` for its policy path, `caddy`, `recovery` and `copyparty` active, and the
tailnet joined. The names Caddy proxies to smortress (`photos.sammohr.dev`,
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

The Caddy configuration, static site, `caddy-apply` program and the
copyparty/recovery units are generated Materia component state, not image content
and not a sysext. `apps/gateway/gateway.pkl` assembles them into the `gateway` component;
`mise run materia-render` writes `apps/materia/components/gateway/`, and
`gateway-update.service` installs that repository tree from
`https://github.com/smores56/homelab` at subpath `apps/materia` for `smoresnet`.
The image keeps the boot contract: firewalld, the tailnet join, the boot
counter, sshd, the reader program/blob, the Materia controller and the greenboot
ordering drop-in. A route, site, apply-program or unit change is a Materia sync,
not an image rebuild and no reboot.

**The first boot is network-first.** With no edge sysext and no baseline DDI,
the controller's first successful run is what puts the component files under
`/var/lib/materia/components/gateway/`, installs `caddy-apply.sh` under
`/var/lib/materia/scripts/` and enables the component units. It writes
`/var/lib/materia/first-sync.complete` only after that run exits 0; until then
the edge may boot degraded, and greenboot waits for the marker instead of
requiring a complete offline runtime. `gateway-update.timer` runs the same
controller at 04:30 `America/New_York` (with a 300 s randomized delay) for
steady-state changes.

**A resource change restarts the lazy apply unit.** The component manifest
declares `caddy-apply.service` as a disabled lazy oneshot and lists the Caddyfile,
the site files, the script and the unit in its `RestartedBy` trigger, so Materia
restarts it only when one of those resources changes. The apply program:

1. exits 0 without starting Caddy while `/etc/caddy/site.env` is absent (a fresh
   sync before `edge-bootstrap.sh` is a step not taken yet, not a fault);
2. runs `caddy validate` on `/var/lib/materia/components/gateway/Caddyfile` with
   `/etc/caddy/site.env`, so a parse error leaves the running configuration in
   service and fails the run into `OnFailure=deploy-page@%n.service`;
3. restarts `caddy.service` (the unit clears `ExecReload`, the file sets
   `admin off`, so a restart is the only load); and
4. asks every owned name for the status and redirect target it owns, failing if
   one is wrong, and probes `photos`, `opds` and `recovery` once as advisory
   lines because their status is smortress's. `builder.sammohr.dev` is an owned
   name: without a client certificate it must answer `403`, the CA paths stay
   reachable without one, and the client-certified gRPC routes are proved by the
   builder's live checks, never by the unauthenticated probe.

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

The component units are enabled by Materia (`copyparty.service`,
`recovery.service`), and `caddy-apply.service` is lazy and disabled. A unit
change is verified with `systemctl status`, not by hand-enabling it. The
component's install is under `/var/lib/materia/components/gateway/` with Caddy's
drop-in pointing at `/var/lib/materia/components/gateway/Caddyfile`; an old
`/usr/share/homelab/Caddyfile`, `/var/lib/extensions/edge.sysext.raw` or
`/usr/libexec/caddy-apply` is not part of the current deployment.

### Daily deploy and greenboot rollback drill (edge)

The server's drill (`hosts/server/runbook.md`, "4.10 Daily deploy and greenboot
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
`systemctl mask caddy` followed by a reboot, unmasked afterwards.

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
(`infra/scripts/reboot-report.sh --host edge --restarts <dump>`); CI cannot reach the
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

### Move the box into the homelab namespace (copy-first cutover)

The live edge predates the shared `homelab` namespace and the current boot
plane. The cutover is copy-first: the old state is copied to `/etc/homelab` and
`/var/lib/homelab`, the deployment switches to `edge:latest`, and the legacy
paths are removed only after the new boot is green. An automatic or manual
rollback therefore still finds a working `/etc` until cleanup; after cleanup the
root-only backup is the recovery path.

The commands run from a checkout on the box. The credential values are the
operator's: this runbook carries no ping URL, auth key or recovery blob.

#### 1. Preflight and back up

Inventory the old deployment, prove DNS for every public name, record the three
acceptance codes, and read the extension state before changing anything. The
old box does not serve `bootstrap` or `mta-sts`, so those two are checked for
DNS here and for certificates in step 4.

<!-- names:legacy -->
```sh
hostname
sudo bootc status
systemctl list-units 'smoresnet-*'
systemctl list-timers --all
systemd-sysext status
sudo ls -l /etc/smoresnet /etc/caddy /var/lib/extensions
sudo ls -l /var/lib/extensions/edge.sysext.raw*
for d in /usr/share/smoresnet /usr/share/homelab; do
  printf '%s: ' "$d"; sudo test -d "$d" && echo present || echo absent
done
sudo tailscale status --json
```

```sh
for name in bootstrap photos opds recovery mta-sts resume keyboards; do
  printf '%-10s %s\n' "$name" "$(dig +short "$name.sammohr.dev")"
done
printf '%-10s %s\n' sammohr.dev "$(dig +short sammohr.dev)"

for name in photos opds recovery; do
  printf '%-10s ' "$name"
  curl -sS -o /dev/null -w '%{http_code}\n' "https://$name.sammohr.dev"
done
```

Expected: the public names' A records at the edge's IPv4 (`infra/tofu/terraform.tfvars`,
`edge_ipv4`), and `photos` 200, `opds` 401, `recovery` 401. Confirm the current
`smoresnet-boot` healthchecks check and keep its ping URL at hand; the old line
may point at a different check, and the URL is never committed.

Take the root-only backup now, before staging anything. It is the rollback
material for both `/etc` and the extension:

<!-- names:legacy -->
```sh
backup=/root/edge-cutover-$(date -u +%Y%m%dT%H%M%SZ)
sudo install -d -m 0700 "$backup"
sudo tar -C / -czf "$backup/state.tgz" \
  etc/smoresnet \
  etc/caddy/edge.env \
  etc/tmpfiles.d/smoresnet-edge.conf \
  var/lib/smoresnet \
  var/lib/extensions
sudo tar -tzf "$backup/state.tgz" | LC_ALL=C sort | sudo tee "$backup/state.paths" >/dev/null
sudo sha256sum "$backup/state.tgz" | sudo tee "$backup/state.tgz.sha256"
```

Prove the archive lists the old paths, and read the digest it recorded:

```sh
sudo cat /root/edge-cutover-*/state.paths
sudo cat /root/edge-cutover-*/state.tgz.sha256
```

#### 2. Stage the copies

Copy every operator file; move nothing. The old deployment keeps serving from
the old paths until the switch, and a failed new boot still finds them.

<!-- names:legacy -->
```sh
sudo install -d -m 0700 /etc/homelab
sudo install -d -m 0755 /var/lib/homelab

sudo cp -a /etc/smoresnet/notifications.yaml /etc/homelab/notifications.yaml
# the old key was edge-boot; the page reads smoresnet-boot
sudo sh -c 'umask 077; grep -q "^smoresnet-boot:" /etc/homelab/notifications.yaml ||
  printf "smoresnet-boot: %s\n" "<ping url>" >>/etc/homelab/notifications.yaml'
sudo chown root:root /etc/homelab/notifications.yaml
sudo chmod 0600 /etc/homelab/notifications.yaml

sudo cp -a /etc/smoresnet/tailscale-authkey /etc/homelab/tailscale-authkey
sudo chmod 0600 /etc/homelab/tailscale-authkey
sudo sh -c 'test ! -e /etc/smoresnet/recovery.secret ||
  cp -a /etc/smoresnet/recovery.secret /etc/homelab/recovery.secret'

sudo cp -a /var/lib/smoresnet/tailscale-enrolled /var/lib/homelab/tailscale-enrolled
sudo cp -a /var/lib/smoresnet/tailnet-node-id /var/lib/homelab/tailnet-node-id

sudo install -m 0640 -o root -g caddy /etc/caddy/edge.env /etc/caddy/site.env
```

The notification copy keeps the old line and gains the current one; the page
reads only `smoresnet-boot`. A plain copy that leaves only the old key makes
every page a silent exit 0. The environment file must be `0640 root:caddy`, or
the unit's `EnvironmentFile` and `caddy-apply` cannot read it.

Prove the copies without touching the old paths:

<!-- names:legacy -->
```sh
sudo grep -q '^smoresnet-boot:' /etc/homelab/notifications.yaml && echo notifications-staged
sudo test -e /var/lib/homelab/tailscale-enrolled && echo marker-staged
sudo cmp /etc/caddy/edge.env /etc/caddy/site.env && echo site-env-identical
sudo stat -c '%a %U:%G %n' /etc/homelab/notifications.yaml \
  /etc/homelab/tailscale-authkey /etc/caddy/site.env
for name in photos opds recovery; do
  printf '%-10s ' "$name"
  curl -sS -o /dev/null -w '%{http_code}\n' "https://$name.sammohr.dev"
done
```

Expected: `notifications-staged`, `marker-staged`, `site-env-identical`,
`600 root:root`, `600 root:root`, `640 root:caddy`, and the three codes from
step 1.

#### 3. Quarantine the legacy extension

The current image has no edge sysext and no baseline DDI: its runtime comes from
the generated Materia component. The old image used
`/var/lib/extensions/edge.sysext.raw`, so an old payload left at the active path
would be a stray extension to the new deployment and a rollback target to keep
intact. Preserve it as the extension half of the rollback and make the active
path absent:

<!-- names:legacy -->
```sh
sudo systemd-sysext status
sudo ls -l /var/lib/extensions/edge.sysext.raw*
sudo sh -c '[ ! -e /var/lib/extensions/edge.sysext.raw ] ||
  mv -f /var/lib/extensions/edge.sysext.raw /var/lib/extensions/edge.sysext.raw.legacy'
sudo test ! -e /var/lib/extensions/edge.sysext.raw && echo legacy-extension-quarantined
sudo ls -l /var/lib/extensions/
```

Leave `edge.sysext.raw.prev` where it is. Do not refresh the merged view now:
the old deployment keeps serving what it merged until the reboot.

#### 4. Stop the old timers and pre-warm the certificates

The old update timer would switch the box back to a digest and the old
extension timer would merge a payload the new image does not read. Stop and
mask both before the switch, and leave them masked:

<!-- names:legacy -->
```sh
sudo systemctl stop smoresnet-platform-update.timer smoresnet-sysext-update.timer
sudo systemctl mask smoresnet-platform-update.timer smoresnet-sysext-update.timer
systemctl is-enabled smoresnet-platform-update.timer smoresnet-sysext-update.timer
```

Expected: `masked` twice.

`bootstrap` and `mta-sts` have no certificate in `/var/lib/caddy` yet, and the
new Caddyfile disables the HTTP challenge, so a temporary Caddy must own 443
and order both before the cutover boot. The new configuration is the checkout's,
not the old image's:

```sh
sudo install -d -m 0755 /run/caddy-prewarm
sudo install -m 0644 apps/materia/components/gateway/Caddyfile /run/caddy-prewarm/Caddyfile
sudo install -m 0640 -o root -g caddy /etc/caddy/site.env /run/caddy-prewarm/site.env
```

Stop the old Caddy, run the new Caddyfile under the same account and storage
directory, and watch the orders:

```sh
sudo systemctl stop caddy.service
sudo systemd-run --unit=caddy-prewarm \
  --property=User=caddy --property=Group=caddy \
  --property=AmbientCapabilities=CAP_NET_BIND_SERVICE \
  --property=EnvironmentFile=/run/caddy-prewarm/site.env \
  --property=WorkingDirectory=/var/lib/caddy \
  /usr/bin/caddy run --environ --config /run/caddy-prewarm/Caddyfile --adapter caddyfile
sudo journalctl -fu caddy-prewarm.service
```

In a second shell, wait for both certificates to appear:

```sh
sudo ls -d /var/lib/caddy/.local/share/caddy/certificates/*/bootstrap.sammohr.dev
sudo ls -d /var/lib/caddy/.local/share/caddy/certificates/*/mta-sts.sammohr.dev
```

Then stop the temporary unit and put the old Caddy back for the remainder of
the window:

```sh
sudo systemctl stop caddy-prewarm.service
sudo systemctl reset-failed caddy-prewarm.service
sudo systemctl start caddy.service
```

Both certificates live under `/var/lib/caddy`, which the new image keeps at the
same path. Skipping this step makes the first cutover boot order inside the
healthcheck's 120 s assertion budget (inside its 600 s unit timeout); one
rollback and a green retry is the accepted failure, which is why the step is
here.

#### 5. Switch to the tag and take the full reboot

The old image's bootc has no soft-reboot path. Switch once to the published tag;
the switch stages the deployment, so the cutover boot is a full reboot. Confirm
the switch with `bootc status`, then reboot:

```sh
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/edge:latest
sudo bootc status
sudo systemctl reboot
```

`bootc switch` uses the running host's policy, so the pull verifies the
repository's signature. If this bootc version tries a soft reboot instead of
staging, force the full one (§Soft reboot).

#### 6. Verify the new deployment, then sweep

Only a green greenboot verdict and five answering names allow cleanup:

```sh
sudo bootc status                     # names edge:latest, not @sha256:
systemctl list-timers image-update.timer gateway-update.timer
sudo systemctl cat image-update.service
sudo systemctl cat gateway-update.service
ls -l /var/lib/materia/first-sync.complete
sudo cat /var/lib/materia/components/gateway/MANIFEST.toml
systemctl status caddy.service recovery.service copyparty.service
sudo systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service
```

Expected: the booted deployment names `edge:latest`; both timers are active;
`image-update.service` carries
`ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto` and
`OnFailure=deploy-page@%n.service`; the first Materia sync has completed (the
marker exists and the component manifest is installed); Caddy, recovery and
copyparty are active; the healthcheck is `success`/`0`.

```sh
for name in bootstrap photos opds recovery mta-sts resume keyboards; do
  printf '%-10s %s\n' "$name" "$(dig +short "$name.sammohr.dev")"
done
printf '%-10s %s\n' sammohr.dev "$(dig +short sammohr.dev)"

for name in photos opds recovery; do
  printf '%-10s ' "$name"
  curl -sS -o /dev/null -w '%{http_code}\n' "https://$name.sammohr.dev"
done
printf '%-10s ' bootstrap
curl -sS -o /dev/null -w '%{http_code}\n' https://bootstrap.sammohr.dev
curl -sS -o /dev/null -w '%{http_code}\n' https://sammohr.dev/
curl -sS -o /dev/null -w '%{http_code}\n' https://resume.sammohr.dev/
curl -sS -o /dev/null -w '%{http_code}\n' https://keyboards.sammohr.dev/
curl -fsS https://mta-sts.sammohr.dev/.well-known/mta-sts.txt
infra/scripts/verify-fleet.sh
```

Expected: `photos` 200, `opds` 401, `recovery` 401, `bootstrap` 302, and the
MTA-STS policy body. A rollback here means the cutover boot did not serve; do
not clean up.

Once green, remove the legacy state and sweep the `/etc` links the old image
left behind:

<!-- names:legacy -->
```sh
sudo rm -rf /etc/smoresnet
sudo rm -f /etc/caddy/edge.env /etc/tmpfiles.d/smoresnet-edge.conf
sudo rm -rf /var/lib/smoresnet
sudo find /etc/systemd/system -xtype l -delete
sudo systemctl daemon-reload
```

The masks survive the sweep because they point at `/dev/null`; they keep the old
digest updater and the old extension timer off if a rollback boots the old
deployment. Prove the cleanup:

<!-- names:legacy -->
```sh
sudo test ! -e /etc/smoresnet &&
  sudo test ! -e /etc/caddy/edge.env &&
  sudo test ! -e /etc/tmpfiles.d/smoresnet-edge.conf &&
  sudo test ! -e /var/lib/smoresnet &&
  echo legacy-paths-gone
sudo find /etc/systemd/system -xtype l     # no output
systemctl is-enabled smoresnet-platform-update.timer smoresnet-sysext-update.timer   # masked
```

Keep the backup and the preserved legacy extension until the first scheduled
03:30 window after the cutover has been green. That window is the proof the new
update path works:

```sh
journalctl -u image-update.service --no-pager -n 80
sudo bootc upgrade --check
```

#### 7. Rollback

**Automatic.** A red greenboot check boots the previous deployment. The copies
made in step 2 are what let that boot work: the old image still finds its
environment file, operator files, enrollment marker and tmpfiles fragment, and
the masked timers keep its nightly digest switch from reapplying the broken
image. The current image installs no baseline, so the preserved legacy extension
is the old deployment's runtime; restore it after the rollback boot:

<!-- names:legacy -->
```sh
sudo cp -f /var/lib/extensions/edge.sysext.raw.legacy /var/lib/extensions/edge.sysext.raw
sudo systemd-sysext refresh
sudo systemctl restart caddy.service
```

**Manual, before cleanup.** Stage the rollback, restore the extension, and
reboot:

<!-- names:legacy -->
```sh
sudo bootc rollback
sudo systemctl stop sysext-update.timer
sudo cp -f /var/lib/extensions/edge.sysext.raw.legacy /var/lib/extensions/edge.sysext.raw
sudo systemd-sysext refresh
sudo systemctl restart caddy.service
sudo systemctl reboot
```

`bootc rollback` reverts `/usr` only. The old extension is the part it does not
restore, and `systemd-sysext refresh` is what merges it back before the reboot.

**After cleanup.** The old `/etc` is gone, so restore the backup first, then
roll back:

<!-- names:legacy -->
```sh
backup=$(sudo ls -d /root/edge-cutover-* | tail -1)
sudo tar -C / -xzf "$backup/state.tgz"
sudo bootc rollback
sudo systemctl reboot
```

The archive carries `edge.sysext.raw` as it was before step 3, so the old
deployment boots with its own extension as well as its own `/etc`. The new
deployment's `/var/lib/materia` component files are harmless state the old
deployment does not read. Prove Caddy after that boot:

```sh
sudo systemd-sysext status
systemctl status caddy.service
```

**Rollback loop guard.** Leave the old timers masked after any rollback until a
replacement image is published. Unmasking them lets the old deployment's 03:30
digest switch reapply the same broken image.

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
  `infra/tofu/terraform.tfstate` in a checkout is an orphan a later `init` offers to copy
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
for name in bootstrap photos opds recovery builder mta-sts resume keyboards sammohr; do
  sudo rm -rf /var/lib/caddy/.local/share/caddy/certificates/*/"$name.sammohr.dev"
done
sudo systemctl restart caddy.service
```

Prove the leaf is P-384 and the handshake is TLS 1.3:

```sh
for name in bootstrap photos opds recovery builder mta-sts resume keyboards sammohr; do
  echo | openssl s_client -connect "$name.sammohr.dev:443" -servername "$name.sammohr.dev" 2>/dev/null \
    | openssl x509 -noout -text | grep -E 'Public-Key|Signature Algorithm' | head -2
done
```

`caddy-apply` validates the installed Caddyfile before it restarts, so a parse
error keeps the previous certificate and configuration in service.

## The public builder on this box

`builder.sammohr.dev` is the public gRPC endpoint in front of NativeLink and
the two stateless step-ca APIs. Caddy uses the normal public ACME P-384
certificate for the name and asks for a client certificate with
`verify_if_given`, trusting only `/etc/caddy/builder/pr-root.crt` and
`/etc/caddy/builder/main-root.crt`. The CA routes `/ca/pr/*` and `/ca/main/*`
are reachable without a client certificate so a GitHub Actions job can exchange
its OIDC token for a one-hour certificate; every gRPC route requires a client
certificate whose issuer is the matching PR or main intermediate, and Caddy
re-originates the connection with that tier's bridge certificate to NativeLink.
`Execution`, `Capabilities` and `/google.longrunning.Operations/` go to the tier's
scheduler execution listener, while CAS, Action Cache and ByteStream go to its
cache listener. The worker, admin and health APIs on smortress are never proxied
here.

The six Service upstreams in `/etc/caddy/site.env` are raw TCP
`https://builder-pr-ca.<tailnet>.ts.net` and siblings, each backed by a
loopback publish on smortress through Tailscale Serve. The CA files, their
operator generation, the CRL and NativeLink restart contract, and the 90-day
static-certificate fallback are in `hosts/server/runbook.md`, "5.30 Deploy the
public builder and step-ca"; Vault is not used.

Prove the public half once the Caddyfile and `site.env` are installed:

```sh
curl -sS -o /dev/null -w '%{http_code}\n' https://builder.sammohr.dev/   # 403 without a client certificate
curl -fsS https://builder.sammohr.dev/ca/pr/roots.pem | openssl x509 -noout -subject
curl -fsS https://builder.sammohr.dev/ca/main/roots.pem | openssl x509 -noout -subject
```

The subjects are `O=Nativelink PR, CN=Nativelink PR Root CA` and
`O=Nativelink Main, CN=Nativelink Main Root CA`; a client certificate from the
PR root cannot reach the main handlers, and the issuer mismatch is a `403`.

## The bootstrap installer name

`bootstrap.sammohr.dev` is the stable URL a fresh personal machine reads:
`curl -fsSL https://bootstrap.sammohr.dev | sh`. Like the other public names it
is a grey-cloud A record at this box (`infra/tofu/cluster.tf`, `edge_hosts`), and Caddy
answers it with a 302 to
`https://raw.githubusercontent.com/smores56/homelab/main/user/scripts/bootstrap.sh`.
The script lives in this repository's `user/` domain, so this name redirects
rather than carrying a copy that would drift; the redirect target is the one
place a machine file names the human-interactive domain, and
`infra/scripts/check/conventions.sh` carries the exception (`docs/conventions.md`,
"The boundary").

**A push to `main` that touches `user/scripts/bootstrap.sh` is privileged code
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
`user/scripts/bootstrap.sh` in this repository.

`curl -fsSL ... | sh` exits 0 even when `curl` fails, because `sh` reads an empty
stream and succeeds; a failed install then looks like a successful no-op. Run it
under `set -o pipefail` (or `curl -fsSO` first) when the exit status matters.

## Mail for the apex and subdomains

`sammohr.dev` takes its mail from Fastmail, and `infra/tofu/mail.tf` is the whole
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
   (`apps/materia/components/gateway/Caddyfile`) answering a policy that names both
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

DMARC is `p=none` for the first week. The `rua` in `infra/tofu/mail.tf` is what makes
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
