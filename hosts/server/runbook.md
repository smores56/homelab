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
grep -qxF 'ghcr.io/smores56/homelab/server:latest' hosts/server/ignition/operator/derived-image \
  && echo tracking-latest                           # P5: the tag the host follows
cosign verify --key infra/lib/containers/cosign.pub "$(cat hosts/server/ignition/operator/derived-image)" >/dev/null \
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
install -m 0644 "$HOME/.config/smortress/cosign.pub" infra/lib/containers/cosign.pub
gh api -X PUT "repos/smores56/homelab/environments/server-image" \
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

**Replacing `infra/lib/containers/cosign.pub` without re-signing the running digest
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
infra/scripts/render-ignition.sh --check    # prints: render-ignition: butane accepted
infra/scripts/render-ignition.sh            # prints the install command to run
stat -c '%a %n' hosts/server/ignition/smortress.ign
jq -r '.storage.luks | map(.name) | join(",")' hosts/server/ignition/smortress.ign
jq -r '.storage.luks | map(has("keyFile")) | join(",")' hosts/server/ignition/smortress.ign
jq -r '.storage.luks | map(.clevis.threshold) | join(",")' hosts/server/ignition/smortress.ign
```

Expect `root`, `false`, `2`: **a `true`, a second device name or another threshold
means a secret or a weaker binding entered the config — stop, do not install.** The
file carries the account password hash: keep it `0600` and remove it afterwards.

Write the live media (Fedora CoreOS `live` at the `VERSION_ID` of
`infra/lib/pins.env`'s tag), verify the read-back hash, then install:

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
infra/scripts/verify-image.sh "$(cat hosts/server/ignition/operator/derived-image)"   # from another machine
```

Expect both markers and `disabled` twice. `infra/scripts/verify-image.sh` must print
`verified <ref>` with a matching registry digest and a legacy `.sig` lookaside
tag.

**The image ships no runtime plane.** The collectors, the generated backup
services, the tailnet Serve reconciler, the Immich dump, the GitHub capture and
the pre-update snapshot all arrive with the first `sysext-first-boot.service` fetch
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
backup services that require the HDD mount fail and page through `deploy-page@%n.service`.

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
  `hosts/server/ignition/smortress.bu`, re-run `bats hosts/server/tests/ignition-boundary.bats`.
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
`sudo bootc switch --enforce-container-sigpolicy ghcr.io/smores56/homelab/server:latest`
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
sudo systemctl stop github-capture.timer immich-dump.timer \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')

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
place until the restore drill in §6.1, so the window was reversible. The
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
  agent-egress-proxy.service \
  agent-local.service agent-media.service agent-model.service \
  agent-collect-sync.timer agent-collect-calendar.timer agent-collect-finance.timer \
  agent-mail-stream.service state-snapshot.timer github-capture.timer \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')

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
  agent-local agent-feeds agent-media; do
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
  zfs-ready@state-agent-local.service \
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
  agent-egress-proxy.service \
  agent-local.service agent-media.service agent-model.service
# `state/apps` was the tenant's dataset and is retired (§5.24); it is not part of
# this rollback.
for ds in immich-postgres immich-dumps syncthing-config opdshelf navidrome \
  agent-local agent-feeds agent-media; do
  sudo zfs set canmount=on "tank/state/$ds"
  sudo zfs mount "tank/state/$ds"
done
# The old image's per-service readiness instances were disabled in step 7.
sudo systemctl enable zfs-ready@state-immich-postgres.service \
  zfs-ready@state-immich-dumps.service zfs-ready@state-syncthing-config.service \
  zfs-ready@state-opdshelf.service zfs-ready@state-navidrome.service \
  zfs-ready@state-agent-local.service \
  zfs-ready@state-agent-feeds.service zfs-ready@state-agent-media.service
sudo bootc rollback
sudo systemctl reboot
```

The copied directories under `/var/lib/state` stay on the pool for a retry; the
old datasets are the live tree again after the rollback boot.

### 1.16 Move the operator repos out of /srv (2026-12-11)

The general agent is retired, so `/srv/git` has no consumer. Move the operator's
clones to `~/Repos` before the image that removes the dataset, then leave the
whole `/srv` tree root-only.

First prove no worktree has uncommitted work; the copy excludes `.worktrees`,
whose gitdir files name the old path:

```sh
dirty=0
for w in /srv/git/*/*/*/.worktrees/*; do
  [ -d "$w" ] || continue
  if [ -n "$(git -C "$w" status --porcelain)" ]; then
    git -C "$w" status --porcelain | sed "s|^|$w: |"
    dirty=1
  fi
done
[ "$dirty" -eq 0 ] || echo "STOP: commit or stash the worktrees above before continuing"
```

Stop the general units while they still exist:

```sh
sudo systemctl stop agent-general.service agent-proxy.service
```

`/srv/git/.ssh` is `core:core 0700`: it is the retired agent's key material, not
an operator credential, and the copy skips it. Read it with `sudo` first only if
you recognise a key you still need; otherwise it goes with the dataset.

Copy as the operator (the tree is still readable at this point), then swap the
link for the real directory:

```sh
# Some tracked ai-sdlc-state files are core-owned and unreadable to smores.
sudo rsync -a --delete --no-owner --no-group --exclude '.worktrees' --exclude '.ssh' \
  /srv/git/ "$HOME/Repos.new/"
sudo chown -R smores:smores "$HOME/Repos.new"
rm "$HOME/Repos"
mv "$HOME/Repos.new" "$HOME/Repos"
for r in "$HOME/Repos"/github.com/*/*; do
  [ -d "$r/.git" ] || continue
  git -C "$r" worktree repair >/dev/null 2>&1 || true
  git -C "$r" worktree prune
done
git config --file "$HOME/.config/git/local.inc" --remove-section maintenance 2>/dev/null || true
git config --file "$HOME/.config/git/local.inc" maintenance.prefetch.enabled false
cd "$HOME/Repos/github.com/smores56/dotfiles"
git fetch origin && git checkout main && git pull --ff-only
sh infra/scripts/install-mise.sh
```

Deploy the image that removes the general units and the `raw/git` row. Destroy
the two datasets only after the copy is verified; `-r` takes their snapshots too:

```sh
if zfs list -H -o name tank/raw/git >/dev/null 2>&1; then
  sudo zfs destroy -r tank/raw/git
else
  sudo rm -rf /var/srv/git
fi
if zfs list -H -o name tank/state/agent-general >/dev/null 2>&1; then
  sudo zfs destroy -r tank/state/agent-general
else
  sudo rm -rf /var/lib/state/agent/general
fi
```

A T3/T4 host keeps both paths as directories inside the one `tank/raw` and
`tank/state` dataset, which is why the fallback removes the directory. Parent
snapshots can still hold the old tree: `sudo zfs list -t snapshot -r tank/raw
tank/state | grep -E 'git|general'` names any to destroy by hand.

Forget the retired Restic units, one backend at a time, with the host's restic
binary. The two units are queried separately: `--tag` filters on every name it
is given, so one call would find nothing. R2 reads the dotenv output as
environment variables.

```sh
sudo bash -c '
  password=/run/homelab/secrets/restic-password.yaml
  for backend in ssd hdd r2; do
    if [[ $backend == r2 ]]; then
      set -a
      . /run/homelab/secrets/r2-credentials.yaml
      set +a
      repo="s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress"
    else
      repo="/var/lib/restic/$backend/restic"
    fi
    for unit in git agent-general; do
      ids=$(restic -r "$repo" --password-file "$password" snapshots --json --no-lock \
        --host smortress --tag "unit:$unit" | jq -r ".[] | .id")
      [[ -z $ids ]] || restic -r "$repo" --password-file "$password" forget $ids
    done
    restic -r "$repo" --password-file "$password" prune
  done'
