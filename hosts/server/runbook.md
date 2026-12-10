# Server runbook

The steps for `smortress`, in the order an operator runs them: install, GitHub
secrets, rotation, the deploy state, the applications, recovery, access and
decommission. Run one procedure to completion before the next, and record the
date and who ran it.

## 1. Install the server from the image

### 1.1 Preflight

**The install wipes the target disk.** A line that does not print what its comment
says it must stops the install.

```sh
tang_url=$(cat hosts/server/ignition/operator/tang-url 2>/dev/null \
  || printf '%s\n' http://10.0.0.193:7654)          # P1: Tang serves the bound key
curl -sS -m5 -o /tmp/tang-adv.json "$tang_url/adv"
served=$(jose fmt -j /tmp/tang-adv.json -g payload -y -o - \
  | jose jwk thp -i - -a S256 | head -n1)
printf 'served: %s\npinned: %s\n' "$served" "$(cat hosts/server/ignition/operator/tang-thumbprint)"
rm -f /tmp/tang-adv.json                            # both thumbprints must be identical
ls -l /dev/tpmrm0                                   # P2: TPM2 present and healthy
cat /sys/class/tpm/tpm0/tpm_version_major
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt    # P3: the kit decrypts (expect $6$)
sops --decrypt --extract '["smores"]["password_hash"]' secrets/boot.json | cut -c1-3
disk=$(cat hosts/server/ignition/operator/disk)                  # P4: the disk is the 980
lsblk -dno MODEL,SIZE,TRAN "$disk"
lsblk -bno SIZE "$disk"
lsblk -rno MOUNTPOINTS "$disk" | grep -c .
grep -qxF 'ghcr.io/smores56/homelab-platform/server:latest' hosts/server/ignition/operator/derived-image \
  && echo tracking-latest                           # P5: the tag the host follows
cosign verify --key lib/containers/cosign.pub "$(cat hosts/server/ignition/operator/derived-image)" >/dev/null \
  && echo signature-verified                        # ... and the tag's image is signed
ip -o link show | awk '$2 != "lo:" {print $2, $9}'  # P6: from the live media
ip -4 route get 10.0.0.193                          # wired UP, route, 200
curl -sS -m5 -o /dev/null -w '%{http_code}\n' http://10.0.0.193:7654/adv
```

P4 expects a `/dev/disk/by-id/nvme-…` path, a MODEL containing `980`, `931.5G`,
`nvme`, `1000204886016` bytes and `0` mounts. P6 expects a wired link `UP`, a
route and an answer of `200`. **A smaller disk cannot be grown into this layout
in place**: a ZFS vdev cannot shrink, so `p5` is recreated, not resized.

Have the kit at hand: both 980 LUKS passphrases, the cosign key and password, the
admin age identity and the smortress SSH host key (`docs/recovery-kit.md`).
The console is the only way to enter a LUKS passphrase.

### 1.2 Sign and publish the image

Once per signing key. The private key and password go into the recovery kit; only
the public key is committed.

```sh
install -d -m 0700 "$HOME/.config/smortress"
export COSIGN_PASSWORD="$(openssl rand -base64 32)"
cosign generate-key-pair --output-key-prefix "$HOME/.config/smortress/cosign"
install -m 0644 "$HOME/.config/smortress/cosign.pub" lib/containers/cosign.pub
gh api -X PUT "repos/smores56/homelab-platform/environments/server-image" \
  --input - <<<'{}' >/dev/null
gh secret set COSIGN_PRIVATE_KEY --env server-image <"$HOME/.config/smortress/cosign.key"
printf '%s' "$COSIGN_PASSWORD" | gh secret set COSIGN_PASSWORD --env server-image
gh secret list --env server-image        # COSIGN_PASSWORD, COSIGN_PRIVATE_KEY
```

```sh
gh workflow run publish-server-image.yml
gh run watch "$(gh run list --workflow publish-server-image.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
read -r ref     # the `pin: ` line from the run summary: .../server:latest
printf '%s\n' "$ref" >hosts/server/ignition/operator/derived-image
```

**Replacing `lib/containers/cosign.pub` without re-signing the running digest
first makes `bootc` reject the next switch.**

### 1.3 Stage the operator values

`hosts/server/ignition/operator/` is gitignored. No secret enters Ignition or the installer
media: the recovery passphrases are not staged for the renderer at all.

```sh
install -d -m 0700 hosts/server/ignition/operator /tmp/homelab-kit
install -m 0644 "$HOME/.ssh/id_ed25519.pub" hosts/server/ignition/operator/ssh_authorized_keys
( umask 077
  openssl rand -base64 48 >/tmp/homelab-kit/root-recovery-passphrase
  openssl rand -base64 48 >/tmp/homelab-kit/data-recovery-passphrase
)
curl -sf "$(cat hosts/server/ignition/operator/tang-url 2>/dev/null \
  || printf '%s\n' http://10.0.0.193:7654)/adv" >/tmp/tang-adv.json
jose fmt -j /tmp/tang-adv.json -g payload -y -o - \
  | jose jwk thp -i - -a S256 | head -n1 >hosts/server/ignition/operator/tang-thumbprint
chmod 0600 hosts/server/ignition/operator/tang-thumbprint
rm -f /tmp/tang-adv.json
read -r disk     # the /dev/disk/by-id path of the 931.5G 980
printf '%s\n' "$disk" >hosts/server/ignition/operator/disk
```

```sh
shred -u /tmp/homelab-kit/root-recovery-passphrase \
  /tmp/homelab-kit/data-recovery-passphrase
rmdir /tmp/homelab-kit
```

The account hash (`["smores"]["password_hash"]` in `secrets/boot.json`) is not an
operator file: it ships as ciphertext, minted by 3.3.

### 1.4 Render Ignition and install

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
scripts/render-ignition.sh --check    # prints: render-ignition: butane accepted
scripts/render-ignition.sh            # prints the install command to run
stat -c '%a %n' hosts/server/ignition/smortress.ign
jq -r '.storage.luks | map(.name) | join(",")' hosts/server/ignition/smortress.ign
jq -r '.storage.luks | map(has("keyFile")) | join(",")' hosts/server/ignition/smortress.ign
jq -r '.storage.luks | map(.clevis.threshold) | join(",")' hosts/server/ignition/smortress.ign
```

Expect `root`, `false`, `2`: **a `true`, a second device name or another threshold
means a secret or a weaker binding entered the config — stop, do not install.** The
file carries the account password hash: keep it `0600` and remove it afterwards.

Write the live media (Fedora CoreOS `live` at the `VERSION_ID` of
`lib/pins.env`'s tag), verify the read-back hash, then install:

```sh
iso=$(ls "$HOME"/Downloads/fedora-coreos-*-live.x86_64.iso | tail -n1)
expected=$(grep -oE '[0-9a-f]{64}' "${iso}.sha256" | head -n1)
test "$expected" = "$(sha256sum "$iso" | cut -d' ' -f1)" && echo iso-matches-published-sha256
read -r media    # the /dev/disk/by-id/usb- path of the stick, never the 980
case "$media" in /dev/disk/by-id/usb-*) ;; *) echo "not a usb by-id path" >&2; exit 1 ;; esac
sudo dd if="$iso" of="$media" bs=4M status=progress oflag=direct
sudo head -c "$(stat -c %s "$iso")" "$media" | sha256sum
sudo coreos-installer install "$(cat hosts/server/ignition/operator/disk)" \
  --ignition-file hosts/server/ignition/smortress.ign \
  --append-karg ip=dhcp --append-karg rd.neednet=1
sudo systemctl reboot
```

```sh
lsblk -o NAME,SIZE,PARTLABEL "$(cat hosts/server/ignition/operator/disk)"
sudo blkid /dev/disk/by-partlabel/luks-root 2>/dev/null; echo "blkid exit $?"
```

Expect `p1` `BIOS-BOOT`, `p2` `EFI-SYSTEM`, `p3` `boot` and `p4`, and `blkid
exit 2`: no `luks-root` label and no `p5`.

### 1.5 The first boot: prove the transition

```sh
sudo rpm-ostree status                     # the derived reference, signed, tracking its tag
sudo journalctl -u ucore-unsigned-autorebase.service \
  -u ucore-signed-autorebase.service --no-pager
sudo bootc status                          # the deployment names server:latest
sudo bootc upgrade --check                 # nothing to stage until the tag moves
ls /etc/ucore-autorebase                   # signed, unverified
systemctl is-enabled ucore-unsigned-autorebase.service ucore-signed-autorebase.service || true
scripts/verify-image.sh "$(cat hosts/server/ignition/operator/derived-image)"   # from another machine
```

Expect both markers and `disabled` twice. `scripts/verify-image.sh` must print
`verified <ref>` with a matching registry digest and a legacy `.sig` lookaside
tag.

**The image ships no runtime plane.** The collectors, the Restic plane, the
tailnet Serve reconciler, the Immich dump, the GitHub capture and the
pre-update snapshot all arrive with the first `sysext-first-boot.service` fetch
(§5.17), not with the image. The image's units are exactly
`hosts/server/boot-units.list` — storage, the decrypted secrets, the tailnet,
greenboot and the update units; everything else in
`hosts/server/sysext/payload.tsv` is the extension's. Prove it after the first
boot with the check in §5.17.

### 1.6 Add the offline recovery passphrases

**Do not reboot before this procedure finishes: root has no passphrase keyslot
yet, and this is the only way in when Tang is unreachable and the TPM is gone.**
The Clevis slot's key is recovered from the running host and destroyed immediately.

```sh
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
test -n "$slot"
sudo sh -c "clevis luks pass -d /dev/disk/by-partlabel/root -s $slot >/run/root-clevis.key && chmod 0400 /run/root-clevis.key"
sudo test -s /run/root-clevis.key
sudo cryptsetup luksAddKey --key-file /run/root-clevis.key /dev/disk/by-partlabel/root
sudo shred -u /run/root-clevis.key
sudo cryptsetup luksAddKey --key-file /etc/luks/data /dev/disk/by-partlabel/luks-data
```

```sh
sudo cryptsetup open --test-passphrase /dev/disk/by-partlabel/root
sudo cryptsetup open --test-passphrase /dev/disk/by-partlabel/luks-data
sudo cryptsetup luksDump /dev/disk/by-partlabel/root \
  | grep -cE '^[[:space:]]*[0-9]+: luks2'          # 2: Clevis plus passphrase
sudo cryptsetup luksDump /dev/disk/by-partlabel/luks-data \
  | grep -cE '^[[:space:]]*[0-9]+: luks2'          # 2: key file plus passphrase
```

Then prove console recovery: power off, unplug the wired NIC so the sss threshold
cannot be met, and boot. systemd asks for the root passphrase, and the data LUKS
opens from `/etc/luks/data` without a second prompt (`cryptsetup status data` →
`active`, the pool → `ONLINE`). Repeat the read-back after every kernel update:

```sh
sudo lsinitrd /boot/ostree/*/initramfs-*.img | grep -E '/etc/luks|/etc/crypttab' || true
```

### 1.7 Stage the age identity and prove the decrypt unit

```sh
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo systemctl restart sops-decrypt.service
sudo cat /run/homelab/secrets/canary.yaml     # canary: sops-decrypt-ok
```

The file must be the unwrapped `AGE-SECRET-KEY-…` identity, not the kit container:
`stat -c '%a %U'` prints `600 root`.

### 1.8 Configure and open the HDD

```sh
ls -l /dev/disk/by-id/ata-*
read -r hdd
printf '%s\n' "$hdd" >/tmp/hdd-device
sudo install -m 0644 -o root -g root /tmp/hdd-device /etc/homelab/hdd-device
openssl rand -base64 48 \
  | sudo install -m 0600 -o root -g root /dev/stdin /var/lib/homelab/keys/hdd.key
sudo cryptsetup luksAddKey "$(cat /etc/homelab/hdd-device)" \
  /var/lib/homelab/keys/hdd.key
sudo systemctl start cryptsetup-hdd.service
ls -l /dev/mapper/luks-hdd
```

The `luksAddKey` prompt accepts the existing HDD passphrase from the kit. Then
remove the HDD and reboot once: boot completes, the unit logs the absence, and the
restic freshness alert is the only failure.

### 1.9 Prove the boundaries

```sh
sudo tailscale up --ssh --hostname smortress
sudo firewall-cmd --zone=bootstrap --list-all   # must show no interfaces
sudo touch /var/lib/homelab/tailscale-enrolled
sudo /usr/libexec/access-lockdown
sudo firewall-cmd --get-active-zones            # default drop, tailscale0 only
sudo zfs unmount tank/raw/photos
sudo systemctl restart zfs-ready@raw-photos.service # fails: nothing is mounted at /srv/photos
sudo zfs mount tank/raw/photos
sudo systemctl restart zfs-ready@raw-photos.service
```

While `photos` is unmounted `zfs-ready@raw-books` and unrelated backups stay up. From a
LAN host that is not on Tailscale, `ssh smores@<lan-ip>` and every application port
must fail. Then update the kit, run its drill with only kit material, and repeat
the media write through this point on a scratch disk before the production wipe.

**The `05-` sshd drop-in sorting before uCore's `90-` is a lockout guard**: sshd
keeps the earlier value for a re-read directive, so the tailnet route has to work
first or the host answers only from the console.

### 1.10 Failure paths

Stop and read the state; do not continue and do not improvise a workaround.

- **P1 fails.** dracut will not reach Tang either: fix the network or Tang,
  re-derive the thumbprint, re-run P1. A host installed anyway is a reinstall.
- **P2 fails.** Threshold 2 can never be met: fix the board, reinstall.
- **P4 or P5 fails.** Rewrite `disk` and re-render, or restore the signing key from
  the kit and re-publish before pinning a digest.
- **The render shows `keyFile` or a second LUKS device.** Fix
  `hosts/server/ignition/smortress.bu`, re-run `bats tests/image/ignition-boundary.bats`.
- **No `p4`, or `blkid` exits 0 on `luks-root`.** Re-run the install; `wipefs -a`
  the target from the live media first if it fails again.
- **No `/etc/ucore-autorebase/unverified` marker** (or, one stage later, no
  `signed`): the stage never ran, usually for want of a network at first boot.

  ```sh
  sudo journalctl -b -u ucore-unsigned-autorebase.service --no-pager
  sudo systemctl restart ucore-unsigned-autorebase.service
  ```

  ```sh
  sudo cryptsetup luksDump /dev/disk/by-partlabel/root | sed -n '/^Keyslots:/,/^Tokens:/p'
  sudo clevis luks list -d /dev/disk/by-partlabel/root
  ```

- **No data mapper.** A missing `/dev/disk/by-partlabel/luks-data` is the
  installer:

  ```sh
  sudo journalctl -b -u data-init.service --no-pager
  sudo systemctl restart data-init.service zpool.service
  ```

- **`clevis luks pass` fails.** It needs Tang *and* the TPM, and without it the
  host has no offline recovery:

  ```sh
  curl -sS -m5 -o /dev/null -w '%{http_code}\n' http://10.0.0.193:7654/adv
  sudo systemd-cryptenroll --tpm2-device=list
  ```

- **A wrong passphrase at `open --test-passphrase`.** Re-copy from the kit; if it
  still fails, add the value again while Tang and the TPM are healthy.

### 1.11 Roll back what an install did

Nothing written yet is nothing to roll back (`rm hosts/server/ignition/smortress.ign`). An
install written but not booted is a second media write with the previous signed
digest in `derived-image`; the disk is wiped either way. After the autorebase the
OS deployment is revertible and the disk is not:


```sh
sudo bootc rollback
sudo systemctl reboot
sudo rpm-ostree status
sudo zpool export tank   # before reinstalling over a host that still boots
```

### 1.12 Move a running host to a newer build

The deployment tracks the published tag, so the update is one command, and
`--apply` restarts only when the run staged something -- in userspace when the
deployment allows a soft reboot, the full boot otherwise. The recipe below takes
that same path:

```sh
sudo bootc upgrade --apply
```

**A login-key rotation rides the same upgrade.** The authorized key ships in the
image (`hosts/server/check/image.sh`, design #767), so the new key is live only
after `bootc upgrade --apply` and a reboot. Keep the previous private key on the
operator machine until the new one has logged in once: `sudo bootc rollback`
restores the deployment that authorizes the old key, and a console is the only
other way in. The shipped sshd (10.5) cannot parse the ML-DSA hybrid key type at
all (`Bad key types`), even though `ssh -Q key` lists it, so the interim key is
ECDSA P-384; the build proves the shipped key's own type is in
`PubkeyAcceptedAlgorithms` with `sshd -T`. Move to ML-DSA when the base ships
OpenSSH 10.6.

To read the tag without staging anything, `sudo bootc upgrade --check`. The pull
is verified by the signature policy on the running host, so an unsigned build of
the repository never lands.

A deployment pinned to a digest does not move that way: `bootc upgrade` against a
digest re-resolves the same digest forever. Move it onto the tag once with
`sudo bootc switch --enforce-container-sigpolicy ghcr.io/smores56/homelab-platform/server:latest`
(§4.5).

**A hand switch by tag stages whatever the tag points at**, verified only by the
signature policy: nothing compares the image the tag moved to with the one the host
ran. **`bootc rollback` reverts the deployment only** — `/var`, the ZFS datasets
and a database migration are not restored.

### 1.13 Move the shared state into the homelab namespace

The paths the fleet shares are named `homelab` now (`/run/homelab`,
`/var/lib/homelab`, `/usr/share/homelab`, `/etc/homelab`, and
`/etc/pki/containers/homelab.pub`), and one cosign key serves every host. `/run` is
tmpfs, so the decrypt target needs no step; the ciphertext store, the retired set and
the operator's files under `/etc` are state, and the image reads them at the new path
from its first boot. Move them in the same window as the switch, then prove the
decrypt:

<!-- names:legacy -->
```sh
sudo systemctl stop sops-decrypt.service
sudo install -d -m 0700 /var/lib/homelab/secrets
sudo mv /var/lib/smortress/secrets/. /var/lib/homelab/secrets/
sudo mv /var/lib/smortress/secrets.retired /var/lib/homelab/secrets.retired 2>/dev/null || true
sudo rmdir /var/lib/smortress                 # fails if a file was left behind: read `ls -A`
sudo install -d -m 0700 /etc/homelab
sudo mv /etc/smortress/. /etc/homelab/        # secrets/*.json, secrets.manifest, hdd-device, agent/
sudo rmdir /etc/smortress                     # fails if a file was left behind: read `ls -A`
sudo rm -f /etc/tmpfiles.d/smortress.conf
sudo systemctl start sops-decrypt.service
sudo cat /run/homelab/secrets/canary.yaml     # canary: sops-decrypt-ok
```

**`hdd-device` moves with the rest of the old `/etc` tree.** `open-hdd.sh` reads
`/etc/homelab/hdd-device`, and a device file left behind leaves the HDD closed at
every boot. The previous image's tmpfiles fragment is not the new image's, and
bootc keeps an `/etc` file the image drops: left in place it makes the old decrypt
directory again at every boot. `/usr/share/homelab` is image content, so the switch
replaces it and no step is needed for it.

**The units the previous image enabled are still linked in `/etc`.** A
deployment replaces `/usr` and keeps `/etc`, so `/etc/systemd/system/*.wants/`
holds one dangling symlink per unit the new image no longer ships -- a renamed
unit under `multi-user.target.wants/`, a retired timer under
`timers.target.wants/`. systemd skips a dangling symlink, so nothing fails and
nothing starts twice. The updater sweeps them: `hosts/server/sysext/retire.list`
names each one, and the next run stops, disables and unlinks it. The same window
can still sweep by hand, for a name the list does not carry yet:

```sh
sudo find /etc/systemd/system -xtype l -delete
```

**The image is the SELinux policy source now.** The build installs
`homelab.cil` at priority 400 and labels tcp/8384 and tcp/8385 `http_port_t` in
the image's `/etc/selinux` store, then links it with `semodule -N --refresh`
(`hosts/server/Containerfile`). bootc generates `/usr/etc` from that store, so a
fresh deployment's default and a healthy host's `/etc/selinux` are the same
bytes. ostree's deployment finalizer has nothing to rebuild, though it relinks
`policy.35` while it finalizes a staged deployment: the mtime moves and the
sha256 does not.
`selinux-nvidia-map.service` and `selinux-caddy-proxy.service` no longer write on
every boot: both invoke `/usr/libexec/selinux-policy-converge`, which reads the
store and repairs only a missing piece.

The first deployment that carries this change takes a **full reboot**, not a soft
one: the policy the host boots was written by the previous unconditional units
and differs from the new image default, so `--soft-reboot=auto` correctly refuses
the userspace restart. That is one-time. On that boot the converge helper removes
the obsolete `agent-nvidia-map` module — it carries the same allow rule as
`homelab` — and the booted store becomes the image's store. Prove it before
calling the host converged:

```sh
sha256sum /etc/selinux/targeted/policy/policy.35 /usr/etc/selinux/targeted/policy/policy.35
sudo semodule -lfull
```

The two hashes must be equal, `semodule -lfull` must list `homelab` at priority
400, and no line may name `agent-nvidia-map`. If the old name is still there, the
one command that removes it is:

```sh
sudo semodule -r agent-nvidia-map
```

**Do not edit `/etc/selinux` locally and expect it to be the durable copy.** A
`semodule -i`, `semanage port -a/-m`, `setsebool -P` or `semanage fcontext` writes
this host's store, not the image default under `/usr/etc`; a change that relinks
the booted `policy.35` makes every later window fall back to a full reboot, and
no other host receives the rule. The image is the only durable source: a rule
that must survive an update and a soft reboot belongs under
`hosts/server/rootfs/usr/share/selinux/homelab/` and ships through the build, not
in this host's `/etc`. When a store is already missing a piece or still differs,
§5.21 has the exact recovery commands.

### 1.14 Rename the ZFS pool to `tank`

The pool is named `tank` now. Datasets, mountpoints and every snapshot path stay
exactly as they are, so nothing below the pool changes: `raw/*` and `state/*` keep
their names and `/var/srv` and `/var/lib` keep their trees. The pool is the
storage table's (`hosts/server/scripts/storage-layout.sh`), and the image's scrub
instance and the boot check are the only other places that spell it.

Do the rename on the **current** image, in one window with nothing holding a
dataset, and boot the image whose table says `tank` afterwards. `init-zpool`
imports only `tank` and refuses to create over a labelled device, so a host that
skipped the import fails the pool unit and the greenboot check instead of coming
up on an empty pool.

<!-- names:legacy -->
```sh
# Quiesce the writers: zpool export refuses a busy dataset by name.
sudo systemctl stop repo-archive.timer immich-dump.timer \
  restic-backup-ssd.timer restic-backup-hdd.timer restic-backup-r2.timer

# The restore point. A recursive snapshot renames with the pool, so this is
# tank@pre-tank, tank/raw/photos@pre-tank, ... after the import.
sudo zfs snapshot -r smortress@pre-tank

# The rename. cachefile=none means the import has to scan the data device.
sudo zpool export smortress
sudo zpool import -d /dev/mapper smortress tank

zpool status tank                       # one vdev, ONLINE, no errors
zpool list -H -o name,health            # tank  ONLINE
sudo zfs list -H -o name -r tank        # every dataset the table names
```

Then boot the image that names the pool: `sudo bootc upgrade --apply` (§1.12),
and after the reboot prove the pool and the scrub timer the new image enables:

<!-- names:legacy -->
```sh
zpool list -H -o name                   # tank
sudo systemctl list-timers 'zfs-scrub-weekly@*'   # zfs-scrub-weekly@tank.timer
sudo systemctl restart zfs-scrub-weekly@tank.timer
```

The previous image's scrub symlink, whose instance name carried the pool's old
name, is left in `/etc`, dangling (§1.13); systemd skips it and one timer is all
the new image enables.
`zpool status tank` and the greenboot verdict (`10-health: zpool: ONLINE`) are the
proof the pool came back under its new name.

**Drill the restore point before trusting it.** A snapshot nobody has restored is
a hope, not a rollback. Clone one raw and one state dataset out of `pre-tank`,
read them, and compare one file against the live tree:

```sh
drill=/var/lib/restic/ssd/drill
sudo install -d -m 0755 "$drill"
sudo zfs clone -o mountpoint="$drill/pre-tank" tank/raw/photos@pre-tank
sudo zfs clone -o mountpoint="$drill/pre-tank-state" tank/state/immich-postgres@pre-tank
sudo find "$drill/pre-tank" -type f | wc -l          # not zero
sudo test -s "$drill/pre-tank-state/PG_VERSION"      # a cluster, not an empty directory
live=$(sudo find /srv/photos -type f | head -n1)
sudo cmp "$live" "$drill/pre-tank/${live#/srv/photos/}"   # byte-identical, and silent
sudo zfs unmount "$drill/pre-tank" "$drill/pre-tank-state"
sudo zfs destroy tank/raw/photos-pre-tank tank/state/immich-postgres-pre-tank
sudo rmdir "$drill/pre-tank" "$drill/pre-tank-state"
```

Record the date, the `zpool status tank` pool line, the file counts and the
compared path here when the drill is run. If the rename itself has to be undone
before the new image boots, export `tank` and import it back under its old name; after
the new image boots, the way back is the pre-rename snapshot, which is what the
drill above proves.

### 1.15 Migrate the state root (completed 2026-12-09 — cannot be re-run)

**This was the state window (SDLC #1380 T3), completed on 2026-12-09. It cannot
be re-run: `tank/state` is the mounted state root and the copy script is gone
(`fdbcdbaa`).** It folded the per-service state datasets into one `tank/state`
dataset at `/var/lib/state`. The old datasets and their snapshots stayed in
place until the restore drill in §1.16, so the window was reversible. The
cache-bound trees (Immich derived media and the model blob) were T2's window and
were not touched here.

The steps below are the record of what was performed on the old-layout image,
with every writer stopped. The new image's units read the new paths, so the copy
happened before the switch and nothing started between the two. Steps that no
longer apply are marked.

```sh
# 1. Quiesce every writer. Every state service is stopped.
sudo systemctl stop \
  immich-dump.timer immich-server.service immich-postgres.service \
  immich-valkey.service immich-machine-learning.service syncthing.service \
  navidrome.service opdshelf.service agent-config.service source-watch.service \
  agent-proxy.service agent-egress-proxy.service \
  agent-local.service agent-general.service agent-media.service agent-model.service \
  agent-collect-sync.timer agent-collect-calendar.timer agent-collect-finance.timer \
  agent-mail-stream.service state-snapshot.timer repo-archive.timer \
  restic-backup-ssd.timer restic-backup-hdd.timer restic-backup-r2.timer

# 2. The restore point. Every old state child is in the recursive snapshot.
sudo zfs snapshot -r tank@pre-state-root

# 3. Make tank/state the mounted state root. It was a namespace dataset.
#    A host on this image already has it mounted: read the pair, skip on yes.
sudo zfs get -H -o value mountpoint,mounted tank/state
sudo zfs set mountpoint=/var/lib/state tank/state
sudo zfs set canmount=on tank/state
sudo zfs mount tank/state

# 4. No longer applies. `state/apps` was the retired tenant's own dataset and is
#    absent from every table; nothing moved under the root here. Skip the step.
```

Step 3 is for the pre-T3 layout only, where `tank/state` was a namespace dataset
(`canmount=off`). On a host already running this image the dataset is already mounted
at `/var/lib/state`, so `zfs set mountpoint` refuses with `cannot unmount
'/var/lib/state': pool or dataset is busy`; skip the step rather than retrying
it, and carry on from step 4, because everything after it works on a mounted root.

Step 5 was the copy: `migrate-state-root.sh --apply` copied each service's
contents into its directory under the root, and `--verify` proved the result.
The script was deleted in `fdbcdbaa` with no remaining caller, so the step
cannot be run again; the probes below are what it checked.

```sh
sudo test -s /var/lib/state/immich/postgres/PG_VERSION   # a cluster, not an empty directory
sudo find /var/lib/state -mindepth 1 -maxdepth 2 -type d | sort
```

Now retire the old datasets so the next boot cannot mount them over the new
tree. Their data and snapshots remain for the rollback:

```sh
for ds in immich-postgres immich-dumps syncthing-config opdshelf navidrome \
  agent-local agent-general agent-feeds agent-media; do
  sudo zfs unmount "tank/state/$ds" 2>/dev/null || true
  sudo zfs set canmount=off "tank/state/$ds"
done
```

Disable the per-service readiness instances the old image enabled. The template
stays, but the new image enables only `zfs-ready@state`:

```sh
sudo systemctl disable --now zfs-ready@state-immich-postgres.service \
  zfs-ready@state-immich-dumps.service zfs-ready@state-syncthing-config.service \
  zfs-ready@state-opdshelf.service zfs-ready@state-navidrome.service \
  zfs-ready@state-agent-local.service zfs-ready@state-agent-general.service \
  zfs-ready@state-agent-feeds.service zfs-ready@state-agent-media.service
```

Stage the image that names the state root and reboot (§1.12):

```sh
sudo bootc upgrade --apply
sudo systemctl reboot
```

After the boot, `zfs-ready@state.service` is active, every state service keeps
its directory under `/var/lib/state`, the cache-bound writers mount under
`/var/lib/cache`, and `state-snapshot.timer` snapshots the one recursive state
tree. Roll back the window if the boot is bad: the copied source datasets are
still whole.

```sh
# Rollback, in this order. Stop the new units first.
# The proxies write the moved state tree, so stop them before the services they front.
sudo systemctl stop immich-dump.timer immich-server.service immich-postgres.service \
  immich-valkey.service immich-machine-learning.service syncthing.service \
  navidrome.service opdshelf.service agent-config.service source-watch.service \
  agent-proxy.service agent-egress-proxy.service \
  agent-local.service agent-general.service agent-media.service agent-model.service
# `state/apps` was the tenant's dataset and is retired (§5.24); it is not part of
# this rollback.
for ds in immich-postgres immich-dumps syncthing-config opdshelf navidrome \
  agent-local agent-general agent-feeds agent-media; do
  sudo zfs set canmount=on "tank/state/$ds"
  sudo zfs mount "tank/state/$ds"
done
# The old image's per-service readiness instances were disabled in step 7.
sudo systemctl enable zfs-ready@state-immich-postgres.service \
  zfs-ready@state-immich-dumps.service zfs-ready@state-syncthing-config.service \
  zfs-ready@state-opdshelf.service zfs-ready@state-navidrome.service \
  zfs-ready@state-agent-local.service zfs-ready@state-agent-general.service \
  zfs-ready@state-agent-feeds.service zfs-ready@state-agent-media.service
sudo bootc rollback
sudo systemctl reboot
```

The copied directories under `/var/lib/state` stay on the pool for a retry; the
old datasets are the live tree again after the rollback boot.

## 2. GitHub: identity, environments, and tokens

### 2.1 The `cloudflare` environment secret

```sh
read -rsp 'Cloudflare API token: ' CLOUDFLARE_API_TOKEN
gh secret set CLOUDFLARE_API_TOKEN --env cloudflare --repo smores56/homelab-platform
unset CLOUDFLARE_API_TOKEN
gh api repos/smores56/homelab-platform/environments/cloudflare/secrets --jq '.secrets[].name'
```

The state backend's R2 pair is two more secrets in the same environment:
`R2_STATE_ACCESS_KEY_ID` and `R2_STATE_SECRET_ACCESS_KEY`.

### 2.2 The plan-only credentials

`cloudflare-plan` holds read-only credentials only. Three pairs:

- `CLOUDFLARE_PLAN_API_TOKEN`, minted in Zero Trust → My Profile → API Tokens with
  exactly three permissions and no others: **Zone:Read**, **DNS:Read** and
  **Workers R2 Storage:Read** on the account. No `Edit`, no `Zone Settings`, no
  token or tunnel permission.
- `R2_STATE_READONLY_ACCESS_KEY_ID` / `R2_STATE_READONLY_SECRET_ACCESS_KEY`, an R2
  token scoped to object read on `homelab-tofu-state`.
- `TAILSCALE_PLAN_OAUTH_CLIENT_ID` / `TAILSCALE_PLAN_OAUTH_CLIENT_SECRET`, the
  plan's own OAuth client, minted in the admin console under Trust credentials →
  OAuth client with exactly four scopes and no tags: `policy_file:read`,
  `devices:core:read`, `devices:posture_attributes:read` and `services:read`.

```sh
read -rsp 'plan OAuth client ID: ' PLAN_CLIENT_ID
printf '%s' "$PLAN_CLIENT_ID" | gh secret set TAILSCALE_PLAN_OAUTH_CLIENT_ID --env cloudflare-plan --repo smores56/homelab-platform
read -rsp 'plan OAuth client secret: ' PLAN_CLIENT_SECRET
printf '%s' "$PLAN_CLIENT_SECRET" | gh secret set TAILSCALE_PLAN_OAUTH_CLIENT_SECRET --env cloudflare-plan --repo smores56/homelab-platform
gh api repos/smores56/homelab-platform/environments/cloudflare-plan/secrets --jq '.secrets[].name'
```

Delete `TAILSCALE_OAUTH_CLIENT_ID` and `TAILSCALE_OAUTH_CLIENT_SECRET` from
`cloudflare-plan` if they are still there; the write pair stays in `cloudflare`.

### 2.3 Environments and their branch policies

Every workflow secret lives in an Environment, and the ones holding write or
signing credentials allow `main` only.

```sh
OWNER=$(cat ~/.config/smores56-agent/owner-token)
GH_TOKEN="$OWNER" gh api -X PUT \
  repos/smores56/homelab-platform/environments/server-image --input - <<'JSON'
{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
GH_TOKEN="$OWNER" gh api -X POST \
  repos/smores56/homelab-platform/environments/server-image/deployment-branch-policies \
  -f name=main -f type=branch
GH_TOKEN="$OWNER" gh api -X PUT \
  repos/smores56/homelab-platform/environments/agent-probe --input - <<'JSON'
{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
GH_TOKEN="$OWNER" gh api -X POST \
  repos/smores56/homelab-platform/environments/agent-probe/deployment-branch-policies \
  -f name=main -f type=branch
for p in main 'smores/*' 'refs/pull/*/merge'; do
  GH_TOKEN="$OWNER" gh api -X POST \
    repos/smores56/homelab-platform/environments/cloudflare-plan/deployment-branch-policies \
    -f name="$p" -f type=branch
