# Offline recovery kit

The kit is the only thing that has to survive every machine. If the hosts,
their disks and the password manager were all unavailable at once, this is what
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
repositories, or the distro package, and `postgresql-client` when a dump needs
`pg_restore`.

## Items

The table is the kit manifest: one row per thing the kit carries, and the
runbook named below is where each row is spent.

| Item | Why recovery needs it | In the kit since |
| --- | --- | --- |
| Fleet machine age identity | the shared machine secret on every host (`/var/lib/homelab/age/keys.txt`), root-only: decrypts the host-staged boot bundle and lets the Materia controllers read the central vault (`AGE-SECRET-KEY-PQ-` line) | existing |
| SOPS admin age identity | passphrase-wrapped per machine (`~/.config/sops/keys.age`); decrypts the central SOPS vault at `units/materia/state/secrets/vault.yml` and every unit-owner namespace | existing |
| YubiKey restore bundle (FIDO2 credential records) | FIDO2 credential handles; PIV keys cannot be exported and are unaffected | existing |
| Server root LUKS offline passphrase | offline unlock of the server OS disk when Tang and TPM2 are unavailable | T2 |
| Server data LUKS offline passphrase | offline unlock of the server data pool (`tank`) when its keyfile is unavailable | T2 |
| Tang JWK key set + thumbprint | the single base64 tar archive printed by `units/hosts/tang/state/scripts/bootstrap.sh` when it first generates keys, stored on this item as the attachment `tang-keys.tar.gz.b64`, with the signing-key advert thumbprint as a custom field. The archive holds every top-level `.jwk` from `/var/db/tang`: the signing key whose private `d` signs the advert, the exchange key whose private `d` derives the Clevis secret, and any retired key (leading `.`) a still-bound token names. This is the second factor for every Clevis-bound disk; losing it means regenerating the set and re-binding each token at the Pi console (`units/hosts/tang/runbook.md`, "3. Capture the Tang key backup" and "6. Restore the key set from the kit") | T5 |
| Restic password — current repositories | one password, one file: `/run/homelab/secrets/restic-password.yaml`, delivered by Materia runtime secrets, opens `ssd`, `hdd` and `r2` | T3 |
| Repository URIs — current | `/var/lib/restic/ssd`, `/var/lib/restic/hdd`, and `s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`. One snapshot is one service, tagged `unit:<service>`, `verified` and `host:smortress`, and records that service's stable paths: `/raw/<group>` and `/state/<path>` (`/raw/photos`, `/state/immich`), the names `units/boot-helper/src/homelab/boot_helper/storage.py` declares. The recovery reader serves only those stable paths | T3 |
| R2 read-only recovery token | sealed with the restic password in the edge's public blob (`units/recovery/README.md`); cannot delete offsite data | T4 |
| Recovery login | `recovery.sammohr.dev`: no Cloudflare account or login, and no setup beyond the URL. The username is `sam@sammohr.dev`; the family password is the only credential, and it is also what decrypts the blob that holds the restic password and the read-only R2 token | T4 |
| This kit and the printed runbooks | printed set: this page, `units/hosts/server/runbook.md`, `units/hosts/laptop/runbook.md`, `units/hosts/edge/runbook.md`, `units/hosts/tang/runbook.md` | T0 |

## Where each row is used

Every item is only real when a procedure spends it. The runbook that spends it:

| Recovery | Runbook |
| --- | --- |
| Reinstall smortress from the image, and the passphrases the install adds | `units/hosts/server/runbook.md`, "1. Install the server from the image" |
| Unlock a disk by hand when Tang and TPM2 are both unavailable | `units/hosts/server/runbook.md`, "1.6 Add the offline recovery passphrases" |
| Restore a service from Restic | `units/hosts/server/runbook.md`, "6.1 Restore an application by hand" |
| Read the backups without smortress, through the reader on the edge | `units/recovery/README.md`, and `units/hosts/edge/runbook.md`, "The recovery reader on this box" |
| Rejoin a fresh host to the tailnet and restore its identity | `units/hosts/server/runbook.md` and `units/hosts/edge/runbook.md`, "Bootstrap the fresh edge" |
| Unlock the laptop's disk and repair its sudo gate | `units/hosts/laptop/runbook.md`, "1. Enrol the key for disk unlock" and "2. The key for sudo, polkit and the lock screen" |
| Seed a rebuilt Tang from the kit, or re-bind a host after losing it | `units/hosts/tang/runbook.md`, "6. Restore the key set from the kit" and "7. Rotate keys" |

Bitwarden item: **homelab core recovery**. Custom fields for short values;
attachments for files (fleet machine age identity, passphrase-wrapped admin age
identity, the Tang key set, and the YubiKey bundle). The paper copy carries the
passphrases and the item name, not the files.

The root and data passphrases are separate rows on purpose: one unlocks the
server OS disk, the other the data pool, and each is added with
`cryptsetup luksAddKey` as its own key slot.

## The backup plane as it is now