```

Gate the tree and drop the server's file-plane link:

```sh
sudo chown root:root /var/srv
sudo chmod 0700 /var/srv
rm -f "$HOME/Sync"
```

Verify: `~/Repos` is not a link, `~/Sync` is absent, `sudo -u smores ls /srv`
fails, and `systemctl status agent-general.service` says the unit is not found.

## 2. GitHub: identity, environments, and tokens

### 2.1 The `cloudflare` environment secret

```sh
read -rsp 'Cloudflare API token: ' CLOUDFLARE_API_TOKEN
gh secret set CLOUDFLARE_API_TOKEN --env cloudflare --repo smores56/homelab
unset CLOUDFLARE_API_TOKEN
gh api repos/smores56/homelab/environments/cloudflare/secrets --jq '.secrets[].name'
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
printf '%s' "$PLAN_CLIENT_ID" | gh secret set TAILSCALE_PLAN_OAUTH_CLIENT_ID --env cloudflare-plan --repo smores56/homelab
read -rsp 'plan OAuth client secret: ' PLAN_CLIENT_SECRET
printf '%s' "$PLAN_CLIENT_SECRET" | gh secret set TAILSCALE_PLAN_OAUTH_CLIENT_SECRET --env cloudflare-plan --repo smores56/homelab
gh api repos/smores56/homelab/environments/cloudflare-plan/secrets --jq '.secrets[].name'
```

Delete `TAILSCALE_OAUTH_CLIENT_ID` and `TAILSCALE_OAUTH_CLIENT_SECRET` from
`cloudflare-plan` if they are still there; the write pair stays in `cloudflare`.

### 2.3 Environments and their branch policies

Every workflow secret lives in an Environment, and the ones holding write or
signing credentials allow `main` only.

```sh
OWNER=$(cat ~/.config/smores56-agent/owner-token)
GH_TOKEN="$OWNER" gh api -X PUT \
  repos/smores56/homelab/environments/server-image --input - <<'JSON'
{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
GH_TOKEN="$OWNER" gh api -X POST \
  repos/smores56/homelab/environments/server-image/deployment-branch-policies \
  -f name=main -f type=branch
GH_TOKEN="$OWNER" gh api -X PUT \
  repos/smores56/homelab/environments/agent-probe --input - <<'JSON'
{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
GH_TOKEN="$OWNER" gh api -X POST \
  repos/smores56/homelab/environments/agent-probe/deployment-branch-policies \
  -f name=main -f type=branch
for p in main 'smores/*' 'refs/pull/*/merge'; do
  GH_TOKEN="$OWNER" gh api -X POST \
    repos/smores56/homelab/environments/cloudflare-plan/deployment-branch-policies \
    -f name="$p" -f type=branch
done
for e in cloudflare cloudflare-plan server-image; do
  printf '%-16s ' "$e"
  GH_TOKEN="$OWNER" gh api \
    "repos/smores56/homelab/environments/$e/deployment-branch-policies" \
    --jq '[.branch_policies[].name] | join(",")'
done
# expect: cloudflare main / cloudflare-plan main,smores/*,refs/pull/*/merge / server-image main
```

### 2.4 The general agent's machine identity is retired

The general agent, its hosted-model proxy and the `smores56-agent` machine user
were retired. The only GitHub credential on the host is
`agent-github-token.yaml`, the operator's own PAT read by `github-capture.service`
(§3.4); nothing mounts a machine token and no image ships an `sdlc` wrapper.
The operator's `sdlc` is the dotfiles CLI, run from `~/Repos`. Revoke the
machine user's PAT, remove it as a collaborator and delete the account; revoke
the 1Password service account. Remove the old Podman secrets on the host:

```sh
sudo podman secret rm agent-hosted-key agent-machine-github-token \
  agent-1password-service-account agent-ui-general-password 2>/dev/null || true
```

The retired runtime bundles (secrets/apps.json and secrets/agents.json) moved to
the component-scoped Materia SOPS vault. The operator runs the one-time
migration with an explicit identity before the next deploy (§5.28, `docs/secrets.md`);
no boot-plane consumer reads those bundles.

### 2.5 The coding agent's token and the deploy gate

The coding agent commits and pushes directly to `main` with a fine-grained PAT
on the owner's account. The token carries `contents: write` on the repos it
owns and nothing else: no administration, no workflows, no ruleset edit. A
classic PAT is too broad; replace one if it is still in `~/.config/gh/token`.

The gate is a quality and review control, not the `/srv` boundary. It lives
outside the agent-writable repos (a separate private repo and its workflow, or
a GitHub App), so the agent cannot edit the check that judges its push. It
holds the path allowlist and runs as a required check the agent cannot bypass.

The flow:

1. The agent pushes to `main`. Required CI runs; the agent cannot merge past a
   red check.
2. A green `main` whose diff is inside the docs allowlist fast-forwards the
   protected `deploy` ref.
3. Any other green commit opens or updates a `deploy` PR. The owner reviews and
   merges it; the gate then fast-forwards `deploy`.
4. The owner's apply (`git-fetch-all`) and a future Materia source consume
   `origin/deploy`, never `main`.

Set the ruleset so `deploy` cannot be force-pushed or deleted and so the gate's
required check cannot be skipped:

```sh
repo=smores56/dotfiles
gh api -X POST "repos/$repo/rulesets" --input - <<'JSON'
{
  "name": "deploy",
  "target": "branch",
  "enforcement": "active",
  "conditions": {"ref_name": {"include": ["refs/heads/deploy"], "exclude": []}},
  "rules": [
    {"type": "deletion"}, {"type": "non_fast_forward"},
    {"type": "required_status_checks",
     "parameters": {"strict_required_status_checks_policy": true,
                    "required_status_checks": [{"context": "deploy-gate"}]}}
  ]
}
JSON
```

The allowlist starts as documentation only. Anything that deploys code, changes
a unit, a launcher, a secret reader or a checkout path is held for the owner's
`deploy` PR. The current `git-fetch-all` follows `origin/deploy`; a checkout
with no `deploy` ref is left alone rather than falling back to `main`.

Bootstrap the ref before the first apply of this change, or the hourly job has
nothing to follow:

```sh
git -C ~/Repos/github.com/smores56/dotfiles fetch origin
git -C ~/Repos/github.com/smores56/dotfiles push origin origin/main:refs/heads/deploy
```

After that the gate owns `deploy`. The one apply that installs the new
`git-fetch-all` is run by hand from `~/Repos`:

```sh
cd ~/Repos/github.com/smores56/dotfiles
git pull --ff-only
mise dot apply --prune
```

## 3. Secrets and rotation

A container that already mounts a rotated file keeps the old value until it
restarts.

### 3.1 Rotate a Cloudflare-derived secret

The R2 pair is authored only in the Cloudflare bundle, then derived:

```sh
sops secrets/cloudflare.json          # the R2 token pair
infra/scripts/cloudflare-derive.sh
infra/scripts/secrets-operator.sh stage r2-credentials.yaml
infra/scripts/secrets-operator.sh verify
```

### 3.2 Add an output the index does not name

An output the index already names is `edit` and `stage`, nothing else. A new one
is an index line plus its key in a bundle, in one commit.

```sh
python3 infra/scripts/secrets-index.py list | grep notifications     # bundle and consumer
infra/scripts/secrets-operator.sh edit notifications.yaml      # notifications.smortress-deploy
infra/scripts/secrets-operator.sh stage notifications.yaml
infra/scripts/secrets-operator.sh verify                       # policy, index and bundles agree
python3 infra/scripts/secrets-check.py --shadow      # manifest matches the index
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
infra/scripts/secrets-operator.sh edit smores-password-hash.yaml     # smores.password_hash
infra/scripts/secrets-operator.sh stage smores-password-hash.yaml
infra/scripts/secrets-operator.sh verify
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

The Immich database password is a component secret in the Materia vault. Edit it
as the operator, commit the ciphertext, and after the host applies it change the
password in PostgreSQL from the applied Podman secret before restarting the two
consumers:

```sh
# In the operator checkout: edit components.immich.immich-db-password in the vault.
sops --config .sops.yaml apps/materia/secrets/vault.yml
python3 infra/scripts/materia-vault.py check
git add apps/materia/secrets/vault.yml
git commit -m 'chore(secrets): rotate the Immich database password'
git push
```

After the pull request merges and the host has run `materia-update.service`:

```sh
pw=$(sudo podman secret inspect --showsecret --format '{{.Secret}}' materia-immich-db-password)
sudo podman exec -i immich-postgres psql -U immich -d immich \
  -v pw="$pw" -c "ALTER USER immich WITH PASSWORD :'pw'" >/dev/null
unset pw
sudo systemctl restart immich-postgres.service immich-server.service
```

### 3.5 Rotate the assistant's credentials

The OpenCode server reads its password from `service.json`, which
`agent-config.service` rewrites at every boot from the decrypted
`agent-ui-assistant-password` secret. A rotation reaches nothing until the writer
restarts first and the container that reads the value restarts after:

```sh
# In the operator checkout: edit components.agent.agent-ui-assistant-password
# and components.agent.tinyfish-api-key in the vault.
sops --config .sops.yaml apps/materia/secrets/vault.yml
python3 infra/scripts/materia-vault.py check
git add apps/materia/secrets/vault.yml
git commit -m 'chore(agent): rotate the assistant credentials'
git push
```

After the host applies the merged commit, restart the writer before the reader:

```sh
sudo systemctl start materia-update.service
sudo systemctl restart agent-config.service
sudo systemctl restart agent-local.service
sudo systemctl restart tinyfish-proxy.service   # when the rotation is the search key
```

Restarting the assistant is the step that is easy to skip: `service.json` is
read when the server starts, so the old password keeps working until it does.
The password file is 0600 owned by 1000, so the boundary that matters is the
mount and the network, not the login gate.

**The server password sits inside a restorable dataset**, so it is in the backup
snapshots and in R2; it gates only the personal deployment.

### 3.6 Change the SOPS policy

`infra/scripts/sops-policy.py` is canonical in this repository. `infra/scripts/check/sops-drift.sh`
renders `.sops.yaml` from it and runs the keyless policy check, so CI fails when
the committed config or any ciphertext's recipient block drifts. Dotfiles keeps a
byte-identical vendored copy and compares toward this repository in its own test,
so the dependency runs one way: a human checkout may audit the machine, never the
reverse. Change the policy here, copy it to dotfiles, then render and rekey:

```sh
python3 infra/scripts/sops-policy.py render --profile platform >.sops.yaml
infra/scripts/secrets-operator.sh rekey --rotate
infra/scripts/secrets-operator.sh verify
```

## 4. Deploy

### 4.1 Create the fleet check

One check covers the public edge and the tailnet names: `infra/scripts/verify-fleet.sh`
iterates both classes and prints one verdict, and
`.github/workflows/verify-fleet.yml` runs it daily. It reads its ping URL from the
`deploy-notify` Environment; give that environment the `main`-only branch policy
2.3 gives `server-image`. It joins the tailnet as `tag:probe` through a **trust
credential** (Settings › Trust credentials › OIDC), so the job holds no secret:
the credential's claims must accept this repository (subject
`repo:smores56/homelab:environment:deploy-notify`), it carries
`tag:probe`, and its client id and audience are set as environment *variables*:

```sh
gh variable set TS_OIDC_CLIENT_ID --env deploy-notify --repo smores56/homelab
gh variable set TS_OIDC_AUDIENCE --env deploy-notify --repo smores56/homelab
```

A join that fails with "provide either an auth key, OAuth secret and tags, or
federated identity" means those two variables are unset — the job then pages
`smoresnet-fleet` rather than passing quietly. Create the check in the project with a `1 day` period
and a `6 hour` grace, then copy its ping URL in:

```sh
OWNER=$(cat ~/.config/smores56-agent/owner-token)
printf 'smoresnet-fleet: %s\n' '<ping url>' | GH_TOKEN="$OWNER" \
  gh secret set NOTIFICATIONS --env deploy-notify --repo smores56/homelab
```

Run it once so the check has an answer, and read the job's own output: it prints
one `ok`/`FAIL`/`note` line per probe, then one verdict.

```sh
GH_TOKEN="$OWNER" gh workflow run verify-fleet.yml --repo smores56/homelab
GH_TOKEN="$OWNER" gh run watch --repo smores56/homelab
```

The script needs a tailnet node for the names class and DNS plus TLS for the edge
class, so it is also the operator's tool during an outage; `--dry-run` prints the
plan without contacting anything:

```sh
infra/scripts/verify-fleet.sh --dry-run                     # the nine entries and the CAA row
infra/scripts/verify-fleet.sh                               # one verdict
FLEET_CERT_MIN_DAYS=100000 infra/scripts/verify-fleet.sh     # every certificate leg, red
CAA_ZONE=example.com infra/scripts/verify-caa.sh            # a zone with no CAA, a notice
```

`verify-caa.sh` prints a `note` and exits 0 until the zone's `CAA` records exist;
its exit status folds into the fleet verdict.

### 4.2 T5: the owner's first run

One sitting, in this order — step 1 can block everything after it.

1. **Apply the CAA records**: `tofu -chdir=infra/tofu apply -no-color` from a clean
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
   `infra/scripts/verify-fleet.sh` at a host that cannot answer, run
   `gh workflow run verify-fleet.yml --ref <branch>`, and watch the run go
   red and the page arrive. Delete the branch.

### 4.3 Create the deploy plane's check

One dead-man check covers the deploy plane: a clean image update pings it, and
a run of a deploy unit that fails pages it. The URL is the `smortress-deploy:` line of
`notifications` in `secrets/boot.json`, which the decrypt unit writes to
`/run/homelab/secrets/notifications.yaml`, and `deploy-page` reads that key
from there. Give the check a period and grace that outlast
one update window, and seed the secret the way 3.2 seeds any other:

```sh
sops secrets/boot.json                     # notifications: smortress-deploy: <ping url>
infra/scripts/secrets-operator.sh stage notifications.yaml
sudo systemctl restart sops-decrypt.service
sudo grep -q '^smortress-deploy:' /run/homelab/secrets/notifications.yaml && echo seeded
```

The test proves the file is there and non-empty, and nothing in that sequence
prints the URL.

### 4.4 The operator's view of the deploy state

`bootc status` is the image a host runs. The image update journals the
deployment it staged or switched to, and the timers below are the only schedules
that move it.

```sh
sudo bootc status
journalctl -u image-update -b --no-pager -n 50
```

Run repository commands only from the operator checkout under `~/Repos`. The
server keeps no repo tree in `/srv`: the raw root is `root:root 0700`, so every
path in `/srv` needs `sudo`, and the operator's clones are the only working
trees. No `git` service is in the backup set.

### 4.5 The update timers

`image-update.timer` fires at 03:00 America/New_York and starts
`image-update.service`, whose whole `ExecStart` is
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
sudo systemctl start image-update.service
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
  ghcr.io/smores56/homelab/server:latest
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
systemctl list-timers image-update.timer state-snapshot.timer
systemctl status image-update.service state-snapshot.service
journalctl -u image-update.service -u state-snapshot.service -b --no-pager
```

The image update is what restarts: `bootc upgrade --apply` hands the staged
deployment to a userspace restart when it is soft-reboot capable and takes a
full boot when it is not -- that is what bootc's `--apply` is -- so the 03:00
window ends in a fresh userspace either way, and greenboot judges that boot.

A soft reboot keeps `_BOOT_ID`, so the image update unit's `-b` journal line
covers both the run that staged the deployment and the userspace that restarted: read
it with `-b` in that window. Only a full-reboot window puts the run in the
previous boot, where the journal shows it without `-b`.

`TimeoutStartSec=8000` is the net under a wedged registry, not a normal budget. An
update that fails pages: both update units carry `OnFailure=` to the page unit,
which reads `/run/homelab/secrets/notifications.yaml`, so a host whose secret
was never seeded says so in the journal instead of paging nowhere.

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
the image update and the runtime extension are pull-only, so a restored host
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
systemctl list-timers image-update.timer
# NEXT 03:00 for the image update, LAST the last real run
sudo journalctl -u image-update.service --no-pager
# one `bootc upgrade` per image update run, and no `Failed with result 'exit-code'`;
# no `-b`, because a run that restarted is journaled in the boot it left
sudo bootc status
# booted: the deployment the host runs; staged: empty until a window pulls again
sudo grub2-editenv /boot/grub2/grubenv list
# boot_success=1 boot_counter=3 and no `default` line — the counter at rest
```

The image update unit's `-b` output is empty after a 03:00 run that restarted and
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

One plane, declared in `infra/lib/notify/checks.tsv` and gated by
`infra/scripts/check/notify.sh`: every ping goes through `infra/scripts/lib/notify.sh`, and a
check's name is its key in the `notifications` document, its row in that file, and
its name in the account. A pinger that dies fails the pull request instead of
aging red in the dashboard — the failure that left two retired checks and `apps`
red for hours (`#1220`).

| check | period / grace | answered by | pushover |
| --- | --- | --- | --- |
| `smortress-deploy` | 5m / 15m | the image update and `deploy-page` on a failed unit | high |
| `smortress-data` | 15m / 45m | `data-health.timer` probing the pool, LUKS and decrypt units | high |
| `smoresnet-boot` | 1d / 6h | a green boot on the edge, and its failed switch | emergency |
| `smoresnet-fleet` | 1d / 6h | `verify-fleet.yml`, daily at 04:23 | high |

All four checks live in one project (the assert reads that project with one
key), and they are declared with exactly the slugs, periods and graces in the
table above — `infra/scripts/notify-sync.sh --assert` compares them.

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
  gh secret set NOTIFICATIONS --env deploy-notify --repo smores56/homelab
# a READ-ONLY project key: the assert can read every check and change none
GH_TOKEN="$OWNER" gh secret set HEALTHCHECKS_READ_KEY --env deploy-notify \
  --repo smores56/homelab
infra/scripts/notify-sync.sh --assert     # HEALTHCHECKS_API_KEY in the environment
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
the push inside five minutes (§4.3 does exactly that), then start a backup
service whose target mount or source path is unavailable and read the second.

## 5. Applications and agents

### 5.1 Publish the images this repository builds

Third-party applications run from their exact upstream references through the
local Zot cache. The policy accepts each exact repository without a signature,
and nothing is copied or signed for them. Only the five images this repository
builds ride the signed publish path:

```sh
gh workflow run publish-images.yml --repo smores56/homelab
gh run watch --repo smores56/homelab
```

A green run prints each built image's row for `infra/scripts/quadlet-images.sh`.
**Make each GHCR package public and confirm the unauthenticated inspect answers
before the host image that names it is deployed**: a private package is a failed
pull on the first boot.

The Zot cache is the only place an upstream tag is rechecked. Its config is
`apps/materia/components/zot/config.json`, its storage is `/var/lib/cache/zot`, and its
listener is loopback only. It is a cache, not a registry of record: a failed Zot
makes the next pull fall back to the primary registry, and losing the cache costs
a slower pull, never a boot.

**Immich moves to the upstream `release` tag with the direct path**: server and
machine learning follow that tag, and the Postgres row is held at
`17-vectorchord1.5.0` because the extension set is the database format. The live
cutover updates `vector` and `vchord`, upgrades Immich, and keeps the old v3.0.3
tags and the `17-vectorchord0.4.3-pgvector0.8.1` image for rollback until it
passes (5.12).

### 5.2 Deploy a Quadlet change

The application Quadlets are payload rows (SDLC #1286): the image ships none, so
a change is an extension release and the 04:00 timer merges it, or the operator
runs the updater by hand. Nothing here is a `bootc switch`, and the live apply
recreates the units whose files changed. The first landing after this move
merges the extension before the image switches: an image that switched first
would boot with no application Quadlet in either artifact until the extension
landed. The direct-app-images cutover is the exception: the server image carries
the exact-repository policy and `registries.conf`, so it must boot before the
sysext that names upstream references. Publish both from the same commit, switch
the image first, then merge the extension. On the host:

```sh
sudo systemctl start sysext-update.service   # fetch, verify, merge, apply
sudo systemctl start image-update.service    # run the update window now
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
backup snapshot until its first run:

```sh
sudo systemctl start files-backup-ssd.service files-backup-hdd.service files-backup-r2.service
```

The Immich dump is the photos backup service's snapshot hook, so each
`photos-backup-<target>.service` writes a fresh dump before taking its snapshot;
the standalone `immich-dump.timer` still writes one at 21:00. **A failed dump
leaves the previous one in place** and fails the photos backup before its
snapshot, so a red dump unit means the repositories carry a stale database; the
dump is root-only and is in no other copy.

### 5.3 Navidrome's first boot and the one-time path cleanup

Navidrome has been a Materia component since §5.26; this section is the original
first boot and the one-time path cleanup. The publish run above must show
`navidrome` at its digest and green before the reboot that ships the unit, or
the first pull fails under the default-reject policy. The first visit to
`https://navidrome.<tailnet>.ts.net/` shows Navidrome's "Create Admin" screen:
create the one admin user here. `/ping` proves the process is up:

```sh
curl -fsS https://navidrome.<tailnet>.ts.net/ping
```

`state/navidrome` changed the `music` service's path list, so the first backup
after this deploy reads the whole library again and starts a new host/path
family. Run `sudo systemctl start music-backup-{ssd,hdd,r2}.service` once, or
let the daily timers take it; there is no separate freshness verifier to turn
red.

Retire the old path family per §6.1a, which covers every service: `music` is one
of the `services` it walks (`hosts/server/scripts/storage-layout.sh`).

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
  | grep -E 'agent-(config|model|local|egress)\.(service|network)'
```

```sh
sudo systemctl stop agent-local agent-model
sudo systemctl stop agent-local-network.service
sudo podman network rm systemd-agent-local
sudo systemctl start agent-local-network.service agent-model.service agent-local.service
```

```sh
sudo systemctl start zfs-ready@state-agent-local.service nvidia-cdi.service
sudo nvidia-ctk cdi list                                     # nvidia.com/gpu=all
sudo systemctl start agent-config.service
sudo systemctl start tinyfish-proxy.service agent-model.service agent-local.service
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
```

Three containers answer `Up`: the model server, the TinyFish MCP proxy and the
personal assistant. The assistant is an OpenCode server serving its session API
and WebUI from the entrypoint's volume-resident binary; the image bootstrap is
the fallback. The data plane is `smores:smores` and the assistant state is
`assistant:assistant`, both `0750`; the app-owned feeds and media stay
`1000:1000`. A `Permission denied` under `/opt/data` means a restore left the
tree root-owned: `chown -R assistant:assistant` it, never widen the mode.

A template change reaches an already-seeded deployment at the next boot: the
seed installs `opencode.json` and `AGENTS.md` `0444` every time, replacing an
edit to the live copy. `service.json` is refreshed the same way. The
local model authenticates nothing, so the OpenCode login shell is the proof.

The template also fixes the assistant's surface: policies deny every provider
except `local`, every MCP server except `tinyfish`, every
skill, and the browser, rune, subagent and direct-web tools; the built-in
build, plan, general and explore agents are disabled. Policies apply after a
client's session approvals, so the desktop app cannot grant the browser to an
assistant session.

```sh
sudo rm /var/lib/state/agent/local/.config/opencode/opencode.json
sudo systemctl restart agent-config.service agent-local.service
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
```

The personal side must have no egress, checked inside its own namespace: the route
and the failed connection are the proof, not a DNS lookup. `/proc/net/route` rather
than `ip route`, because the agent image ships no iproute2.

```sh
sudo podman exec agent-local python3 -c \
  'import socket; socket.create_connection(("1.1.1.1", 443), 3)' ; echo "exit=$?"
sudo podman exec agent-local python3 -c \
  'import socket; print(socket.create_connection(("agent-model", 8080), 3))'
```

**`agent-local.network` cannot be `Internal=true`**: netavark forwards no published
port on an internal network and firewalld never trusts one, so the container
listens, the unit is green, and the host cannot connect.

### 5.6 Check the agent Serve route

The personal assistant is an OpenCode server in the `agent-local` container:
`svc:assistant` fronts `127.0.0.1:49376`, and `svc:agent` is the coding server
on 49374. The TinyFish MCP proxy on `127.0.0.1:18009` has no route: a tailnet
path would let any device spend the search key. The retired general Services
(`127.0.0.1:18007`) and the hosted proxy on 18003 are gone; `tailscale-serve`
prunes them on its next run.

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://assistant.<tailnet>.ts.net/
cfg=$(umask 077; mktemp)
sudo podman secret inspect --showsecret --format '{{.Secret}}' \
  materia-agent-ui-assistant-password |
  sed 's/^/user = "opencode:/; s/$/"/' >"$cfg"
curl -fsS -K "$cfg" -o /dev/null https://assistant.<tailnet>.ts.net/api/info
rm -f "$cfg"
curl -fsS http://127.0.0.1:18009/healthz
```

The first call answers `200` with the OpenCode login shell; `/api/info` answers
only with the password the seed wrote into `service.json`, and the config file
keeps it out of curl's argv. The last call is the search proxy's health.

The personal assistant searches through a TinyFish MCP tool served by
`tinyfish-proxy`: the assistant names the proxy and never the provider, and the
proxy is the only holder of the key. It joins `agent-egress.network` for its
upstream and `agent-local.network` for the assistant, so the sealed side keeps no
default route. The egress bridge is filtered by `agent-egress`: its
`agent_egress` table drops the tailnet, RFC1918, link-local and loopback
destinations and keeps only the bridge's peers, DNS and public egress.
`sudo nft list table inet agent_egress` reads the live rules. The assistant's
`opencode.json` mounts both MCP sidecars as remote servers with OAuth off, and
the only web path is the proxy's `search` and `fetch_content`. The proof is a
connected catalog entry and a tool call:

```sh
sudo podman logs agent-local --since 5m 2>&1 | grep -iE 'mcp|tinyfish'
sudo podman logs tinyfish-proxy --since 5m 2>&1 | tail -5
```

**The search key is a Materia component secret.** It lives under
`components.agent.tinyfish-api-key` in the runtime vault; a host whose rendered
component predates that secret fails the controller's vault check before any
service changes. Merge the vault entry and the component declaration together,
then run:

```sh
sudo systemctl start materia-update.service
sudo systemctl restart tinyfish-proxy.service
```

### 5.7 Collector sign-ins

Two collectors need a credential this repository cannot invent: the SimpleFIN
access URL, entered in the application's own UI, and the Mozilla account's Sync
session, created once inside a container because its reader has no UI. **The
SimpleFIN access URL embeds the account credentials**: never paste it into a
shell that logs. The mail and calendar collectors hold no session at all: both
read Thundermail with an app password that the `agent` component's Materia
secret mounts deliver, and the one-time procedure that moved their feeds off the
bridge is §5.20.

**Every collector is personal-only**: the personal deployment is the only one,
and no collector runs anywhere else. `uidvalidity changed` or `folders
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
  --network systemd-agent-ffs \
  --env HTTPS_PROXY=http://10.89.73.2:3128 \
  --user 1000:1000 --read-only --cap-drop=all --security-opt no-new-privileges \
  --tmpfs /tmp:rw,size=32m \
  --volume /var/lib/state/agent/local/quarantine/firefox-sync:/sync:z \
  --entrypoint /bin/sh \
  ghcr.io/smores56/homelab/agent-runtime:latest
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
session, which is why the dataset is a restore unit of its own. There is no SOPS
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

The bridge those units used is renamed in this change: the tree ships
`agent-ffs.network` (podman network `systemd-agent-ffs`, policy label `ffs`)
because the only client left is `agent-collect@sync`, which reads the account
with `ffsclient`. A live host still has the old bridge's generated
`systemd-agent-waterfox-network.service` and its `systemd-agent-waterfox`
network, and Podman refuses two bridges on one subnet, so the old one goes
first, after the update and before the new units start:

```sh
sudo systemctl stop agent-collect@sync.service agent-egress-proxy.service
sudo systemctl stop systemd-agent-waterfox-network.service
sudo systemctl reset-failed systemd-agent-waterfox-network.service 2>/dev/null || true
sudo systemctl daemon-reload
sudo podman network ls --format '{{.Name}}' | grep -qx systemd-agent-waterfox \
  && sudo podman network rm systemd-agent-waterfox
sudo systemctl start agent-egress-proxy.service agent-collect@sync.service
```

The proxy restarts because its `Network=` moved: a running container keeps the
bridge it was created on. Its policy label moved too, so the image's document
and the unit's `--source ffs` agree; a document still keyed `waterfox` is a
startup refusal, not a silently empty allowlist.

### 5.8 Verify the assistant's WebUI

The assistant is one process: the OpenCode server serves the session API and the
WebUI from the binary the entrypoint selects. A failed updater candidate leaves
the previous tree or the image bootstrap answering, not a dead unit.

```sh
sudo systemctl start agent-local.service
sudo journalctl -u agent-local.service -n 60 --no-pager
curl -sS -o /dev/null -w '49376 / -> %{http_code}\n' http://127.0.0.1:49376/
sudo podman exec agent-local /bin/sh -c \
  'exec /opt/data/opencode/bin/current/opencode --version 2>/dev/null ||
   exec /opt/opencode/bootstrap/opencode --version'
```

`/` answers `200` with the login shell. The seeded service file is the gate and
must be `0600`:

```sh
sudo stat -c '%u:%g %a' /var/lib/state/agent/local/.config/opencode/service.json
```

From a tailnet device open `https://assistant.<tailnet>.ts.net/` and sign in with
the password in `agent-ui-assistant-password.yaml`.

The egress probe in `infra/scripts/assistant-proof.sh` exits non-zero: the personal
side has no default route.
The workspace is `/opt/data/workspace`, deliberately: it keeps sessions and the
assistant's scratch files out of the trees the collector owns. The data plane is
mounted, not a project folder: `/srv/files` read-only with `todos/` and `notes/`
writable. Never make a Syncthing tree the workspace -- the assistant writes its
own workspace, and a Syncthing folder is the operator's tree.

### 5.9 Fetch the pinned model

The model is in no backup: it is a blob a checksum re-derives. Fetch it once
into the cache root, `tank/cache` at `/var/lib/cache`, which the pool unit and
`zfs-ready@cache.service` must have mounted (the T2 migration creates it; §5.22).

The artifact is `SC117/Qwen4-35B-A3B-abliterated-UD-GGUF`, quant `UD-IQ4_XS`,
two shards. The second shard is shared with the fallback quant, so a fallback
fetch downloads only the first one.

```sh
sudo install -d -m 0750 -o 1000 -g 1000 /var/lib/cache/agent/model
base='https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/resolve/main/UD-IQ4_XS'
name=Qwen4-35B-A3B-abliterated-UD-IQ4_XS
for shard in 00001-of-00002 00002-of-00002; do
  sudo curl -fL --retry 3 --continue-at - \
    -o "/var/lib/cache/agent/model/$name-$shard.gguf.part" \
    "$base/$name-$shard.gguf?download=true"
done
sudo bash -c 'cd /var/lib/cache/agent/model && sha256sum -c -' <<'EOF'
7cfc30e5159a67346061c2084cf4e65f068b2b0ad17c12f255903767acdf317f  Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf.part
419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4  Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00002-of-00002.gguf.part
EOF
for shard in 00001-of-00002 00002-of-00002; do
  sudo mv "/var/lib/cache/agent/model/$name-$shard.gguf.part" \
          "/var/lib/cache/agent/model/$name-$shard.gguf"
done
sudo chown 1000:1000 /var/lib/cache/agent/model/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-*.gguf
```

The sizes and checksums are the pin (`20516282464` and `11520258240` bytes).
**The first shard's name must be exactly this**:
`apps/materia/components/agent/agent-model.container` starts the server with
`-m /models/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf`, and
llama.cpp finds the second shard by the `-0000N-of-0000M` suffix.

Measure the primary shape before the cutover, with both the assistant and the
model server stopped so the card is free. The server build registers
`--fit-print` only for the `fit-params` example, not for `llama-server`; if the
image ships `llama-fit-params`, run that with `--fit-print on` for the estimate.
Otherwise load the fixed shape once and read the server's own log and the card:

```sh
sudo systemctl stop agent-local.service agent-model.service
sudo podman run -d --rm --name qwen4-fit --device nvidia.com/gpu=all \
  --security-opt label=type:nvidia_container_t \
  --volume /var/lib/cache/agent/model:/models:ro,z \
  ghcr.io/ggml-org/llama.cpp:server-cuda \
  --host 127.0.0.1 --port 8080 -ngl 99 -c 196608 --parallel 3 --kv-unified -ub 128 \
  -fa on -ctk q8_0 -ctv q8_0 --jinja --alias local-agent \
  --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \
  -m /models/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf
sleep 90
sudo podman logs qwen4-fit 2>&1 |
  grep -E 'initializing, n_slots|compute buffer|KV self size|load time'
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
sudo podman stop qwen4-fit
```

**Measured on 2026-12-11**: `n_slots = 3`, `n_ctx_slot = 196608`,
`kv_unified = true`, 22,168 MiB resident on the card, 2,408 MiB (2.35 GiB)
headroom. That is the shipped shape. The assistant config names that full slot
(`limit.context: 196608`) and compacts at 85% (`buffer: "15%"`, 167,117 tokens),
with background compaction off: the pool cannot hold a main session and a
background summary at once, so the summary runs synchronously when due. A
llama.cpp context collision is not recoverable in OpenCode 2.5.1 (it arrives as
an HTTP 500, not a classified overflow), so this headroom is the protection.
The pool fits one large request at a time; a large subagent concurrent with a
near-ceiling session is the remaining way to overflow it. Keep it while
`24576 - used_memory` is at least ~1.9 GiB. If a change loses that
headroom, drop to the measured 131,072
pool (21,176 MiB, 3.32 GiB headroom) before reaching for UD-Q3_K_XL. Only if
even the 131,072 pool fails: fetch the fallback first shard, copy the shared
second shard to the fallback name, and switch to `UD-Q3_K_XL` with
`-c 196608 --parallel 3` (three 64k slices, no unified):

```sh
base='https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/resolve/main/UD-Q3_K_XL'
name=Qwen4-35B-A3B-abliterated-UD-Q3_K_XL
sudo curl -fL --retry 3 --continue-at - \
  -o "/var/lib/cache/agent/model/$name-00001-of-00002.gguf.part" \
  "$base/$name-00001-of-00002.gguf?download=true"
echo '4abe69b9844d2e5ec4f1eb91af014cf32d789277d19cc67126c8b149ce5bc9e7  /var/lib/cache/agent/model/Qwen4-35B-A3B-abliterated-UD-Q3_K_XL-00001-of-00002.gguf.part' \
  | sudo sha256sum -c -
sudo mv "/var/lib/cache/agent/model/$name-00001-of-00002.gguf.part" \
        "/var/lib/cache/agent/model/$name-00001-of-00002.gguf"
sudo cp "/var/lib/cache/agent/model/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00002-of-00002.gguf" \
        "/var/lib/cache/agent/model/$name-00002-of-00002.gguf"
sudo chown 1000:1000 "/var/lib/cache/agent/model/$name-"*.gguf
```

Record the printed compute buffer, the `nvidia-smi --query-compute-apps` figure
and the load time in the unit comment and the design's validation. `mmproj-BF16.gguf`
(`db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e`) is the vision
projector and is **not** enabled in this cut: it would take the headroom the
utility slots need.

Only after the new model answers, remove the retired Inkling file. The model
publishes no host port, so the check runs from the assistant container once it
is up:

```sh
sudo systemctl start agent-model.service agent-local.service
for _ in $(seq 1 30); do
  sudo podman exec agent-local curl -fsS http://agent-model:8080/v1/models >/dev/null 2>&1 && break
  sleep 2
done
sudo podman exec agent-local curl -fsS http://agent-model:8080/v1/models |
  jq -e '.data[0].id == "local-agent"'
sudo rm /var/lib/cache/agent/model/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf
```

### 5.10 Run the agent runtime drill

```sh
infra/scripts/agent-runtime-drill.sh --dry-run mounts        # plan only, unprivileged
sudo systemctl stop agent-collect-finance.timer \
  agent-collect-calendar.timer agent-collect-sync.timer
sudo systemctl stop agent-mail-stream.service syncthing.service
sudo systemctl stop agent-local.service
sudo infra/scripts/agent-runtime-drill.sh mounts
sudo infra/scripts/agent-runtime-drill.sh credentials
sudo infra/scripts/agent-runtime-drill.sh restore agent-local --backend all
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

### 5.11 Reseed the assistant's config

The templates are copied once, so a template change needs the copies removed;
the seed recreates them and refreshes `service.json` in the same pass. Nothing in
the seeded documents is migrated in place.

```sh
sudo rm /var/lib/state/agent/local/.config/opencode/opencode.json \
        /var/lib/state/agent/local/.config/opencode/AGENTS.md
sudo systemctl restart agent-config.service agent-local.service
sudo jq -r .model /var/lib/state/agent/local/.config/opencode/opencode.json
sudo journalctl -u agent-config.service -n 20 --no-pager
```

The printed model must be `local/local-agent`; a missing `service.json` means the
seed did not run and every login will be refused.

**Retirement note.** The nanobot image, the old `config.json`, `.nanobot` home,
workspace, sessions and caches are gone; the old state lived in
`/var/lib/state/agent/local`. `watch/`, `quarantine/` and `index/` stayed because
the collectors own them, including the Firefox Sync session and the hledger
account mapping. The old WebUI secret `agent-ui-personal-password.yaml` was
replaced by `agent-ui-assistant-password.yaml`; backup snapshots that still carry
the old value age out under retention.

### 5.12 Roll back an app update

Every application image floats (SDLC #1282): a third-party Quadlet names its
exact upstream reference through the local Zot cache, a built Quadlet names
`ghcr.io/smores56/homelab/<name>:latest`, and `AutoUpdate=registry` re-resolves
the tag. The nightly `state-snapshot.timer` is the restore point: at 02:30
America/New_York it takes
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

# Start the recorded digest, not the moved tag: the Quadlet's reference now
# names the image that failed.
sudo podman run -d --name immich-server-prev \
  ghcr.io/immich-app/immich-server@<recorded-digest>
```

`zfs rollback -r` destroys the intermediate pre-update snapshots on those
datasets, so a second rollback needs the next night's snapshot. The snapshot the
run took is held: `zfs destroy` refuses it until `zfs release autoupdate
tank/state@preupdate-<date>` frees it, which is what stops a hand-run prune from
taking the restore point out from under a rollback. `state-snapshot.sh` only ever
releases its own tag on snapshots older than the three it keeps.

A rollback that works is then a fix, not a state to live in: correct the row in
`infra/scripts/quadlet-images.sh`. A built row needs `publish-images.yml`; a
third-party row moves on the next pull through Zot. If the image must stay where
it is, put the version in the row beside the reason -- that is what a hold is
for:

```sh
# infra/scripts/quadlet-images.sh
# The extension set is the database format: vchord 1.5.0 is what the current
# Immich release requires, and an older image cannot read its data.
'immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord1.5.0'
```

The Quadlet never changes: its row's tag is what the next pull resolves through
Zot, and a built image's `:latest` is what the publish workflow moves. A hold in
the row stops `AutoUpdate=registry` from moving that unit until the row changes.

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
sudo systemctl stop image-update.timer
```

Take a rollback point and stop the application:

```sh
sudo systemctl start photos-backup-ssd.service photos-backup-hdd.service \
  photos-backup-r2.service   # wait for each service to finish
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
sudo systemctl start image-update.timer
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

### 5.16 Stage the sysext verity key

`publish-sysext.yml` signs with `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` in
the `server-image` environment. Generate the pair once, stage both, and keep the
private half in the recovery kit:

```sh
openssl req -x509 -newkey rsa:4096 -keyout sysext-key.pem -out sysext-cert.pem \
  -days 3650 -nodes -subj '/CN=homelab sysext'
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
`infra/lib/sysext/README.md`; §5.16 staged the key, and §4.6/§4.10 remain the boot
verdict and its drill. What follows is the plane's own operator surface.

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
their template, the backup services, the tailnet Serve reconciler, the Immich dump,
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
no longer ships these names — `infra/lib/sysext/prune-image.sh` took them out — so a
merged path with an `active` state can only have come from the extension:

```sh
systemctl --user show -p FragmentPath zellij-main.timer
systemctl --user is-active zellij-main.timer
journalctl --user -u zellij-main.timer -n 20 --no-pager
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
   in that list) or the extension does (a row here). `infra/lib/sysext/check-boundary.sh`
   and `infra/scripts/check/publish-scope.sh` refuse a unit in both files and a unit in
   neither, so a unit added to `units/systemd` and left unclassified, or a moved
   unit whose old line stays, fails the gate.
3. Take the name out of `hosts/server/Containerfile`: the whole-directory copies
   are pruned by `infra/lib/sysext/prune-image.sh` from the same table, but a name the
   Containerfile still mentions is refused by `infra/lib/sysext/check-boundary.sh`, and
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
   `infra/scripts/check/publish-scope.sh`. The manifest row is the routing statement;
   there is no second routing list to edit.

A unit that leaves the tree -- a rename, a deleted collector -- is not finished
by deleting its file: its `/etc/systemd/system` link outlives the unit, and the
image's enable list is additive, so nothing else removes it. Add the old name to
`hosts/server/sysext/retire.list` — one name, a tab and the date it left, per
line; the list ships inside the extension at
`/usr/share/homelab/sysext-retire.txt`, so a new name lands on the next merge and
not on the next image boot. The next updater run stops, disables and unlinks it
and pages if one refuses, and `infra/lib/sysext/check-boundary.sh` refuses a retired
name the tree still ships. The live check is `systemctl is-enabled <name>`, which
must answer `not-found` after that run.

`bats infra/lib/sysext/tests/sysext-boundary.bats` holds the boundary, and
`hosts/server/check.sh` holds the symlink and the timer's home. Watch the next
run with the three commands at the top.

### 5.18 Move mail and calendar pages into their raw datasets (#1267)

The image ships the split: the collectors write mail pages to `/srv/email` and
calendar pages to `/srv/calendar`, and keep only ledgers in
`/var/lib/state/agent/feeds`. The existing pages must move before the new units start,
or the first pass refuses every ledger whose page file is not in the page tree.

The units are the image's: `Containerfile` copies `hosts/server/units/` and the
quadlets, and no row of `hosts/server/sysext/payload.tsv` names them. So
`image-update.service` is what lands them, and it reboots; a sysext
run updates none of them. Deploy first, then run this before the collectors'
next pass:

```sh
repo=$HOME/Repos/github.com/smores56/homelab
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

**The backup covers the post-swap layout.** The first backup after the swap
wrote verified snapshot `09be84aa` (2026-12-06 03:11:53), and its drill restored
74,671 files (7.381 GiB) into `/email`, `/calendar` and
`/lib/state/agent/feeds`. A restored page hashed identically to its
live copy, and the restored mailbox document read 74,343 objects with `ok=true`
against 74,343 live pages and 93 calendar pages.

**There is no rename back.** The old pages and both ledgers were deleted with the
rest of the leftovers, so the `feeds` snapshots taken for the migration are the
only record of what the old provider served; they age out under retention.

**Nothing is left to clean up.** The bridge's units, secret, images and volume,
the set-aside page trees and ledgers, the quarantine directories, the
`/root/tuta-baseline` restore point and the retired `tmail` key in the old agents
bundle were all removed when the swap completed, and the payload ships neither the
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
`infra/scripts/reboot-report.sh --since <date> --host server --restarts <dump>` with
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
  "ghcr.io/smores56/homelab/server@$digest"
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
cache. Everything in it is rebuilt or re-fetched, never restored: no backup profile
walks `/var/lib/cache`, and the per-service project quotas are what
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

The new image must be published and signed before the window. Hold the machine
update so a deploy does not land between the move and the reboot:

```sh
sudo systemctl stop image-update.timer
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
sudo systemctl start image-update.timer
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
sudo systemctl stop image-update.timer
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
(`sudo bootc status` names the deployment), and the service-based backup units
(SDLC #1380 T5/T6) are deployed. The old per-group driver stages
`<mountpoint>/.zfs/snapshot`, which a merged group no longer has; a backup
between this move and T6 fails that group rather than reading the wrong tree.
Hold the deploy so the image cannot move under the window:

```sh
sudo systemctl stop image-update.timer
```

Stop every writer and reader of the raw tree. The migration script refuses to
run while any of these is active, and the list is the same list:

```sh
sudo systemctl stop \
  immich-server.service immich-machine-learning.service immich-postgres.service \
  immich-valkey.service navidrome.service opdshelf.service pattern.service \
  syncthing.service agent-local.service agent-config.service \
  source-watch.service github-capture.service tailscale-serve.service \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')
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
repo=$HOME/Repos/github.com/smores56/homelab
git -C "$repo" pull --ff-only
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --plan
```

Apply it. The script takes `tank/raw@pre-t4-merge` once, copies from each group's
snapshot, verifies names, types and sizes, and turns the legacy dataset off:

```sh
repo=$HOME/Repos/github.com/smores56/homelab
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --apply
```

Verify the result, then prove it from the host's own tools:

```sh
repo=$HOME/Repos/github.com/smores56/homelab
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --verify
sudo zfs list -H -o name,canmount,mountpoint -r tank/raw | sort
findmnt -T /var/srv -o TARGET,SOURCE,FSTYPE
sudo find /srv/photos -mindepth 1 -maxdepth 1 | head
sudo zfs project -d /srv/github
sudo zfs get -H -p -o value projectquota@7010 tank/raw
```

`findmnt` must name `tank/raw` at `/var/srv`; every legacy dataset must read
`canmount=off`; each group directory must hold its files; and the archive's project quota must be
`53687091200` bytes (50 GiB). A failure here is the stop point: run the rollback
below, re-enable `image-update.timer`, and report the failing command with its
output. Do not delete a legacy dataset to make a check pass.

Start the writers again, in dependency order, and re-enable the deploy:

```sh
sudo systemctl start \
  agent-config.service agent-local.service source-watch.service \
  syncthing.service opdshelf.service pattern.service navidrome.service \
  immich-postgres.service immich-valkey.service immich-machine-learning.service \
  immich-server.service tailscale-serve.service \
  github-capture.timer \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')
sudo systemctl start image-update.timer
sudo systemctl status immich-server.service navidrome.service syncthing.service --no-pager
```

**Rollback.** The legacy datasets still hold the originals. Stop the same writers,
turn them back on, and start the writers again; the copied directories stay in
place, hidden under the remounted trees, because a later forward run resumes from
the same snapshot rather than guessing which copy won:

```sh
sudo systemctl stop image-update.timer
sudo systemctl stop \
  immich-server.service immich-machine-learning.service immich-postgres.service \
  immich-valkey.service navidrome.service opdshelf.service pattern.service \
  syncthing.service agent-local.service agent-config.service \
  source-watch.service github-capture.service tailscale-serve.service \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')
repo=$HOME/Repos/github.com/smores56/homelab
sudo "$repo/hosts/server/scripts/migrate-raw-root.sh" --rollback
findmnt -T /srv/photos -o TARGET,SOURCE,FSTYPE
sudo systemctl start \
  agent-config.service agent-local.service source-watch.service \
  syncthing.service opdshelf.service pattern.service navidrome.service \
  immich-postgres.service immich-valkey.service immich-machine-learning.service \
  immich-server.service tailscale-serve.service \
  github-capture.timer \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')
sudo systemctl start image-update.timer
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
sudo systemctl stop image-update.timer \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')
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
sudo systemctl start image-update.timer \
  $(systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' | awk '{print $1}')
```

### 5.25 Cut over to the OpenCode assistant

The order matters: the secret exists before any unit that reads it, the bootc
image carries the templates and the new seed, the tailnet policy before the Serve
reconciler, and the model files before `agent-model` starts. Run one numbered
step to completion.

1. Author `components.agent.agent-ui-assistant-password` in the runtime vault
   and add the matching `OPENCODE_ASSISTANT_PASSWORD` to the dotfiles cipher.
   Commit both ciphers on their own branches in the same step; both must decrypt
   to the same value (the values are never printed):

   ```sh
   sops --config .sops.yaml apps/materia/secrets/vault.yml
   python3 infra/scripts/materia-vault.py check
   git add apps/materia/secrets/vault.yml
   git commit -m 'feat(agent): add the assistant password to the runtime vault'
   git push
   ```

2. Apply the tailnet policy (`gh workflow run tofu-apply.yml` or `tofu apply`)
   so `svc:agent` exists and `svc:assistant` keeps its grants.

3. Land the server image that carries `opencode.json`, `AGENTS.md` and the new
   seed, publish the assistant image, and merge the sysext with the units, pin
   and Serve script. Then deploy all three:

   ```sh
   sudo bootc upgrade
   sudo podman pull ghcr.io/smores56/homelab/assistant:latest
   sudo podman pull ghcr.io/smores56/homelab/agent-runtime:latest
   sudo systemd-tmpfiles --create /etc/tmpfiles.d/homelab.conf
   ```

   Reboot into the staged bootc image, then restart the seed and the routes:

   ```sh
   sudo systemctl restart sops-decrypt.service agent-config.service
   sudo systemctl restart agent-local.service
   sudo systemctl restart tailscale-serve.service
   ```

   `tailscale-serve` is an active oneshot; the sysext merge does not re-run it.

4. Fetch the Qwen4 shards and measure the primary shape (§5.9), then start the
   model and the assistant:

   ```sh
   sudo systemctl start agent-model.service
   sudo systemctl start agent-local.service
   ```

5. Confirm the assistant answers on 49376 and the model is loaded, then delete
   only the retired children and the old image. **Do not remove the dataset
   root**: `watch/`, `quarantine/`, `index/` and the assistant's
   `.config/opencode/` are live.

   ```sh
   sudo rm -f /var/lib/state/agent/local/config.json
   sudo rm -rf /var/lib/state/agent/local/.nanobot
   sudo podman rmi ghcr.io/smores56/homelab/nanobot:latest
   ```

6. On the laptop and on smortress, pull and apply the dotfiles, then run the
   secret decrypt step so each machine has the assistant client and its own
   password file. The host advertises the Services but is not one of their
   clients, so its own Service names do not resolve; prove those from the
   laptop:

   ```sh
   getent hosts assistant.<tailnet>.ts.net agent.<tailnet>.ts.net
   curl -fsS -o /dev/null -w 'assistant %{http_code}\n' https://assistant.<tailnet>.ts.net/
   curl -fsS -o /dev/null -w 'agent %{http_code}\n' https://agent.<tailnet>.ts.net/
   ! getent hosts opencode.<tailnet>.ts.net
   ```

   Expect two Service VIPs, `200` from both URLs, and no `opencode` name. Then
   run the host and boundary proof on smortress:

   ```sh
   sudo infra/scripts/assistant-proof.sh
   ```

7. Record the human sign-off below: lock/unlock, the data-plane read and write,
   and the phone pairing.

Human sign-off (2026-12-11, Sam Mohr, passed):

- [x] `assistant.<tailnet>.ts.net` opens the assistant and `/api/info` authenticates.
- [x] `agent.<tailnet>.ts.net` opens the coding server; `opencode.<tailnet>` is gone.
- [x] The assistant offers `local/local-agent`; the vault refused a write and `todos` accepted one.
- [x] The laptop's tailnet legs answer 200; `sudo infra/scripts/assistant-proof.sh`
      exits 0 and no nanobot container or image remains.
- [x] The phone paired with `assistant.<tailnet>.ts.net` and the desktop lists both servers.

### 5.21 Apply the OPDShelf state with Materia

OPDShelf is the Pkl/Materia pilot: `apps/materia.pkl` renders `apps/materia`
from `apps/opdshelf/opdshelf.pkl`, and the host reads that generated tree over
Git. The design and
the generated files' contract are in `apps/opdshelf/README.md`; these are the
live steps. The controller is part of the image, so it lands with an ordinary
image update; after that, application and network changes need no bootc or
extension build.

```sh
sudo systemctl status materia-update.timer
# The extension's old network predated NetworkDeleteOnStop and had no NetworkName,
# so its bridge was systemd-opdshelf; the generated network names it opdshelf.
# The first apply removed the old consumer and bridge; the generated files own
# both from then on.
sudo systemctl stop opdshelf.service opdshelf-network.service
sudo podman rm -f opdshelf
sudo podman network rm systemd-opdshelf
# The running image predates the unit's StateDirectory/ConfigurationDirectory;
# create both control directories once. Images with the directives do it.
sudo install -d -m 0700 /var/lib/materia /etc/materia
sudo install -d -m 0755 /etc/containers/systemd
# :stable is Materia v0.8.3, which validates source_subpath before it clones.
# Seed the source cache once; the controller updates this clone on every run.
# Drop this when the pinned image contains the upstream subpath fix.
sudo git clone --branch main https://github.com/smores56/homelab /var/lib/materia/source
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager
sudo systemctl status opdshelf.service opdshelf-network.service
```

Materia installs `/etc/containers/systemd/opdshelf/`. The extension's static
`opdshelf.container` and `opdshelf.network` and their payload rows are retired,
so the component is the only source; removing it cannot re-expose the old unit.

Prove a network recreate on a scratch bridge before touching the real one:

```sh
sudo install -d /run/containers/systemd
sudo tee /run/containers/systemd/materia-scratch.network >/dev/null <<'EOF'
[Unit]
Description=Scratch network recreate proof

[Network]
NetworkName=materia-scratch
NetworkDeleteOnStop=true
Options=mtu=1400
EOF
sudo systemctl daemon-reload
sudo systemctl start materia-scratch-network.service
sudo podman network inspect materia-scratch --format '{{.Options.mtu}}'   # 1400
sudo systemctl stop materia-scratch-network.service
sudo podman network exists materia-scratch                               # must fail
sudo rm /run/containers/systemd/materia-scratch.network
sudo systemctl daemon-reload
```

Change `networkMtu` in `apps/opdshelf/opdshelf.pkl`, run
`mise run materia-render`, commit `apps/materia` with the Pkl, merge, then:

```sh
sudo systemctl start materia-update.service
sudo podman network inspect opdshelf --format '{{.Options.mtu}}'
sudo podman inspect opdshelf --format '{{.State.StartedAt}}'
sudo systemctl is-active immich-server.service navidrome.service          # unrelated
```

The proof is the inspected MTU, the container's new `StartedAt`, and the
unrelated services still active. A successful `materia update` alone is not.

Rollback is the service check in the unit (`MATERIA_ROLLBACK__KIND=service`):
a changed service that enters `failed`, or a final state that differs from the
plan, checks out the previous revision from `/var/lib/materia/source` and
re-applies it. For a bad commit that still reports healthy, revert it in Git,
merge, and start the unit again. Do not delete `/var/lib/materia/source`; it
holds the revision rollback returns to.

### 5.22 Prepare the Beszel host plane

Beszel is the next Materia component. The hub needs the exact-repository policy
and the Zot prefixes that ship in the server image, and the agent needs the
cache and socket directories that ship in the image's tmpfiles and its state
row in the storage table. This is the boot-plane landing; the hub and agent
components are the next subsections.

Wait for the host-plane pull request to be green and for
`publish-server-image` and `publish-server-sysext` to finish, then:

```sh
sudo systemctl start sysext-update.service
sudo systemctl start image-update.service
sudo systemctl reboot
```

After the reboot:

```sh
jq -e '.transports.docker["docker.io/henrygd/beszel"][0].type == "insecureAcceptAnything"' \
  /etc/containers/policy.json
jq -e '.transports.docker["docker.io/henrygd/beszel-agent"][0].type == "insecureAcceptAnything"' \
  /etc/containers/policy.json
test -d /var/lib/state/beszel && echo state-dir
test -d /var/lib/cache/beszel-agent && test -d /var/lib/cache/beszel-socket && echo cache-dirs
sudo systemctl start tailscale-serve.service
tailscale serve status | grep dashboard
```

The `svc:dashboard` route points at `http://127.0.0.1:8090`; it answers only
after the hub component lands. The policy and the directories are the boot
proof.

### 5.23 Deploy the Beszel hub

The hub is the first Beszel component in `apps/materia.pkl`. It publishes only
`127.0.0.1:8090`; `svc:dashboard` fronts it. The host plane is §5.22, and its
reboot must already have happened.

After the hub component pull request is green:

```sh
sudo podman pull docker.io/henrygd/beszel:latest
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
systemctl status beszel.service beszel-network.service --no-pager

curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8090
sudo ss -ltnp | grep ':8090'
sudo podman port beszel
sudo stat -c '%U:%G %a %n' /var/lib/state/beszel   # root:root 750
tailscale serve status | grep dashboard
```

The hub runs as root with every capability dropped, so its state directory is
`root:root 0750`; `stat` shows that. A uid-1000 directory makes PocketBase's
SQLite open fail (`unable to open database file (14)`) and leaves the unit in
`start-limit-hit` after the restart burst.

The first boot is interactive:

1. Open `https://dashboard.stonecat-jazz.ts.net` and create the admin account.
2. Add System: name `smortress`, Host/IP `/beszel_socket/beszel.sock`.
3. Copy the public key shown there. Create a token at `/settings/tokens`
   (name it `smortress`). Neither value goes into Git or chat.
4. Leave the system pending until the agent's secret plane lands (§5.24).

The hub's PocketBase data is `/var/lib/state/beszel`, in the `beszel` restore
unit. The generated `beszel-{ssd,hdd,r2}` profiles are staged, not started; the
agent's cache and socket paths are not in them.

The hub answers on loopback only. `ss` and `podman port` must show
`127.0.0.1:8090`, and `tailscale serve status` must name `svc:dashboard`.

### 5.24 Add the Beszel agent's secrets

The agent's public key and token are generated by the hub, not by this
repository. The operator adds them under `components.beszel` in the Materia
runtime vault in the agent pull request; the values never enter Git except as
SOPS ciphertext.

In the operator checkout, before the agent pull request merges:

```sh
# Edit components.beszel.beszel-agent-key and beszel-agent-token in the vault.
sops --config .sops.yaml apps/materia/secrets/vault.yml
python3 infra/scripts/materia-vault.py check
git add apps/materia/secrets/vault.yml
git commit -m "feat(beszel): add the agent key and token"
git push
```

After the pull request is green and `publish-server-image` and
`publish-server-sysext` have finished, on the host:

```sh
sudo systemctl start sysext-update.service
sudo systemctl start image-update.service
sudo systemctl reboot
```

After the reboot, apply the component state so Materia installs the two Podman
secrets from the vault and starts the agent:

```sh
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -60
sudo podman secret ls | grep beszel
sudo systemctl status beszel-agent.service --no-pager
sudo journalctl -u beszel-agent.service -b --no-pager | tail -60
```

The dashboard's smortress system should turn green. The agent's `LISTEN` is the
shared unix socket, not a TCP port; the hub reaches it through
`/var/lib/cache/beszel-socket`.

The agent runs as `container_runtime_t` because it reads the rootful Podman
socket, and at MCS `s0` so the hub's categories dominate the socket. The
image's `homelab.cil` carries the one `container_t -> container_runtime_t`
`connectto` allow. A hub log line `dial unix /beszel_socket/beszel.sock:
connect: permission denied` means the booted image predates that rule; check
`ausearch -m avc -ts recent` and boot the image that carries it.

### 5.25 Enable the Beszel agent

After §5.24's manual start is green and the dashboard shows the smortress system
connected, merge the component manifest change (the `[Install]` section and the
`beszel-agent.service` row). Then:

```sh
sudo systemctl start materia-update.service
systemctl is-active beszel beszel-agent
sudo journalctl -u beszel-agent.service -b --no-pager | tail -60
```

Prove the metrics and the boundaries:

```sh
sudo podman exec beszel-agent zpool list
sudo podman exec beszel-agent smartctl --scan
sudo podman exec beszel-agent smartctl -H /dev/nvme0
sudo ls -l /var/lib/cache/beszel-socket/beszel.sock
sudo ss -ltnp | grep ':8090'          # only 127.0.0.1
sudo ss -ltnp | grep ':45876'         # no listener: the agent is on a unix socket
sudo podman port beszel beszel-agent  # only 127.0.0.1:8090
( source hosts/server/scripts/storage-layout.sh; service_paths_for beszel )  # /state/beszel
( source hosts/server/scripts/storage-layout.sh; path_backed_up /var/lib/cache/beszel-agent; echo "exit $?" )  # 1
```

The dashboard shows the ZFS pools, the NVMe SMART data, and the container
stats. The agent also mounts the host's system D-Bus socket with
`SERVICE_PATTERNS=*.service` and `/var/lib/restic/ssd/nativelink` at
`/extra-filesystems/nativelink`, so it reports systemd unit health --
including `nativelink-cas.service`, `nativelink-scheduler.service` and
`nativelink-worker.service` -- and NativeLink's cache filesystem usage and I/O
on the Samsung 970 SSD. The live
dashboard proof is in task:operator-runtime-validation.

### 5.26 Apply Navidrome as a Materia component

Navidrome is the last stateless application off the extension's static
Quadlets. Its model is `apps/navidrome/navidrome.pkl`; the generated repository
now assigns `opdshelf`, `beszel`, and `navidrome` to smortress. The image and
the backup plane are unchanged: the `music` unit still snapshots `/raw/music`
and `/state/navidrome`, and `AutoUpdate=registry` still moves the upstream tag.
The OPDShelf static rows retire in the same change, so no payload copy can
re-expose an app whose component is removed.

The old static network set no `NetworkName`, so its bridge is `systemd-navidrome`;
the component names its bridge `navidrome`. Stop the old consumer and remove the
old bridge once, then let Materia install and start the component:

```sh
sudo systemctl stop navidrome.service navidrome-network.service
sudo podman rm -f navidrome
if sudo podman network exists systemd-navidrome; then
  sudo podman network rm systemd-navidrome
fi
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
systemctl status navidrome.service navidrome-network.service --no-pager
```

Apply the image and sysext that carry the retirement (`publish-server-image` and
`publish-server-sysext` on the merge commit) before the pruning proof, so the
old `/usr/share/containers/systemd/navidrome.*` copies are gone as well.

Prove the app and the unrelated apps:

```sh
sudo podman port navidrome                    # 127.0.0.1:4533
sudo podman network inspect navidrome --format '{{.Name}} {{.Options}}'
curl -fsS https://navidrome.<tailnet>.ts.net/ping
systemctl is-active opdshelf.service beszel.service immich-server.service
```

`/ping` must answer and the OPDS catalog, dashboard, and Immich must still be
active. The state and backup paths are unchanged, so no new dump or backup is
needed.

To prove native pruning, remove the Navidrome import and
`navidrome.catalog.component()` from `apps/materia.pkl`, run
`mise run materia-render`, commit and merge, then:

```sh
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
test ! -e /etc/containers/systemd/navidrome/navidrome.container
test ! -e /var/lib/materia/components/navidrome/profiles.toml
! systemctl is-active --quiet navidrome.service
! sudo podman container exists navidrome
systemctl is-active opdshelf.service beszel.service immich-server.service
```

Materia stops the services and removes the files it installed; the state dataset
stays for a restore, and the other applications are untouched. Restore the
component and re-apply to finish.

### 5.27 Retire the Syncthing and Immich static units

The config-only releases put both components beside the static payload. This
build removes the static Syncthing container, host-check and GUI proxy units,
the Immich network and the four Immich containers. The Immich dump script,
service and timer stay host-owned; `agent-media` remains a second consumer of
`immich.network`.

Apply the image and sysext that carry the retirement (`publish-server-image` and
`publish-server-sysext` on the merge commit). The boot removes the payload
copies; the next `materia-update.service` run installs the component copies at
`/etc/containers/systemd/{syncthing,immich}/`.

The running image created an enablement link for the retired payload proxy with
tmpfiles; an upgrade does not remove it. Drop it and let Materia enable the
component copy:

```sh
sudo rm -f /etc/systemd/system/multi-user.target.wants/syncthing-gui-proxy.service
sudo systemctl daemon-reload
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -40
```

Prove the component is the only source:

```sh
test ! -e /usr/share/containers/systemd/syncthing.container
test ! -e /usr/share/containers/systemd/syncthing-hostcheck.container
test ! -e /usr/lib/systemd/system/syncthing-gui-proxy.service
test ! -e /usr/share/containers/systemd/immich-server.container
test ! -e /usr/share/containers/systemd/immich.network
ls /etc/containers/systemd/syncthing/ /etc/containers/systemd/immich/
systemctl is-enabled syncthing-gui-proxy.service
systemctl is-active syncthing.service syncthing-hostcheck.service \
  syncthing-gui-proxy.service immich-server.service immich-postgres.service \
  immich-valkey.service immich-machine-learning.service agent-media.service
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:2283/api/server/ping
```

The proxy must be `enabled`, the seven services active and ping `200`.

### 5.27a Prove the raw groups after the staging fix

The backup profiles snapshot the lifecycle roots, so a raw child dataset is
inside the snapshot. Run the photos backup services and prove a raw group is in
the snapshot:

```sh
sudo systemctl start photos-backup-ssd.service photos-backup-hdd.service
sudo journalctl -u photos-backup-ssd.service -b --no-pager | tail -60
```

The profiles bracket each run with a `tank/raw@resticprofile-photos-<target>`
snapshot. Restore the latest verified `photos` snapshot and count the library:

```sh
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  restore latest --host smortress --tag unit:photos,verified \
  --target /var/lib/restic/ssd/drill/photos
sudo find /var/lib/restic/ssd/drill/photos/raw/photos -type f | wc -l
sudo du -sh /var/lib/restic/ssd/drill/photos/raw/photos
```

The count must be nonzero and close to `/srv/photos`; an empty tree means the
build did not carry the staging fix. Then compare one file byte-for-byte,
restore the dump with `pg_restore` into a scratch database, and remove the
drill tree.

### 5.28 Runtime secrets vault and shared-network recovery

#### Migrate the runtime secrets into the component vault

Runtime application and agent secrets left the boot bundle with the agent-plane
migration. Run this once as the operator, from a checkout or history that still
has the retired bundles, before the first deploy of the new component state:

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
python3 infra/scripts/materia-vault.py migrate --rev <commit-with-retired-bundles>
python3 infra/scripts/materia-vault.py check
git add apps/materia/secrets/vault.yml
git commit -m 'chore(secrets): migrate runtime secrets to the Materia vault'
```

`migrate` decrypts in a private temporary directory, writes the vault encrypted
to the canonical recipients, and verifies the round-trip without printing a
value. Never paste a secret value into chat, a unit file or a command line.
After the ciphertext merges, apply it and prove the component Podman secrets:

```sh
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -60
sudo podman secret ls | grep '^materia-'
```

#### Recovery matrix for the shared networks

The shared networks use `NetworkDeleteOnStop=true`: stopping a network's
generated unit deletes its bridge, and a failed or interrupted apply can leave
the bridge absent. Every consumer is listed in its component manifest's
`RestartedBy`, so a Materia apply recreates the network and restarts only those
consumers:

| Network file | Generated unit | Bridge | Expected dependent restarts |
| --- | --- | --- | --- |
| `agent-local.network` | `agent-local-network.service` | `systemd-agent-local` | `agent-local`, `agent-model`, `tinyfish-proxy` |
| `agent-egress.network` | `agent-egress-network.service` | `systemd-agent-egress` | `tinyfish-proxy` |
| `agent-collect.network` | `agent-collect-network.service` | `systemd-agent-collect` | `agent-egress-proxy`, `agent-media`, `agent-collect-calendar`, `agent-collect-finance`, `agent-mail-stream` |
| `agent-ffs.network` | `agent-ffs-network.service` | `systemd-agent-ffs` | `agent-egress-proxy`, `agent-collect-sync`, `agent-collect-calendar` |
| `immich.network` | `immich-network.service` | `systemd-immich` | `immich-postgres`, `immich-valkey`, `immich-machine-learning`, `immich-server` and lazy `agent-media` |

#### Recover a missing shared network

Audit every attachment first, including stopped containers and foreign
containers another owner started. Start the network unit before its consumers,
and do not touch services outside the matrix row. The variables shown are for
`agent-local`; replace them with the row of the network being recovered.

<!-- network-recovery:missing -->
```sh
net=systemd-agent-local
unit=agent-local-network.service
consumers="agent-local.service agent-model.service tinyfish-proxy.service"
sudo systemctl start "$unit"
sudo systemctl start $consumers
sudo podman network inspect "$net" --format '{{.Name}} {{.Options}} {{.Subnets}}'
```

#### Clear a refused network removal

`podman network rm` refuses while any container is attached, including a
stopped container or a foreign container that does not belong to this component.
Stop the expected Materia consumers, inspect every attachment by name and
status, remove only the expected consumer containers, and disconnect an unknown
or stopped foreign container only after its owner has stopped it; never remove a
foreign container. Then remove the stale bridge and start the network and its
expected consumers again. The egress policy is applied by the egress network
unit's own `ExecStartPost`.

<!-- network-recovery:blocked -->
```sh
net=systemd-agent-local
unit=agent-local-network.service
consumers="agent-local.service agent-model.service tinyfish-proxy.service"
containers="agent-local agent-model tinyfish-proxy"
foreign=foreign-db   # replace with the actual foreign container name
sudo systemctl stop $consumers
sudo podman ps -a --filter "network=$net" --format '{{.Names}}\t{{.Status}}'
sudo podman rm -f $containers 2>/dev/null || true
sudo podman network disconnect "$net" "$foreign" 2>/dev/null || true
if sudo podman network exists "$net"; then
  sudo podman network rm "$net"
fi
sudo systemctl start "$unit"
sudo systemctl start $consumers
```

Verify the recovered bridge, its options and the restarted consumers; no
unrelated application or network changes:

```sh
sudo podman network inspect "$net" --format '{{.Name}} {{.Options}} {{.Subnets}}'
sudo podman ps --format '{{.Names}} {{.Status}}'
systemctl is-active "$unit" $consumers
```

### 5.29 Deploy NativeLink CAS, scheduler and worker

The NativeLink component state is `apps/nativelink/nativelink.pkl`; the
generated repository assigns `nativelink` to smortress and runs
`nativelink-cas`, `nativelink-scheduler` and `nativelink-worker` on the
`nativelink` network. The CAS and Action Cache data and the worker's 50 GiB
scratch live on the Samsung 970 ext4 SSD at `/var/lib/restic/ssd/nativelink`, a
sibling of the Restic repository subtree at `/var/lib/restic/ssd/restic`.
tmpfiles creates the root-owned cache and worker directories; the CAS and
worker units require `var-lib-restic-ssd.mount`, no Restic profile names the
cache, and the scheduler has no writable volume. CAS keeps an internal plain
client listener on 50051 for the scheduler's gRPC stores. The PR and main mTLS
listeners are published on loopback only (`127.0.0.1:50053` and `50054` on CAS,
`127.0.0.1:50055` and `50056` on the scheduler) for the raw TCP Tailscale
Services the public edge reads. The scheduler's private worker API, admin and
health listeners stay on port 50061 and the worker's private health listener
stays on port 50062; both stay on the component network and are never
published. The worker container is bounded to 4 CPUs and 8 GiB RAM, runs one
action at a time with `use_namespaces` and `use_mount_namespace` (hence
`PodmanArgs=--privileged` on Podman), and mounts only its scratch directory and the
read-only `worker.json5` -- no step-ca state, Podman socket, host secret or
other sensitive path. Remote execution is enabled for same-repository account
PRs and direct main pushes through the public `builder.sammohr.dev` endpoint and
step-ca CAs in §5.30; forks and other events stay local.

Apply the component and confirm the units:

```sh
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
systemctl status nativelink-network.service nativelink-cas.service \
  nativelink-scheduler.service nativelink-worker.service --no-pager
systemctl is-active nativelink-network.service nativelink-cas.service \
  nativelink-scheduler.service nativelink-worker.service
sudo journalctl -u nativelink-cas.service -u nativelink-scheduler.service \
  -u nativelink-worker.service -b --no-pager | tail -60
```

Prove the storage, network and private listeners:

```sh
systemctl is-active var-lib-restic-ssd.mount
findmnt -no FSTYPE,OPTIONS /var/lib/restic/ssd
sudo stat -c '%U:%G %a %n' /var/lib/restic/ssd/nativelink \
  /var/lib/restic/ssd/nativelink/cas /var/lib/restic/ssd/nativelink/ac \
  /var/lib/restic/ssd/nativelink/worker
sudo podman network inspect nativelink --format '{{.Name}} {{.Options}}'
sudo podman ps --filter name=nativelink --format '{{.Names}}\t{{.Status}}'
sudo podman port nativelink-cas nativelink-scheduler  # 127.0.0.1:50053-50056 only
test -z "$(sudo podman port nativelink-worker)"      # worker publishes nothing
sudo podman inspect nativelink-worker --format '{{.HostConfig.Privileged}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Memory}} {{.HostConfig.NanoCpus}}'  # true true 8589934592 4000000000
sudo podman inspect nativelink-worker --format '{{range .Mounts}}{{.Source}}:{{.Destination}} {{end}}'  # scratch and worker.json5 only
sudo ss -ltnp | grep -E ':(50053|50054|50055|50056)\b'
sudo ss -ltnp | grep -E ':(50051|50052|50061|50062)\b' || echo no-private-host-listener
test ! -e /var/lib/materia/components/nativelink/profiles.toml
( source hosts/server/scripts/storage-layout.sh; path_backed_up /var/lib/restic/ssd/nativelink; echo "exit $?" )  # 1
```

The cache directories are `root:root 0750` on the ext4 SSD; the CAS store is
bounded to 50 GiB and the Action Cache to 5 GiB, and the worker scratch is
bounded to 50 GiB beside them. The Beszel agent reports the three NativeLink
services (`nativelink-cas.service`, `nativelink-scheduler.service` and
`nativelink-worker.service`) over systemd and the cache filesystem as
`/extra-filesystems/nativelink`. Live warm hit, cold-cache local fallback,
worker execution, stress limits, sensitive-path isolation and dashboard proofs,
and the public builder's OIDC/mTLS/build and reachability proofs, are in
task:operator-runtime-validation; worker, admin and health APIs stay private
and are never routed through `builder.sammohr.dev`.

If the `nativelink` bridge is missing, follow the shared-network recovery
procedure above with `unit=nativelink-network.service` and
`consumers="nativelink-cas.service nativelink-scheduler.service nativelink-worker.service"`;
the bridge name is `nativelink`.

### 5.30 Deploy the public builder and step-ca

`builder.sammohr.dev` is the public gRPC endpoint in front of NativeLink and the
two stateless step-ca APIs. The declarative state is `apps/builder/builder.pkl`
for the CAs and their claim templates, `apps/nativelink/nativelink.pkl` for the
PR/main mTLS listeners, `apps/gateway/Caddyfile` for the public edge block,
`apps/host-jobs/host-jobs.pkl` and `infra/tofu/tailscale.tf` for the six raw TCP
Services, and `infra/scripts/edge-bootstrap.sh` for the eight Service upstreams
Caddy substitutes. `apps/render.sh` writes the component files under
`apps/materia/components/builder/` and updates the NativeLink, host-jobs and
gateway components.

The two step-ca instances are stateless: each is initialized with
`step ca init --no-db`, its committed configuration has no `db` stanza, every
client certificate lasts one hour (`minTLSCertDuration`,
`defaultTLSCertDuration` and `maxTLSCertDuration` are `1h`, with
`disableRenewal: true`), and each has an OIDC provisioner pointed at
`https://token.actions.githubusercontent.com/.well-known/openid-configuration`.
The PR audience is `nativelink-pr` (port 9001, template `nativelink-pr.tpl`) and
the main audience is `nativelink-main` (port 9002, template
`nativelink-main.tpl`). Both templates require `repository_id` `1453945519` and
check `event_name` and `ref`: PR requires `event_name` `pull_request` with a
`^refs/pull/[0-9]+/merge$` ref, while main requires `event_name` `push` and
`ref` `refs/heads/main`. The PR and main roots and intermediates are separate
files under `/var/lib/step-ca/pr` and `/var/lib/step-ca/main`; no listener trusts
the other tier's root. The public name uses the normal ACME public certificate
for `builder.sammohr.dev`, verifies a client certificate with `verify_if_given`
against the two roots, exposes `/ca/pr/*` and `/ca/main/*` without a client
certificate, selects PR or main gRPC handlers by the verified client issuer,
and re-originates mTLS to the matching NativeLink listener with that tier's
bridge certificate. `Execution`, `Capabilities` and
`/google.longrunning.Operations/` route to the tier's scheduler execution
listener, while CAS, Action Cache and ByteStream route to its cache listener.
The scheduler's worker API, admin and health APIs on port 50061 and the worker's
health API on port 50062 stay private, are never published, and are never
proxied on `builder.sammohr.dev`.

#### Prepare the builder CAs on smortress

The CA keys, passwords, serving certificates, bridge certificates, CRL and
optional static fallback certificates are host-only operator state under
`/var/lib/step-ca/{pr,main}`. They are not in git, not in SOPS, not in the
Materia vault, and **Vault is not used**. The Mode 0700 directories are created
by `hosts/server/rootfs/etc/tmpfiles.d/homelab.conf` at boot; create them now
before the first start and generate one random password per CA without printing
it:

```sh
sudo install -d -m 0700 /var/lib/step-ca \
  /var/lib/step-ca/pr /var/lib/step-ca/pr/secrets \
  /var/lib/step-ca/main /var/lib/step-ca/main/secrets
sudo sh -c 'umask 077; for tier in pr main; do
  [ -s "/var/lib/step-ca/$tier/secrets/password" ] ||
    openssl rand -base64 32 > "/var/lib/step-ca/$tier/secrets/password"
done'
```

Initialize each CA once inside the official `smallstep/step-ca:0.31.0` image.
The image carries both `step-ca` and the `step` CLI; `step ca init --no-db`
writes the root and intermediate certificates, the encrypted keys and a
generated configuration. The generated `config/` directory is removed after
initialization because the runtime configuration is the component's
`nativelink-pr-ca.json` or `nativelink-main-ca.json`, mounted at
`/etc/step-ca/ca.json`; that removes the unused JWK provisioner and leaves only
the separate PR/main roots and keys in operator state.

```sh
step_image=docker.io/smallstep/step-ca:0.31.0
step_init() {
  local tier=$1 name=$2 port=$3 provisioner=$4
  sudo podman run --rm --user 0 \
    --env STEPPATH="/var/lib/step-ca/$tier" \
    --volume /var/lib/step-ca:/var/lib/step-ca:z \
    --entrypoint /usr/local/bin/step "$step_image" \
    ca init --no-db --name "$name" --dns builder.sammohr.dev \
      --address "0.0.0.0:$port" --provisioner "$provisioner" \
      --provisioner-password-file "/var/lib/step-ca/$tier/secrets/password" \
      --password-file "/var/lib/step-ca/$tier/secrets/password"
}
step_init pr "Nativelink PR" 9001 nativelink-pr
step_init main "Nativelink Main" 9002 nativelink-main
sudo rm -rf /var/lib/step-ca/pr/config /var/lib/step-ca/main/config
```

Prove the two intermediates have the separate subjects the edge's issuer
expressions and the templates expect:

```sh
for tier in pr main; do
  sudo openssl x509 -in "/var/lib/step-ca/$tier/certs/intermediate_ca.crt" \
    -noout -subject
done
```

Expected: `subject=O=Nativelink PR, CN=Nativelink PR Intermediate CA` and
`subject=O=Nativelink Main, CN=Nativelink Main Intermediate CA`.

Generate each tier's NativeLink serving certificate (`CN` and SAN
`builder.sammohr.dev`), its edge bridge client certificate, and an empty signed
CRL with the same intermediate. Both certificate bundles include the
intermediate chain and are valid for 8760h; re-run the certificate commands
before they expire with `--force`, copy the new bridge files to the edge, and
restart NativeLink and Caddy. The `--no-db` CA has no revocation database and
its CRL endpoint is not implemented, so the CRL file NativeLink reads is signed
directly by the intermediate with OpenSSL. Short certificate TTL is the primary
revocation mechanism; **CRL changes require a NativeLink restart**.

```sh
step_image=docker.io/smallstep/step-ca:0.31.0
step_cli() {
  sudo podman run --rm --user 0 \
    --volume /var/lib/step-ca:/var/lib/step-ca:z \
    --entrypoint /usr/local/bin/step "$step_image" "$@"
}
for tier in pr main; do
  dir=/var/lib/step-ca/$tier
  sudo install -d -m 0700 "$dir/tls" "$dir/crl"
  step_cli certificate create builder.sammohr.dev \
    "$dir/tls/serving.crt" "$dir/tls/serving.key" \
    --san builder.sammohr.dev --profile leaf --not-after 8760h \
    --bundle --force --no-password --insecure \
    --ca "$dir/certs/intermediate_ca.crt" \
    --ca-key "$dir/secrets/intermediate_ca_key" \
    --ca-password-file "$dir/secrets/password"
  step_cli certificate create bridge-client \
    "$dir/tls/bridge.crt" "$dir/tls/bridge.key" \
    --profile leaf --not-after 8760h \
    --bundle --force --no-password --insecure \
    --ca "$dir/certs/intermediate_ca.crt" \
    --ca-key "$dir/secrets/intermediate_ca_key" \
    --ca-password-file "$dir/secrets/password"
  step_cli crypto key format --pem --pkcs8 \
    --password-file "$dir/secrets/password" --no-password --insecure \
    --out "$dir/crl/intermediate_ca_key.pem" \
    "$dir/secrets/intermediate_ca_key"
  sudo install -d -m 0700 "$dir/crl"
  sudo sh -c 'test -e "$1/crl/index.txt" || : > "$1/crl/index.txt"; \
    test -e "$1/crl/crlnumber" || printf "01\n" > "$1/crl/crlnumber"' _ "$dir"
  sudo tee "$dir/crl/openssl.cnf" >/dev/null <<EOF
[ ca ]
default_ca = nativelink_ca

[ nativelink_ca ]
database = $dir/crl/index.txt
crlnumber = $dir/crl/crlnumber
default_crl_days = 3650
default_md = sha256
certificate = $dir/certs/intermediate_ca.crt
private_key = $dir/crl/intermediate_ca_key.pem

[ req ]
distinguished_name = dn

[ dn ]
EOF
  sudo openssl ca -batch -config "$dir/crl/openssl.cnf" -gencrl \
    -cert "$dir/certs/intermediate_ca.crt" \
    -keyfile "$dir/crl/intermediate_ca_key.pem" \
    -out "$dir/tls/crl.pem"
  sudo chmod 0644 "$dir/tls/crl.pem"
  sudo rm -f "$dir/crl/intermediate_ca_key.pem"
done
for tier in pr main; do
  dir=/var/lib/step-ca/$tier
  sudo openssl verify -CAfile "$dir/certs/root_ca.crt" \
    -untrusted "$dir/certs/intermediate_ca.crt" "$dir/tls/serving.crt"
  sudo openssl verify -CAfile "$dir/certs/root_ca.crt" \
    -untrusted "$dir/certs/intermediate_ca.crt" "$dir/tls/bridge.crt"
  sudo openssl x509 -in "$dir/tls/serving.crt" -noout -issuer -ext subjectAltName
  sudo openssl crl -in "$dir/tls/crl.pem" -noout -issuer -nextupdate
done
```

Expected: both `verify` commands print `OK`; the serving certificate's issuer is
the matching intermediate and its SAN is `DNS:builder.sammohr.dev`; the CRL's
issuer is the matching intermediate and its `nextUpdate` is in the future.
NativeLink reads `certs/root_ca.crt`, `tls/serving.crt`, `tls/serving.key` and
`tls/crl.pem` from the read-only `/var/lib/step-ca/<tier>` mount of both its CAS
and scheduler containers.

#### Stage the edge trust roots and bridge certificates

The edge needs the two roots and the two bridge pairs before it can validate
and load the builder Caddyfile. Build the six-file bundle on smortress, copy it
over the tailnet (or to the public address before a fresh edge joins), and
install it `root:caddy 0640` under `/etc/caddy/builder`; never leave the private
keys world-readable or in a repository.

```sh
sudo install -d -m 0700 /root/edge-builder
sudo install -m 0600 /var/lib/step-ca/pr/certs/root_ca.crt /root/edge-builder/pr-root.crt
sudo install -m 0600 /var/lib/step-ca/main/certs/root_ca.crt /root/edge-builder/main-root.crt
sudo install -m 0600 /var/lib/step-ca/pr/tls/bridge.crt /root/edge-builder/pr-bridge.crt
sudo install -m 0600 /var/lib/step-ca/pr/tls/bridge.key /root/edge-builder/pr-bridge.key
sudo install -m 0600 /var/lib/step-ca/main/tls/bridge.crt /root/edge-builder/main-bridge.crt
sudo install -m 0600 /var/lib/step-ca/main/tls/bridge.key /root/edge-builder/main-bridge.key
```

From the operator workstation, copy the bundle to the edge (on a running edge
use `root@smoresnet.stonecat-jazz.ts.net` instead of the public address):

```sh
scp -rp root@smortress.stonecat-jazz.ts.net:/root/edge-builder/. \
  root@192.236.188.99:/root/edge-builder/
```

On the edge, install the files before bootstrap (or re-run
`edge-bootstrap.sh` with empty stdin before the builder Caddyfile is merged):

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

The edge bootstrap writes `/etc/caddy/site.env` with the six builder upstreams
(`BUILDER_PR_CA_UPSTREAM`, `BUILDER_MAIN_CA_UPSTREAM`,
`BUILDER_PR_CACHE_UPSTREAM`, `BUILDER_MAIN_CACHE_UPSTREAM`,
`BUILDER_PR_EXEC_UPSTREAM` and `BUILDER_MAIN_EXEC_UPSTREAM`) in addition to
`SMORTRESS_FQDN`, `EDGE_ACME_EMAIL`, `IMMICH_UPSTREAM` and `OPDS_UPSTREAM`.
The Caddyfile refuses to validate if the builder files or those variables are
missing.

#### Apply the tailnet, host and edge changes

After the pull request merges, `tofu-apply` creates the `builder.sammohr.dev`
A record and the six `tailscale_service` resources with their edge grants, and
publishes the updated host-jobs Serve script. Confirm the tailnet Services and
restart the reconciler on smortress:

```sh
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
sudo systemctl restart tailscale-serve.service
tailscale serve status | grep -E 'svc:builder-(pr|main)-(ca|cache|exec)'
```

Expected: six `svc:builder-*` Services, each advertised on `tcp/443` to the
matching loopback port (9001/9002 for the CAs, 50053-50056 for NativeLink).
Then apply the builder component and confirm both CAs and the NativeLink mTLS
listeners are running:

```sh
sudo podman pull docker.io/smallstep/step-ca:0.31.0
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
systemctl status builder-network.service step-ca-pr.service step-ca-main.service \
  nativelink-network.service nativelink-cas.service nativelink-scheduler.service \
  nativelink-worker.service --no-pager
systemctl is-active builder-network.service step-ca-pr.service step-ca-main.service \
  nativelink-network.service nativelink-cas.service nativelink-scheduler.service \
  nativelink-worker.service
sudo podman port step-ca-pr step-ca-main        # 127.0.0.1:9001 and 127.0.0.1:9002 only
sudo podman port nativelink-cas nativelink-scheduler  # 127.0.0.1:50053-50056 only
test -z "$(sudo podman port nativelink-worker)"      # worker publishes nothing
sudo ss -ltnp | grep -E ':(9001|9002|50053|50054|50055|50056)\b'
sudo ss -ltnp | grep -E ':(50051|50052|50061|50062)\b' || echo no-private-host-listener
jq -e 'has("db") | not' \
  /var/lib/materia/components/builder/nativelink-pr-ca.json \
  /var/lib/materia/components/builder/nativelink-main-ca.json
sudo grep -F 'repository_id' \
  /var/lib/materia/components/builder/nativelink-pr.tpl \
  /var/lib/materia/components/builder/nativelink-main.tpl
```

Expected: both CAs are active and all three NativeLink services are active;
the only host publishes are loopback `127.0.0.1:9001`, `127.0.0.1:9002` and
`127.0.0.1:50053`-`50056`; 50051 is internal to the `nativelink` component
network, 50052 is not used, the scheduler's worker API, admin and health
listener on 50061 and the worker health listener on 50062 have no host publish;
both JSON configs print `true` for `has("db") | not`; both templates print their
`repository_id` guard.

Prove the public edge half from a checkout once the builder Caddyfile and
`/etc/caddy/site.env` are installed (and `caddy-apply` has restarted Caddy):

```sh
curl -sS -o /dev/null -w '%{http_code}\n' https://builder.sammohr.dev/
curl -fsS https://builder.sammohr.dev/ca/pr/roots.pem | openssl x509 -noout -subject
curl -fsS https://builder.sammohr.dev/ca/main/roots.pem | openssl x509 -noout -subject
```

Expected: `403` for the root without a client certificate, and the two root
subjects `O=Nativelink PR, CN=Nativelink PR Root CA` and
`O=Nativelink Main, CN=Nativelink Main Root CA`. Live OIDC token issuance and
rejection, mTLS connections, builds, fork-local behavior and full public API
reachability are proved in task:operator-runtime-validation; do not treat the
unauthenticated `403` as that proof.

#### OIDC token exchange and client commands

A GitHub Actions job with `permissions: id-token: write` requests an OIDC token
for the tier's audience and exchanges it through the matching public CA path.
The job never holds a CA key; the token's `repository_id`, `event_name` and
`ref` claims are what the template checks, and a wrong repository, audience,
event or ref makes step-ca reject the request without issuing a certificate.
For the PR tier:

```sh
# builder.sammohr.dev terminates public TLS at the edge with a public ACME
# certificate; step CLI uses --root for that HTTPS transport. Combine the
# runner's public roots with the tier root, which the CA publishes at
# /ca/pr/roots.pem, and keep pr-root.crt as the root the client trusts for
# NativeLink's server certificate.
curl -fsS https://builder.sammohr.dev/ca/pr/roots.pem -o pr-root.crt
cat /etc/ssl/certs/ca-certificates.crt pr-root.crt > builder-roots.pem
oidc=$(curl -fsS \
  -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=nativelink-pr" | jq -r .value)
step ca certificate builder.sammohr.dev client.crt client.key \
  --ca-url https://builder.sammohr.dev/ca/pr \
  --root builder-roots.pem \
  --token "$oidc"
```

For the main tier the audience is `nativelink-main`, the CA URL is
`https://builder.sammohr.dev/ca/main`, and the tier root is fetched from
`/ca/main/roots.pem` into `main-root.crt` and combined into `builder-roots.pem`
the same way. The issued certificate is a one-hour `clientAuth` certificate
whose issuer is that tier's intermediate; `openssl x509 -in client.crt -noout
-dates -issuer` shows it. A certificate from the PR root is rejected by the main
handlers and vice versa; never commit a client certificate or key.

#### CI remote execution and local fallback

CI calls Pants through `infra/scripts/remote-pants.sh`; the `check` job has
`permissions: id-token: write` and passes `github.event.pull_request.head.repo.full_name`
as `PR_HEAD_REPO`. A same-repository pull request selects the `pr` instance and
reads the cache without writing it; a direct push to `refs/heads/main` selects
`main` and may write the cache. Forks (including a missing head repository),
dispatches, schedules and every other event run Pants locally with remote
execution and remote caches disabled and never request an OIDC token. Before
enabling remote execution the helper checks
`https://builder.sammohr.dev/ca/<tier>/health`, fetches the tier root, mints the
one-hour client certificate with the `step` CLI, and requires the tier's
`Capabilities/GetCapabilities` response to advertise `exec_enabled`. Any auth,
health or remote Pants failure retries the same command locally with remote
execution and remote caches disabled; remote execution is an accelerator, never
a build requirement. The scheduler fails an action that no worker can take after
60 seconds and the helper bounds each Pants remote request at 300 seconds, so an
absent or wedged worker reaches that retry instead of hanging the job. On a
normal pull request diff the selector and the local bats/pytest steps remain the
baseline and the hermetic `hosts/server/tests:state-snapshot` Pants target is
the representative remote action; with no diff (nightly/dispatch) the full
`test ::` graph runs through the same helper.

Prove the wiring from a checkout without touching the builder:

```sh
bats infra/scripts/tests/remote-pants.bats
python3 infra/scripts/pants-build.py
pants --remote-execution=false --remote-cache-read=false --remote-cache-write=false list \
  hosts/server/tests:state-snapshot
grep -F 'infra/scripts/remote-pants.sh' .github/workflows/ci.yml
grep -F 'id-token: write' .github/workflows/ci.yml
```

Prove the public builder health endpoints from anywhere (an unauthenticated 200
only proves the step-ca health route; it is not the mTLS executable proof):

```sh
curl -fsS https://builder.sammohr.dev/ca/pr/health
curl -fsS https://builder.sammohr.dev/ca/main/health
```

Live same-repo OIDC issuance, worker execution, fork-local builds, worker
stress/isolation limits and an execution-service outage retry are proved in
task:operator-runtime-validation; do not treat these static checks or the
unauthenticated health answer as that proof.

#### Static-certificate fallback (90-day rotation)

If the real-token step-ca spike fails, the operator can issue static client
certificates signed by the same PR/main intermediates and rotate them every 90
days. **Vault is not used**: the static pairs live only in root-only
`/var/lib/step-ca/{pr,main}/static` and the CI secret store, never in git, SOPS,
the Materia vault or a container image. Generate one pair per tier for 90 days
(`--not-after 2160h` is 2160 hours, or 90 days):

```sh
step_image=docker.io/smallstep/step-ca:0.31.0
step_cli() {
  sudo podman run --rm --user 0 \
    --volume /var/lib/step-ca:/var/lib/step-ca:z \
    --entrypoint /usr/local/bin/step "$step_image" "$@"
}
for tier in pr main; do
  dir=/var/lib/step-ca/$tier
  sudo install -d -m 0700 "$dir/static"
  step_cli certificate create "github-actions-$tier" \
    "$dir/static/client.crt" "$dir/static/client.key" \
    --profile leaf --not-after 2160h --bundle --force \
    --no-password --insecure \
    --ca "$dir/certs/intermediate_ca.crt" \
    --ca-key "$dir/secrets/intermediate_ca_key" \
    --ca-password-file "$dir/secrets/password"
done
for tier in pr main; do
  dir=/var/lib/step-ca/$tier
  sudo openssl verify -CAfile "$dir/certs/root_ca.crt" \
    -untrusted "$dir/certs/intermediate_ca.crt" "$dir/static/client.crt"
  sudo openssl x509 -in "$dir/static/client.crt" -noout -enddate -issuer
done
```

Expected: both `verify` commands print `OK`, the issuer is the matching
intermediate, and `notAfter` is 90 days out. Stage each pair into the CI secret
store under the PR or main names and point the workflow at the matching CA URL
and root. Rotate before day 90 by re-running the generation loop with `--force`,
staging the new pair, and retiring the old secret; the old pair expires on its
own one-hour-to-90-day schedule. If a static key is exposed, regenerate and
stage the pair immediately. The stateless CA has no revocation database, so the
old certificate is bounded by its 90-day expiry unless you add its serial to the
CRL and restart NativeLink; the short-lived OIDC path remains the preferred
design, and this fallback keeps `Vault is not used`.

## 6. Recover

### 6.1 Restore an application by hand

Stop every writer of the unit's datasets first, including `immich-dump.timer`,
and stop that service's three backup timers so no snapshot runs while you
restore.

Each service has one resticprofile profile per repository, `<service>-ssd`,
`<service>-hdd` and `<service>-r2`, all reading the same
`/run/homelab/secrets/restic-password.yaml`. Restore a verified snapshot with
the host's restic binary; `ssd` and `hdd` differ only in the repository path,
and `r2` reads the dotenv output with `set -a; . /run/homelab/secrets/r2-credentials.yaml; set +a` before the command.

```sh
drill=/var/lib/restic/ssd/drill
for unit in files photos books beszel music wallpapers github feeds agent-local agent-media home; do
  sudo restic -r /var/lib/restic/ssd/restic \
    --password-file /run/homelab/secrets/restic-password.yaml \
    restore latest --host smortress --tag "unit:$unit,verified" \
    --exclude-xattr security.selinux --target "$drill/$unit"
done
# The table's owners: smores for the data plane and capture archive, the
# assistant for its state, uid 1000 for the app-owned feeds and media, and root
# for the root-running Beszel hub.
sudo chown -R smores:smores "$drill"/{files,photos,books,music,wallpapers,github}
sudo chown -R assistant:assistant "$drill/agent-local"
sudo chown -R 1000:1000 "$drill"/{feeds,agent-media}
sudo chcon -R -t container_file_t "$drill"
```

For `hdd`, replace the repository with `/var/lib/restic/hdd/restic`; for `r2`,
export the dotenv output and use the repository URI in the profiles
(`s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`).
The restore lands each recorded path under the target: `/raw/<group>` becomes
`$drill/<unit>/raw/<group>` and `/state/<path>` becomes
`$drill/<unit>/state/<path>`.

**A restored tree keeps the snapshot's ownership and has no label**, and the
`chcon` is the line that is always required: the restore excludes
`security.selinux`, so Podman would refuse the bind without it, and the `chown`
lines re-apply the dataset's owner where a snapshot predates the per-file
ownership. Start the units again as 5.5 gives, then the dump timer.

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

Every recorded path belongs to a live mountpoint named by the storage table: for
`books` the two restored trees are `$drill/books/raw/books` and
`$drill/books/state/opdshelf`, so copy each tree over its live mountpoint; never
copy `$drill` itself.

### 6.1a Retire the old snapshot path family

Before SDLC #1380 moved the trees onto `/raw` and `/state`, a snapshot recorded
raw groups at `/<group>` and service state at `/lib/<path>` — the real
mountpoint with `/var/srv` or `/var` dropped (`/var/srv/photos` -> `/photos`,
`/var/lib/state/immich/postgres` -> `/lib/immich/postgres`). Before 2026-11-30 a
snapshot recorded `<mountpoint>/.zfs/snapshot/<backend>`. A snapshot is
immutable, so both families coexist and the reader selects the newest
`verified` one. After the first new-family snapshot is `verified` for a service
in a backend, drop exactly the old family with the host's restic binary:

```sh
sudo bash -c '
  password=/run/homelab/secrets/restic-password.yaml
  units="files photos books beszel music wallpapers github feeds agent-media agent-local home"
  for backend in ssd hdd; do
    repo="/var/lib/restic/$backend/restic"
    for unit in $units; do
      ids=$(restic -r "$repo" --password-file "$password" snapshots --json --no-lock \
        --host smortress --tag "unit:$unit,verified" \
        | jq -r --arg b "$backend" \
            ".[] | select((.paths|length) > 0)
             | select([.paths[] | endswith(\"/.zfs/snapshot/\" + \$b)] | all)
             | .id")
      [[ -z $ids ]] || restic -r "$repo" --password-file "$password" forget $ids
    done
    restic -r "$repo" --password-file "$password" prune
  done'
```

For `r2`, export `/run/homelab/secrets/r2-credentials.yaml` with `set -a` and
run the same loop against the R2 repository URI. A `forget` takes an exclusive
lock, so wait for a running backup to finish; add `--dry-run --no-lock` to the
`forget` to preview the same set without taking it.

The daily profile timers run every service on their own; use
`sudo systemctl start <service>-backup-<target>.service` when you need a
new-family snapshot before the timer fires. There is no separate freshness
verifier: a service that cannot reach its repository fails and pages through
`OnFailure=deploy-page@%n.service`, and the reader serves the newest verified
snapshot it finds.

### 6.1b Prove a restore keeps the feeds absence markers

`feeds` is its own restore unit (`/raw/email`, `/raw/calendar`,
`/state/agent/feeds`), not part of a gateway's state: it is the only copy of the
calendar, finance, browsing and mail sources, and
`hosts/server/scripts/storage-layout.sh` says why. Those sources supply no
tombstone, so a feed keeps a page the provider stopped listing and records when
and why. A restore that drops `absent_since` or `absence_reason`, or leaves a
folder's ledger disagreeing with the mailbox document or with the page bytes in
`raw/email`, is not a restore of the feed. Restore the unit with the command in
§6.1, then check the marks in `$drill/feeds/state/agent/feeds`:

```sh
state=$drill/feeds/state/agent/feeds
jq -r '.pages | to_entries[]
  | select(.value.present == true and .value.absent_since != null
           and .value.absence_reason != null)
  | .key' "$state/calendar/state.json" | head
jq -e '.folders | length > 0' "$state/mail/state.json" >/dev/null
```

The restored mail pages are at `$drill/feeds/raw/email`, the calendar pages at
`$drill/feeds/raw/calendar`, and the ledgers at `$drill/feeds/state/agent/feeds`.
It is not a restore unless all three agree: (a) at least one page the provider
stopped listing in `calendar`, `finance` or `browsing` is still `present: true`
with an `absent_since` and one of the three reasons — `provider-window`,
`provider-supplies-no-tombstone`, `provider-retention-expiry` — and its bytes
still match the ledger's `sha256` and `size`; (b) for one mail folder, the
folder's ledger and `feeds/mail/state.json` agree on `objects` and `uid` (and
`uidvalidity`); and (c) that folder's pages are present in `raw/email` at the
addresses the ledger records. The marks survive a restore; they do not make the
provider state current.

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