done
for e in cloudflare cloudflare-plan server-image; do
  printf '%-16s ' "$e"
  GH_TOKEN="$OWNER" gh api \
    "repos/smores56/homelab-platform/environments/$e/deployment-branch-policies" \
    --jq '[.branch_policies[].name] | join(",")'
done
# expect: cloudflare main / cloudflare-plan main,smores/*,refs/pull/*/merge / server-image main
```

### 2.4 The machine user and its scoped token

The general shell's `gh` acts on GitHub as a dedicated machine account, never as
`smores56`, with a ceiling of Write: push branches, open pull requests, edit
issues, and nothing else. The `sdlc` CLI is not an exception: it runs as the
same machine user.

1. Create the account in a browser, with an address that is not the owner's and not
   a `+` alias; enable TOTP 2FA, store the recovery codes, add no SSH key, OAuth
   app, security key or organisation.
2. Create the classic PAT as the machine user, scope `repo` only. Without
   `workflow` the token cannot create or update `.github/workflows/**`.
3. Make it a Write collaborator everywhere and accept the invitations as the
   machine user. Archived repositories refuse the change.

   ```sh
   OWNER=$(cat ~/.config/smores56-agent/owner-token)
   MACHINE=$(cat ~/.config/smores56-agent/token)
   while read -r r; do
     out=$(GH_TOKEN="$OWNER" gh api -X PUT \
       "repos/smores56/$r/collaborators/smores56-agent" -f permission=push 2>&1) || {
         printf 'skip %s: %s\n' "$r" "$(printf '%s' "$out" | tr '\n' ' ')"; continue; }
     printf 'invited %s\n' "$r"
   done < <(gh repo list smores56 --limit 400 --json name --jq '.[].name')
   GH_TOKEN="$MACHINE" gh api user/repository_invitations --paginate \
     --jq '.[] | [.id, .repository.full_name] | @tsv' |
   while IFS=$'	' read -r id repo; do
     GH_TOKEN="$MACHINE" gh api -X PATCH "user/repository_invitations/$id" >/dev/null &&
       printf 'accepted %s\n' "$repo"
   done
   ```

   ```sh
   while read -r r; do
     role=$(GH_TOKEN="$OWNER" gh api \
       "repos/smores56/$r/collaborators/smores56-agent/permission" --jq .role_name)
     perms=$(GH_TOKEN="$MACHINE" gh api "repos/smores56/$r" \
       --jq '[.permissions.admin,.permissions.maintain,.permissions.push] | @tsv')
     printf '%-24s %-6s %s\n' "$r" "$role" "$perms"
   done < <(gh repo list smores56 --limit 400 --json name,isArchived \
     --jq '.[] | select(.isArchived|not) | .name')
   ```

4. Author the machine PAT into the host's SOPS bundle, as the operator:

   ```sh
   scripts/secrets-operator.sh edit agent-machine-github-token.yaml
   scripts/secrets-operator.sh stage agent-machine-github-token.yaml
   sudo systemctl restart quadlet-secrets.service agent-general.service
   ```

   The general agent's `gh` wrapper and its git credential helper read
   `/run/secrets/agent-machine-github-token`; the gateway environment never
   holds the value. `agent-general.service` mounts it; `agent-local.service`
   mounts no token and its `gh` fails closed.


### 2.5 Prove the ceiling

A plain `git push` authenticates as the owner even when the URL carries
`x-access-token`, so the proof must run through a clean environment:

```sh
TOKEN_FILE="$HOME/.config/smores56-agent/token"
printf '#!/bin/sh\ncat "%s"\n' "$TOKEN_FILE" >/tmp/askpass-machine.sh
chmod 700 /tmp/askpass-machine.sh
gitm() {
  env -i PATH=/usr/bin:/bin HOME=/tmp/empty-home GIT_CONFIG_NOSYSTEM=1 \
    GIT_CONFIG_GLOBAL=/dev/null GIT_ASKPASS=/tmp/askpass-machine.sh \
    GIT_TERMINAL_PROMPT=0 git -c credential.helper= \
    -c user.name='smores56 agent' \
    -c user.email='smores56-agent@users.noreply.github.com' "$@"
}
gitm clone --depth 1 https://x-access-token@github.com/smores56/homelab-platform.git
cd homelab-platform && git commit --allow-empty -m 'authority probe'
gitm push origin HEAD:refs/heads/probe      # succeeds
gitm push origin HEAD:main                  # rejected: repository rule violations
gitm push --force origin HEAD:main          # the same message
gitm push origin :main                      # refusing to delete the current branch
```

A push touching `.github/workflows/**` is refused earlier, by the missing
`workflow` scope; Administration endpoints answer `404`. Close the probe PR,
delete the branch, then revoke the transient owner token and remove both local
copies:

```sh
rm -f ~/.config/smores56-agent/owner-token ~/.config/smores56-agent/token
```

Rotating the machine PAT is: revoke it as the machine user, create a
replacement with scope `repo` only, then `scripts/secrets-operator.sh edit
agent-machine-github-token.yaml`, stage it, and restart `quadlet-secrets.service
agent-general.service`. The operator's `~/.config/smores56-agent/token` is only
for the ceiling proof above; the host's copy is the SOPS value.

### 2.6 The sdlc CLI and the single identity

The general agent has one GitHub identity, the machine user §2.4 creates. `gh`,
the `sdlc` CLI and git all authenticate with the mounted machine token; there is
no second token and no owner identity inside the agent.

The CLI is not in the image. The general deployment mounts `/srv/git` and the
wrapper runs `/srv/git/github.com/smores56/ai-sdlc/sdlc_commands.py` (the older
`sdlc_issues.py` name is still accepted for a checkout that has not moved). The general
workspace's `skills/` is a symlink to that checkout's `skills/`, so an agent
edit is a checkout edit, not a copy in the state dataset. The agent commits and
pushes there with the machine credential. A missing checkout warns and removes a
workspace `skills/` that is a symlink, so nanobot can create a real directory
instead of crash-looping on the dangling link; the next seed run with the
checkout present links it again. `sdlc` exits non-zero; it never falls back to a
stale vendored copy.

The first start after this change moves an old real `skills/` directory to
`skills.pre-symlink.<utc>` and creates the link. The hourly `git-fetch.timer`
fast-forwards the checkout; the symlink follows it.

```sh
# Agent skill edit: edit through the workspace symlink, then commit/push.
git -C /srv/git/github.com/smores56/ai-sdlc status --short
git -C /srv/git/github.com/smores56/ai-sdlc add skills/<name>
git -C /srv/git/github.com/smores56/ai-sdlc commit -m 'docs(skills): ...'
git -C /srv/git/github.com/smores56/ai-sdlc push
```

## 3. Secrets and rotation

A container that already mounts a rotated file keeps the old value until it
restarts.

### 3.1 Rotate a Cloudflare-derived secret

The R2 pair is authored only in the Cloudflare bundle, then derived:

```sh
sops secrets/cloudflare.json          # restic-backup-rw-*
scripts/cloudflare-derive.sh
scripts/secrets-operator.sh stage r2-credentials.yaml
scripts/secrets-operator.sh verify
```

### 3.2 Add an output the index does not name

An output the index already names is `edit` and `stage`, nothing else. A new one
is an index line plus its key in a bundle, in one commit.

```sh
python3 scripts/secrets-index.py list | grep notifications     # bundle and consumer
scripts/secrets-operator.sh edit notifications.yaml      # notifications.smortress-deploy
scripts/secrets-operator.sh stage notifications.yaml
scripts/secrets-operator.sh verify                       # policy, index and bundles agree
python3 scripts/secrets-check.py --shadow      # manifest matches the index
```

Only a secret whose *manifest line* changes needs the image and a reboot. A hand
edit of `/etc/homelab/secrets.manifest` is neither needed nor kept: bootc merges
`/etc` once per deployment, so the image's `/usr/share` copy is the author and the
seed rewrites the read copy on every boot.

### 3.3 Rotate the smores account password

```sh
read -rsp 'smores account password: ' password; echo
printf '%s\n' "$password" | openssl passwd -6 -stdin   # the hash to paste
unset password
scripts/secrets-operator.sh edit smores-password-hash.yaml     # smores.password_hash
scripts/secrets-operator.sh stage smores-password-hash.yaml
scripts/secrets-operator.sh verify
```

Commit the bundle, put the password in the recovery kit, then apply it and prove
it at the console — never over the SSH session the old password protects:

```sh
sudo systemctl restart user-password.service
sudo journalctl -b -u user-password.service --no-pager
sudo getent shadow smores | cut -d: -f2 | cut -c1-3   # must print $6$
```

The journal must contain `re-applied the smores password field from ciphertext`.

### 3.4 Rotate an application secret

Rotate the ciphertext and stage it, then change the password in PostgreSQL from the
staged copy before restarting the containers that read it:

```sh
scripts/secrets-operator.sh edit immich-db-password.yaml   # immich.db_password: openssl rand -hex 32
scripts/secrets-operator.sh stage immich-db-password.yaml
sudo podman exec -i immich-postgres psql -U immich -d immich \
  -c "ALTER USER immich WITH PASSWORD '$(sudo sops --decrypt --extract '["immich"]["db_password"]' /var/lib/homelab/secrets/apps.json)'"
sudo systemctl restart quadlet-secrets.service immich-postgres.service immich-server.service
git commit -am 'chore(core): rotate the Immich database password'
git push
```

### 3.5 Rotate the agent's credentials

nanobot reads its WebUI password from `channels.websocket.tokenIssueSecret`, which
`agent-config.service` rewrites into
`/var/lib/state/agent/{local,general}/config.json` at every start from the decrypted
`agent-ui-*-password` secret. The hosted provider key never enters either agent:
it is `agent-hosted-key`, mounted by `agent-proxy.service` alone. A rotation
therefore reaches nothing until the writer restarts first and the containers that
read the values restart after:

```sh
scripts/secrets-operator.sh edit agent-hosted-key.yaml             # agent.hosted_key: the provider's key, not ours
scripts/secrets-operator.sh edit agent-ui-personal-password.yaml   # ui.personal_password
scripts/secrets-operator.sh edit agent-ui-general-password.yaml    # ui.general_password
scripts/secrets-operator.sh edit tinyfish-api-key.yaml             # tinyfish.api_key: the search account's key
scripts/secrets-operator.sh stage agent-hosted-key.yaml            # all four are in agents.json
sudo systemctl restart quadlet-secrets.service agent-config.service
sudo systemctl restart agent-local.service agent-general.service
sudo systemctl restart agent-proxy.service   # when the rotation is the hosted key
sudo systemctl restart tinyfish-proxy.service agent-general.service   # when it is the search key
git commit -am 'chore(agent): rotate the agent credentials'
git push
```

Restarting the agent is the step that is easy to skip: it read the old config
when it started, so the WebUI keeps accepting the old password until it restarts.
The password is written into the dataset config, so the agent process itself can
read it; the boundary that matters is the mount and the network, not the login
gate.

The machine GitHub token is not in this list: it is §2.4, and a rotation
restarts `quadlet-secrets.service agent-general.service`.

**The WebUI passwords sit inside a restorable dataset**, so they are in the Restic
snapshots and in R2; they gate only their own deployment. The provider key is in
no dataset at all.


### 3.6 Change the SOPS policy

`scripts/sops-policy.py` is canonical in this repository. `scripts/check/sops-drift.sh`
renders `.sops.yaml` from it and runs the keyless policy check, so CI fails when
the committed config or any ciphertext's recipient block drifts. Dotfiles keeps a
byte-identical vendored copy and compares toward this repository in its own test,
so the dependency runs one way: a human checkout may audit the machine, never the
reverse. Change the policy here, copy it to dotfiles, then render and rekey:

```sh
python3 scripts/sops-policy.py render --profile platform >.sops.yaml
scripts/secrets-operator.sh rekey --rotate
scripts/secrets-operator.sh verify
```

## 4. Deploy

### 4.1 Create the fleet check

One check covers the public edge and the tailnet names: `scripts/verify-fleet.sh`
iterates both classes and prints one verdict, and
`.github/workflows/verify-fleet.yml` runs it daily. It reads its ping URL from the
`deploy-notify` Environment; give that environment the `main`-only branch policy
2.3 gives `server-image`. It joins the tailnet as `tag:probe` through a **trust
credential** (Settings › Trust credentials › OIDC), so the job holds no secret:
the credential's claims must accept this repository (subject
`repo:smores56/homelab-platform:environment:deploy-notify`), it carries
`tag:probe`, and its client id and audience are set as environment *variables*:

```sh
gh variable set TS_OIDC_CLIENT_ID --env deploy-notify --repo smores56/homelab-platform
gh variable set TS_OIDC_AUDIENCE --env deploy-notify --repo smores56/homelab-platform
```

A join that fails with "provide either an auth key, OAuth secret and tags, or
federated identity" means those two variables are unset — the job then pages
`smoresnet-fleet` rather than passing quietly. Create the check in the project with a `1 day` period
and a `6 hour` grace, then copy its ping URL in:

```sh
OWNER=$(cat ~/.config/smores56-agent/owner-token)
printf 'smoresnet-fleet: %s\n' '<ping url>' | GH_TOKEN="$OWNER" \
  gh secret set NOTIFICATIONS --env deploy-notify --repo smores56/homelab-platform
```

Run it once so the check has an answer, and read the job's own output: it prints
one `ok`/`FAIL`/`note` line per probe, then one verdict.

```sh
GH_TOKEN="$OWNER" gh workflow run verify-fleet.yml --repo smores56/homelab-platform
GH_TOKEN="$OWNER" gh run watch --repo smores56/homelab-platform
```

The script needs a tailnet node for the names class and DNS plus TLS for the edge
class, so it is also the operator's tool during an outage; `--dry-run` prints the
plan without contacting anything:

```sh
scripts/verify-fleet.sh --dry-run                     # the nine entries and the CAA row
scripts/verify-fleet.sh                               # one verdict
FLEET_CERT_MIN_DAYS=100000 scripts/verify-fleet.sh     # every certificate leg, red
CAA_ZONE=example.com scripts/verify-caa.sh            # a zone with no CAA, a notice
```

`verify-caa.sh` prints a `note` and exits 0 until the zone's `CAA` records exist;
its exit status folds into the fleet verdict.

### 4.2 T5: the owner's first run

One sitting, in this order — step 1 can block everything after it.

1. **Apply the CAA records**: `tofu -chdir=tofu apply -no-color` from a clean
   checkout of `main`.
2. **Read the zone back**: `dig +short CAA sammohr.dev` must print **both**
   `0 issue "letsencrypt.org"` and `0 issuewild "letsencrypt.org"` **plus**
   Cloudflare's appended set (`pki.goog`, `sectigo.com`, DigiCert, `ssl.com`).
   Anything short of the two declared values: `git revert` the commit and
   re-apply; never edit the zone by hand.
3. **Force the renewal** on the VPS. **`rm -rf` on the wrong path takes every
   name's certificate with it**: list first, copy the path into the delete.

   ```sh
   ssh root@smoresnet
   ls -d /var/lib/caddy/.local/share/caddy/certificates/*/photos.sammohr.dev
   rm -rf /var/lib/caddy/.local/share/caddy/certificates/*/photos.sammohr.dev
   systemctl restart caddy
   openssl s_client -connect photos.sammohr.dev:443 -servername photos.sammohr.dev \
     </dev/null 2>/dev/null | openssl x509 -noout -subject -dates
   ```

   `subject` must be `photos.sammohr.dev` and `notAfter` the new window. If
   finalize fails with `urn:ietf:params:acme:error:unauthorized - authorizations
   for these identifiers not found`, stop Caddy, move
   `/var/lib/caddy/.local/share/caddy/acme` aside, start Caddy so it registers a
   fresh account, and let it obtain. The issuer must be `acme-v02`, not
   `acme-staging-v02`.
4. **Kanbei's Universal SSL re-validation**: SSL/TLS → Edge Certificates must show
   `kanbei.sammohr.dev` (and the zone's wildcard) active, not pending or expired.
5. **Create the Healthchecks check and `NOTIFICATIONS`**: `1 day` period, `6 hour`
   grace, then the `gh secret set` above.
6. **One green dispatch**: `gh workflow run verify-fleet.yml`, then read the
   `ok`/`note` lines.
7. **One deliberate failure**: from a scratch branch, point one probe in
   `scripts/verify-fleet.sh` at a host that cannot answer, run
   `gh workflow run verify-fleet.yml --ref <branch>`, and watch the run go
   red and the page arrive. Delete the branch.

### 4.3 Create the deploy plane's check

One dead-man check covers the deploy plane: a clean platform update pings it, and
a run of a deploy unit that fails pages it. The URL is the `smortress-deploy:` line of
`notifications` in `secrets/boot.json`, which the decrypt unit writes to
`/run/homelab/secrets/notifications.yaml`, and `deploy-page` reads that key
from there. Give the check a period and grace that outlast
one update window, and seed the secret the way 3.2 seeds any other:

```sh
sops secrets/boot.json                     # notifications: smortress-deploy: <ping url>
scripts/secrets-operator.sh stage notifications.yaml
sudo systemctl restart sops-decrypt.service
sudo grep -q '^smortress-deploy:' /run/homelab/secrets/notifications.yaml && echo seeded
```

The test proves the file is there and non-empty, and nothing in that sequence
prints the URL.

### 4.4 The operator's view of the deploy state

`bootc status` is the image a host runs. The platform update journals the
deployment it staged or switched to, and the timers below are the only schedules
that move it.

```sh
sudo bootc status
journalctl -u platform-update -b --no-pager -n 50
```

Run repository commands only from the operator checkout
(`/var/home/smores/homelab-platform`): `/srv/git/…` is the agent workspace, and
the two can be at different commits. `/srv/git` is also the `raw/git` dataset:
`hosts/server/scripts/init-zpool.sh` creates it, owns it as `smores:smores`, and
re-applies its ACL at every boot, so no repository or script takes ownership of
it. `dotfiles` links `~/Repos` to it (and `~/Sync` to `/srv/files`) because both
are mountpoints; the image never writes into `$HOME`.

### 4.5 The update timers

`platform-update.timer` fires at 03:00 America/New_York and starts
`platform-update.service`, whose whole `ExecStart` is
`bootc upgrade --apply --soft-reboot=auto`. The deployment tracks the published
tag (`server:latest`), so the pull follows it, stages what it finds, and `--apply`
takes the restart only when the run staged something -- in userspace when the new
deployment allows it, and as a full reboot when it does not (§5.21). The timer is not `Persistent=`, so a host that was off is not
owed an update on the way up: the next window is the retry. Nothing on the host
polls GitHub; the published tag is the reference. The edge runs the same shape at
03:30 and the Pi at Sunday 04:30 against their own references
(`hosts/edge/runbook.md`, `hosts/tang/runbook.md`).

To move the box before its window, start that unit; it is the only lever:

```sh
sudo systemctl start platform-update.service
```

`bootc upgrade --check` is the read-only probe: it pulls metadata and answers
whether the tag has moved, without staging or rebooting anything.

```sh
sudo bootc upgrade --check      # "No update available" until the tag moves
```

The signature is checked on that pull, every time. bootc pulls through
`/etc/containers/policy.json`, whose default rule is `reject`, so an image the
repository's cosign key did not sign fails the run instead of booting; the unit
passes no policy flag because the policy is the check.

**One-time: move a digest-pinned deployment onto the tag.** A host installed
before this rule runs `server@sha256:…`, or the mixed form
`server:latest@sha256:…` that a digest switch leaves behind. bootc follows
neither: a digest re-resolves the same image forever, and the mixed form fails
the pull outright with `Docker references with both a tag and digest are
currently not supported`. Move it once, by hand:

```sh
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab-platform/server:latest
sudo bootc status               # the deployment now names server:latest
```

- [ ] **Not yet proved on a host (spike):** `bootc upgrade --check` follows the
      published tag and reports an update after a publish, and an unsigned build
      of the repository is refused by the policy on the same pull. Until that line
      is ticked, the fallback is the digest-resolved switch this runbook used to
      describe. One host has run the mixed form: the probe refused it with the
      tag-and-digest error above, before any pull, which is why the switch is a
      step and not a note.

`state-snapshot.timer` fires at 02:30 America/New_York, after the 21:00 Immich
dump and the midnight R2 backup and before the 03:00 bootc window. It takes the
pre-update snapshot of every `state/*` dataset, holds it for three nights,
records what each container was running, and then runs `podman auto-update` --
so it is the only schedule an application image moves on, and a bad image is a
rollback to that snapshot (5.12). It is not `Persistent=` either: a host that was
off is not owed an update, and a missed run must not fire during a restore drill.

```sh
systemctl list-timers platform-update.timer state-snapshot.timer
systemctl status platform-update.service state-snapshot.service
journalctl -u platform-update.service -u state-snapshot.service -b --no-pager
```

The platform update is what restarts: `bootc upgrade --apply` hands the staged
deployment to a userspace restart when it is soft-reboot capable and takes a
full boot when it is not -- that is what bootc's `--apply` is -- so the 03:00
window ends in a fresh userspace either way, and greenboot judges that boot.

A soft reboot keeps `_BOOT_ID`, so the platform unit's `-b` journal line covers
both the run that staged the deployment and the userspace that restarted: read
it with `-b` in that window. Only a full-reboot window puts the run in the
previous boot, where the journal shows it without `-b`.

`TimeoutStartSec=8000` is the net under a wedged registry, not a normal budget. An
update that fails pages: both update units carry `OnFailure=` to the page unit,
which reads `/run/homelab/secrets/notifications.yaml`, so a host whose secret
was never seeded says so in the journal instead of paging nowhere.

A successful window ends with the restart it asked bootc for, and systemd sends
that restart as `SIGTERM` to `platform-update.service`. The unit names the signal
in `SuccessExitStatus=SIGTERM` because `Type=oneshot` is the one service type
systemd does not already read `SIGTERM` as a clean exit for: a staged update that
restarts is `success`, not `failed`, and `OnFailure=` is never requested on that
path. A real failure -- a nonzero exit before staging, `TimeoutStartSec=8000`, or
an abnormal `SIGKILL`/`SIGSEGV` -- still fails the unit and pages exactly once. An
operator's `systemctl stop` or a maintenance reboot during the window sends the
same `SIGTERM`, so it is success and does not page: the operator asked for it,
and the next window retries.

The update does not judge its own boot. The next boot is judged by greenboot, and
what a green and a red verdict look like is 4.6 and 4.10.

### 4.6 The boot verdict and the rollback

Two nets, and greenboot owns both. The check in userspace is
`/etc/greenboot/check/required.d/10-health.sh`, which sources this host's
assertions from `/etc/greenboot/assertions.d/10-health.sh`: it waits up to 300 s
for the pool to read `ONLINE` and for every unit in
`/usr/share/homelab/deploy-units.txt` to be active, and the healthcheck's
drop-in raises the unit's timeout to 600 s so a slow boot is not a failed one.
The counter is the net under a boot that never reaches userspace at all.

- **Green**: the healthcheck exits 0, greenboot marks the deployment good and
  clears the counter, and `boot-counter-arm.service` puts
  `boot_success=1 boot_counter=3` back — `Requires=` on the healthcheck is what
  keeps the arm out of a red boot. `greenboot-set-rollback-trigger.service`
  records the staged deployment when ostree finalizes it, so a deployment the
  bootloader dropped is not made permanent.
- **Red**: the healthcheck exits non-zero, and its journal carries the report
  lines the check writes — `10-health: <unit>: not active`,
  `10-health: zpool: <health>`, and the closing
  `10-health: this deployment is not serving; greenboot will roll it back`.
  greenboot then records its verdict and reboots; `boot_success` is not 1, so on
  the boot that follows GRUB's counter spends an attempt, and when the attempts
  are gone GRUB selects the rollback entry and greenboot runs
  `bootc rollback --apply`, putting the previous deployment back. A switch that
  fails on its own pages through the deploy units' `OnFailure=`; a boot verdict is
  greenboot's, and the unit's exit status is what it reads.

```sh
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service --no-pager
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service  # success / 0
sudo grub2-editenv /boot/grub2/grubenv list     # boot_success=1, boot_counter=3, no default
sudo bootc status --json | jq -r '.status.booted.image.imageDigest'
```

A refusal is not a state you clear on the host: a red boot is a deployment to fix
by publishing a new image, and the rollback only puts the previous one back.
4.10 is the rehearsal that proves both nets on a host you can reboot.

### 4.7 A restored or rebuilt host

There is no deploy record to seed: `bootc status` is the image the host runs, and
the platform update and the runtime extension are pull-only, so a restored host
reaches the same state on its next window and merge.

```sh
sudo bootc status --json | jq -r '.status.booted.image.imageDigest'
```

### 4.9 Serve routes

`tailscale-serve.service` declares every route at boot. **Repair an
empty Serve table by starting the unit, never by retyping a `tailscale serve`
command.** HTTPS certificates for the tailnet are an admin-console toggle.

```sh
sudo systemctl start tailscale-serve.service
tailscale serve status
```

The CLI is the base image's (SDLC #1299, T14): the reconciler runs
`/usr/libexec/tailscale-cli`, which execs `/usr/bin/tailscale`, the same stream
binary as the `tailscaled` it talks to. So the CLI and the daemon move together
with the stream, and a CLI that does not answer is a stream fault, not a Serve
one — check the pair and the subcommand before reading any route:

```sh
tailscale version 2>&1 | head -1
tailscaled --version 2>&1 | head -1   # the same version line: one stream, one CLI
tailscale serve --help >/dev/null && echo 'the CLI answers'
```

Expect one host route on 443 to `http://127.0.0.1:2283` (Immich, plus
`/wallpapers/`), and the `svc:` names. Nothing here is Funnel. The wallpaper route is a `Path` target rather than a
`Proxy`:

```sh
curl -fsS https://smortress.<tailnet>.ts.net/wallpapers/ | head
systemctl status zfs-ready@raw-wallpapers.service   # an empty listing means not mounted
```

The Syncthing GUI is reachable only through the `svc:sync` Service: a loopback
proxy answers on `127.0.0.1:8385` and forwards with the Host rewritten, and
`syncthing-hostcheck.service` writes the GUI's own host check back on at
every boot.

```sh
sudo systemctl status syncthing-hostcheck.service
sudo curl -fsS -H 'Host: evil.example' -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:8384/rest/noauth/health          # 403: the check is on
curl -fsS -o /dev/null -w '%{http_code}\n' https://sync.<tailnet>.ts.net/rest/noauth/health
tailscale serve status                              # no :10000 entry
```

The identity and the peer list live in `/var/lib/state/syncthing/config`, and
they are only there while `tank/state/syncthing-config` is mounted at that path.
A child dataset still mounted at the pre-T3 `/var/lib/syncthing/config` leaves
the path the unit reads as a plain directory on `tank/state`: Syncthing starts
against it, generates a certificate, and its device ID changes, which makes every
peer's record stale while the GUI and the LAN listener still look healthy. Read a
device-ID mismatch as this first:

```sh
findmnt -T /var/lib/state/syncthing/config      # want tank/state/syncthing-config, not tank/state
zfs list -o name,mountpoint tank/state/syncthing-config
```

The recovery is a copy of the real tree onto the path the unit reads, with the
daemon stopped so it cannot write into the directory being replaced:

```sh
sudo systemctl stop syncthing.service
sudo rsync -a --delete /var/lib/syncthing/config/ /var/lib/state/syncthing/config/
sudo systemctl start syncthing.service
```

The old ID is back afterwards, so no peer needs re-adding. Keep the legacy mount
until a sync cycle is clean, then retire it with `sudo zfs set canmount=off`.

A route that still answers on `10000` is a stale handler:
`sudo systemctl start tailscale-serve.service` retires it, or do it by
hand with `tailscale serve --https=10000 off`.

A dead proxy or a failed enforcement is a GUI nobody can open. This hand recovery
is a stopgap, because a reboot re-runs the enforcement and the Serve producer:

```sh
key=$(sudo sed -n 's:.*<apikey>\(.*\)</apikey>.*:\1:p' /var/lib/state/syncthing/config/config.xml)
sudo curl -fsS -X PATCH -H "X-API-Key: $key" -H 'Content-Type: application/json' \
  -d '{"insecureSkipHostcheck": true}' http://127.0.0.1:8384/rest/config/gui
sudo tailscale serve --bg --https=10000 http://127.0.0.1:8384
```

The GUI has no password of its own: the tailnet-only route is its whole access
control.

### 4.10 Daily deploy and greenboot rollback drill

Two halves: what an operator reads after any deploy (read-only, no reboot), and a
rollback rehearsal that needs a spare host or a maintenance window. The first half
runs every day; the second runs after anything that touches greenboot, the
counter or the update units.

#### Observation — safe, after every deploy

```sh
systemctl list-timers platform-update.timer
# NEXT 03:00 for the platform, LAST the last real run
sudo journalctl -u platform-update.service --no-pager
# one `bootc switch` per platform run, and no `Failed with result 'exit-code'`;
# no `-b`, because a platform run that switched is journaled in the boot it left
sudo bootc status
# booted: the deployment the host runs; staged: empty until a window pulls again
sudo grub2-editenv /boot/grub2/grubenv list
# boot_success=1 boot_counter=3 and no `default` line — the counter at rest
```

The platform unit's `-b` output is empty after a 03:00 run that switched and
rebooted: its lines belong to the boot it left, so read it without `-b` for the
last window.

**The green verdict** is `systemctl show -p Result -p ExecMainStatus
greenboot-healthcheck.service` reading `Result=success` and `ExecMainStatus=0`
for this boot, with `boot-counter-arm.service` active in the same boot
(that unit `Requires=` the healthcheck, so it cannot have run on a red one):

```sh
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service --no-pager
```

**The red verdict** is `Result=exit-code` with the check's own report lines in
the journal (`10-health: <unit>: not active`, `10-health: zpool: <health>`, then
`10-health: this deployment is not serving; greenboot will roll it back`), no arm
in that boot, and `boot_counter` left to be spent; greenboot records the verdict
and reboots, and after the attempts the rollback entry is what boots.

#### Rollback rehearsal — spare host or maintenance window

**This reboots the host at least once and, if it works, twice**: run it on a spare
host, or inside a maintenance window on smortress. There is no `--dry-run` for a
boot: the mechanism is the bootloader's, and the only honest rehearsal is a boot
the check is meant to fail.

The mechanism, in order: greenboot's healthcheck exits non-zero → `boot_success`
is not 1, so the counter is not cleared and `boot-counter-arm.service`
never runs → greenboot records the verdict and reboots → GRUB's snippet in
`/boot/grub2/custom.cfg` spends one `boot_counter` per boot → when the attempts
are gone, GRUB selects the rollback entry and greenboot runs
`bootc rollback --apply`, returning the previous deployment.

**Force the condition** by giving greenboot's check a second assertion file: the
shared check refuses to run when `/etc/greenboot/assertions.d/` does not hold
exactly one file, so it fails deterministically without waiting out the 300 s
budget.

```sh
sudo install -m 0644 /dev/null /etc/greenboot/assertions.d/99-drill.sh   # the failure
sudo /etc/greenboot/check/required.d/10-health.sh; echo "exit $?"       # 1: 2 assertion files
sudo rm /etc/greenboot/assertions.d/99-drill.sh                         # BEFORE the reboot
```

Run the check script, not `systemctl restart greenboot-healthcheck.service`: the
script is the check and nothing else, while the unit's failure path is greenboot's
own, and a rehearsal must not hand it a red boot by accident.

That is the userspace half: the check fails on demand and the arm unit is
`Requires=`-ed out. Removing the file **before** the reboot matters, and so does
knowing that a rollback reverts `/usr`, not `/etc`: an extra assertion file left
behind fails greenboot on every later boot too, and no rollback clears it. On a
spare host, leave the file in place and reboot: it fails the boot, so nothing
else has to.

```sh
sudo install -m 0644 /dev/null /etc/greenboot/assertions.d/99-drill.sh
sudo grub2-editenv /boot/grub2/grubenv set boot_success=0      # what a red boot leaves
sudo reboot
```

After that reboot, before removing the drill file:

```sh
journalctl -b -u greenboot-healthcheck.service --no-pager      # the red verdict
sudo grub2-editenv /boot/grub2/grubenv list                    # boot_counter spent, no boot_success
sudo bootc status                                              # booted: the previous deployment
```

A slower variant that proves the same net without a drill file is masking one
unit from `/usr/share/homelab/deploy-units.txt` (`sudo systemctl mask
user-password.service`) and rebooting; unmask it before the host is left
alone. Either way, the rehearsal is done only when a green boot has put
`boot_success=1 boot_counter=3` back (the observation step above) — that is the
arm unit proving it ran, which is the half a red boot cannot show.

### 4.11 Notifications

One plane, declared in `lib/notify/checks.tsv` and gated by
`scripts/check/notify.sh`: every ping goes through `scripts/lib/notify.sh`, and a
check's name is its key in the `notifications` document, its row in that file, and
its name in the account. A pinger that dies fails the pull request instead of
aging red in the dashboard — the failure that left two retired checks and `apps`
red for hours (`#1220`).

| check | period / grace | answered by | pushover |
| --- | --- | --- | --- |
| `smortress-deploy` | 5m / 15m | the platform update and `deploy-page` on a failed unit | high |
| `smortress-restic` | 1h / 45m | `restic-verify.timer` at `*:40` | high |
| `smoresnet-boot` | 1d / 6h | a green boot on the edge, and its failed switch | emergency |
| `smoresnet-fleet` | 1d / 6h | `verify-fleet.yml`, daily at 04:23 | high |

All four checks live in one project (the assert reads that project with one
key), and they are declared with exactly the slugs, periods and graces in the
table above — `scripts/notify-sync.sh --assert` compares them.

Two Pushover integrations, created once in the project with **no checks
selected** so they apply to all four, then toggled per check: `pushover` (priority
1, which bypasses quiet hours) and `pushover-emergency` (priority 2, retry 300s,
expire 3600s, repeating until acknowledged). Emergency is only on `smoresnet-boot`:
it is the one condition that is actionable and does not clear itself. Email stays
enabled on all four — an alert whose only transport is the phone has no second way
to arrive — and Account Settings › Email Reports › hourly "any check down" is the
backstop for when the phone channel is the thing that broke.

Two operator values, and one command that proves them:

```sh
# the document a host stages: the same one-line-per-check file CI carries
printf 'smoresnet-fleet: %s\n' '<ping url>' | GH_TOKEN="$OWNER" \
  gh secret set NOTIFICATIONS --env deploy-notify --repo smores56/homelab-platform
# a READ-ONLY project key: the assert can read every check and change none
GH_TOKEN="$OWNER" gh secret set HEALTHCHECKS_READ_KEY --env deploy-notify \
  --repo smores56/homelab-platform
scripts/notify-sync.sh --assert     # HEALTHCHECKS_API_KEY in the environment
```

`--assert` fails on a declared check the account lacks, and on a period or grace
that drifted; a check in the account that the declaration does not name is a
`note` (delete it, or add the row) and fails only under `--strict`. The daily
workflow runs it beside the fleet probe, and an assert failure pings
`smoresnet-fleet`'s `/fail` so the assertion pages rather than only reddening a run.

Rotating anything here is one edit plus one stage: the check urls are
`notifications` in `secrets/boot.json` (§3.2), the edge's copy is staged by hand
and must carry `smoresnet-boot:` (§ its own runbook), and the account is compared by
`--assert`. Prove the plane once a host is deployed: stop a planned app and read
the push inside five minutes (§4.3 does exactly that), then force a restic
verdict red and read the second.

## 5. Applications and agents

### 5.1 Publish and sign the application images

The host's default-reject policy accepts an application image only when it is
signed by the smortress cosign key and pushed under
`ghcr.io/smores56/homelab-platform`.

```sh
gh workflow run publish-app-images.yml --repo smores56/homelab-platform
gh run watch --repo smores56/homelab-platform
skopeo inspect --no-tags --format '{{.Digest}}' \
  docker://ghcr.io/smores56/homelab-platform/immich-server:latest
```

The copy is by tag and the workflow also runs daily: the row's upstream reference
is the hold, and our `:latest` moves when that hold moves, so an upstream release
reaches the host without a commit here. The mirror signs the digest it landed and
refuses the push if the tag moved while it signed, which is what makes "the tag
resolves to what I signed" the proof.

The images this repository builds itself are one workflow over a matrix
(`publish-images.yml`), so a dispatch publishes all five:

```sh
gh workflow run publish-images.yml --repo smores56/homelab-platform
gh run watch --repo smores56/homelab-platform
```

A green run prints every mirrored reference and each built image's image row for
`scripts/quadlet-images.sh`. **Make each GHCR package public and confirm the
unauthenticated inspect answers before the platform image that names it is
deployed**: a private package is a failed pull on the first boot.

**Immich stays on v3.0.3 until the cutover restore has passed**: its database was
written by that version, and a major bump is its own window, never a step inside a
data migration. That is a hold in the table, not a digest in the Quadlet: the row
names the version and the comment above it says why (5.12).

### 5.2 Deploy a Quadlet change

The application Quadlets are payload rows (SDLC #1286): the image ships none, so
a change is an extension release and the 04:00 timer merges it, or the operator
runs the updater by hand. Nothing here is a `bootc switch`, and the live apply
recreates the units whose files changed. The first landing after this move
merges the extension before the image switches: an image that switched first
would boot with no application Quadlet in either artifact until the extension
landed. Publish both, then on the host:

```sh
sudo systemctl start sysext-update.service     # fetch, verify, merge, apply
sudo systemctl start platform-update.service   # resolve the tag and switch
sudo systemctl reboot
```

The apply pass names what it recreated; a changed `.network` is stopped with its
containers, removed and recreated. Read the generator and the containers:

```sh
journalctl -b | grep -i quadlet-generator
journalctl -u sysext-update.service -n 20
systemctl list-units --all 'immich-*' 'opdshelf*' 'syncthing*' 'navidrome*'
sudo podman ps --format '{{.Names}} {{.Status}}'
```

Read the generator's own errors first: a container whose network file is missing
is dropped with `requested Quadlet unit <name>.network was not found`.
`immich-server`, `immich-postgres`, `immich-valkey`,
`immich-machine-learning`, `opdshelf`, `syncthing` and `navidrome` should all be
`Up`.

`/etc/containers/systemd` is mutable and survives a `bootc` update, and Quadlet
reads it before `/usr/share/containers/systemd`; the extension ships every
application Quadlet in `/usr/share`. Never leave a whole `.container` in `/etc`
for a name the extension ships: the generator reads `/etc` first, so a stale copy
shadows the payload's unit without a word. A per-host change is a `<name>.container.d/20-*.conf` drop-in. The new `syncthing` recovery group has no
Restic status until its first backup:

```sh
sudo systemctl start restic-backup@r2.service restic-verify.service
```

The Immich dump runs at 21:00 UTC so a same-day dump lands inside the 00:00 R2 run
with three hours of margin. **A failed dump leaves the previous one in place**, so
a red dump unit means R2 carries a stale database; the dump is root-only and is in
no other copy.

### 5.3 Navidrome's first boot and the one-time path cleanup

The publish run above must show `navidrome` at its digest and green before the
reboot that ships the unit, or the first pull fails under the default-reject
policy. The first visit to `https://navidrome.<tailnet>.ts.net/` shows Navidrome's
"Create Admin" screen: create the one admin user here. `/ping` proves the process
is up:

```sh
curl -fsS https://navidrome.<tailnet>.ts.net/ping
```

`state/navidrome` changed the `music` unit's path list, so the first backup after
this deploy reads the whole library again and starts a new `host,paths` family.
Until the first new-family snapshot is `verified` in each backend,
`restic-verify.service` reports `music` stale: that is the expected red
window, not a fault.

Retire the old path family per §6.1a, which covers every unit: `music` is one of
the `units` it walks (`hosts/server/scripts/storage-layout.sh`).

**There is no routine `unlock`**: an exit 11 is a retried failure, and a stale lock
goes by hand only after the holder is confirmed gone, never from a timer.

### 5.4 Verify the applications and the closed LAN

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://immich.<tailnet>.ts.net/api/server/ping
curl -fsS -o /dev/null -w '%{http_code}\n' https://opds.<tailnet>.ts.net/healthz
curl -fsS -o /dev/null -w '%{http_code}\n' https://sync.<tailnet>.ts.net/rest/noauth/health
```

All three answer 200 from a tailnet device. From a machine on the LAN that is
**not** on the tailnet, both of these must time out: a connection means the
default zone is no longer `drop` or a Quadlet published an address it should not
have.

```sh
curl --max-time 3 http://10.0.0.125:22000
ssh -o ConnectTimeout=3 smores@10.0.0.125
```

The e-readers accept **EPUB only and absolute hrefs**: a PDF, CBZ or CBR in the
catalog is dropped without a message, so a book that is present in the tree can
still be invisible to the reader.

### 5.5 Validate the units and check the listeners

```sh
systemd-analyze verify hosts/server/units/systemd/nvidia-cdi.service
sudo /usr/lib/systemd/system-generators/podman-system-generator -dryrun -v 2>&1 \
  | grep -E 'agent-(config|model|local|general|proxy)\.(service|network)'
systemctl cat agent-proxy.service | head -40
```

```sh
sudo systemctl stop agent-local agent-model
sudo systemctl stop agent-local-network.service
sudo podman network rm systemd-agent-local
sudo systemctl start agent-local-network.service agent-model.service agent-local.service
```

```sh
sudo systemctl start zfs-ready@state-agent-model.service zfs-ready@state-agent-local.service \
  zfs-ready@state-agent-general.service nvidia-cdi.service
sudo nvidia-ctk cdi list                                     # nvidia.com/gpu=all
sudo systemctl start agent-config.service
sudo systemctl start agent-proxy.service tinyfish-proxy.service agent-model.service agent-general.service agent-local.service
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
sudo podman logs agent-local 2>&1 | grep -E 'WebSocket server listening|Health endpoint'
```

Five containers answer `Up`: the model server, the model proxy, the TinyFish
MCP proxy and the two agents. Each
agent is one process serving the agent loop and its WebUI, plus a health listener
on loopback (`127.0.0.1:18790`, deliberately unpublished); there is no separate
web UI container any more. The datasets must be `1000:1000 0750` and
`config.json` `0600` before the agents start. A `Permission denied` under
`/opt/data` means a restore left the tree root-owned: `chown -R 1000:1000` it,
never widen the mode.

A template change does not reach an already-seeded deployment, because the config
is copied in once and never rewritten. The WebUI password is the exception: the
seed unit refreshes that one field at every boot. `200` on the proxy's
`/v1/models` is the only proof the hosted provider key works; `401` means the
ciphertext still holds the seeded random value.

```sh
sudo rm /var/lib/state/agent/local/config.json
sudo systemctl restart agent-config.service agent-local.service
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18003/v1/models
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18008/
sudo podman exec agent-local curl -fsS http://127.0.0.1:18790/health
```

The personal side must have no egress, checked inside its own namespace: the route
and the failed connection are the proof, not a DNS lookup. `/proc/net/route` rather
than `ip route`, because neither agent image ships iproute2.

```sh
sudo podman exec agent-local python3 -c \
  'import socket; socket.create_connection(("1.1.1.1", 443), 3)' ; echo "exit=$?"
sudo podman exec agent-local python3 -c \
  'import socket; print(socket.create_connection(("agent-model", 8080), 3))'
```

**`agent-local.network` cannot be `Internal=true`**: netavark forwards no published
port on an internal network and firewalld never trusts one, so the container
listens, the unit is green, and the host cannot connect.

### 5.6 Check the agent Serve routes

The two agent WebUIs are Services, not paths: `svc:assistant` fronts the personal
deployment on `127.0.0.1:18008` and `svc:agent` the general one on
`127.0.0.1:18007`. **There is no handler for `127.0.0.1:18003` and there must
never be one**: a tailnet path to the proxy would let any device spend the
provider key. The TinyFish MCP proxy on `127.0.0.1:18009` is in the same class
and has no route either. The retired `/apps/agent-local` and
`/apps/agent-general` handlers are pruned by `tailscale-serve` on its
next run.

The WebUI answers on the Service; the health listener is not published, so it is
probed from inside the container. `/webui/bootstrap` is the gate: `401` without a
password, `200` with one.

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://assistant.<tailnet>.ts.net/
curl -fsS -o /dev/null -w '%{http_code}\n' https://agent.<tailnet>.ts.net/
curl -sS -o /dev/null -w '%{http_code}\n' \
  https://agent.<tailnet>.ts.net/webui/bootstrap   # 401 without a session
sudo podman exec agent-general curl -fsS http://127.0.0.1:18790/health
curl -fsS http://127.0.0.1:18009/healthz
```

Both agents search through a TinyFish MCP tool served by
`tinyfish-proxy`; each agent names the proxy and never the provider, and
the proxy is the only holder of the key. The proxy is attached to both
`agent-general.network` and `agent-local.network`: it keeps the egress route on
the general side, and the sealed personal agent reaches it on its own bridge
without a default route. nanobot 0.4.2 has one switch for its built-in web tools,
so `tools.web.enable` is false on both and the MCP server provides `search` and
`fetch_content`. The general deployment also enables `run_web_automation`, its
browser, because it has no attached desktop client; the tool is metered and runs
in the cloud, and the proxy still holds the key. The MCP connection is
asynchronous: the startup line `Registered N tools` is printed before it, so the
proof is `MCP connected servers: ['tinyfish']` and the tool `mcp_tinyfish_search`
in a turn. The configs whitelist the whole Podman bridge pool (`10.89.0.0/16`) in
`tools.ssrf_whitelist`; without it nanobot's SSRF guard refuses the private
address. Do not pin a single bridge /24: the allocator hands them out, and a
bridge created earlier can take the pinned range before its owner's network
exists. A turn that searches logs a
call to it:

```sh
sudo podman logs agent-general --since 5m 2>&1 | grep -E 'Registered .*tools|mcp_tinyfish|Tool call'
sudo podman logs tinyfish-proxy --since 5m 2>&1 | tail -5
```

**The search key is a bundle addition, so stage it before the image lands.**
`tinyfish-api-key.yaml` is named by the image's manifest; a host whose staged
`agents.json` predates the key fails `sops-decrypt` on the new boot,
and every unit that requires it (both agents, the proxy) stays down. Stage with
`scripts/secrets-operator.sh stage tinyfish-api-key.yaml` (or install the
ciphertext into `/var/lib/homelab/secrets/agents.json`) **before** the update,
then restart `sops-decrypt`. The recovery on a host that already booted
red is the same install, then restart decrypt, quadlet-secrets and agent-config,
then start the units.

**The scoped 1Password service account is one token, one mount.** `agent-general`
and `agent-opencode` mount `agent-1password-service-account` as a 0400 file;
`/usr/local/bin/op` reads that file and execs `/usr/lib/1password/op` with
`OP_SERVICE_ACCOUNT_TOKEN` in that one process's environment. Neither image has a
personal account config, a `~/.config/op`, or a 1Password app socket, and the
personal deployment mounts no token, so `op` fails closed there instead of
finding an identity.

The service account and its vault are the operator's to create in the 1Password
web UI: a dedicated vault holding only the items the agents should read, the
service account granted read access to it and nothing else, and the token copied
once. Then the token goes into the bundle, under the key the index names:

```sh
scripts/secrets-operator.sh edit agent-1password-service-account.yaml   # set agent.1password_service_account_token
scripts/secrets-operator.sh stage agent-1password-service-account.yaml  # before the update that mounts it
```

Stage it before the image lands, for the same reason as the search key: the
image's manifest names the output, so a staged `agents.json` without the key
fails `sops-decrypt` and takes every unit that requires it down. `stage` names
the consumers to restart; a running container keeps the secret value it was
created with, so a rotation needs both agent units restarted, not just decrypt.

The proof is from both containers: the service account answers, a dedicated-vault
item reads, and a vault it was not granted does not. Substitute the dedicated
vault's name and a real item reference:

```sh
for c in agent-general agent-opencode; do
  echo "== $c: identity and vaults"
  sudo podman exec "$c" op whoami
  sudo podman exec "$c" op vault list
  echo "== $c: dedicated vault (expect the item)"
  sudo podman exec "$c" op read 'op://<dedicated-vault>/<item>/<field>' >/dev/null && echo readable
  echo "== $c: a vault outside the grant (expect a denial)"
  sudo podman exec "$c" op read 'op://Private/<item>/<field>' >/dev/null 2>&1 \
    && echo "READABLE -- the service account is scoped too wide" || echo denied
done
```

`<field>` is the field id the item names, not always `password`: a Login item has
`password`, an API credential has `credential`. `op item get <item> --vault
<dedicated-vault> --format json | jq -r '.fields[].id'` lists them.
`Using configuration at non-standard location "/tmp/op-config"` on stderr is the
wrapper's own `OP_CONFIG_DIR`, not a fallback to a personal account.

`op whoami` must name the service account, not a human; a denial that is a sign-in
prompt instead of a permission error means the wrapper fell back to something,
which it has no path to do. The binary is a checksum pin in `lib/pins.env` and
both agent images install it, so a bump that moves one image fails the suite.

### 5.7 Collector sign-ins

Two collectors need a credential this repository cannot invent: the SimpleFIN
access URL, entered in the application's own UI, and the Mozilla account's Sync
session, created once inside a container because its reader has no UI. **The
SimpleFIN access URL embeds the account credentials**: never paste it into a
shell that logs. The mail and calendar collectors hold no session at all: both
read Thundermail with an app password that `quadlet-secrets` renders, and the
one-time procedure that moved their feeds off the bridge is §5.20.

**Every collector is personal-only**: the general deployment holds no personal
source, and no collector may run there. `uidvalidity changed` or `folders
disappeared` is a refusal and not a deletion — the collector exits non-zero and a
human reconciles it.

**The browsing feed is read from Mozilla Sync, and the session file is the
account's login**: `ffsclient` in the runtime image pulls the account's history
collection every fifteen minutes, and a copy of `session.secret` is a copy of the
login. A leaked one is revoked from the account's connected-devices list, not by
rotating the password. The reader keeps itself signed in: it refreshes the OAuth
token with the stored refresh token and rewrites the file in place, so there is
exactly one interactive moment, and it is the one below.

`ffsclient login` takes the password as an argument, which is why it is **not** a
unit and never a command line typed on the host: the value would land in the
shell history, the journal and `podman inspect`. Run it in a container whose
argv holds nothing but the reader's own flags, and type the password into the
container's shell. `--user 1000:1000` is not optional: without it the file is
written by root, and every pass of the unit -- which runs as 1000 -- fails to read
a session that `check-session` in this container calls valid:

```sh
# The directory agent-config-seed creates at 0700; make it now if this host has
# not booted with the unit yet, because Podman would create a root-owned one.
sudo install -d -o 1000 -g 1000 -m 0700 \
  /var/lib/state/agent/local/quarantine/firefox-sync
sudo podman run --rm -it \
  --network systemd-agent-waterfox \
  --env HTTPS_PROXY=http://10.89.74.2:3128 \
  --user 1000:1000 --read-only --cap-drop=all --security-opt no-new-privileges \
  --tmpfs /tmp:rw,size=32m \
  --volume /var/lib/state/agent/local/quarantine/firefox-sync:/sync:z \
  --entrypoint /bin/sh \
  ghcr.io/smores56/homelab-platform/agent-runtime:latest
# inside the container, where the password never becomes an argument of podman
# (it is still an argument of ffsclient itself, readable from `podman top` for
# as long as the process lives: this is a one-shot, not a daemon, and
# --rm leaves nothing behind):
read -r fxpassword
ffsclient login <the account's address> "$fxpassword" --otp <six digits> \
  --sessionfile /sync/session.secret --device-name smortress
ffsclient check-session --sessionfile /sync/session.secret; echo $?
exit
```

A successful login writes `/sync/session.secret` (0600, owned by 1000:1000), and
that file is the whole credential: the unit mounts its directory read-write only
for the pull, and the feed never holds a copy. `check-session` exits 0 on a valid
session, 81 when the account rejected it and 64 when there is no file at all. The
account's connected-devices list gains a `smortress` entry; revoking that entry
is what invalidates the file, and the login above is then the only way back.

The session survives a reboot but not a revoked device, and it is part of
`state/agent-local`: restoring that dataset to another host restores a working
session, which is why the dataset is a Restic unit of its own. There is no SOPS
entry for it -- the ciphertext would be a second copy of the same live credential,
and the login above is repeatable in minutes.

`ffsclient` rewrites the file in place when it refreshes, so a pass killed at the
wrong instant can leave it empty or half-written: the unit then refuses every
tick with `failed to unmarshal session file`, which the journal says verbatim.
`ConditionPathExists` still passes in that state, so the tick is a failure and not
a skip. Recovery is the login above, run again; nothing else repairs the file.

The pass runs on its timer; nothing has to be started by hand, and starting it
by hand is how one is checked:

```sh
sudo systemctl start agent-collect@sync.service
sudo journalctl -u agent-collect@sync -o cat -n 20
```

**The first pulled visit is the proof**: `/opt/data/feeds/browsing/state.json`
moves its `captured_at` and its `sync_modified`, and `history.jsonl` grows where
this host could not previously see -- a device that had stopped syncing, a page
past the twenty-visit window. A pass whose `sync_modified` never moves is a
rejected session (`check-session` above) or a refused hostname -- `sudo
journalctl -u agent-egress-proxy` names the host the policy did not grant.

**The retired browser's data is deleted only after that proof**, and by hand,
because it is the irreversible half: the profile is a copy of the account's
session and nothing in the tree references it any more.

```sh
# The profile holds `signedInUser.json`, `logins.json` and `key4.db`: deleting it
# revokes this host from the account by removing the only copy of its session.
sudo rm -rf /var/lib/state/agent/local/quarantine/waterfox-profile \
  /var/lib/state/agent/local/quarantine/waterfox
sudo rm -f /var/lib/state/agent/local/quarantine/waterfox-seed.tar.gz
# The units are gone from the tree and hosts/server/sysext/retire.list names them:
# the updater stops, disables and unlinks each one on its next run. Until that run
# a host can drop the links by hand.
sudo find /etc/systemd/system -maxdepth 2 -name '*waterfox*' -print -delete
sudo podman rm -f agent-waterfox 2>/dev/null || true
```

The bridge those units used is still named `agent-waterfox.network` and renamed
in a maintenance window, not here (see the issue that tracks it): Podman refuses
two bridges on one subnet, so the old one has to be removed first.

### 5.8 Verify the browser UIs

Each deployment is one process: `nanobot gateway` serves the agent loop, the WebUI
and a loopback health listener. There is no separate UI container, no workspace and no legacy
rollback UI.

```sh
sudo systemctl start agent-local.service agent-general.service
sudo journalctl -u agent-local.service -n 60 --no-pager \
  | grep -E 'WebSocket server listening|Health endpoint'
for port in 18008 18007; do
  curl -sS -o /dev/null -w "$port / -> %{http_code}\n" http://127.0.0.1:$port/
  curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:$port/webui/bootstrap
done
```

`/` answers `200` with the sign-in shell; `/webui/bootstrap` must answer `401`,
which is the gate. The health listener is checked from inside the container:

```sh
sudo podman exec agent-local curl -fsS http://127.0.0.1:18790/health
``` A `200` there means no
password reached the process, so read the seeded config (which must be `0600`):

```sh
sudo stat -c '%u:%g %a' /var/lib/state/agent/local/config.json
sudo sed -n 's/.*"tokenIssueSecret": "\(.*\)".*/secret present/p' /var/lib/state/agent/local/config.json
sudo podman exec agent-local python3 -c \
  'import socket; socket.create_connection(("1.1.1.1", 443), 3)'; echo "exit=$?"
