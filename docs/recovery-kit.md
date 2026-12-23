# Offline recovery kit

The kit is the only thing that has to survive if the hosts, their disks and
the password manager were all unavailable at once. Two copies: one Bitwarden
item and one printed copy stored with the YubiKey PUK.

- No backup contains the only copy of anything needed to read that backup.
- Every value is recorded once, here, and spent by the runbook it names.
- An item is in the kit only after a cold restore used it.
- The drill must run on a machine with nothing installed: restic 0.19.1 (the
  version that wrote the repositories) or the distro package, and
  `postgresql-client` when a dump needs `pg_restore`.

## Items

| Item | Why recovery needs it | In the kit since |
| --- | --- | --- |
| Fleet machine age identity | the shared machine secret on every host (`/var/lib/homelab/age/keys.txt`), root-only: decrypts the host-staged boot bundle and lets the Materia controllers read the central vault (`AGE-SECRET-KEY-PQ-` line) | existing |
| SOPS admin age identity | passphrase-wrapped per machine (`~/.config/sops/keys.age`); decrypts the central SOPS vault at `units/materia/state/secrets/vault.yml` and every unit-owner namespace | existing |
| YubiKey restore bundle | FIDO2 credential handles; PIV keys cannot be exported and are unaffected | existing |
| Server root LUKS offline passphrase | offline unlock of the server OS disk when Tang and TPM2 are unavailable | T2 |
| Server data LUKS offline passphrase | offline unlock of the server data pool (`tank`) when its keyfile is unavailable | T2 |
| Tang JWK key set + thumbprint | the base64 tar archive printed by `units/hosts/tang/state/scripts/bootstrap.sh` when it first generates keys, stored as `tang-keys.tar.gz.b64` with the signing-key advert thumbprint as a custom field. The archive holds every top-level `.jwk` from `/var/db/tang`: the signing key, the exchange key and any retired key (leading `.`) a still-bound token names. Losing it means regenerating and re-binding each token at the Pi console (`units/hosts/tang/runbook.md`, "3. Capture the Tang key backup", "6. Restore the key set from the kit", "7. Rotate keys") | T5 |
| Restic password — current repositories | one password, one file: `/run/homelab/secrets/restic-password.yaml`, delivered by the `backups` Materia component, opens `ssd`, `hdd` and `r2` | T3 |
| Repository URIs — current | `/var/lib/restic/ssd`, `/var/lib/restic/hdd`, and `s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`. One snapshot is one service, tagged `unit:<service>`, `verified` and `host:smortress`, and records that service's stable paths: `/raw/<group>` and `/state/<path>` (for example `/raw/photos`, `/state/immich`), the names `units/boot-helper/src/homelab/boot_helper/storage.py` declares. The recovery reader serves only those stable paths | T3 |
| R2 read-only recovery token | sealed with the restic password in the edge's public blob (`units/recovery/README.md`); cannot delete offsite data | T4 |
| Recovery login | `recovery.sammohr.dev`: no Cloudflare account or login. The username is `sam@sammohr.dev`; the family password decrypts the blob holding the restic password and read-only R2 token | T4 |
| This kit and the printed runbooks | this page, `units/hosts/server/runbook.md`, `units/hosts/laptop/runbook.md`, `units/hosts/edge/runbook.md`, `units/hosts/tang/runbook.md` | T0 |

## Where each row is used

| Recovery | Runbook |
| --- | --- |
| Reinstall smortress from the image, and the passphrases the install adds | `units/hosts/server/runbook.md`, "1. Install the server from the image" |
| Unlock a disk by hand when Tang and TPM2 are both unavailable | `units/hosts/server/runbook.md`, "1.6 Add the offline recovery passphrases" |
| Restore a service from Restic | `units/hosts/server/runbook.md`, "6.1 Restore an application by hand" |
| Read the backups without smortress, through the reader on the edge | `units/recovery/README.md`, and `units/hosts/edge/runbook.md`, "The recovery reader on this box" |
| Rejoin a fresh host to the tailnet and restore its identity | `units/hosts/server/runbook.md` and `units/hosts/edge/runbook.md`, "Bootstrap the fresh edge" |
| Unlock the laptop's disk and repair its sudo gate | `units/hosts/laptop/runbook.md`, "1. Disk unlock candidate and fallback" and "2. The key for sudo, polkit and the lock screen" |
| Seed a rebuilt Tang from the kit, or re-bind a host after losing it | `units/hosts/tang/runbook.md`, "6. Restore the key set from the kit" and "7. Rotate keys" |