`github-capture.timer` starts the capture every Saturday at 21:00, three
hours before the R2 run, and writes `smores56`'s repositories, issues, pull
requests, releases, discussions, wikis and gists into `/var/srv/github/github`.
The dataset is the `github` restore unit, so its history is already in the
three backup repositories. A capture runs as the dataset's owner -- `smores`, the account
`hosts/server/scripts/storage-layout.sh` names and `init-zpool` applies -- reads
the PAT from the unit credential
`github-token`, and never writes the token into the archive: `git` is given the
clone URL with the credential stripped and re-answers it through `GIT_ASKPASS`.

Run it outside the schedule and read the result:

```sh
sudo systemctl start github-capture.service
sudo journalctl -u github-capture.service --no-pager -n 40
sudo jq '{captured_at, tool, repo_count}' /var/srv/github/github/manifest.json
sudo ls /var/srv/github/github/repositories | head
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
  leaves when it did not apply the table's owner (`raw/github` is
  `smores:smores`). The capture runs as the dataset's owner and refuses root,
  because every write would then leave the dataset root-owned.

**The first capture is the large one.** It clones every repository and fetches
every large file, and the dataset is bounded at 50G
(`hosts/server/scripts/storage-layout.sh`). Watch the first run and correct the
quota from `zfs list tank/raw/github` once it is done: the next run
fetches deltas, so the first is also the widest R2 upload this unit will cause.

Restore it like any other unit (6.1 gives the drill), then let `git` prove the
result rather than trusting the copy:

```sh
drill=/var/lib/restic/ssd/drill
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  restore latest --host smortress --tag unit:github,verified \
  --exclude-xattr security.selinux --target "$drill/github"