```

From a tailnet device open `https://assistant.<tailnet>.ts.net/` (the personal
deployment, on the pinned local model) and `https://agent.<tailnet>.ts.net/` (the
general deployment), signing in with each deployment's own password:

```sh
sops -d --extract '["ui"]["personal_password"]' secrets/agents.json
sops -d --extract '["ui"]["general_password"]' secrets/agents.json
```

The egress probe above exits non-zero on the personal side. The general side has
egress and reaches the hosted model only through `agent-proxy`.

Each deployment's instance workspace is `/opt/data/workspace`, deliberately: it
keeps sessions, memory and skills out of the trees the agent also edits. The data
plane is a topic's *project folder*, chosen in the WebUI: `/srv/files` with
**Full Access** on the personal side, `/srv/git` on the general side. Never make a
Syncthing or repository tree the instance workspace -- nanobot initializes a git
repository and a memory directory in it.

### 5.9 Fetch the pinned model

The model is in no backup: it is a blob a checksum re-derives. Fetch it once
into the cache root, `tank/cache` at `/var/lib/cache`, which the pool unit and
`zfs-ready@cache.service` must have mounted (the T2 migration creates it; §5.22).

```sh
sudo install -d -m 0750 -o 1000 -g 1000 /var/lib/cache/agent/model
sudo curl -fL --retry 3 --continue-at - -o /var/lib/cache/agent/model/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf.part \
  'https://huggingface.co/AtomicChat/Inkling-2-Mini-Uncensored-GGUF/resolve/main/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf?download=true'
echo '36e99f1f56ca33cb356f19d7e3822938f65af1cde978ad13170238928d4c955f  /var/lib/cache/agent/model/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf.part' \
  | sudo sha256sum -c -
sudo mv /var/lib/cache/agent/model/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf.part \
        /var/lib/cache/agent/model/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf
sudo chown 1000:1000 /var/lib/cache/agent/model/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf
```

