# Offline recovery kit

The kit is the only thing that has to survive every machine. If the host, its
disks and the password manager were all unavailable at once, this is what
rebuilds access. Two copies, both offline-capable: one item in Bitwarden
(fields and small files) and one printed copy stored with the YubiKey PUK.

Rules that make it a kit rather than a list:

- No backup contains the only copy of anything needed to read that backup.
- Every value is recorded once, in one place, and referenced here rather than
  duplicated into chat, issues or a runbook.
- An item is only "in the kit" after a cold restore used it. Adding a row
  without the drill is the same as not having it.

The drill has to be possible on a machine with nothing installed, so the kit
also says how to get the tools: restic 0.19.1, the version that wrote the
legacy repositories, or the distro package, and `postgresql-client` when a dump
needs `pg_restore`.

## Items

The table is the kit manifest: one row per thing the kit carries, and the
runbook named below is where each row is spent.

| Item | Why recovery needs it | In the kit since |
| --- | --- | --- |
| Restic password — legacy repositories | opens `/var/backup/restic` and `restic-backup` in R2; the same password protects the `trees/*` repositories | 2026-11-15 (T0) |
| Legacy repository URIs | `/var/backup/restic` on the HDD, and `s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/restic-backup` including its `trees/{immich,opdshelf,navidrome,graphiti}` sub-repositories | 2026-11-15 (T0) |
| R2 access key id + secret — legacy | reads the offsite repository without smortress | 2026-11-15 (T0) |
| HDD LUKS passphrase | opens `/var/backup` on a replacement host | 2026-11-15 (T0) |
| 980 root LUKS passphrase (current install) | reads the legacy OS disk before it is wiped | 2026-11-15 (T0) |
| 970 LUKS passphrase (current rollback disk) | opens the old-generation rollback before it is converted into the SSD repository | 2026-11-15 (T0) |
| smortress SSH host private key | the host's SOPS age identity: the single `AGE-SECRET-KEY-PQ-` line in `/var/lib/homelab/age/keys.txt` (classic identity removed 2026-12-06), and the identity a reinstall restores before sshd starts | 2026-11-15 (T0) |
| SOPS admin age identity | PQ only (`age1pq`): decrypts the central SOPS vault at `units/materia/state/secrets/vault.yml`; the passphrase-encrypted copy per machine holds one `AGE-SECRET-KEY-PQ-` line (classic line removed 2026-12-06) | existing |
| YubiKey restore bundle (FIDO2 credential records) | FIDO2 credential handles; PIV keys cannot be exported and are unaffected | existing |
| New 980 root LUKS passphrase | offline unlock of the new OS disk (Tang + TPM2 is the unattended path) | T2 |
| New 980 data LUKS passphrase | offline unlock of the data pool (`tank`) | T2 |
| cosign signing key | re-signs a derived image when CI is unavailable | T2 |
| sysext verity private key + certificate | re-signs the laptop's runtime layer DDIs by hand, and the public half is the only thing its merge trusts; the pair is CI's `SYSEXT_VERITY_KEY`/`SYSEXT_VERITY_CERT` | T11 |
| Tang JWK key set + thumbprint | every `.jwk` under `/var/db/tang`, as file attachments on this item with names unchanged: the signing key whose private `d` signs the advert, the exchange key whose private `d` derives the Clevis secret, and any retired key (leading `.`) a still-bound token names. The advert thumbprint is a custom field. This is the second factor for every Clevis-bound disk; losing it means regenerating the set and re-binding each token at a console (`units/hosts/tang/runbook.md` §5) | T5 |
| Tang rebuild inputs | the SmoresNet WiFi PSK and the `smores` account's sha512crypt hash (`hosts.server.smores.password_hash` in the central vault), as file attachments named `wifi-psk` and `password-hash`. The renderer reads them from `units/hosts/tang/state/ignition/operator/` on every card write, and a re-image cannot recover them from the image; the runbook attaches them before the Debian card is retired (`units/hosts/tang/runbook.md` §1 and §11) | T5 |
| Restic password — new repositories | one password, one file: `/run/homelab/secrets/restic-password.yaml`, decrypted at boot, opens `ssd`, `hdd` and `r2` | T3 |
| Repository URIs — new | `/var/lib/restic/ssd`, `/var/lib/restic/hdd`, and `s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`. One snapshot is one service, tagged `unit:<service>`, `verified` and `host:smortress`, and records that service's stable paths: `/raw/<group>` and `/state/<path>` (`/raw/photos`, `/state/immich`), the names `units/boot-helper/src/homelab/boot_helper/storage.py` declares. A snapshot from before SDLC #1380 T2..T4 recorded `/<group>` and `/lib/<path>` (`/photos`, `/lib/immich/postgres`), and one from before 2026-11-30 recorded `<mountpoint>/.zfs/snapshot/<backend>`; the reader maps both to the stable paths (`units/recovery/README.md`), and a restore reads the snapshot's own paths | T3 |
| R2 read-only recovery token | sealed with the restic password in the edge's public blob (`units/recovery/README.md`); cannot delete offsite data | T4 |
| Recovery login | `recovery.sammohr.dev`: no Cloudflare account or login, and no setup beyond the URL. The username is `sam@sammohr.dev`; the family password is the only credential, and it is also what decrypts the blob that holds the restic password and the read-only R2 token | T4 |
| RackNerd ctrl login + 2FA recovery codes | the only way to reinstall the edge VPS or open its console; without them a dead edge is a support ticket | T1 |
| Tailscale admin login + 2FA recovery codes | a reinstall destroys the edge's node identity, and rejoining needs a new preauthorized `tag:vps` key minted in that console | T1 |
| Edge Caddy data directory | `/var/lib/caddy/.local/share/caddy`: the ACME account key and the two certificates, so a rebuild re-issues nothing (`units/hosts/edge/runbook.md`) | T1 |
| This kit and the four host runbooks | printed set: this page, `units/hosts/server/runbook.md`, `units/hosts/laptop/runbook.md`, `units/hosts/edge/runbook.md`, `units/hosts/tang/runbook.md` | T0 |