mirror=$drill/github/raw/github/github/repositories/dotfiles/repository
sudo git -C "$mirror" fsck --connectivity-only
sudo git -C "$mirror" log --oneline -1
sudo git -C "$mirror" for-each-ref | wc -l
```

A mirror that restores is a repository: `fsck` proves the objects, `log` proves a
usable history, and the ref count is what `manifest.json` recorded for it. If
`grep -r` ever finds the PAT under `/var/srv/github`, the shim did not run
and that is a fault to report, not a rotation to do.

### 6.4 Inspect and clear a backup profile

A generated backup service runs one resticprofile profile for one service and
one repository. Before its container starts, `ExecStartPre` destroys any stale
`tank/raw@resticprofile-<service>-<target>` or
`tank/state@resticprofile-<service>-<target>` snapshot and creates fresh ones
over the lifecycle roots the service's paths live in. The container reads those
`.zfs/snapshot/...` trees through read-only binds at the stable `/raw/...` and
`/state/...` paths; resticprofile runs init, backup, retention/prune and check;
and `ExecStopPost` destroys the snapshots whether the run succeeded or failed.
There is no recursive run snapshot and no `zfs hold`.

Inspect the active snapshot, the service state and the journal:

```sh
sudo systemctl status photos-backup-ssd.service --no-pager
sudo journalctl -u photos-backup-ssd.service -b --no-pager | tail -80
sudo zfs list -H -o name -t snapshot -r tank/raw tank/state | grep resticprofile-photos-ssd || true
sudo podman ps -a --filter 'name=resticprofile-photos-ssd' --format '{{.Names}} {{.Status}}'
```

If a killed service left its container or snapshot behind, remove exactly that
service-and-target name; `ExecStartPre` also clears a stale snapshot on the next
run. **Never use a wildcard**: an exact snapshot name belongs to one service and
one target.

```sh
sudo podman rm -f resticprofile-photos-ssd
sudo zfs destroy tank/raw@resticprofile-photos-ssd
sudo zfs destroy tank/state@resticprofile-photos-ssd
```

The profiles themselves are the source: one `<service>-<target>` profile per
service and repository in `/var/lib/materia/components/<component>/profiles.toml`.
Validate a profile with `resticprofile --config <profiles.toml> --name
<profile> show` or preview a run with `resticprofile --dry-run --config
<profiles.toml> --name <profile> backup`; no host driver, lifecycle record or
freshness verifier exists beside it.

### 6.5 Back up, verify and retain the services

Materia generates one oneshot and one daily timer per profile:
`<service>-backup-<target>.service` and `.timer`, where `<target>` is `ssd`,
`hdd` or `r2`. Each timer is `OnCalendar=daily`, `Persistent=true`, with
`RandomizedDelaySec=900`; each service requires the readiness probes its
snapshot paths need (`zfs-ready@raw-<group>.service` or
`zfs-ready@state.service`), `sops-decrypt.service`, the local target mount for
`ssd`/`hdd` and `immich-postgres.service` for `photos`. The service runs its
snapshot hook before `ExecStart` (`/var/lib/materia/scripts/immich-dump.sh` for
`photos`), mounts the read-only `.zfs/snapshot/resticprofile-<service>-<target>`
tree at the stable `/raw` and `/state` paths, and pages
`deploy-page@%n.service` on failure through `OnFailure=`.

Run one profile now, on the local or remote repository:

```sh
sudo systemctl start photos-backup-ssd.service
sudo journalctl -u photos-backup-ssd.service -n 80 --no-pager
sudo systemctl start photos-backup-r2.service
sudo journalctl -u photos-backup-r2.service -b --no-pager | tail -80
```

List the verified snapshots for a service on a repository and inspect their
tags and paths:

```sh
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  snapshots --json --no-lock --host smortress --tag unit:photos,verified \
  | jq -r '.[] | [.id, (.tags | join(",")), (.paths | join(","))] | @tsv'