The size and the checksum are the pin (`16525559776` bytes). **The name must be
exactly this**: `hosts/server/units/quadlet/agent-model.container` starts the server with
`-m /models/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf`, so a different file name is an
image change. The Uncensored build is the same base with a merged refusal-removal
LoRA: same byte count, same AD quant layout, same llama.cpp layout, so the llama.cpp
pin and the memory arithmetic in the unit do not move.

### 5.10 Run the agent runtime drill

```sh
scripts/agent-runtime-drill.sh --dry-run mounts        # plan only, unprivileged
sudo systemctl stop agent-collect-finance.timer \
  agent-collect-calendar.timer agent-collect-sync.timer
sudo systemctl stop agent-mail-stream.service syncthing.service
sudo systemctl stop agent-local.service agent-general.service agent-proxy.service
sudo scripts/agent-runtime-drill.sh mounts
sudo scripts/agent-runtime-drill.sh credentials
sudo scripts/agent-runtime-drill.sh restore agent-local --backend all
sudo scripts/agent-runtime-drill.sh restore agent-general --backend all
```

`present and listable` or `readable` on any line is the finding: a container that
can read `/run/homelab/secrets/restic-password.yaml`,
`/run/homelab/secrets/r2-credentials.yaml` or `/var/lib/homelab/age/keys.txt` can
destroy every recovery point. A target inside a mounted dataset is refused, so
drill on `/var/lib/restic/hdd/drill`, never under `/var/tmp`. A good run ends
`0 failed`; start the writers again as 5.5 gives, and remove the leftover tree:

```sh
sudo rm -rf /var/lib/restic/ssd/drill/ssd-agent-*
```

### 5.11 Reseed a deployment's config

The config is seeded once and never reconciled, so a template change needs the
copy removed; the seed unit recreates it and refreshes the WebUI password from the
secret in the same pass. Nothing in the seeded document is migrated in place.

```sh
sudo rm /var/lib/state/agent/local/config.json
sudo systemctl restart agent-config.service agent-local.service
sudo python3 -c 'import json; c=json.load(open("/var/lib/state/agent/local/config.json")); print(c["agents"]["defaults"]["provider"], c["agents"]["defaults"]["model"])'
sudo journalctl -u agent-local.service -n 20 --no-pager
```

The printed pair must be the template's `custom` provider and its model; a missing
`tokenIssueSecret` means the seed did not run, and every login will be refused.