Three independent destinations and nothing else: `ssd` and `hdd` are local
repositories on their own disks (`/var/lib/restic/ssd`, `/var/lib/restic/hdd`)
and `r2` is the bucket above. One runtime password opens all three. The single
backup spec at `units/tooling/src/homelab/tooling/backups.py` renders the
grouped Materia `backups` component: one shared
`units/materia/state/components/backups/profiles.toml` with the three target
mixins (`ssd`, `hdd`, `r2`) once and one concrete profile per service and
target (`<service>-ssd`, `<service>-hdd`, `<service>-r2`), plus the concrete
backup services and the daily timer template. The runner is the upstream
`docker.io/creativeprojects/resticprofile:0.35.0` image, held at the CI-tested
release while the v2 mixin format is a preview. There is no `copy`: each target
is its own job and timer, so R2 never depends on a local repository being
mounted or current. Initialization, backup, retention/prune and a rotating
check are composed inside each profile.

The backup service list covers authoritative data and hard-to-recreate state:
`/srv` datasets for photos, books, music, files, email, calendar, finance,
history, sdlc, github and wallpapers; assistant and coding agent sessions;
mbsync/vdirsyncer/ffsclient collector state; beets library/config; and
Immich/Navidrome/OPDShelf/Zot(config/state)/Syncthing/Beszel data. Rebuildable
caches (Zot blob cache, browser cache, model weights/cache, build caches),
per-agent mise tool trees and owner home directories are excluded. There is no
restic backup on the laptop or work Mac: dotfiles live in git and synced files
are backed up on smortress.

Each backup service brackets its container with a per-profile ZFS snapshot: it
snapshots the lifecycle roots its service paths live in before starting, mounts
the `.zfs/snapshot/resticprofile-<service>-<target>` tree read-only at the
stable `/raw/<group>` and `/state/<path>` paths, and destroys the snapshot on
exit, including on failure. The container has no host ZFS access. A snapshot is
tagged `unit:<service>`, `verified` and `host:smortress`; the services are the
backup spec's, and the layout derives its restore units and paths from that
same spec rather than a second list. Daily timers use `OnCalendar=daily`,
`Persistent=true` and `RandomizedDelaySec=900`; retention is `keep-daily 14`,
`keep-weekly 8`, `keep-monthly 12`, with prune after backup and a post-backup
check reading `1/30`.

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


## The runtime layers

The laptop's three runtime layers (`laptop-desktop-runtime`,
`laptop-session-apps`, `laptop-credential-apps`) are unsigned `systemd-sysext`
DDIs; the server, edge and tang have none. No verity key, certificate or signed
image policy exists, and every host carries the same minimal static container
policy. The layers are built and published by the repository's own workflows
using the committed layer manifests and packages; a hand rebuild uses the same
recipe without signing flags:

```sh
units/platform/state/sysext/build.sh --host laptop --layer laptop-session-apps \
  --source build/sysext/payload --out /tmp/sysext \
  --release-image ghcr.io/ublue-os/ucore-minimal:stable
sudo install -m 0644 /tmp/sysext/laptop-session-apps.sysext.raw \
  /var/lib/extensions/laptop-session-apps.sysext.raw
sudo systemd-sysext refresh
```

The shared recipe needs `systemd-repart` with `erofs-utils` and a Fedora SELinux
policy on the building machine: the labels are the layer payload's, applied per
layer, and a builder without them produces a DDI that downgrades the directories
it merges under. Copy the live file to that layer's `.prev` first if the hand
landing is meant to be revertible — the updater does that on every run.

On a host running layer content it should not, the updater restores the failing
layer's `.prev` automatically; copying `.prev` back or removing the live file and
refreshing (`units/hosts/laptop/runbook.md`, "Roll back a bad extension") leaves
the plane on the image alone.

## Drill

Run after the kit changes. The standing drill uses only the kit items and no
smortress involvement:

1. On a machine that is not smortress, with only kit material, install restic
   from the kit's tool line and open each of the three repositories; list
   snapshots from each.
2. Restore one file from each destination and one service, e.g. `books`, whose
   snapshot path is `/raw/books` and `/state/opdshelf`, on the restored side of
   the SSD.
3. Confirm the restored file contents, not just the exit status.
4. Download one file through `recovery.sammohr.dev` with smortress powered off,
   so the shared login and the read-only R2 token are proven rather than
   described (`units/recovery/README.md`, "The drill: smortress powered off").
5. With the Pi and smortress off, download the Tang attachment and decode the
   archive (`base64 -d tang-keys.tar.gz.b64 | tar -xzf - -C /tmp/tang-keys`).
   Run `jose jwk thp -i <file>` on each advertised `.jwk`: the thumbprint it
   prints must be the item's custom-field value, and the filename is the one
   `tangd-keygen` gave it. A name starting with `.` is a key rotated out of the
   advert, so it has no custom-field value to match; its presence is the check.
   That is the cold restore of the key set, and it needs neither host.
6. Record the date in the table above and on the paper copy.

## Rotation

Rotating a value means: update Bitwarden, rewrite the paper copy, run the
drill, then update this table. Rotating the Restic password protects nothing
unless the old repository is re-keyed or retired, so the password changes with
the repository, not on a calendar. The Tang key set rotates with the Tang
runbook's restore-and-rebind procedure; the fleet machine and admin age
identities rotate with the central SOPS recipient rekey.