```

Each profile composes initialization, backup, retention/prune after the backup,
and a rotating data check. The retention and check sections are the policy, with
no repository-wide schedule or verifier stamps to age:

```toml
[photos-ssd.backup]
check-after = true

[photos-ssd.retention]
after-backup = true
prune = true
keep-daily = 14
keep-weekly = 8
keep-monthly = 12
host = "smortress"
tag = "unit:photos,verified"

[photos-ssd.check]
read-data-subset = "1/30"
```

A failed backup service pages `deploy-page@%n.service`; read the journal above
and the service's own failure body. To clear a snapshot a killed service left
behind, use the exact name in §6.4; never remove a `resticprofile-*` snapshot by
wildcard. Independent repositories mean one failing destination never blocks
another: `r2` does not `copy` from `ssd` or `hdd`, and the three are independent
jobs.

## 7. Tailnet and access

### 7.1 The web terminal

`https://terminal.<tailnet>.ts.net/` is zellij's own web client.
`dev.mise.zellij-web.service` and `dev.mise.zellij-main-timer.timer` are
mise-managed user units declared in `user/global/mise.personal.toml`; the
extension still ships `/usr/bin/zellij`, and the image's tmpfiles fragment
lingers the owner so the manager starts at boot with no login. `mise bootstrap`
writes the units under `~/.config/systemd/user` and owns their enablement,
restarts, removal and drift status; the systemd directives the mise schema has
no key for (`ConditionUser=smores`, `KillMode=process`, and the start-limit
pair for the web unit) live in mise-managed drop-ins beside them. Serve
terminates TLS for `svc:terminal` and forwards to `127.0.0.1:8082`, so the
unit rename has no route impact.