The first boot after the Hermes swap is also the cutover. The seed removes the
dead `.env` and `webui.env` (it cannot delete what already sits in a Restic
snapshot, but nothing stages it any more), and the retired containers leave
stopped stubs and one named volume behind:

```sh
sudo podman rm -f agent-webui-general agent-webui-personal \
  agent-workspace-personal
sudo podman volume rm agent-workspace-state
sudo podman image prune -f
```

### 5.12 Roll back an app update

Every application image floats (SDLC #1282): each Quadlet names
`ghcr.io/smores56/homelab-platform/<name>:latest` with `AutoUpdate=registry`, and
the mirror moves that tag when the image row's upstream hold moves. The nightly
`state-snapshot.timer` is the restore point: at 02:30 America/New_York it takes
`zfs snapshot -r tank/state@preupdate-<YYYYmmdd>`, holds every snapshot with
`autoupdate`, releases and destroys nights older than three, records what each
container was running in `/var/lib/homelab/app-update/<YYYYmmdd>.tsv`, and only
then runs `podman auto-update`.

```sh
systemctl list-timers state-snapshot.timer
journalctl -u state-snapshot.service -b --no-pager
ls /var/lib/homelab/app-update/
cat /var/lib/homelab/app-update/$(date +%Y%m%d).tsv   # name  image  digest
zfs list -t snapshot -o name,creation -r tank/state | grep preupdate
```

**A bad image is a rollback, not a restore drill.** Stop the unit, roll the state
datasets back to that night, and start the image the record names:

```sh
# The unit the update restarted, from `podman auto-update`'s journal line.
sudo systemctl stop immich-server.service

# One night, every state dataset: the snapshot name is the same on all of them.
sudo zfs rollback -r tank/state@preupdate-20261204

# What ran before the update, and the digest it resolved to.
grep 'immich-server' /var/lib/homelab/app-update/20261204.tsv
sudo podman images --digests | grep immich-server

# Start the recorded digest, not the moved tag: the Quadlet's `:latest` now names
# the image that failed.
sudo podman run -d --name immich-server-prev \
  ghcr.io/smores56/homelab-platform/immich-server@<recorded-digest>
```

`zfs rollback -r` destroys the intermediate pre-update snapshots on those
datasets, so a second rollback needs the next night's snapshot. The snapshot the
run took is held: `zfs destroy` refuses it until `zfs release autoupdate
tank/state@preupdate-<date>` frees it, which is what stops a hand-run prune from
taking the restore point out from under a rollback. `state-snapshot.sh` only ever
releases its own tag on snapshots older than the three it keeps.

A rollback that works is then a fix, not a state to live in: correct the hold or
the upstream in `scripts/quadlet-images.sh`, let the mirror publish, and let the
next night's update move the tag. If the image must stay where it is, put the
version in the row beside the reason -- that is what a hold is for:

```sh
# scripts/quadlet-images.sh
# The database format is the hold: a dump from another major does not load here.
'immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord0.4.3-pgvector0.8.1'
```

The mirror copies the row's reference when it is next dispatched (or on its daily
tick), so the host's `:latest` becomes that tagged build and auto-update stops
moving it until the row changes. The Quadlet never changes: `:latest` there means
"whatever the mirror signed last", not "the newest upstream build".

A failed update leaves the night's snapshot held and the previous images running:
the unit exits non-zero into its `OnFailure=` page, and nothing prunes the
snapshot that a rollback would need.

### 5.13 Read the agent's data plane

What an agent reads, per source, is written once in
[`docs/agent-data-plane.md`](../../docs/agent-data-plane.md): the libraries at
`/srv/photos` and `/srv/music`; finance and browsing as feeds under
`/opt/data/feeds`; and mail and calendar as pages under `/opt/data/email` and
`/opt/data/calendar`, with their ledgers still under `/opt/data/feeds`. The host
side of the ledgers is `/var/lib/state/agent/feeds`; the pages are the `/srv/email` and
`/srv/calendar` datasets.

A feed is current when its own `state.json` is fresh: it is written last and
replaced whole, so its presence is the promise that the pages beside it are all
there. Mail's is the mailbox document, and `ok: false` or a folder whose `run_at`
is newer than the top-level one is a pass that did not finish the mailbox:

```sh
sudo jq -r '.run_at, .ok, (.folders | keys | join(","))' /var/lib/state/agent/feeds/mail/state.json
sudo head -c 200 /var/lib/state/agent/feeds/mail/recent.jsonl; echo
sudo jq -r '[.run_at, .counts.objects, .watermark] | @json' /var/lib/state/agent/feeds/mail/INBOX/state.json
```

Read it from where the agent reads it, and prove it read-only at the same time: a
write must fail, and a missing file means the collector never wrote the feed
rather than that the mailbox is empty.

```sh
sudo podman exec agent-local python3 -c \
  "import json; print(json.load(open('/opt/data/feeds/mail/state.json'))['run_at'])"
sudo podman exec agent-local python3 -c \
  "open('/opt/data/feeds/mail/probe', 'w')"; echo "exit=$?"   # non-zero: read-only
```

`/opt/data/watch/changes.jsonl` covers edits to `/srv/files` and never a feed: a
silent watcher says nothing about a collector, which is why every feed carries its
own `state.json`.
### 5.14 Split Immich's media location (#1213)

Immich's media location moves from `/srv/photos` (the whole tree) to
`/var/lib/immich/media` (derived only), with `/srv/photos` mounted at
`/data/library`. Immich rewrites its own database paths on the first boot with
`IMMICH_MEDIA_LOCATION=/data`. Do not run `immich-admin change-media-location`:
it does not update the saved value, and the next boot would rewrite every path a
second time.