Bitwarden item: **homelab core recovery**. Custom fields for short values;
attachments for files (fleet machine age identity, passphrase-wrapped admin age
identity, Tang key set, YubiKey bundle). The paper copy carries the passphrases
and the item name, not the files. The root and data passphrases are separate
rows because one unlocks the server OS disk and the other the data pool.

## The backup plane as it is now

Three independent destinations: `ssd` and `hdd` are local repositories
(`/var/lib/restic/ssd`, `/var/lib/restic/hdd`) and `r2` is the bucket above.
One runtime password opens all three. The single backup spec at
`units/tooling/src/homelab/tooling/backups.py` renders the grouped `backups`
Materia component: one shared
`units/materia/state/components/backups/profiles.toml` with the three target
mixins (`ssd`, `hdd`, `r2`), one concrete profile per service and target
(`<service>-ssd`, `<service>-hdd`, `<service>-r2`), concrete backup services and
the daily timer template. The runner is the upstream
`docker.io/creativeprojects/resticprofile:0.35.0` image, held at the CI-tested
release while the v2 mixin format is preview. Each target is its own job and
timer, so R2 never depends on a local repository being mounted or current.

Backup covers authoritative data and hard-to-recreate state: the `/srv` datasets
for photos, books, music, files, email, calendar, finance, history, sdlc, github
and wallpapers; assistant and coding agent sessions; mbsync/vdirsyncer/ffsclient
state; beets library/config; and Immich/Navidrome/OPDShelf/Zot/Syncthing/Beszel
state. Rebuildable caches (Zot cache, browser cache, model weights/cache,
agent mise tool trees) and owner home directories are excluded. There is no
Restic backup on the laptop or work Mac: dotfiles live in git and synced files
are backed up on smortress.

Each backup service brackets its container with a per-profile ZFS snapshot: it
snapshots the lifecycle roots its service paths live in before starting, mounts
the `.zfs/snapshot/resticprofile-<service>-<target>` tree read-only at the
stable `/raw/<group>` and `/state/<path>` paths, and destroys the snapshot on
exit, including on failure. The container has no host ZFS access. A snapshot is
tagged `unit:<service>`, `verified` and `host:smortress`. Daily timers use
`OnCalendar=daily`, `Persistent=true` and `RandomizedDelaySec=900`; retention is
`keep-daily 14`, `keep-weekly 8`, `keep-monthly 12`, with prune after backup and
a post-backup check.

There is no progress publisher or second verifier: every backup service pages
`deploy-page@%n.service` through `OnFailure=` when it fails, and the reader on
the edge is what a person browses. Both mount units carry `nofail`, so a missing
backup disk is a red check that pages rather than an unbootable host, and
greenboot reads none of it.

## Drill

Run after the kit changes, with only kit material:

1. On a machine that is not smortress, install restic from the kit's tool line
   and open each of the three repositories; list snapshots from each.
2. Restore one file from each destination and one service, e.g. `books`, whose
   snapshot path is `/raw/books` and `/state/opdshelf`, on the restored side of
   the SSD.
3. Confirm the restored file contents, not just the exit status.
4. With smortress powered off, download one file through
   `recovery.sammohr.dev` so the shared login and read-only R2 token are proven
   (`units/recovery/README.md`, the drill with smortress offline).
5. With the Pi and smortress off, decode the Tang attachment with
   `base64 -d tang-keys.tar.gz.b64 | tar -xzf - -C /tmp/tang-keys`. Run
   `jose jwk thp -i <file>` on each advertised `.jwk`: the thumbprint must be
   the item's custom-field value. A filename starting with `.` is a key rotated
   out of the advert and is checked for presence only.
6. Record the date in the table above and on the paper copy.

## Rotation

Rotating a value means updating Bitwarden, rewriting the paper copy, running the
drill, then updating this table. The Restic password changes with the repository,
not on a calendar. The Tang key set rotates with the Tang runbook's
restore-and-rebind procedure; the fleet machine and admin age identities rotate
with the central SOPS recipient rekey.