The owner's `smortress` session is not this unit's: a zellij session ends with its
last pane or with a quit, and creating it only when the web server started left
a box with nothing for a remote session manager to list — the pane shows
sessions that exist, so an empty box has nothing to attach to.
`dev.mise.zellij-main-timer.timer` runs `zellij attach smortress
--create-background` every 30 seconds whether or not anything is attached, so
`smortress` exists from boot and comes back after it is closed. Both units carry
the same `Environment=PATH=` declaration, because a session server inherits the
environment of whatever created it and its panes exec the shell the owner's
config names; a run of the timer on a live session is one IPC status query and
exits. To make a deliberate `zellij kill-session smortress` stick instead of
being undone a minute later,
`systemctl --user stop dev.mise.zellij-main-timer.timer` first.

The units stay pinned with `ConditionUser=smores` in their drop-ins. Were the
declaration ever installed for every lingered account, 127.0.0.1:8082 would be
arbitrated by whoever binds first; the agent-runner accounts are lingered too,
so without that pin their server could hold the port, the owner's copy would
die on "Address already in use" until `start-limit-hit`, and the terminal would
answer with *their* session tree and token DB. The symptom is a login that
refuses every owner token with "Unauthorized or revoked login token", because
the store follows `HOME`.

```sh
# as smores: the mise-declared units match their declarations and are active
mise bootstrap linux systemd-units status --missing
# active for the owner, in the owner's slice -- not uid 970/971/972
ss -ltnpe | grep 8082
sudo -u smores -H XDG_RUNTIME_DIR=/run/user/$(id -u smores) \
  systemctl --user status dev.mise.zellij-web.service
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
  systemctl --user is-active dev.mise.zellij-web.service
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
shell. `dev.mise.zellij-main-timer.timer` brings `smortress` back either way.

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
(`infra/lib/sudoers/11-agent-socket`) is what lets `pam_rssh` find the agent at all**:
sudo drops the variable before the PAM stack runs, and without the keep every
escalation silently falls back to the password.

**A credential minted with `-O no-touch-required` signs exactly like one without
it** — the public half records no touch policy and `pam_rssh` never reads the
user-presence bit — so covering the sensor is the only proof the tap is required,
and `IdentitiesOnly=yes` is what keeps the login credential from passing the
refusal line for the wrong reason. An empty `sudo_authorized_keys` in the image is
`PAM_AUTH_ERR`, so the password is the way in until the lines land.

#### The web terminal's panes

A pane the mise-declared web terminal starts has no `ssh -A` session behind it,
so it carries no agent and sudo there falls straight to the password.
`ssh-agent-sock.path` closes that: it watches `~/.ssh/agent` and, after
every change, repoints `$XDG_RUNTIME_DIR/agent-forwarded` at the newest socket
that answers `ssh-add -l`. Asking is the only reliable probe: sshd leaves dead
socket files behind, and one of those can be the newest entry. The zellij unit
declarations set `SSH_AUTH_SOCK=%t/agent-forwarded`, panes inherit it, so a web
pane gets the tap **while any `ssh -A` session is live**. With none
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

`https://agent.<tailnet>.ts.net/` is OpenCode's V2 server, paired with the
OpenCode app. The server runs as the agent in a rootless Podman Quadlet
(`agent-coding.container`) under the agent's user manager: a private
`pasta` network namespace with its own loopback and internet, publishing
`127.0.0.1:49374` on the host. The only mounts are the agent home and `~/Documents`.
`/srv`, `~/Sync` and the owner's `~/Repos` are absent, so the
coding server is not a reader of the personal data plane. The agent works in
its own checkouts under its home. The old direct `opencode.service` is masked
for the agent so it cannot start a second listener. The binary is the agent's
own (`~/.opencode/bin/opencode`, installed with OpenCode's curl installer and
refreshed weekly by the mise-declared `dev.mise.opencode-update-timer.timer` in
the agent's manager, installed from `user/global/mise.agent.toml` by
`install-agent-account.sh`); the wrapper proves the candidate
inside the runtime image and restores `opencode.last-good` if it cannot run or
serve. The Quadlet mounts the agent home into the generic runtime image, so the
dynamically linked binary finds its libc. A second weekly timer runs
`podman auto-update` in the agent's rootless store, and the Quadlet's
`AutoUpdate=registry` restarts the container when the runtime tag moves.
`serve --service` reads `~/.config/opencode/service.json` for the port, the
password and the provider environment. Serve terminates TLS for `svc:agent` and
forwards to `127.0.0.1:49374`.