The storage template must be enabled before the window: it is what moves an
upload from the media dataset into the raw library, and without it every new
original stays under `state/immich-media/upload`. Enable it in Administration >
Settings > Storage Template with `{{y}}/{{y}}-{{MM}}-{{dd}}/{{filename}}`
(Immich's default) and run the Storage Template Migration job once, so uploads
already staged become library files. The preflight and `--verify` both refuse a
disabled template. A restore of a pre-window `immich-postgres` snapshot brings
back the disabled setting, so enable the template again after a restore.

Hold the deploy before the unit change reaches `main`, because the poll applies
an image whenever it lands:

```sh
sudo systemctl stop platform-update.timer
```

Take a rollback point and stop the application:

```sh
# The instance is the destination, not the unit: %i is ssd, hdd or r2, and one
# run covers every recovery group.
sudo systemctl start restic-backup@ssd.service   # and wait for its verified tag
sudo systemctl stop immich-server.service immich-machine-learning.service \
  immich-postgres.service immich-valkey.service
```

Confirm the saved media location is the old root; the script refuses otherwise,
because Immich would skip its rewrite:

```sh
sudo podman exec immich-postgres psql -U immich -d immich -tAc \
  "select value->>'location' from system_metadata where key='MediaLocation'"   # /data/library
```

Run the plan, then the move:

```sh
sudo hosts/server/scripts/immich-media-split.sh --dry-run
sudo hosts/server/scripts/immich-media-split.sh --apply
```

Release the deploy and let the new image boot; Immich writes its `.immich`
markers, rewrites the paths and logs `Media location changed
(from=/data/library, to=/data)`. Then verify:

```sh
sudo journalctl -u immich-server.service -b | grep 'Media location changed'
sudo hosts/server/scripts/immich-media-split.sh --verify
sudo podman exec immich-postgres psql -U immich -d immich -tAc \
  "select (select count(*) from asset), (select count(*) from album), (select count(*) from person)"
sudo systemctl start platform-update.timer
```

Expect 17,630 assets, 37 albums and 583 people, no derived directory under
`/srv/photos`, and a new upload under `/srv/photos/admin/<YYYY>/<YYYY-MM-DD>/`.
`--verify` fails when the boot did not rewrite the saved media location or when a
path lost its `library/` level (`/data/admin/...`, the signature of a second
rewrite). It also reports rows whose `originalPath` already named a derived tree
before the split: the first window had 211 (`127 encoded-video`, `84 upload`),
all of which were under `/data/library/` in the pre-window dump, so the split
moved their bytes without inventing them (SDLC #1219).
If the boot fails, restore the pre-window `immich-postgres` snapshot and
`immich.dump`, move `admin/*` back under `library/`, move the media trees back
into `/srv/photos`, and start the previous image.

### 5.15 Prove the sysext merge (T1 spike)

The spike answers one question before any unit moves: does a signed system
extension merge into `/usr`, and does `daemon-reload` make its unit visible
without touching the host `/etc`? It is throwaway: one unit, one release file,
one self-signed key.

The workstation is bootc, so `erofs-utils` goes into a transient overlay for
the spike; the production build is CI (T2).

```sh
sudo dnf install --transient erofs-utils
scripts/sysext-spike.sh build --out /tmp/sysext-spike
scp /tmp/sysext-spike/spike.sysext.raw smortress:/tmp/
```

Use an empty `--out` directory: the script reuses the key and certificate it
finds there.

On smortress, as root, install the DDI and merge it. `--image-policy=root=verity`
checks the verity hash; the signature trust store is T2.

```sh
sudo install -d -m 0755 /var/lib/extensions
sudo install -m 0644 /tmp/spike.sysext.raw /var/lib/extensions/spike.sysext.raw
sudo systemd-sysext refresh --image-policy=root=verity
sudo systemctl daemon-reload
sudo systemctl start sysext-spike.service
systemctl is-active sysext-spike.service
sudo systemd-sysusers; echo "sysusers=$?"
sudo systemctl restart user-password; echo "password=$?"
sudo journalctl -u user-password -b --no-pager | tail -10
```

Expected: `Merged extensions into '/usr'`; `sysext-spike.service` is `active`;
`systemd-sysusers` exits 0. The sysext does not overlay `/etc`, so the password
unit's failure must be its own input
(`smores-password-hash.yaml` missing or not sha512crypt), never
`Permission denied`. Record both exit codes and the journal line.

`device-mapper: ... Required key not available` is the untrusted signature
partition: `root=verity` still sets up verity and ignores the signature, and the
signed trust store is T2. This spike is the one place that policy is deliberate —
it runs on a throwaway key — and it must never reach a real merge, which is
`root=signed` (§5.17).

Roll back the spike:

```sh
sudo rm -f /var/lib/extensions/spike.sysext.raw
sudo systemd-sysext refresh
sudo systemctl daemon-reload
```

`systemd-sysext.service` does not reload PID 1; the explicit `daemon-reload`
after `refresh` is the step that makes the unit visible. That is the point this
spike proves.

### 5.16 Stage the sysext verity key

`publish-sysext.yml` signs with `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` in
the `server-image` environment. Generate the pair once, stage both, and keep the
private half in the recovery kit:

```sh
openssl req -x509 -newkey rsa:4096 -keyout sysext-key.pem -out sysext-cert.pem \
  -days 3650 -nodes -subj '/CN=homelab-platform sysext'
gh secret set SYSEXT_VERITY_KEY --env server-image < sysext-key.pem
gh secret set SYSEXT_VERITY_CERT --env server-image < sysext-cert.pem
```

The certificate's public half ships in the image's verity trust store (T3);
rotating it is a bootc change, not a sysext change.

### 5.17 Operate the runtime extension

Everything this host may change without a reboot rides one signed image under
`/var/lib/extensions`: the workload units, the Quadlets, the programs they run and
their configs. The line, the artifact list and the trust rule are
`docs/conventions.md`; the recipe, the labels and the publish job are
`lib/sysext/README.md`; §5.15 proved the merge and the reload, §5.16 staged the
key, and §4.6/§4.10 remain the boot verdict and its drill. What follows is the
plane's own operator surface.

```sh
sudo systemd-sysext status
systemctl list-timers sysext-update.timer
sudo journalctl -u sysext-update -b --no-pager | tail -30
```

`status` names each merged file under `EXTENSIONS` and the moment it merged under
`SINCE`; a `-` under `/usr` is a host running the image alone, which is what a
host looks like before its first landing — `sysext-first-boot.service`
pulls that landing in on the first boot that finds no local file, and the timer is
the steady state afterwards. The release file states what the merged image was
built for (the host id and the Fedora release its `os-release` has to match):

```sh
cat /usr/lib/extension-release.d/extension-release.server
```

`systemd-sysext` merges an extension only for the release it declares, so a
reviewed mismatch here is a merge that refuses the image rather than a plane that
lands on the wrong host.

The updater now makes that refusal itself, before it replaces anything: it reads
the downloaded image's `extension-release.<name>` and compares its `ID` and
`VERSION_ID` to `/etc/os-release`. A mismatch exits with `release-moved` and
leaves the installed plane and its `.prev` exactly as they were — systemd only
logs an ignored extension at `log_debug`, so the pre-check is what turns that
silence into a page. The page names the two releases. Fix the side that moved -- usually the
publish (the base the extension derives from), but when the base stream itself
moved ahead of this host, the host takes the new base instead -- then start the
unit once with `sudo systemctl start sysext-update.service`. No reboot is needed
to recover: the previous plane is still merged.

After a merge the run reads the merged release file back
(`/usr/lib/extension-release.d/extension-release.server`) and fails when it is
missing or a different version from the one it installed. That is the only
signal that a `systemd-sysext` which reported success did not actually move the
plane. The failure pages, and the image this run installed is now the live file
with the previous one at `.prev`: re-running alone re-fetches the same asset and
reports `already at`, so the fix is the image (republish, or take a working
base), then `sudo systemctl start sysext-update.service`. The boot path probes
only when it actually merged something; a host with no file and no baseline has
no plane to read back and is not a failure.

A fresh install has no runtime plane until that landing. The image's units are
exactly `hosts/server/boot-units.list` — storage, the decrypted secrets, the
tailnet, greenboot and the update units; everything else
(`hosts/server/sysext/payload.tsv`) is the extension's: the collector timers and
their template, the Restic plane, the tailnet Serve reconciler, the Immich dump,
the GitHub capture, the pre-update snapshot and the retired-name list. The first
boot with a network runs
`sysext-first-boot.service` — the same fetch the timer would do, bounded at five
minutes — and installs the release; a boot with no network leaves the host on the
image alone until a boot with one. That is the accepted gap: none of the missing
set is boot contract, and the install itself is on-network (the tailnet join is
what the rest of the procedure needs). Prove the plane arrived:

```sh
systemctl status sysext-first-boot.service --no-pager | grep -E 'Active: active \(exited\)'
sudo sha256sum /var/lib/extensions/server.sysext.raw
systemctl list-timers 'agent-collect-*' --all --no-pager
```

`list-timers` naming the three collector timers is the live check: those units
are the extension's, so they can only answer once the release merged. A host that
answers `not found` is a host before that landing, not a broken one.

`/usr/share/homelab/sysext-units.txt` is the extension's own unit list, the
payload rows read back by the stager: one bare name per line. A Quadlet is
listed as the unit its generator writes (`foo.container` is `foo.service`) and
is also named in `sysext-quadlets.txt`, the subset `systemd-analyze` cannot
read. A user unit is named in `sysext-user-units.txt` instead, because PID 1
cannot start it. The updater reads them and that is the whole start procedure —
on a timer run every system unit is verified before any of them runs and the
generated ones are not, since `systemd-analyze` answers `Unit ... not found` for
a name that exists only after a generator run; at boot every name is asked of
PID 1 instead (`LoadState`), which answers for both kinds — then the ones
`systemctl is-enabled` reports enabled are started, generated units included. A
template unit file (`foo@.service`) is never listed: nothing starts one by its
own name, and `systemctl start` on it answers `missing the instance name`, so
only an instance starts it. The user list gets its own pass: for each lingered
account whose manager is running, the updater reloads it and starts each
inactive unit, or restarts it when the merge replaced the running plane; a
manager that is not up is left to the tmpfiles wants link.
Read this file, not the manifest, when a unit the extension ships does not come up:
a name that is not listed was never shipped -- or is a template, which is started
through an instance -- and a name that is listed but inactive is a start that
failed with its reason in the updater's journal.

A listed unit that is enabled and inactive does not need a reboot.
`sysext-boot.service` is the boot half of the same updater: it runs it
with `--boot`, which merges the extension the timer already installed
(`systemd-sysext refresh`, same image policy) and then reloads, verifies and
starts as the timer's run does, except that a name it cannot use is counted and
paged while the rest start — and it is ordered after
`systemd-sysext.service` and `systemd-tmpfiles-setup.service` and before
`timers.target` and `multi-user.target`. The ordering is the point: a
`daemon-reload` after `timers.target` has been reached pulls no newly enabled
timer in, so a unit the merge enables has to be started by something that runs
before the target does. The boot path fetches nothing — that is the timer's job —
so a boot with no network still starts the plane the host already has. The
timer's own run does the same pass inside its window, which is why nothing waits
for the next reboot: the run that merges is the run that starts.

Prove a merged unit runs. `FragmentPath` is the fastest answer, because the image
no longer ships these names — `lib/sysext/prune-image.sh` took them out — so a
merged path with an `active` state can only have come from the extension:

```sh
systemctl show -p FragmentPath restic-backup-hdd.timer
systemctl is-active restic-backup-hdd.timer
sudo journalctl -u restic-backup-hdd.timer -n 20 --no-pager
```

Rolling back is two files and three commands, and it is the operator's: the
updater validates and pages, it never rolls back, because the plane has no runtime
probe and a half-swapped host is worse than a host whose timer went red.

```sh
sudo cp -a /var/lib/extensions/server.sysext.raw.prev /var/lib/extensions/server.sysext.raw
sudo systemd-sysext refresh --image-policy=root=signed
sudo systemctl daemon-reload
```

`.prev` is one generation deep: the next landing copies the live file over it, so
a rollback target that matters is copied out of `/var/lib/extensions` before the
timer runs again. `bootc rollback` does not cover this: `/usr` comes from the image
and the extension merges above it, so the bootc deployment and the extension are
reverted separately. Neither covers `/var` or the datasets.

The merge policy is the gate, not the presence of a policy. It is `root=signed`
since SDLC #1344; the string before it, `root=verity+signed`, parsed with `verity`
in the mask, so a signature that did not verify fell back to the root hash and
the merge exited 0 — smortress logged `Required key not available` and then
`Merged` on 2026-12-05. `signed` carries no verity-only alternative: an image
with no signature partition fails the policy, and a foreign key or a bad
signature fails when the volume is activated (`do_crypt_activate_verity()`),
both before `/usr` moves — `refresh` dissects every image in a private namespace
and only swaps the overlay once all of them succeed. An image that is not an
extension tree is counted among the ignored ones instead.

The policy only holds because the anchor is
`/usr/lib/verity.d/homelab-sysext.crt`. The kernel keyring never holds this key
for a runtime extension — dm-verity activation answers `Required key not
available` on every merge — so systemd verifies in userspace, and that validator
enumerates only `*.crt` (`validate_signature_userspace()` in
`src/shared/dissect-image.c`). An anchor named `.pem` is skipped without a word,
which is the state this change was made against: verification was never
attempted, and only the root hash gated the merge.

The verdict depends on three things, each of which fails closed into an unmerged
`/usr` at boot: a systemd built with OpenSSL, the validator's allow switches on
(`DISSECT_IMAGE_ALLOW_USERSPACE_VERITY` is set by `systemd-sysext`;
`$SYSTEMD_ALLOW_USERSPACE_VERITY` and `systemd.allow_userspace_verity=` default
to on), and an extensions directory whose every image the anchor covers — a
leftover throwaway DDI refuses the whole refresh, so prune `/var/lib/extensions`
before the boot that carries `.crt`. The store is a directory search as well:
`/etc/verity.d`, `/run/verity.d` and `/usr/local/lib/verity.d` are read with the
same `.crt` suffix, and an empty same-named file there masks the image's anchor.

Rehearse the refusal on a copy of the live image with one base64 character of its
signature changed. Flip the second-to-last character: the DER ends in the
signer's signature OCTET STRING, so whatever the key type and certificate size,
the change lands inside the signature, the envelope still parses, the JSON and
the root hash still match, and the signature is the only input that fails. A
midpoint flip lands in the embedded certificate, which `PKCS7_NOINTERN` ignores —
the anchor is what OpenSSL is given — so that copy verifies and merges. Zeroing
the partition fails while the metadata is read, before the policy is consulted,
and a flip on a length byte leaves the envelope unparseable, which fails under
both policies. The timer stops for the length of the rehearsal: a run that finds
the changed file re-downloads the release and copies the bad image into `.prev`,
which is the rollback.

A host whose booted image still carries the anchor as `.pem` can run the whole
rehearsal now: `/etc/verity.d` is searched before the image's, so the certificate
is staged there, proven, and removed again. The first `refresh` after staging is
the "correct key still merges" half.

```sh
image=/var/lib/extensions/server.sysext.raw   # laptop.sysext.raw on the laptop
read -r start size < <(sfdisk -d "$image" | awk -F'[=, ]+' '$0 ~ /verity-sig/ {
    for (i = 1; i <= NF; i++) { if ($i == "start") s = $(i + 1); if ($i == "size") n = $(i + 1) } }
  END { print s, n }')

sudo systemctl stop sysext-update.timer
sudo install -D -m 0644 /usr/lib/verity.d/homelab-sysext.pem /etc/verity.d/homelab-sysext.crt
sudo systemd-sysext refresh --always-refresh=yes --image-policy=root=signed; echo "rc=$?"   # 0

sudo cp -a "$image" /tmp/server.sysext.raw.good
sudo cp -a "$image" /tmp/server.sysext.raw.bad
sudo dd if=/tmp/server.sysext.raw.bad of=/tmp/sig.json bs=512 skip="$start" count="$size" status=none
sudo python3 - /tmp/sig.json <<'PY'
import re, sys
b = open(sys.argv[1], 'rb').read()
m = re.search(rb'"signature"\s*:\s*"([A-Za-z0-9+/=]+)"', b)
i = m.start(1) + len(m.group(1).rstrip(b'=')) - 2
b = bytearray(b)
b[i] = ord('A') if b[i] != ord('A') else ord('B')
open(sys.argv[1], 'wb').write(bytes(b))
PY
sudo dd if=/tmp/sig.json of=/tmp/server.sysext.raw.bad bs=512 seek="$start" conv=notrunc status=none
sudo mv /tmp/server.sysext.raw.bad "$image"

sudo systemd-sysext refresh --always-refresh=yes --image-policy=root=signed; echo "rc=$?"   # nonzero
sudo systemd-sysext status                            # still merged: the plane never moved
sudo systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed; echo "rc=$?"   # 0

sudo cp -a /tmp/server.sysext.raw.good "$image"
sudo systemd-sysext refresh --always-refresh=yes --image-policy=root=signed; echo "rc=$?"   # 0
sudo rm -f /tmp/server.sysext.raw.good /tmp/sig.json
sudo rm -f /etc/verity.d/homelab-sysext.crt
sudo rmdir --ignore-fail-on-non-empty /etc/verity.d
sudo systemctl start sysext-update.timer
```

The four `rc`s are 0, nonzero, 0, 0: the signed image merges, the tampered copy is
refused under `root=signed` and merged under the old string, and the restored file
merges again. If the tampered `refresh` is zero the signature still verified, and
if both of its calls fail the envelope no longer parses; restore and retry in
either case. A timer run that
merges a refused image exits through `OnFailure=deploy-page@sysext-update.service`.
The restore is part of the drill — `sysext-boot.service` merges the same file at
the next boot. The drill runs after a boot whose image carries the `.crt` anchor;
with the anchor still named `.pem` the first `refresh` refuses for want of a
certificate instead.

A verify failure is not a rollback either. `does not verify` in the updater's
journal means the merged tree asks for something this host cannot run — an
`ExecStart=` path nothing ships, an ordering cycle, a name the image and the
extension both own — so a timer run starts none of the listed units, exits
nonzero into the `OnFailure=` page, and leaves the merge and `.prev` exactly as
they are. The boot unit is the other case: nothing is running yet and its job is
to fill the machine, so it asks PID 1 for every name (`LoadState` — a Quadlet's
unit has no file for the analyzer to read), starts the loadable set in one
transaction, and counts the names it could not load or verify. Those count as a
page, not a degraded boot: on the server greenboot's verdict is
`deploy-units.txt`, which names no runtime unit. The edge's verdict probes the
services its payload carries, so a failed edge runtime unit is a boot failure as
well.
Read the failure and decide: the live plane is what a host has to run, and `.prev`
is the rollback for a plane that merged and then misbehaved, not for one that
never started. A boot that pages for one unusable runtime unit leaves the rest of
the plane up and repeats the page on every boot: `sysext-boot.service` is
`RemainAfterExit=yes` and runs each boot, and the nightly run does not clear it —
for a shipped `unit` row that does not verify the timer path starts none of the
listed units — so fix the name or the unit file and publish. A start that fails
is the same shape — named in the journal, counted, nonzero exit, no revert.

To add a row, five edits and the checkers that hold them:

1. Add `<source from the repository root>` and `<destination under /usr>`,
   tab-separated, to `hosts/server/sysext/payload.tsv`. A destination ending in
   `/` keeps the source's basename.
2. If the source is a unit, delete its line from `hosts/server/boot-units.list`,
   which is the image's half of the same decision. A unit under
   `hosts/server/units/systemd/` has exactly one owner: the image ships it (a line
   in that list) or the extension does (a row here). `lib/sysext/check-boundary.sh`
   and `scripts/check/publish-scope.sh` refuse a unit in both files and a unit in
   neither, so a unit added to `units/systemd` and left unclassified, or a moved
   unit whose old line stays, fails the gate.
3. Take the name out of `hosts/server/Containerfile`: the whole-directory copies
   are pruned by `lib/sysext/prune-image.sh` from the same table, but a name the
   Containerfile still mentions is refused by `lib/sysext/check-boundary.sh`, and
   so is a name in `deploy-units.txt` — a unit greenboot requires cannot ride a
   plane the updater replaces.
4. If it is a unit with an `[Install]` section, add the tmpfiles `L` line under
   `hosts/server/rootfs/etc/tmpfiles.d/homelab.conf` pointing at the `/usr` path
   the merge installs. The image cannot enable a unit it does not ship; the link is
   allowed to dangle until the first merge, which systemd reads as a unit to skip,
   and the run that merges starts it — a reboot is not the step that makes a new
   row live.
   A Quadlet needs no line — its generator writes the symlink from the file's own
   `[Install]`.
5. Nothing else: every caller delegates its trigger to
   `.github/workflows/classify-push.yml`, which classifies the push's paths with
   `scripts/check/publish-scope.sh`. The manifest row is the routing statement;
   there is no second routing list to edit.

A unit that leaves the tree -- a rename, a deleted collector -- is not finished
by deleting its file: its `/etc/systemd/system` link outlives the unit, and the
image's enable list is additive, so nothing else removes it. Add the old name to
`hosts/server/sysext/retire.list` — one name, a tab and the date it left, per
line; the list ships inside the extension at
`/usr/share/homelab/sysext-retire.txt`, so a new name lands on the next merge and
not on the next image boot. The next updater run stops, disables and unlinks it
and pages if one refuses, and `lib/sysext/check-boundary.sh` refuses a retired
name the tree still ships. The live check is `systemctl is-enabled <name>`, which
must answer `not-found` after that run.

`bats tests/image/sysext-boundary.bats` holds the boundary, and
`hosts/server/check.sh` holds the symlink and the timer's home. The first landing
of the timer path on this host is still unproven; §5.15's merge is what has been
observed, so the first run of the timer is the step that turns this section from a
procedure into a record. Watch it with the three commands at the top.

### 5.18 Move mail and calendar pages into their raw datasets (#1267)

The image ships the split: the collectors write mail pages to `/srv/email` and
calendar pages to `/srv/calendar`, and keep only ledgers in
`/var/lib/state/agent/feeds`. The existing pages must move before the new units start,
or the first pass refuses every ledger whose page file is not in the page tree.

The units are the image's: `Containerfile` copies `hosts/server/units/` and the
quadlets, and no row of `hosts/server/sysext/payload.tsv` names them. So
`platform-update.service` is what lands them, and it reboots; a sysext
run updates none of them. Deploy first, then run this before the collectors'
next pass:

```sh
repo=/srv/git/github.com/smores56/homelab-platform
git -C "$repo" pull --ff-only
sudo systemctl stop agent-mail-stream.service
sudo systemctl stop agent-collect-calendar.timer
sudo "$repo/hosts/server/scripts/migrate-agent-pages.sh"          # plan
sudo "$repo/hosts/server/scripts/migrate-agent-pages.sh" --apply  # move
sudo systemctl restart agent-local.service                        # new mounts
sudo systemctl start agent-mail-stream.service
sudo systemctl start agent-collect-calendar.timer
```

The plan names the counts. A destination that already holds different bytes is
refused, and nothing is overwritten; a second run is a no-op. The state files
(`state.json`, `recent.jsonl`, the per-folder ledgers) never move. If the move is
aborted, run the same command again: it finishes the remaining pages.

Verify:

```sh
sudo find /srv/email -name '*.eml' | wc -l
sudo find /srv/calendar -name '*.ics' | wc -l
sudo jq -r '.run_at' /var/lib/state/agent/feeds/mail/state.json
sudo journalctl -u agent-mail-stream -b --no-pager | tail -20
```

The first pass reconciles the ledgers against the moved pages and writes nothing
for a page both already hold. `/srv/calendar/events` rolls back as a move,
back to `/var/lib/state/agent/feeds/calendar/events`. The mail pages do not: they are
year directories named by each message's own date and bytes, so rolling back to a
deployment that predates that layout is the `feeds` snapshot from §5.20 plus a
`git revert` of the deployment, never a `mv`.

### 5.19 Provision the agent's Sieve scripts (#1266)

The sidecar writes only `main` and `agent-rules`; `human-rules` is the owner's
and `managed` is Stalwart's own (it is reserved: `PUTSCRIPT` of that name is
refused, and the server generates it from the account's managed rules). Provision
the other three once, in the Stalwart admin UI under the account's Sieve scripts:

- `human-rules`: the owner's rules, empty (`keep;`) until there are any.
- `agent-rules`: the agent's rules, empty (`keep;`).
- `main`: the active script, and the only one that runs:

```
require ["include", "fileinto", "reject"];
include :personal :optional "managed";
include :personal "human-rules";
include :personal "agent-rules";
```

`include` only works if every included name exists, which is why the three are
created together; `:optional` keeps a missing `managed` from breaking
evaluation. Activate `main` in the same panel.

Verify from the host, with the sidecar's own tools once the image that ships it
has deployed (§5.2) and the Quadlet is running:

```sh
# The enabled tools reach the sidecar as agent-media over agent-local.network.
curl -sS -X POST http://agent-media:18010/mcp \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"sieve_script_list","arguments":{}}}'
# expect every provisioned name with only main active
sudo ls -l /var/lib/state/agent/media/sieve /var/lib/state/agent/media/audit.jsonl
```

`main` is trusted to keep its includes: the agent owns that script, and a
rewrite that drops them turns the owner's rules off without an error.

### 5.20 The Thundermail swap: completed (#1324)

The Tuta-to-Thundermail migration is done, and the one-time procedure it needed
went with the host state it ran against. Both collectors read Thundermail
directly:

- `agent-mail-stream.service` streams the mailbox's own IMAPS into `/srv/email`,
  with its ledger at `/var/lib/state/agent/feeds/mail`.
- `agent-collect@calendar.service` reads the same account's CalDAV into
  `/srv/calendar`, with its ledger at `/var/lib/state/agent/feeds/calendar`.

**What proved the mailbox moved whole.** The staged pass finished at 74,330 pages
across 6 folders and was promoted on its `ok` ledger and page count; the export's
set difference was then closed against the live ledger: 74,316 distinct feed IDs
against 74,256 distinct export IDs, and every one of the 14 unmatched export
entries was a malformed extraction -- nine `...cid....@chat.expedia.com>` with a
stray trailing `>`, five tails of a `Received:` header ending
`...@content.travelers.com> by mail.us-east-1...`. Each was matched to its page by
the clean ID (nine) or the unique `smtpplusmessageinspector.NNN` token in the 2021
pages (five), so no message the export carried is missing from the feed. The live
feed then reported `written: 13` (mail that arrived after staging), `objects:
74343`, `deleted: 0`, and no absent folders.

**The backup covers the post-swap layout.** The first `restic-backup ssd
--unit feeds` after the swap wrote verified snapshot `09be84aa` (2026-12-06
03:11:53), and its drill restored 74,671 files (7.381 GiB) into `/email`,
`/calendar` and `/lib/state/agent/feeds`. A restored page hashed identically to its
live copy, and the restored mailbox document read 74,343 objects with `ok=true`
against 74,343 live pages and 93 calendar pages.

**There is no rename back.** The old pages and both ledgers were deleted with the
rest of the leftovers, so the `feeds` snapshots taken for the migration are the
only record of what the old provider served; they age out under retention.

**Nothing is left to clean up.** The bridge's units, secret, images and volume,
the set-aside page trees and ledgers, the quarantine directories, the
`/root/tuta-baseline` restore point and the `tmail` key in `secrets/agents.json`
were all removed when the swap completed, and the payload ships neither the
bridge nor the old calendar client.

**Verification, any time:**

```sh
# 1. The mailbox total, from the document the live feed writes.
sudo jq -r '"\( [.folders[].objects] | add ) messages in \(.folders | length) folders, ok=\(.ok)"' \
  /var/lib/state/agent/feeds/mail/state.json
# 2. A message that has to be there, by its subject, in the newest 5000.
sudo grep -c '<the subject of a message you know>' /var/lib/state/agent/feeds/mail/recent.jsonl
# 3. The calendar's collections, and a page for every object.
sudo jq -r '"\(.watermark.collections) collections, \(.counts.objects) objects"' \
  /var/lib/state/agent/feeds/calendar/state.json
sudo find /srv/calendar -name '*.ics' | wc -l
```
### 5.21 Soft reboot: what it resets, and forcing a full one

The update window runs `bootc upgrade --apply --soft-reboot=auto` (§4.5). bootc
stages the published tag and `--apply` takes the restart only when it staged
something; `auto` makes that restart a **soft reboot** when the new deployment
can take one -- the same kernel, initramfs, kargs, SELinux policy and bootloader
-- and the usual full reboot when it cannot. `required` is deliberately not used:
a kernel change must fall back to the reboot it needs instead of failing the
night.

A soft reboot resets every process. systemd re-executes, the units come up in the
new userspace, and containers, the mail stream, the agent collectors and any
`zellij` session end and restart. It does not reset the kernel, its modules,
sysctls, firmware or the bootloader; a change to any of those is exactly what
`auto` refuses to take as a soft reboot.

**SELinux policy is part of the gate.** bootc compares the compiled
`etc/selinux/targeted/policy/policy.*` of the booted and staged deployments, so
the image bakes the local `homelab` module at priority 400 and the 8384/8385
`http_port_t` labels and links the store before it ships. The image default under
`/usr/etc` and a healthy host's `/etc` are then byte-identical. The two boot
units (`selinux-nvidia-map.service` and `selinux-caddy-proxy.service`) only
invoke `/usr/libexec/selinux-policy-converge`, whose own transaction is
conditional: it writes only a missing module or port label, logs why, and
reloads the policy before the container starts, so a converged host adds
nothing. The first deployment that carries this change still takes one full
reboot, because the policy the old host booted differs from the new image
default; after that boot the two copies must match (§1.13).

The file is nonetheless relinked at every shutdown that finalizes a staged
deployment.
`ostree-finalize-staged` relinks `/etc/selinux/targeted/policy/policy.35`
while it finalizes the staged deployment, on the soft-reboot path included,
so the mtime moves while the bytes do not change. A fresh mtime on
`policy.35` is expected and is not the divergence this section warns about;
divergence is a changed module set, port label, boolean or file-contexts entry
-- the store's contents, not the file's timestamp.

A converge repair is exceptional, not a steady state. Because the write changes
the booted `policy.35`, the next window may fall back to a full reboot. A
repair that recurs names an image defect — fix the image, do not teach the host
to write at every boot.

Local `/etc/selinux` edits are not stable across soft reboots. `semodule -i`,
`semanage port -a/-m`, `setsebool -P` or `semanage fcontext` writes the host's
store, and a change that relinks the booted `policy.35` leaves the staged
deployment carrying the image default, so every window falls back to a full
reboot until the edit is removed or moved into the image. The image's store is
the source; a local write is a divergence, not a fix.

The exact recovery when the store is missing a piece, still differs, or a host
came from the previous image:

```sh
# What /etc carries that its deployment's default does not, policy files included.
sudo ostree admin config-diff

# What the running store holds: priority and module name. Expect 400 homelab;
# no line may name agent-nvidia-map.
sudo semodule -lfull

# Retire the old module name if a host still carries it.
sudo semodule -r agent-nvidia-map

# Relink the compiled policy from the store's own modules and reload it.
sudo semodule -B
```

Then compare the booted and image copies again:

```sh
sha256sum /etc/selinux/targeted/policy/policy.35 /usr/etc/selinux/targeted/policy/policy.35
```

Equal hashes mean the next `/usr`-only update can soft-reboot. If they still
differ, stop and escalate with both hashes and the `ostree admin config-diff`
output: do not copy `/usr/etc/.../policy.35` over `/etc`, which would make the
files agree while the loaded policy and the store did not.

Which one happened is recorded, not inferred: `systemctl show -p
SoftRebootsCount` counts userspace restarts, and `/proc/sys/kernel/random/boot_id`
moves only on a full reboot, so each window writes `soft`, `full` or `none` for
the previous one to `/var/lib/homelab/update/restarts.tsv` (§4.5's timer, one
window behind). The weekly report reads it when it is handed the file --
`scripts/reboot-report.sh --since <date> --host server --restarts <dump>` with
that host's `/var/lib/homelab/update/restarts.tsv` copied off the box. The CI
run cannot reach a host, so its issues say `unknown` rather than guess.

#### Proving a soft reboot by hand

A bare `systemctl soft-reboot` does nothing here. It re-executes PID 1 from the
root the host already booted, so `SoftRebootsCount` stayed 0, the boot id did
not move and `/run/nextroot` was never created (measured 2026-12-09).
bootc prepares `/run/nextroot` when it applies a staged deployment, so only a
`bootc upgrade --apply` or `bootc switch --apply` can take the userspace restart.
`required` is not a guard. Against an unchanged spec, `bootc switch --apply
--soft-reboot required` printed `Image specification is unchanged.` and took the
ordinary full reboot (`boot_id 90c0faeb…` to `58ece24b…`, `SoftRebootsCount`
still 0): `required` governs the fallback only once a deployment is actually
staged. To prove the capability deliberately, stage the digest the host already
booted as a digest-only reference -- the same commit under a different spec --
and apply it:

```sh
digest=$(sudo bootc status --json | jq -r '.status.booted.image.imageDigest')
sudo bootc switch --apply --soft-reboot required \
  "ghcr.io/smores56/homelab-platform/server@$digest"
```

That run prints `Staged deployment is soft-reboot capable, preparing for
soft-reboot...`, `SoftRebootsCount` goes 0 -> 1 and the boot id does not move.
The content is not part of it: `/etc` and `/usr/etc` `policy.35` keep the same
bytes across the soft reboot (`ef644c69…` both sides, 2026-12-09), while
`ostree-finalize-staged` moves only the mtime.

Force a full reboot when the question is the kernel:

```sh
# bootc has staged /run/nextroot: a plain reboot now becomes a soft one.
sudo SYSTEMCTL_SKIP_AUTO_SOFT_REBOOT=1 systemctl reboot
```

A userspace that does not come up is the wedge case, and it is the same path: if
units are stuck, `systemctl list-jobs` names what is holding the queue, and a
reboot with that variable set replaces the whole system rather than re-executing
it. `bootc rollback` is unchanged — a soft-rebooted deployment is an ordinary
OSTree deployment, so it rolls back to the previous digest and boots it.

This is the OSTree backend's behaviour, and it is what the box reports today:
`bootc status` shows `store: ostreeContainer` and no composefs. On the composefs
backend `--soft-reboot=auto` leaves the deployment staged *without* a restart, so
switching to it would require this section to change rather than the window
quietly becoming a no-op.

### 5.22 Move rebuildable data onto the cache root (#1380 T2)

The cache root is `tank/cache` at `/var/lib/cache`. It holds the model blob,
Immich's derived media, Valkey's append-only queue and Immich's machine-learning
cache. Everything in it is rebuilt or re-fetched, never restored: no Restic
repository walks `/var/lib/cache`, and the per-service project quotas are what
keep a writer from filling the pool. The migration moves four trees in this
order: model, Immich derived media, Valkey, ML cache. A tree whose source is
already empty is a previous run, not an error; a tree whose source and
destination both hold bytes stops the script for a human to choose.

The old datasets `state/agent-model` and `state/immich-media` were left mounted
and empty as this window's drain targets and dropped from every table in
`fdbcdbaa`; `snapshots.py`'s `LEGACY_LIVE_PATHS` keeps pre-fold snapshots
readable until retention has cycled past 2026-12-09. Cache is not a rollback
point: the way back is to move the trees again (below) or, for the model and
container images, to re-fetch and re-pull.

The new image must be published and signed before the window. Hold the platform
update so a deploy does not land between the move and the reboot:

```sh
sudo systemctl stop platform-update.timer
sudo bootc status                    # the staged deployment names the branch image
```

Stop every writer. The model and the local gateway are stopped together:

```sh
sudo systemctl stop immich-server.service immich-machine-learning.service \
  immich-valkey.service agent-model.service agent-local.service
```

Confirm nothing still writes the old trees:

```sh
sudo podman ps --format '{{.Names}}'          # immich and agent containers are gone
```

Read the plan before it changes anything. It names every source and destination
in the order the script applies:

```sh
sudo hosts/server/scripts/migrate-cache.sh --dry-run
```

Apply the move. The script creates `tank/cache` at `/var/lib/cache` when it is
absent, mounts it, and moves each tree's entries, leaving a source mountpoint in
place and empty:

```sh
sudo hosts/server/scripts/migrate-cache.sh --apply
```

Apply the project quotas from the storage table. `immich/media` is bounded at
100G under project 7001 on the `tank/cache` dataset:

```sh
sudo hosts/server/scripts/apply-cache-quota.sh
sudo hosts/server/scripts/apply-cache-quota.sh --check
```

Boot the image that ships the cache units. The data is already in place, so the
new Quadlets start against it rather than against an empty mount:

```sh
sudo bootc upgrade --apply
sudo systemctl reboot
```

After the reboot, prove the mount, the readiness unit and the quotas before
starting anything:

```sh
sudo zfs list -H -o name,mountpoint,quota -r tank/cache
sudo systemctl status zfs-ready@cache.service cache-quota.service --no-pager
sudo zfs get -H -o property,value all tank/cache | grep projectquota
sudo hosts/server/scripts/migrate-cache.sh --verify
```

The readiness unit must be `active (exited)` and every `projectquota@` value must
be non-zero. The verify run fails if any source still holds data or a destination
is missing.

Then start the application units and release the update timer:

```sh
sudo systemctl start immich-valkey.service immich-postgres.service \
  immich-server.service immich-machine-learning.service
sudo systemctl start agent-local.service agent-model.service
sudo systemctl start platform-update.timer
```

Prove the applications and one new upload, then record the result here:

```sh
sudo podman ps --format '{{.Names}} {{.Status}}'
curl -fsS http://127.0.0.1:2283/server-info/ping
sudo journalctl -u immich-server.service -b --no-pager | grep 'Media location'
```

**Rollback.** Stop the new image's writers first, then move every tree back. The
cache dataset and its quotas are left in place because the previous image does
not read them:

```sh
sudo systemctl stop platform-update.timer
sudo systemctl stop immich-server.service immich-machine-learning.service \
  immich-valkey.service agent-model.service agent-local.service
sudo hosts/server/scripts/migrate-cache.sh --rollback
sudo bootc rollback
sudo systemctl reboot
```

After the reboot the previous image's services read the old paths. If `bootc
rollback` is unavailable, the same result is the reverse move plus the previous
image's units; the model is re-fetched (§5.9) because cache is rebuildable,
never restored.

### 5.23 Merge the raw groups into `tank/raw` (SDLC #1380 T4)

`tank/raw` is the one dataset behind `/var/srv` now, and every raw group is a
directory inside it. The migration copies each group from a recursive snapshot
into the parent, verifies the copy, and then sets the legacy per-group dataset
`canmount=off`. It moves the smallest group first and the largest last, measured
from the live `used`: `music` is next-to-last and the photo library, `photos`, is
the final move. A legacy dataset is never destroyed here; it and its snapshot are
the rollback until the restore drill in T9 passes.

**Precondition.** The booted image is the one with this section's table
(`sudo bootc status` names the deployment), and the service-based Restic plane
(SDLC #1380 T5/T6) is deployed. The old per-group driver stages
`<mountpoint>/.zfs/snapshot`, which a merged group no longer has; a backup run
between this move and T6 fails that group rather than reading the wrong tree.
Hold the deploy so the image cannot move under the window:

```sh
sudo systemctl stop platform-update.timer
```

Stop every writer and reader of the raw tree. The migration script refuses to
run while any of these is active, and the list is the same list:

```sh
sudo systemctl stop \
  immich-server.service immich-machine-learning.service immich-postgres.service \
  immich-valkey.service navidrome.service opdshelf.service pattern.service \
  syncthing.service agent-local.service agent-general.service agent-config.service \
  source-watch.service repo-archive.service tailscale-serve.service \
  restic-backup-ssd.timer restic-backup-hdd.timer restic-backup-r2.timer \
  restic-verify.timer
```

Prove the copy has room before it starts. The target lives in the same pool as
the source, so the pool must hold the live bytes while both copies exist; the
script repeats this check and refuses a pool that is too full:

```sh
sudo zfs list -H -o name,used,avail -r tank/raw
sudo zfs get -H -o value available tank
```

Read the measured order and the plan. Nothing is created or moved by this step:

```sh
repo=/srv/git/github.com/smores56/homelab-platform
git -C "$repo" pull --ff-only
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --plan
```

Apply it. The script takes `tank/raw@pre-t4-merge` once, copies from each group's
snapshot, verifies names, types and sizes, and turns the legacy dataset off:

```sh
repo=/srv/git/github.com/smores56/homelab-platform
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --apply
```

Verify the result, then prove it from the host's own tools:

```sh
repo=/srv/git/github.com/smores56/homelab-platform
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --verify
sudo zfs list -H -o name,canmount,mountpoint -r tank/raw | sort
findmnt -T /var/srv -o TARGET,SOURCE,FSTYPE
sudo find /srv/photos -mindepth 1 -maxdepth 1 | head
sudo getfacl -p /srv/git | head
sudo zfs project -d /srv/repo-archive
sudo zfs get -H -p -o value projectquota@7010 tank/raw
```

`findmnt` must name `tank/raw` at `/var/srv`; every legacy dataset must read
`canmount=off`; each group directory must hold its files; `/srv/git` must carry
the operator's writable ACL; and the archive's project quota must be
`53687091200` bytes (50 GiB). A failure here is the stop point: run the rollback
below, re-enable `platform-update.timer`, and report the failing command with its
output. Do not delete a legacy dataset to make a check pass.

Start the writers again, in dependency order, and re-enable the deploy:

```sh
sudo systemctl start \
  agent-config.service agent-local.service agent-general.service source-watch.service \
  syncthing.service opdshelf.service pattern.service navidrome.service \
  immich-postgres.service immich-valkey.service immich-machine-learning.service \
  immich-server.service tailscale-serve.service \
  repo-archive.timer \
  restic-backup-ssd.timer restic-backup-hdd.timer restic-backup-r2.timer restic-verify.timer
sudo systemctl start platform-update.timer
sudo systemctl status immich-server.service navidrome.service syncthing.service --no-pager
```

**Rollback.** The legacy datasets still hold the originals. Stop the same writers,
turn them back on, and start the writers again; the copied directories stay in
place, hidden under the remounted trees, because a later forward run resumes from
the same snapshot rather than guessing which copy won:

```sh
sudo systemctl stop platform-update.timer
sudo systemctl stop \
  immich-server.service immich-machine-learning.service immich-postgres.service \
  immich-valkey.service navidrome.service opdshelf.service pattern.service \
  syncthing.service agent-local.service agent-general.service agent-config.service \
  source-watch.service repo-archive.service tailscale-serve.service \
  restic-backup-ssd.timer restic-backup-hdd.timer restic-backup-r2.timer \
  restic-verify.timer
repo=/srv/git/github.com/smores56/homelab-platform
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --rollback
findmnt -T /srv/photos -o TARGET,SOURCE,FSTYPE
sudo systemctl start \
  agent-config.service agent-local.service agent-general.service source-watch.service \
  syncthing.service opdshelf.service pattern.service navidrome.service \
  immich-postgres.service immich-valkey.service immich-machine-learning.service \
  immich-server.service tailscale-serve.service \
  repo-archive.timer \
  restic-backup-ssd.timer restic-backup-hdd.timer restic-backup-r2.timer restic-verify.timer
sudo systemctl start platform-update.timer
```

`findmnt -T /srv/photos` must name `tank/raw/photos` again. The rollback loses
writes made into the merged directories after the forward move; the legacy
datasets are the previous image's state, which is what a rollback restores.

### 5.24 Retire the apps account and its datasets

Only a host installed before 2026-12-07 has the tenant account. A fresh install
has none of it, and the migration verifies clean without changing anything. The
account, the `state/apps` dataset and the tenant's cache tree are all that
remained of the retired tenant plane; the image no longer creates or enables
any of them, and `systemd-sysusers` never removes an account by itself. The old
image's sysusers unit survives in `/etc/sysusers.d`, which bootc never overlays,
and it recreates the account at the next boot unless the retirement removes it
too.

Stop the update timers and every application writer first. The migration refuses
to run while a process is still using the account, so stop it before the plan:

```sh
sudo systemctl stop platform-update.timer restic-backup-ssd.timer \
  restic-backup-hdd.timer restic-backup-r2.timer
```

Then stop the tenant's own user manager, which nothing above touches. Linger
keeps `user@<uid>.service` running around a lone systemd and dbus with no login
behind it, the migration refuses while it is active, and only disabling linger
keeps it down after the reboot. The uid is the account's own, `id -u apps`
(972 on the live host):

```sh
sudo loginctl disable-linger apps
sudo systemctl stop user@972.service
```

Read the plan. It names the account, its sysusers unit, both trees and the
stale readiness instance:

```sh
sudo hosts/server/scripts/migrate-apps-removal.sh
```

Apply it. The default deletes the two trees; `--reown` keeps the bytes and hands
them to root instead. Both remove the account and its sysusers unit, disable the
retired readiness instance and never reuse the uid:

```sh
sudo hosts/server/scripts/migrate-apps-removal.sh --apply
sudo hosts/server/scripts/migrate-apps-removal.sh --verify
```

The verify run fails unless the account is gone, the tenant's sysusers unit under
`/etc/sysusers.d` and its `.bak-*` backups are gone, the readiness instance is disabled, and
`tank/state/apps` and `/var/lib/cache/apps` are absent (or root-owned after
`--reown`). Record the result here and restart the timers:

```sh
sudo systemctl start platform-update.timer restic-backup-ssd.timer \
  restic-backup-hdd.timer restic-backup-r2.timer
```

## 6. Recover

### 6.1 Restore an application by hand

Stop every writer of the unit's datasets first, including
`immich-dump.timer`.

```sh
sudo systemctl stop immich-dump.timer
sudo systemctl stop immich-server.service immich-machine-learning.service immich-postgres.service \
  immich-valkey.service opdshelf.service syncthing.service navidrome.service
# Every restic command here runs the signed mirror: the host has no restic of its
# own. The three restic units name the same `:latest`, which the mirror moves.
restic_image=ghcr.io/smores56/homelab-platform/restic:latest
drill=/var/lib/restic/ssd/drill
for unit in files photos books music wallpapers git repo-archive feeds agent-local agent-general agent-media; do
  sudo RESTIC_IMAGE="$restic_image" /usr/libexec/restic-restore-drill ssd "$unit" --target "$drill/$unit"
done
# The owner is the table's per dataset: uid 1000 for everything except the
# operator's trees and the capture archive.
sudo chown -R 1000:1000 "$drill"/{files,photos,books,music,feeds,agent-local,agent-general,agent-media}
sudo chown -R smores:smores "$drill"/{wallpapers,git,repo-archive}
sudo chcon -R -t container_file_t "$drill"
```

**A restored tree keeps the snapshot's ownership and has no label**, and the
`chcon` is the line that is always required: the drill restores with
`--exclude-xattr security.selinux`, so Podman would refuse the bind without it,
and the `chown` lines re-apply the dataset's owner where a snapshot predates the
per-file ownership. Start the units again as 5.5 gives, then the dump timer.

**Never restore over a live dataset** while an application is writing it, and
never start a restored Syncthing with its folders live: pause every peer first and
only then designate a primary, or the cluster syncs into a tree whose identity was
just restored. A physically restored Immich cluster carries the password that was
current when the snapshot was taken, so set it from the decrypted secret or rotate
the ciphertext, or the server cannot log in.

**The sidecar's dataset is a copy, not the source.** After restoring
`agent-media`, the Sieve scripts in `sieve/` must be pushed back to the provider
— the mirror exists so a deleted or overwritten script can be re-uploaded, and
the provider does not converge on its own. Use the operator's Sieve panel (5.19)
or `PUTSCRIPT` with the restored bodies, and leave `active` alone unless the
restore is meant to change which script runs. `audit.jsonl` is evidence: restore
it, never edit it.

The drill prints each restored path with the live mountpoint it belongs to. For
`books` the tree is `$drill/books/books` and `$drill/books/lib/opdshelf`, so copy
each printed first column over its second; copy the dataset, not `$drill/lib`,
which is a folder inside the drill rather than the host's library tree.

### 6.1a Retire the old snapshot path family

A snapshot records raw groups at `/<group>` and service state at
`/lib/<path>` — the real mountpoint with `/var/srv` or `/var` dropped
(`/var/srv/photos` -> `/photos`, `/var/lib/state/immich/postgres` ->
`/lib/immich/postgres`). Before 2026-11-30 a snapshot recorded
`<mountpoint>/.zfs/snapshot/<backend>`. A snapshot is immutable, so both families
coexist and every reader selects the newest `verified` one. After the first
new-family snapshot is `verified` for a unit in a backend, drop exactly the old
family:

There is no restic on the host: every command runs the signed mirror, so the
block below names that image itself -- the same `:latest` the three units set as
`RESTIC_IMAGE`, which the mirror moves on its daily tick.

```sh
sudo RESTIC_IMAGE=ghcr.io/smores56/homelab-platform/restic:latest bash -c '
  source /usr/libexec/restic-plane-common
  for backend in ssd hdd r2; do
    load_backend_env "$backend"
    repo=$(repo_for "$backend")
    for unit in "${units[@]}"; do
      ids=$(restic_run 600 "$repo" 0 snapshots --json --no-lock --host smortress \
        --tag "unit:$unit,verified" \
        | jq -r --arg b "$backend" \
            ".[] | select((.paths|length) > 0)
             | select([.paths[] | endswith(\"/.zfs/snapshot/\" + \$b)] | all)
             | .id")
      [[ -z $ids ]] || restic_with_lock 600 "$repo" forget $ids
    done
  done'
```

A `forget` takes an exclusive lock, so wait for a running backup to finish; the
block above already waits two minutes for one through `restic_with_lock`, and
`restic_run 600 "$repo" 0 forget --dry-run --no-lock $ids` previews the same set
without taking it.

`state_init` keeps an existing status file, so the first verify after the deploy
falls back to the new stage set and reports every unit stale until its next
successful run. Run `restic-backup@{ssd,hdd,r2}` once after deploying
(or let the timers take it) before reading that red as a fault; `agent-local` is
the slowest and uses its long first-upload bound.

### 6.1b Prove a restore keeps the feeds absence markers

`feeds` is its own restore unit (`raw/email raw/calendar state/agent-feeds`),
not part of a gateway's state: it is the only copy of the calendar, finance,
browsing and mail sources, and `hosts/server/scripts/storage-layout.sh` says why.
Those sources supply no tombstone, so a feed keeps a page the provider stopped
listing and records when and why. A restore that drops `absent_since` or
`absence_reason`, or leaves a folder's ledger disagreeing with the mailbox
document or with the page bytes in `raw/email`, is not a restore of the feed.
Restore the unit and let the drill read the marks:

```sh
# The image the three restic units name; the mirror moves the tag.
restic_image=ghcr.io/smores56/homelab-platform/restic:latest
drill=/var/lib/restic/ssd/drill
sudo RESTIC_IMAGE="$restic_image" /usr/libexec/restic-restore-drill ssd feeds --target "$drill/feeds"
sudo /usr/libexec/restic-feeds-drill "$drill/feeds"
```

The first command restores the verified `feeds` snapshot into a scratch tree and
prints the live mountpoint each of the unit's three datasets belongs to: the
drill reads the mail pages at `$drill/feeds/email`, the calendar pages at
`$drill/feeds/calendar`, and the ledgers at `$drill/feeds/lib/state/agent/feeds`. The
second exits non-zero unless all three agree. (a) At least one page the provider
stopped listing in `calendar`, `finance` or `browsing` is still `present: true`
with an `absent_since` and one of the three reasons — `provider-window`,
`provider-supplies-no-tombstone`, `provider-retention-expiry` — and its bytes
still match the ledger's `sha256` and `size`. (b) For one mail folder, the
folder's ledger and `feeds/mail/state.json` agree on `objects` and `uid` (and
`uidvalidity`); the folder is the first the mailbox document lists unless
`--folder <name>` names another, and a name with `/`, `:` or `%` is read from its
`folder_key` directory. One ledger speaks only for its folder, and the mailbox
document is what speaks for the mailbox, so the drill requires the two to agree
rather than trusting either alone. (c) That folder's first live page — the
ledger keys it by the provider's UID and records the address its bytes live at —
resolves under `$drill/feeds/email/<address>` with the bytes the folder ledger
stored.

A good run prints the carried page and the agreeing folder and ends with
`the restored feeds tree keeps its absence markers`; anything else names the
page or field that disagreed. The drill proves the marks survived, not that the
provider state is current: `feeds/mail/state.json` names the last finished pass
and the folders the provider no longer lists.

### 6.2 The boot counter

The counter comes from the hook `grub.cfg` does read:
`boot-counter.service` installs greenboot's snippet as
`/boot/grub2/custom.cfg`, which `41_custom.cfg` sources. Prove it on the host:

```sh
sudo bootupctl status                              # No components are adoptable.
sudo grep -c 'boot_counter' /boot/grub2/custom.cfg # 1
systemctl is-enabled greenboot-set-rollback-trigger  # enabled
sudo journalctl -b -u boot-counter.service --no-pager -n 5
# "the boot counter is already installed at /boot/grub2/custom.cfg"
sudo grub2-editenv /boot/grub2/grubenv list        # boot_success=1, boot_counter=3, no default
```

**Do not enable `kernel.panic`**: a panic that reboots is only survivable while the
counter is installed. `/usr/share/homelab/deploy-units.txt` is what "serving"
means for this host. A boot that never reaches userspace spends one of the three
attempts; **a host whose counter was never installed has neither rollback** and is
a console recovery from the pre-reboot snapshot.

```sh
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service --no-pager -n 20
# greenboot's verdict for this boot, and the arm that leaves boot_counter=3 at rest
```

4.10 is the rehearsal: what forces a red boot, and what the counter reads
before and after a green one.

**The public recovery reader is not on this host any more**: it, its file server
and its encrypted R2 credential run on the edge, so reading the snapshots needs
nothing from smortress. `docs/recovery.md` is the design and the at-rest
guarantees, and `hosts/edge/runbook.md` is the procedure on the box. Plain restic
with the kit's password remains the fallback when the edge itself is gone.

### 6.3 Capture and restore the GitHub archive

`repo-archive.timer` starts the capture every Saturday at 21:00, three
hours before the R2 run, and writes `smores56`'s repositories, issues, pull
requests, releases, discussions, wikis and gists into `/var/srv/repo-archive/github`.
The dataset is the `repo-archive` restore unit, so its history is already in the
Restic plane. A capture runs as the dataset's owner -- `smores`, the account
`hosts/server/scripts/storage-layout.sh` names and `init-zpool` applies -- reads
the PAT from the unit credential
`github-token`, and never writes the token into the archive: `git` is given the
clone URL with the credential stripped and re-answers it through `GIT_ASKPASS`.

Run it outside the schedule and read the result:

```sh
sudo systemctl start repo-archive.service
sudo journalctl -u repo-archive.service --no-pager -n 40
jq '{captured_at, tool, repo_count}' /var/srv/repo-archive/github/manifest.json
ls /var/srv/repo-archive/github/repositories | head
```

`manifest.json` is written whole by a rename after the capture passes its checks,
so `captured_at` is when the archive last advanced *and was accepted*. A run that
fails after the capture leaves the mirrors updated and the manifest at the previous
capture: the manifest is the last good record, not a log. Each entry carries the
mirror's `head` and `refs`; a repository with no commits has `"head": null` and is
not a failure. `--incremental` fetches issues and pull requests from a
repository-level checkpoint, so an edit that does not bump the repository's own
timestamps can wait for the next run that does.

**A red unit is the point, not a surprise.** Four failures are the checks doing
their work, and each keeps the previous manifest:

- `the tool skipped a resource` — the tool could not capture it: a repository it
  cannot reach, or a resource set it abandoned. A repository made private or
  emptied upstream stops appearing; a *renamed* one does not — the old directory
  keeps its head and the new name is added beside it, so the archive grows a
  duplicate until it is removed by hand.
- `is not a git repository` — a clone did not finish, and the tool cannot fetch
  into the wreck either: it exits rather than repairing it. Remove that one
  directory under `github/repositories/<name>/` and re-run.
- `refusing to replace the previous manifest` (a repository lost its head, or the
  count fell) — a fetch broke, or a directory under `repositories/` was removed.
  The archive holds the last good capture until a run passes.
- `a git command failed during the capture` — the tool printed a failed `git` and
  kept going; the line it printed is repeated in the journal. This is what a fetch
  that hit the dataset's quota looks like.
- `is not a mountpoint` — the dataset is not mounted. Nothing was written; see 6.1
  for the pool, and never run the unit by hand with the dataset unmounted.
- `is not writable by its owner uid N` — the dataset's owner lost the write bit,
  so nothing under it can be written. The mount table lists a dataset whether or
  not a user can reach it, so this is the first check that notices.
- `is owned by root` — the dataset root is root-owned, which `init-zpool` only
  leaves when it did not apply the table's owner (`raw/repo-archive` is
  `smores:smores`). The capture runs as the dataset's owner and refuses root,
  because every write would then leave the dataset root-owned.

**The first capture is the large one.** It clones every repository and fetches
every large file, and the dataset is bounded at 50G
(`hosts/server/scripts/storage-layout.sh`). Watch the first run and correct the
quota from `zfs list tank/raw/repo-archive` once it is done: the next run
fetches deltas, so the first is also the widest R2 upload this unit will cause.

Restore it like any other unit (6.1 gives the drill), then let `git` prove the
result rather than trusting the copy:

```sh
# The image the three restic units name; the mirror moves the tag.
restic_image=ghcr.io/smores56/homelab-platform/restic:latest
drill=/var/lib/restic/ssd/drill
sudo RESTIC_IMAGE="$restic_image" /usr/libexec/restic-restore-drill ssd repo-archive --target "$drill/repo-archive"
mirror=$drill/repo-archive/repo-archive/github/repositories/dotfiles/repository
sudo git -C "$mirror" fsck --connectivity-only
sudo git -C "$mirror" log --oneline -1
sudo git -C "$mirror" for-each-ref | wc -l
```

A mirror that restores is a repository: `fsck` proves the objects, `log` proves a
usable history, and the ref count is what `manifest.json` recorded for it. If
`grep -r` ever finds the PAT under `/var/srv/repo-archive`, the shim did not run
and that is a fault to report, not a rotation to do.

### 6.4 Keep, inspect and clear a backup run

A run is one recursive `tank@run-<id>` snapshot held while every service in it
is backed up. The slot id is `<scope>-<UTC slot>` (`ssd` and `hdd` hourly, `r2`
daily), so it is safe to compute again after a crash. A retry after a failed
attempt is a new run in the same slot, `<slot-id>-r<N>`: it gets its own
snapshot, hold and fixed window, and the failed attempt's id never names it. A
successful slot and a stopped slot are not retried; a stop is an operator
decision, not a fault. `hosts/server/scripts/run-lifecycle.sh`
and `hosts/server/units/systemd/run-lifecycle@.service` are the whole mechanism;
`docs/backup-runs.md` states the lifecycle. A backup source starts an instance,
and the three outcomes destroy the snapshot on their own; the commands below are
for a run that is still in flight, or for one whose driver died before it could
destroy.

Read the active run. The state file is also the list of services this run still
owes, and the deadline is the end of the retry window; it never moves.

```sh
sudo /usr/libexec/run-lifecycle status ssd
sudo jq -r '.run_id, .deadline, (.services - .completed - .hook_failed)[]' \
  /var/lib/homelab/run/state/"$(sudo cat /var/lib/homelab/run/active/ssd)".json
sudo zfs list -H -o name -t snapshot -r tank | grep '@run-'
sudo zfs holds -H tank@run-<id>          # one line per dataset, tag run-<id>
```

Complete one service by hand only when its backup has actually finished; pass the
run id the active pointer names, and marking a service the run has not covered
is what `complete` refuses when the service is not in `.services`.

```sh
sudo /usr/libexec/run-lifecycle complete \
  "$(sudo cat /var/lib/homelab/run/active/ssd)" files
```

Stop the run. `ExecStopPost` destroys the snapshot and releases the hold; a
SIGTERM that reaches the script does the same through its own trap.

```sh
sudo systemctl stop run-lifecycle@ssd.service
sudo /usr/libexec/run-lifecycle status ssd    # no active run
sudo zfs list -H -o name -t snapshot -r tank | grep '@run-ssd-' || echo "destroyed"
```

Destroy one named run by hand when its driver is gone. `success` and `failure`
destroy the same set; the outcome only names what the record says happened. The
command releases only that run's `run-<id>` tag and destroys only snapshots whose
name ends in `@run-<id>`. A still-running run is `stop`'s job: `finish` refuses
an active run unless you add its scope, and it refuses an id whose record names a
different scope, so a typo or another source's `RUN_ID` cannot take a live run
down. A run whose driver wrote a terminal verdict but died before destroying has
a terminal record, so `finish <run-id> failure` works without the scope.

```sh
sudo /usr/libexec/run-lifecycle finish <run-id> failure
sudo /usr/libexec/run-lifecycle finish <run-id> failure    # idempotent
sudo /usr/libexec/run-lifecycle finish <run-id> failure ssd  # live run
```

If the verdict cannot be written at all (the state directory is unwritable) or
the state file is already gone, remove the pointer and the record when present,
then release and destroy by the exact id. Leaving either behind makes the next
`begin` resume the id after its snapshot is gone, which is the two-points-in-time
mix this path exists to avoid.
**Never use a wildcard here**: `tank@run-*` would take every run's snapshot,
including one another source is still using. Read the names `zfs holds` printed
and pass each one; the recursive destroy then takes its children.

```sh
sudo rm -f /var/lib/homelab/run/active/<scope> \
  /var/lib/homelab/run/state/<id>.json
sudo zfs holds -H tank@run-<id>
sudo zfs release run-<id> tank@run-<id> tank/raw@run-<id> \
  tank/state@run-<id> tank/cache@run-<id>
sudo zfs destroy -r tank@run-<id>
```

`begin` resumes a running attempt: starting the same slot again finds the
snapshot and its holds and runs no hook twice. It refuses a closed slot (success
or stopped) with a nonzero exit and the outcome in the message. After a failed
attempt it starts the next attempt as `<slot-id>-r1` (then `-r2`, …) from the
existing records and any surviving snapshot, with a fresh snapshot and hold
under that id; it does not reopen the failed id. The retry window is never
extended: each attempt has its own fixed deadline, and a retry is a new run, not
a longer window. A successful or stopped slot is not retried. A `finish` still
holding an old attempt's id cannot destroy the retry: the ids differ, and it has
nothing left to destroy once the old snapshot is gone. A `wait` that started for
an older attempt re-reads `active/<scope>` and returns without touching the
retry; `stop` always resolves the current pointer. A hook that fails still leaves the snapshot; it is
the crash-consistent fallback, and the run ends failed after the other services
finish. A run that never completes is destroyed at the end of its fixed retry
window, so the hold cannot outlive the run.

### 6.5 Back up, verify and retain the services

T6 turns the backup unit into the service. `restic-backup@<backend>.service`
starts `run-lifecycle begin`, backs up every due service from that one recursive
snapshot, marks each success complete, and closes the run with `wait` (success)
or `finish` (a service already failed); `ExecStopPost` destroys the snapshot on
a stop. A service's Restic snapshot carries `run:<id>`, `unit:<service>` and
`host:smortress`, and only becomes `verified` after its summary passes. The
lifecycle datasets must already be mounted (the per-group `zfs-ready@raw-<group>`
probes, `@state`, `@cache`); T2–T4 are the live migrations that
create them, and a
host without them fails a service as `run-snapshot-missing` instead of walking a
live tree.

Run one backend now (the timers do the same: ssd and hdd hourly at :05, r2 daily
at midnight). The command is a `sudo` step:

```sh
sudo systemctl start restic-backup@ssd.service
sudo journalctl -u restic-backup@ssd.service -n 80 --no-pager
sudo /usr/libexec/run-lifecycle status ssd
```

Read one service's durable result. The state names the run and the snapshot the
verifier will judge; the journal is the append-only completion trail.

```sh
sudo jq '{service,run,result:.last_attempt.result,reason:.last_attempt.reason,snapshot:.final.snapshot}' \
  /var/lib/homelab/restic/state/ssd-photos.json
sudo tail -n 1 /var/lib/homelab/restic/journal/ssd-photos.jsonl
```

List the verified snapshots for a service and the tags that make it a recovery
point. Every command runs the signed mirror, never the host binary:

```sh
sudo RESTIC_IMAGE=ghcr.io/smores56/homelab-platform/restic:latest bash -c '
  source /usr/libexec/restic-plane-common
  load_backend_env ssd
  repo=$(repo_for ssd)
  restic_run 600 "$repo" 0 snapshots --json --no-lock --host smortress \
    --tag "unit:photos,verified" \
    | jq -r ".[] | [.id, (.tags | join(\",\")), (.paths | join(\",\"))] | @tsv"'
```

The verifier is the freshness and paging check. It judges every service the
backend owes, fails closed on a missing state, a failed latest attempt, a
snapshot absent from the repository, a missing `run:`/`unit:`/`host:` tag, a
wrong path set or an age past the service's budget, and pages the one
`smortress-restic` check with a body naming each failed service. The timer runs
at :40; run it by hand after a deploy or a manual backup:

```sh
sudo /usr/libexec/restic-verify --no-ping   # report only, no page
sudo /usr/libexec/restic-verify             # report and ping smortress-restic
```

Retention is repository-wide and runs once a day from the same driver:
`forget --tag "unit:<service>,verified" --keep-daily 14 --keep-weekly 8
--keep-monthly 12` for every service, then one `prune`, and a weekly
`check --read-data-subset=1/30`. The stamps are
`/var/lib/homelab/restic/maintenance/<backend>.daily` and `.check`; the log is
`/var/lib/homelab/restic/maintenance/<backend>.log`. The daily services
(`music`, `repo-archive`) are skipped by the hourly local runs and are covered by
the daily r2 run, so their ssd/hdd verdicts are absent rather than stale.

```sh
sudo grep -E 'forget|prune|check' /var/lib/homelab/restic/maintenance/ssd.log | tail -n 20
sudo stat -c '%n %y' /var/lib/homelab/restic/maintenance/ssd.*
```

A failed backup unit pages `deploy-page@%n.service`; the per-service detail is
in the journal and in the verifier's failure body. To clear a run a stopped or
crashed driver left behind, use §6.4's `run-lifecycle stop`/`finish`; never
remove a `tank@run-*` snapshot by wildcard.

## 7. Tailnet and access

### 7.1 The web terminal

`https://terminal.<tailnet>.ts.net/` is zellij's own web client.
`zellij-web.service` is a machine-owned user unit: the extension ships both the
unit and `/usr/bin/zellij`, the image's tmpfiles fragment writes the wants links,
and linger starts the owner's manager at boot with no login. The updater's user
pass reloads that manager and starts or restarts the units after a merge, so a
release lands without a reboot. Serve terminates TLS for `svc:terminal`.
This needs no bootstrap step and no `dotfiles` checkout.

The owner's `smortress` session is not this unit's: a zellij session ends with its
last pane or with a quit, and creating it only when the web server started left
a box with nothing for a remote session manager to list — the pane shows
sessions that exist, so an empty box has nothing to attach to.
`zellij-main.timer` runs `zellij attach smortress --create-background` every
30 seconds whether or not anything is attached, so `smortress` exists from boot and
comes back after it is closed. Both units carry the same `Environment=PATH=`,
because a session server inherits the environment of whatever created it and its
panes exec the shell the owner's config names; a run of the timer on a live
session is one IPC status query and exits. To make a deliberate
`zellij kill-session smortress` stick instead of being undone a minute later,
`systemctl --user stop zellij-main.timer` first.

The global enable reaches every lingered account, and 127.0.0.1:8082 is
arbitrated by whoever binds first, so the unit pins `ConditionUser=smores`.
Without that pin the agent-runner accounts, which are lingered too, can win the
race: their server holds the port, the owner's copy dies on "Address already in
use" until `start-limit-hit`, and the terminal answers with *their* session tree
and token DB. The symptom is a login that refuses every owner token with
"Unauthorized or revoked login token", because the store follows `HOME`.

```sh
# active for the owner, in the owner's slice -- not uid 970/971/972
ss -ltnpe | grep 8082
sudo -u smores -H XDG_RUNTIME_DIR=/run/user/$(id -u smores) \
  systemctl --user status zellij-web.service
```

**One read-write login token, printed once, is the whole credential: store it in
the password manager, never in this repository.** The token store follows `HOME`,
so the command must run as the owner with the owner's home — `-H` is what makes it
work from a root shell.

```sh
sudo -u smores -H /usr/bin/zellij web --create-token --token-name operator
sudo -u smores -H /usr/bin/zellij web --list-tokens
```

A token does not expire, so rotation is a revoke and a mint:

```sh
sudo -u smores -H /usr/bin/zellij web --revoke-token operator
```

The host-local proof is the server, its owner, the session list and the
Service, in that order. `zellij web --status` is not the probe: it exits 0
whether the server is running or not.

```sh
sudo -u smores -H XDG_RUNTIME_DIR=/run/user/$(id -u smores) \
  systemctl --user is-active zellij-web.service
curl -fsS http://127.0.0.1:8082/info/version
sudo -u smores -H /usr/bin/zellij list-sessions    # smortress
tailscale serve status --json | jq '.Services["svc:terminal:443"]'
```

**The terminal is tailnet-only.** It is not published on the public edge: the
only URL is `https://terminal.<tailnet>.ts.net/`, served by Serve on
`svc:terminal` and gated by Tailscale's ACL (owner-only) and zellij's login
token. There is no rate limit in front of `/command/login` (stock Caddy has no
such module), and the token has no expiry or lockout. Anyone holding it can read
and write every WebSharing session and spawn a new shell as the owner: treat it
as an SSH key for this host, rotate it when a device is lost, and prefer
`--create-read-only-token` for a viewer.

From a tailnet device, the login page, the token login and attaching to `main` are
the rest of the proof. **A web pane is its own tty**, so sudo there gets its own
30-minute ticket (`timestamp_type=tty`), and **the token has no expiry, rate
limit or lockout**: treat the token as the whole boundary. Escalation inside a
web pane has no forwarded agent to ask for the tap unless §7.2's stable socket
has a live session behind it.

#### Restore the operator's home state

`~smores/.cache/zellij` (zellij's resurrection data) and `~smores/.local/share`
(the web terminal's token store) live on the root filesystem, outside every
dataset. `task:declare-home-state` declares both as `home_state` rows, and the
`home` restore unit returns each from its capture directory under
`/var/lib/state/home`.

**A restore recreates a session empty.** Only the saved layout returns: panes,
the processes in them and their scrollback are gone, so every pane starts a new
shell. `zellij-main.timer` brings `smortress` back either way.

The token store returns whatever tokens it held at capture, and a token does not
expire; a revoked or lost one is re-minted by the documented command:

```sh
sudo -u smores -H /usr/bin/zellij web --create-token --token-name operator
sudo -u smores -H /usr/bin/zellij web --list-tokens
```

Store the printed token in the password manager again, never in this repository.

**`~/.ssh` is neither backed up nor restored**, and re-provisioning it is an ssh
decision outside this procedure.

`task:capture-home-state` captures both rows into `/var/lib/state/home` on
`home-state-snapshot.timer`, and the `home` restore unit returns that directory.
Until the first capture has run, the directory is empty to the backup plane and
a `home` restore has nothing to return.

### 7.2 Sudo: one touch on the forwarded agent

`ssh -A smortress` forwards the client's agent, which holds the touch-required
`sk-ssh-ed25519` credential; `/etc/pam.d/sudo` asks the client for one tap, and the
account password sits behind it. **`Defaults env_keep += "SSH_AUTH_SOCK"`
(`lib/sudoers/11-agent-socket`) is what lets `pam_rssh` find the agent at all**:
sudo drops the variable before the PAM stack runs, and without the keep every
escalation silently falls back to the password.

**A credential minted with `-O no-touch-required` signs exactly like one without
it** — the public half records no touch policy and `pam_rssh` never reads the
user-presence bit — so covering the sensor is the only proof the tap is required,
and `IdentitiesOnly=yes` is what keeps the login credential from passing the
refusal line for the wrong reason. An empty `sudo_authorized_keys` in the image is
`PAM_AUTH_ERR`, so the password is the way in until the lines land.

#### The web terminal's panes

A pane the machine-owned web terminal starts has no `ssh -A` session behind it,
so it carries no agent and sudo there falls straight to the password.
`ssh-agent-sock.path` closes that: it watches `~/.ssh/agent` and, after
every change, repoints `$XDG_RUNTIME_DIR/agent-forwarded` at the newest socket
that answers `ssh-add -l`. Asking is the only reliable probe: sshd leaves dead
socket files behind, and one of those can be the newest entry. The zellij
service ships `Environment=SSH_AUTH_SOCK=%t/agent-forwarded`, panes inherit it,
so a web pane gets the tap **while any `ssh -A` session is live**. With none
live the link is removed, `pam_rssh` returns `PAM_AUTHINFO_UNAVAIL` and the
password is the fallback — the behaviour with no link at all.

```sh
ls -l /run/user/$(id -u)/agent-forwarded            # -> the live socket, or absent
SSH_AUTH_SOCK=/run/user/$(id -u)/agent-forwarded ssh-add -l
```

**That also hands a web pane whatever the newest session forwarded**: the same
exposure `ssh -A` creates, narrowed to touch-required keys, and reachable by
anyone holding the terminal token. It is a deliberate trade, not a side effect.

### 7.3 OpenCode for the phone app

`https://opencode.<tailnet>.ts.net/` is OpenCode's V2 server, paired with the
OpenCode app, and the server is `agent-opencode` in the agent sandbox (§7.4).
Serve terminates TLS for `svc:opencode` and forwards to the container's loopback
publish on 49375; once the host retirement in §7.4 has run, the host has no
OpenCode listener, no user unit and no `~/.local/share/opencode` session store.

The Service is declared in `tofu/tailscale.tf`; apply the tailnet policy before
the host's reconciler runs, or the first advertise fails until the Service
exists.

Pair the phone against the Service name, not the loopback address, so the app
stores the tailnet URL. The link is one-time and expires in five minutes:

```sh
sudo podman exec agent-opencode opencode pair --url https://opencode.<tailnet>.ts.net
```

The host-local proof is the container, its loopback port and the Service, in
that order. The secret file is root-only, so read it in the substitution rather
than on the command line:

```sh
sudo systemctl is-active agent-opencode.service
sudo sh -c 'curl -fsS -u "opencode:$(cat /run/homelab/secrets/agent-ui-general-password.yaml)" \
  http://127.0.0.1:49375/api/info'
tailscale serve status --json | jq '.Services["svc:opencode"]'
```

**The server is the sandbox's tool environment, not the host's.** A paired
session reads and writes `/srv/git`, `/srv/books` and the general session dataset
through the container's mounts; it cannot read `~/Repos`, `~/.ssh` or the
owner's decrypted secrets. The tailnet grant is owner-only and the password is
the second gate, so treat the pairing as an SSH key: rotate the password, which
signs every paired session out, when a device is lost. It is tailnet-only and
the public edge does not proxy it.

### 7.4 OpenCode in the agent sandbox

The phone app's server is `agent-opencode`, a sibling of `agent-general` on
`agent-general.network` (SDLC agent sandbox). The host user service and its
weekly updater are retired from the tree: after the cleanup below, nothing on
the host listens on 49374 or writes `~/.local/share/opencode` any more, and the
container keeps 49375 and `/var/lib/state/agent/general/opencode`. This section
is the container's shape, update path and retirement cleanup; pairing and the
route proof are §7.3.

The OpenCode install is not image content. `/opt/opencode` is a nested volume in
the same dataset (`/var/lib/state/agent/general/opencode/opt/opencode`): the
image ships only a checksum-pinned bootstrap under `/usr/lib/opencode/bootstrap`,
and `agent-opencode-update` seeds `current/`, upgrades it from the official
`anomalyco/opencode` release, and keeps the previous tree as `last-good/`. The
plugin cache lives inside the selected tree, so plugins move and roll back with
the binary. The updater runs as uid 1000, writes only this volume, and is bounded
by `OPENCODE_UPDATE_TIMEOUT` (60 seconds by default); the entrypoint starts the
last runnable tree when the release check, download or `--version` check fails.

The image is `ghcr.io/smores56/homelab-platform/agent-opencode:latest`, built
from the signed `agent-runtime` image plus the bootstrap pin and the machine-user
wrappers. `publish-images.yml` builds and signs it on a merge that touches
`images/agent-opencode/**`; a manual publish uses the same workflow and the
`server-image` environment:

```sh
gh workflow run publish-images.yml
gh run watch "$(gh run list --workflow=publish-images.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

The Quadlet and its config ride the runtime extension. The config is the
merged `/usr/share/homelab/agent/opencode/opencode.json`, mounted read-only; the
sessions are the dataset subdirectory the config seed creates, and the running
tree and its `last-good` copy are the `opt/opencode` directory beside it. The
server password is the general deployment's UI password secret, mounted as
`/run/secrets/opencode-server-password`; the machine GitHub token is the same
file `agent-general` mounts. The model and TinyFish traffic go through
`agent-proxy:18003` and `tinyfish-proxy:18009` by container name, so no provider
key is mounted into this container.

Before the container can find the sdlc CLI and its state, both checkouts must be
siblings under `/srv/git/github.com/smores56`. The `sdlc` wrapper defaults
`AI_SDLC_STATE` to the `ai-sdlc-state` sibling; set `SDLC_STATE_DIR` to point at
another tree:

```sh
sudo -u smores -H git -C /srv/git/github.com/smores56 clone https://github.com/smores56/ai-sdlc.git
sudo -u smores -H git -C /srv/git/github.com/smores56 clone https://github.com/smores56/ai-sdlc-state.git
```

Install/restart the Quadlet and prove the session store and the two trees:

```sh
sudo systemctl daemon-reload
sudo systemctl restart agent-opencode.service
sudo systemctl is-active agent-opencode.service
sudo podman exec agent-opencode git -C /srv/git/github.com/smores56/homelab-platform status --short
sudo podman exec -w /srv/git/github.com/smores56/ai-sdlc agent-opencode sdlc next
sudo ls -l /var/lib/state/agent/general/opencode/data/opencode/opencode.db
```

The startup update is best effort: its log says whether it installed a release
or kept the previous tree, and `opencode --version` is the version the running
server execs. `running` is the selected tree (`current` or `last-good`):

```sh
sudo podman logs agent-opencode 2>&1 | grep agent-opencode-update
sudo podman exec agent-opencode opencode --version
sudo readlink -f /var/lib/state/agent/general/opencode/opt/opencode/running
sudo ls -l /var/lib/state/agent/general/opencode/opt/opencode/
```

A failed update leaves both trees in place and is not a service failure. To roll
the running version back by hand, stop the unit, put `last-good` back at
`current`, and start it; the next start still checks for a newer release:

```sh
sudo systemctl stop agent-opencode.service
sudo sh -c 'cd /var/lib/state/agent/general/opencode/opt/opencode &&
  rm -rf failed && mv current failed && mv last-good current'
sudo systemctl start agent-opencode.service
```

The loopback health check and the phone pairing are §7.3.

`svc:opencode` points at 49375. Rolling this step back is reverting this change
and restarting `tailscale-serve.service`; do not restore the host user service
as a fallback, because that is the second listener and second session store this
change removes.

#### Retiring the host service on the live host

The host user service and its weekly updater are no longer image or extension
content: the three unit files, their payload rows and the tmpfiles wants links
are gone, and no live host boots them. The host that ran them before the merge
may still have the owner's manager holding `opencode.service` running from its
deleted file, so stop it once as the owner. Run the first block **before** the
merge that removes the files, while the unit still exists; if the merge already
landed, the stop may answer "Unit opencode.service could not be found" and there
is nothing left to stop.

From the owner's account on smortress (`ssh smortress` as `smores`):

```sh
systemctl --user stop opencode.service opencode-update.timer opencode-update.service
systemctl --user disable opencode.service opencode-update.timer
rm -f ~/.config/systemd/user/default.target.wants/opencode.service \
  ~/.config/systemd/user/timers.target.wants/opencode-update.timer
```

After the merge has removed the three files, reload the owner's manager and
remove the global wants links the old image wrote under `/etc/systemd/user`:

```sh
systemctl --user daemon-reload
sudo rm -f /etc/systemd/user/default.target.wants/opencode.service \
  /etc/systemd/user/timers.target.wants/opencode-update.timer
systemctl --user status opencode.service opencode-update.timer
```

Both status lines must say the units could not be found.

Prove the port and the route: nothing listens on 49374, the container owns
49375, and Serve still names the container:

```sh
ss -ltn | grep 49374 || echo "no host OpenCode listener"
sudo systemctl is-active agent-opencode.service
tailscale serve status --json | jq '.Services["svc:opencode"]'
```

Once the phone has paired with the container and any history on the host has
been exported, the old installer and session store are dead weight. Removing
them does not touch the container's dataset:

```sh
rm -rf ~/.opencode ~/.local/share/opencode
```

### 7.5 Block private and tailnet egress from the agent-general bridge

`agent-general.network` is internet-connected by design: the agents need the
public web and the two proxies need their pinned upstreams. It is not a route
into the tailnet, the private LAN, link-local space or the smortress host. The
policy is one nftables table for the whole bridge, matched on the bridge's own
source subnet, so every container on it -- `agent-general`, `agent-opencode`
and the browser sidecar that joins later -- is covered, including a container
the sidecar's task adds without touching this policy. The table allows the
bridge's own subnet (the two proxies are peers there), DNS to the bridge's
resolver on the gateway, and everything public; it drops `100.64.0.0/10`,
`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16` and
`127.0.0.0/8`.

The policy is image content: `/usr/share/homelab/nftables/agent-general.nft`
holds the reviewed ranges and the program is
`/usr/libexec/agent-general-egress`. The bridge's generated network unit runs
the program in its `ExecStartPost`, after `podman network create` and before
its start job completes; every container that joins the network
`Requires/After` that job, so no container starts without the policy. The
subnet and gateway are read from `podman network inspect`, because the
allocator owns them. No reboot ordering change is needed: an image boot starts
the network unit before the containers on it, and a network stop removes the
table with `ExecStopPost`. A failed apply fails the network unit and leaves the
containers down rather than unguarded.

#### Apply on the live host

Deploy this change the normal way -- the platform update window or a `bootc
switch` and reboot -- and boot the deployment. The drop-in and the renderer
arrive with the image; there is no hand copy onto the host. On that boot the
network unit loaded the table before the containers started, so nothing else is
needed. On a host that has the new userspace but whose network unit started
before the drop-in was read, reload the manager and apply once; this does not
restart any container:

```sh
sudo systemctl daemon-reload
sudo /usr/libexec/agent-general-egress apply
```

Restarting the bridge is the other path; it stops and starts every container
attached to it, so do it in a maintenance window:

```sh
sudo systemctl restart agent-general-network.service
```

The restart stops the containers first (they require the network unit), removes
the table on the way down, recreates the bridge and applies the table before the
containers start again. A check of the ordering is the generated units' own
dependencies and the table's presence:

```sh
systemctl show agent-general-network.service -p ExecStartPost
systemctl show agent-general.service agent-opencode.service -p Requires -p After
sudo nft list table inet agent_general_egress
```

`ExecStartPost` must name `/usr/libexec/agent-general-egress apply`, and each
container's `Requires`/`After` must name `agent-general-network.service`. The
table's two chains are `forward` and `input`, both at priority `-10`.

#### Verify from the containers

Run the three parts from both containers on the bridge. The policy matches the
bridge's subnet, not a container name, so a container added later is covered
without editing the table.

```sh
for c in agent-general agent-opencode; do
  sudo podman inspect "$c" >/dev/null 2>&1 || { echo "skip $c (not created yet)"; continue; }
  echo "== $c: DNS"
  sudo podman exec "$c" python3 -c 'import socket; print(socket.getaddrinfo("example.com", 443)[0][4])'
  echo "== $c: public web"
  sudo podman exec "$c" curl -fsS -o /dev/null -w '%{http_code}\n' https://example.com
  echo "== $c: model proxy"
  sudo podman exec "$c" curl -fsS -o /dev/null -w '%{http_code}\n' http://agent-proxy:18003/v1/models
  echo "== $c: TinyFish proxy"
  sudo podman exec "$c" curl -fsS -o /dev/null -w '%{http_code}\n' http://tinyfish-proxy:18009/healthz
  echo "== $c: private and tailnet destinations (expect timeouts)"
  # Connect-only. `curl -f` fails on a 4xx even when the TCP handshake succeeded,
  # so it reports a reachable target as blocked; the socket connect is the thing
  # the policy decides.
  for target in 100.64.0.1 10.0.0.125 172.16.0.1 192.168.1.1 169.254.169.254; do
    if sudo podman exec "$c" python3 -c \
        'import socket,sys; socket.create_connection((sys.argv[1], 443), 3)' "$target" 2>/dev/null; then
      echo "REACHABLE $target"
    else
      echo "blocked $target"
    fi
  done
done
```

DNS must resolve, public web and both proxies must answer, and every protected
target must fail. A private target that answers is a policy that is not loaded
or a bridge that is not the one the policy names; read `sudo nft list table inet
agent_general_egress` before touching the containers. The host's loopback is in
the `input` chain's blocked set as part of `127.0.0.0/8`; from a container,
`127.0.0.1` is the container's own loopback, and the host's advertised
addresses are the same blocked ranges reached through `forward`.

#### Roll back

The policy follows the image. To stop enforcing it on a live host without
booting an older deployment, remove the table; the next network start applies it
again unless the drop-in is gone:

```sh
sudo /usr/libexec/agent-general-egress flush
sudo nft list table inet agent_general_egress   # expected: No such file or directory
```

A bad policy is an image fix and a new deployment, not a hand edit of
`/usr/share/homelab/nftables/agent-general.nft`: that file is read-only image
content, and an edit under `/usr` disappears at the next boot.

## 8. Decommission evidence

### 8.1 Retire the Cloudflare SSH route

SSH is tailnet-only, so the Cloudflare route is deleted and not replaced.

```sh
./scripts/tofu-cloudflare.sh plan -no-color     # expect: 5 to destroy, 0 to add, 0 to change
gh workflow run tofu-apply.yml                  # re-run the merge's plan-and-apply without a merge
./scripts/tofu-cloudflare.sh state list | grep ssh || echo "no ssh objects in state"
```

**A replace or a destroy anywhere else means the state and the config disagree:
stop and compare.** The two tunnel objects were never in `tofu/` state, so the
account is the only place to prove they are gone:

```sh
account=$(awk -F'"' '/^account_id/ { print $2 }' tofu/terraform.tfvars)
export CLOUDFLARE_API_TOKEN=$(sops -d --extract '["platform-zone-rw-api-token"]' secrets/cloudflare.json)
curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/accounts/$account/cfd_tunnel?is_deleted=false" |
  jq -r '.result[] | "\(.id)  \(.name)  \(.status)"'
# expect: no output — the account holds no live tunnel, so nothing is left to join
curl -sS -X DELETE -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/accounts/$account/cfd_tunnel/<tunnel-id>"  # only for an id listed above
```

An empty listing, an empty Access → Applications list and a `tofu` plan with no
destroy left are the three proofs.

### 8.2 Remove the reader's Access gate

```sh
./scripts/tofu-cloudflare.sh plan -no-color     # expect: destroys only, or no changes once applied
gh workflow run tofu-apply.yml                  # re-run the merge's plan-and-apply without a merge
curl -sS -o /dev/null -D - https://recovery.sammohr.dev/ | head -3
```

The probe must show the reader's own Basic challenge -- `401` with
`WWW-Authenticate: Basic realm="Smores recovery"` -- never a redirect to
`*.cloudflareaccess.com`: an Access redirect means something recreated an
application on the name. `scripts/verify-fleet.sh` asserts the same thing from
outside.

### 8.3 Remove the stale `~/.cloudflared` caches

**Clean every operator machine and root account**: a connector left behind keeps
retrying a tunnel that no longer exists.

```sh
rm -rf ~/.cloudflared                      # per operator machine and per root account
ls ~/.cloudflared 2>/dev/null || echo "no connector cache"
systemctl --user list-units 'cloudflared*'  # a unit left behind keeps retrying
```