## Where each row is used

Every item is only real when a procedure spends it. The runbook that spends it:

| Recovery | Runbook |
| --- | --- |
| Reinstall smortress from the image, and the passphrases the install adds | `units/hosts/server/runbook.md`, "1. Install the server from the image" |
| Unlock a disk by hand when Tang and TPM2 are both unavailable | `units/hosts/server/runbook.md`, "1.6 Add the offline recovery passphrases" |
| Restore a service from Restic | `units/hosts/server/runbook.md`, "6.1 Restore an application by hand" |
| Read the backups without smortress, through the reader on the edge | `units/recovery/README.md`, and `units/hosts/edge/runbook.md`, "The recovery reader on this box" |
| Rebuild the edge VPS from the image and its Caddy data directory | `units/hosts/edge/runbook.md`, "Install the edge from the live ISO" and "Bootstrap the fresh edge" |
| Rejoin the edge to the tailnet with a new `tag:vps` key | `units/hosts/edge/runbook.md`, "Bootstrap the fresh edge" |
| Unlock the laptop's disk and repair its sudo gate | `units/hosts/laptop/runbook.md`, "1. Enrol the key for disk unlock" and "2. The key for sudo, polkit and the lock screen" |
| Re-sign a derived image when CI is unavailable | `units/hosts/server/runbook.md`, "1.2 Sign and publish the image" |
| Re-sign the laptop's runtime layers by hand, or retire the key that signed one | this page, "The runtime layers' key"; `units/hosts/laptop/runbook.md`, "Stage the sysext verity key" and "The compositor's extension" |
| Seed a rebuilt Tang from the kit, or re-bind a host after losing it | `units/hosts/tang/runbook.md`, "5. The Tang keys" ("Restore the key set from the kit") and "11. The key-restore and cutover drill" |