The container runs with SELinux separation disabled. The server executes a
binary from the agent's home and writes its rootless store there; relabelling
either tree to `container_file_t` would reach the whole home and the Podman
store itself. The user split and the two mounts are the boundary, and the
sandbox claim is not one this host makes.

Rootless podman needs a subordinate UID/GID range for the agent; the dotfiles
installer adds the next free 65536 block after every existing range when
`/etc/subuid`/`/etc/subgid` have no `agent` entry, so the agent never shares the
owner's mapping. If the agent's rootless store was created under a different
graph driver (the `overlay overwritten by vfs` warning), reset that empty store
once:

```sh
sudo -u agent -H env -C /var/home/agent HOME=/var/home/agent \
  XDG_RUNTIME_DIR=/run/user/$(id -u agent) podman system reset --force
```

The host is local-first: the laptop's `opencode` and Rune clients default to
`127.0.0.1:49374` and work with the tailnet down. `OPENCODE_REMOTE=1` (or an
explicit `--server`) is the opt-in to `agent.<tailnet>.ts.net`.

The assistant client reads its own 600 `~/.config/opencode/assistant-password`.
With the agent on its own UID that file is out of the agent's reach, so it stays
a file; there is no 1Password dependency. The assistant server is the separate
`assistant` principal on smortress (uid 967), not the shared application uid
1000.

The Service is declared in `infra/tofu/tailscale.tf`; apply the tailnet policy before
the host's reconciler runs, or the first advertise fails until the Service
exists.

The image's sysusers/tmpfiles create the `agent` (uid/gid 968) and `assistant`
(uid/gid 967) accounts with their own groups and homes; the owner's home mode,
the `~/Documents` ACL, the binary, the service config and the Quadlet come from
the dotfiles repo's `install-agent-account.sh`, run as root. The owner's
`~/Repos` is not shared.
Stop a manually started `opencode serve` before the installer: it is not a
unit, so the script can stop the old units but not that process, and the
Quadlet cannot publish `49374` while it holds the port. `ss -ltn | grep 49374`
must print nothing first.

`/srv` is `smores`-owned again; `storage-layout.sh` declares the dataset owners
and the assistant's read ACLs, and `migrate-agent-home-isolation.sh` does the
one-time recursive chown before the assistant's next boot.
Review the scripts first: they live in the owner's dotfiles checkout, which
the agent cannot write. The boundary is the Unix user split, not a data UID.

The assistant's move to uid 967 is a one-time ownership migration. The script
stops the assistant, Syncthing, the application containers and the collector
writers itself, then starts them again after the ACL pass:

```sh
sudo hosts/server/scripts/migrate-agent-home-isolation.sh --dry-run
sudo hosts/server/scripts/migrate-agent-home-isolation.sh
```

The storage layout re-applies the same owners and ACLs at every boot.


Install and configure it as the agent, not root: the binary, the service config
and the session database all follow `HOME`, and `-H` is what makes that the
agent's home. Stop the unit before the `service set` commands: changing a
setting stops the background server itself, and a systemd-owned server would be
restarted by `Restart=always` before the new config is in place. On a host whose
`service.json` already exists, copy its password to the agent's home to keep
paired clients working; otherwise generate a password and update the dotfiles
secret below. The dotfiles `install-agent-account.sh` is the normal path: it
reads the owner's 600 `remote-password` and writes the agent's 600
`service.json` without the value in argv. If the owner's `service.json` is
absent, the installer warns and writes only the shell; run the two
`service set env` commands below for the provider keys before pairing. Use the
manual commands below only as a fallback.

```sh
sudo -u agent -H sh -c 'curl -fsSL https://opencode.ai/v2/install | bash -s -- --no-modify-path'
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  systemctl --user stop agent-coding.service
sudo -u agent -H /var/home/agent/.opencode/bin/opencode service set port 49374
sudo -u agent -H /var/home/agent/.opencode/bin/opencode service set password "$(openssl rand -hex 24)"
sudo -u agent -H /var/home/agent/.opencode/bin/opencode service set env NEURALWATT_API_KEY '<value>'
sudo -u agent -H /var/home/agent/.opencode/bin/opencode service set env TINYFISH_API_KEY '<value>'
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  systemctl --user start agent-coding.service
```

The two provider keys are the same pair the desktop's service carries; the
values come from the password manager and never from this repository. The
password is the second gate after the tailnet, and a paired app stays signed in
until it changes, so store it in the password manager. The dotfiles shim reads
the password from `~/.config/opencode/remote-password` on the laptops; after
changing the service password, update the dotfiles secret that feeds that file,
run the dotfiles decrypt script, and re-pair any device that already held the
old password.

Pair the phone from the agent's account. The link is one-time and expires in
five minutes; `--url` makes it name the Service instead of localhost, so the app
stores the tailnet URL.

```sh
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  /var/home/agent/.opencode/bin/opencode pair \
  --url https://agent.<tailnet>.ts.net
```

The host-local proof is the server, its account and the Service, in that order:

```sh
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  systemctl --user is-active agent-coding.service
sudo -u agent -H sh -c 'curl -fsS -u "opencode:$(jq -r .password "$HOME/.config/opencode/service.json")" \
  http://127.0.0.1:49374/api/info'
tailscale serve status --json | jq '.Services["svc:agent"]'
```

**The server is the agent's full tool environment, not a sandbox.** A paired
session can read and write everything the `agent` account can, including its own
checkouts and the shared `~/Documents`, and it can run any program the agent
can. The owner's `~/Repos`, 600 secrets, the assistant data and the `/srv` data
plane stay outside that account. The tailnet grant is owner-only and the
password is the second gate, so
treat the pairing as an SSH key: rotate the password, which signs every paired
session out, when a device is lost. It is tailnet-only and the public edge does
not proxy it.

The session store is the agent's `~/.local/share/opencode/opencode.db`; it is
outside every dataset and every `home_state` row, so a reinstall loses the
history even though a reboot does not. Export anything worth keeping before
replacing the install.

### 7.4 Why the coding server is in a rootless netns

The coding server is not a sandbox and the design does not present it as one.
The owner wants read-write `~/Documents` and applies from `~/Repos`; the agent
works in its own checkouts and the owner's `~/Repos` is outside its reach. A
merged `deploy` commit still runs as `smores` through the apply, and that is the
accepted residual: the gate and the owner's review are the authorization.

The rootless Quadlet is the accident layer. It gives the server its own network
namespace, so an accidental scan or a grabbed URL cannot reach the host's
loopback; only the published `127.0.0.1:49374` is reachable from the host. It
keeps the server's direct filesystem view to the two mounts it was given: the
agent home and `~/Documents`. `/srv`, `~/Sync` and the owner's `~/Repos` are not
in the container.

The boundary that does hold is the user split. The agent cannot become `smores`
because the trees the owner executes from are outside its reach: `~/Repos`, the
systemd units and the dotfiles client are not writable by the agent, and
`~/Documents` is shared data the owner does not execute. The owner's home is 700
with only `u:agent:--x` for the `~/Documents` path. `/srv` is `smores`-owned; the
assistant reads it through an ACL, with read-write only on `todos` and `notes`.
The coding agent has no `/srv` ACL. The assistant is its own `assistant` user,
and it cannot read the owner's or agent's home. Syncthing stays on the shared
application uid and gets its file-plane access from the same ACL.

The old `agent-opencode` container is still retired; the new Quadlet is
`agent-coding`, not that bridge. If a host still carries the old unit, stop it
before the merge removes the Quadlet:

```sh
sudo systemctl stop agent-opencode.service
sudo systemctl disable agent-opencode.service 2>/dev/null || true
```

After the account installer has run, the only listener is the new container and
the old direct unit is masked for the agent:

```sh
ss -ltn | grep 49374
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  systemctl --user is-active agent-coding.service
tailscale serve status --json | jq '.Services["svc:agent"]'
```

`svc:agent` must name `http://127.0.0.1:49374`. The route is the rootless
container's published port; no other volume is involved.

The proof is the root-run script, which covers the user split, the shared
folder, the assistant principal, the netns and mounts, local-first, and the
deploy ref:

```sh
cd ~/Repos/github.com/smores56/dotfiles
sudo infra/scripts/check-agent-boundary.sh
```

## 8. Decommission evidence

### 8.1 Retire the Cloudflare SSH route

SSH is tailnet-only, so the Cloudflare route is deleted and not replaced.

```sh
./infra/scripts/tofu-cloudflare.sh plan -no-color     # expect: 5 to destroy, 0 to add, 0 to change
gh workflow run tofu-apply.yml                  # re-run the merge's plan-and-apply without a merge
./infra/scripts/tofu-cloudflare.sh state list | grep ssh || echo "no ssh objects in state"
```

**A replace or a destroy anywhere else means the state and the config disagree:
stop and compare.** The two tunnel objects were never in `infra/tofu/` state, so the
account is the only place to prove they are gone:

```sh
account=$(awk -F'"' '/^account_id/ { print $2 }' infra/tofu/terraform.tfvars)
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
./infra/scripts/tofu-cloudflare.sh plan -no-color     # expect: destroys only, or no changes once applied
gh workflow run tofu-apply.yml                  # re-run the merge's plan-and-apply without a merge
curl -sS -o /dev/null -D - https://recovery.sammohr.dev/ | head -3
```

The probe must show the reader's own Basic challenge -- `401` with
`WWW-Authenticate: Basic realm="Smores recovery"` -- never a redirect to
`*.cloudflareaccess.com`: an Access redirect means something recreated an
application on the name. `infra/scripts/verify-fleet.sh` asserts the same thing from
outside.

### 8.3 Remove the stale `~/.cloudflared` caches

**Clean every operator machine and root account**: a connector left behind keeps
retrying a tunnel that no longer exists.

```sh
rm -rf ~/.cloudflared                      # per operator machine and per root account
ls ~/.cloudflared 2>/dev/null || echo "no connector cache"
systemctl --user list-units 'cloudflared*'  # a unit left behind keeps retrying
```