Bitwarden item: **homelab core recovery**. Custom fields for short values;
attachments for files (age identity, host key, cosign key, the Tang key set). The paper copy
carries the passphrases and the item name, not the files.

The current and the new root passphrases are separate rows on purpose: the old
one unlocks the disk being wiped, the new one is generated at T2 and only
reaches the new disk when the operator adds it with `cryptsetup luksAddKey`
after the install (§1.6). The data passphrase is added the same
way, with the data key file as the existing key.

## The backup plane as it is now

Three independent destinations and nothing else: `ssd` and `hdd` are local
repositories on their own disks (`/var/lib/restic/ssd`, `/var/lib/restic/hdd`)
and `r2` is the bucket above. One password opens all three. The single
backup spec at `units/tooling/src/homelab/tooling/backups.py` renders each
component's service units, timer template, manifest backup block and
resticprofile profiles (`<service>-ssd`, `<service>-hdd`, `<service>-r2`) in
its `profiles.toml`, using three target mixins, and each runs the upstream
`docker.io/creativeprojects/resticprofile:0.35.0` image, held at the
CI-tested release while the v2 mixin format is a preview. There is no `copy`:
each target is its own job and timer, so R2 never depends on a local repository
being mounted or current. Initialization, backup, retention/prune and a
rotating check are composed inside each profile.

Each backup service brackets its container with a per-profile ZFS
snapshot: it snapshots the lifecycle roots its service paths live in before
starting, mounts the `.zfs/snapshot/resticprofile-<service>-<target>` tree
read-only at the stable `/raw/<group>` and `/state/<path>` paths, and destroys
the snapshot on exit, including on failure. The container has no host ZFS
access. A snapshot is tagged `unit:<service>`, `verified` and
`host:smortress`; the services are the backup spec's, and the layout derives
its restore units and paths from that same spec rather than a second list.

Two couplings this plane does not have, and did not regain:

- **No progress publisher or second verifier.** No unit, script or timer
  publishes backup progress anywhere, and no freshness verifier judges the
  repositories. Every backup service pages `deploy-page@%n.service`
  through `OnFailure=` when it fails. What a person browses is the reader's view
  on the edge (`units/recovery/README.md`).
- **No boot involvement.** Both mount units carry `nofail`, so a missing or
  unreadable disk is a red destination that fails and pages the backup service
  requiring it, never an unbootable host. Greenboot's check reads none of it and
  the deploy plane never waits for a backup, so a backup failure is a red check
  in its own right and never a reason to roll a deployment back.

The legacy repositories (`/var/backup/restic`, the `restic-backup` R2 bucket and
its `trees/*` sub-repositories) are read-only migration sources: nothing writes
them any more, and their kit rows stay until they are retired.

## The runtime layers' key

Runtime layers are signed `systemd-sysext` DDIs (the laptop currently has four
layers: `laptop-desktop-runtime`, `laptop-session-apps`,
`laptop-credential-apps`, `laptop-network`; the other hosts have none yet), and verity has no
revocation list: what makes an extension trustworthy is the certificate baked
into every host image through the shared `sysext-support` module. The server's
runtime is image content or native Materia component state; the edge's Caddy
configuration, static site and application units come from Materia. Three items,
three homes, and no private key in this repository:

| Item | Where it lives | What it does |
| --- | --- | --- |
| Private key | Bitwarden attachment, and `SYSEXT_VERITY_KEY` in the `server-image` environment | signs a layer DDI; `.github/workflows/publish.yml` reaches the reusable `publish-sysext.yml` definition as the routine user |
| Certificate | the same item, as `SYSEXT_VERITY_CERT` | the certificate every host checks a layer DDI's signature against |
| Trust anchor | `units/platform/state/containers/sysext-verity.pem`, which every host image installs as `/usr/lib/verity.d/homelab-sysext.crt` | what the merge verifies against, under `--image-policy=root=signed`; the `.crt` name is what the userspace verifier enumerates |

Staging the pair in the `server-image` environment is
`units/hosts/laptop/runbook.md`, "Stage the sysext verity key".

It is not the cosign key and cannot be: bootc cannot verify a verity signature and
`systemd-sysext` cannot verify cosign, so one key per artifact class is the only
arrangement with one verification step per merge.

**Re-sign by hand.** CI unavailable, or a payload to try before publishing: build
the DDI locally with the kit's pair. The merge trusts authorship and not the
release, so a build signed by this pair lands like any other — which is also
this row's drill. A throwaway `--key`/`--cert` pair is refused under
`root=signed`, which is the point of the anchor and not a recovery path.

```sh
units/platform/state/sysext/build.sh --host laptop --layer laptop-session-apps \
  --source build/sysext/payload --out /tmp/sysext \
  --key sysext-key.pem --cert sysext-cert.pem \
  --release-image quay.io/fedora/fedora-bootc:45
sudo install -m 0644 /tmp/sysext/laptop-session-apps.sysext.raw \
  /var/lib/extensions/laptop-session-apps.sysext.raw
sudo systemd-sysext refresh --image-policy=root=signed
```

The shared recipe needs `systemd-repart` with `erofs-utils` and a Fedora SELinux
policy on the building machine: the labels are the layer payload's, applied per
layer, and a builder without them produces a DDI that downgrades the directories
it merges under. Copy the live file to that layer's `.prev` first if the hand
landing is meant to be revertible — the updater does that on every run, and a
hand install that skips it costs the layer its rollback target.

**Retire the key.** A leaked private key signs a DDI the laptop will merge, so the
answer is a new pair in this order:

1. Replace `units/platform/state/containers/sysext-verity.pem` with the new certificate and rebuild
   every host image. The anchor is image content shipped by `sysext-support`, so
   each host trusts the new key only after its own bootc reboot.
2. Set `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` in `server-image` to the new
   pair and republish each layer release, so the assets are signed by the key the
   hosts are moving to.
3. Until a host has rebooted, its merge still accepts the old signature. A
   release asset can be deleted, but the anchor is the only thing that revokes:
   nothing else in the plane can refuse a signature it was built to trust.
4. Remove the old pair from the kit and from the CI secrets in the same pass, and
   record the rotation in the table above and on the paper copy.

On a host running layer content it should not, the updater restores the failing
layer's `.prev` automatically; copying `.prev` back or removing the live file and
refreshing (`units/hosts/laptop/runbook.md`, "Roll back a bad extension") leaves
the plane on the image alone. That removes what was merged; it does not repair the
anchor.

## Drill

Run after the kit changes, and once before the legacy repositories are retired.
The standing drill uses only the new items and no smortress involvement:

1. On a machine that is not smortress, with only kit material, install restic
   from the kit's tool line and open each of the three new repositories; list
   snapshots from each.
2. Restore one file from each destination and one service, e.g. `books`, whose
   snapshot path is `/raw/books`, on the restored side of the SSD.
3. Confirm the restored file contents, not just the exit status.
4. Download one file through `recovery.sammohr.dev` with smortress powered off,
   so the shared login and the read-only R2 token are proven rather than
   described (`units/recovery/README.md`, "The drill: smortress powered off").
5. With the Pi and smortress off, download the Tang attachments and run
   `jose jwk thp -i <file>` on each advertised one: the thumbprint it prints must
   be the item's custom-field value (and the name `tangd-keygen` gave the file).
   A name starting with `.` is a key rotated out of the advert, so it has no
   custom-field value to match; its presence is the check. That is the cold
   restore of the key set, and it needs neither host.
6. Record the date in the table above and on the paper copy.

The legacy pass: the same steps against the legacy HDD repository and the R2
`restic-backup` bucket, using the legacy password and URIs, restoring one file
from `/var/lib/data/books` and one from `/var/lib/data/vault`. It exists to prove
the old copies are still readable before they are deleted, and it retires with
them.

## Rotation

Rotating a value means: update Bitwarden, rewrite the paper copy, run the
drill, then update this table. Rotating the Restic password protects nothing
unless the old repository is re-keyed or retired, so the password changes with
the repository, not on a calendar.
