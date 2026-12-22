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
tang_url=$(cat units/hosts/server/state/ignition/operator/tang-url 2>/dev/null \
  || printf '%s\n' http://10.0.0.193:7654)          # P1: Tang serves the bound key
curl -sS -m5 -o /tmp/tang-adv.json "$tang_url/adv"
served=$(jose fmt -j /tmp/tang-adv.json -g payload -y -o - \
  | jose jwk thp -i - -a S256 | head -n1)
printf 'served: %s\npinned: %s\n' "$served" "$(cat units/hosts/server/state/ignition/operator/tang-thumbprint)"
rm -f /tmp/tang-adv.json                            # both thumbprints must be identical
ls -l /dev/tpmrm0                                   # P2: TPM2 present and healthy
cat /sys/class/tpm/tpm0/tpm_version_major
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt    # P3: the kit decrypts (expect $6$)
sops --decrypt --extract '["hosts"]["server"]["smores"]["password_hash"]' units/materia/state/secrets/vault.yml | cut -c1-3
disk=$(cat units/hosts/server/state/ignition/operator/disk)                  # P4: the disk is the 980
lsblk -dno MODEL,SIZE,TRAN "$disk"
lsblk -bno SIZE "$disk"
lsblk -rno MOUNTPOINTS "$disk" | grep -c .
grep -qxF 'ghcr.io/smores56/homelab/server:latest' units/hosts/server/state/ignition/operator/derived-image \
  && echo tracking-latest                           # P5: the tag the host follows
cosign verify --key units/platform/state/containers/cosign.pub "$(cat units/hosts/server/state/ignition/operator/derived-image)" >/dev/null \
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
install -m 0644 "$HOME/.config/smortress/cosign.pub" units/platform/state/containers/cosign.pub
gh api -X PUT "repos/smores56/homelab/environments/server-image" \
  --input - <<<'{}' >/dev/null
gh secret set COSIGN_PRIVATE_KEY --env server-image <"$HOME/.config/smortress/cosign.key"
printf '%s' "$COSIGN_PASSWORD" | gh secret set COSIGN_PASSWORD --env server-image
gh secret list --env server-image        # COSIGN_PASSWORD, COSIGN_PRIVATE_KEY
```

```sh
gh workflow run publish.yml
gh run watch "$(gh run list --workflow publish.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
read -r ref     # the `pin: ` line from the run summary: .../server:latest
printf '%s\n' "$ref" >units/hosts/server/state/ignition/operator/derived-image
```

**Replacing `units/platform/state/containers/cosign.pub` without re-signing the running digest
first makes `bootc` reject the next switch.**

### 1.3 Stage the operator values

`units/hosts/server/state/ignition/operator/` is gitignored. No secret enters Ignition or the installer
media: the recovery passphrases are not staged for the renderer at all.

```sh
install -d -m 0700 units/hosts/server/state/ignition/operator /tmp/homelab-kit
install -m 0644 "$HOME/.ssh/id_ed25519.pub" units/hosts/server/state/ignition/operator/ssh_authorized_keys
( umask 077
  openssl rand -base64 48 >/tmp/homelab-kit/root-recovery-passphrase
  openssl rand -base64 48 >/tmp/homelab-kit/data-recovery-passphrase
)
curl -sf "$(cat units/hosts/server/state/ignition/operator/tang-url 2>/dev/null \
  || printf '%s\n' http://10.0.0.193:7654)/adv" >/tmp/tang-adv.json
jose fmt -j /tmp/tang-adv.json -g payload -y -o - \
  | jose jwk thp -i - -a S256 | head -n1 >units/hosts/server/state/ignition/operator/tang-thumbprint
chmod 0600 units/hosts/server/state/ignition/operator/tang-thumbprint
rm -f /tmp/tang-adv.json
read -r disk     # the /dev/disk/by-id path of the 931.5G 980
printf '%s\n' "$disk" >units/hosts/server/state/ignition/operator/disk
```

```sh
shred -u /tmp/homelab-kit/root-recovery-passphrase \
  /tmp/homelab-kit/data-recovery-passphrase
rmdir /tmp/homelab-kit
```

The account hash (`["hosts"]["server"]["smores"]["password_hash"]`) and the
rest of the boot-only leaves live in
`units/materia/state/secrets/vault.yml`; none is an operator plaintext file.
Project them into the host-staged age-encrypted boot bundle before rendering
Ignition (the renderer requires this ciphertext file):

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
uv run --locked --all-packages homelab-tooling boot-secrets render
stat -c '%a %n' units/hosts/server/state/ignition/operator/boot-secrets   # 600
```

`boot-secrets render` decrypts only the indexed `hosts.server` leaves as the
operator, encrypts them to the canonical machine age recipient, refuses to
overwrite without `--force`, and never prints a value. `render-ignition`
embeds that ciphertext at `/var/lib/homelab/boot-secrets` (root:root `0600`),
so no vault, runtime index or plaintext enters the installer or image.

### 1.4 Render Ignition and install

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
uv run --locked --all-packages homelab-tooling render-ignition --check    # prints: render-ignition: butane accepted
uv run --locked --all-packages homelab-tooling render-ignition            # prints the install command to run
stat -c '%a %n' units/hosts/server/state/ignition/smortress.ign
jq -r '.storage.luks | map(.name) | join(",")' units/hosts/server/state/ignition/smortress.ign
jq -r '.storage.luks | map(has("keyFile")) | join(",")' units/hosts/server/state/ignition/smortress.ign
jq -r '.storage.luks | map(.clevis.threshold) | join(",")' units/hosts/server/state/ignition/smortress.ign
jq -r '.passwd.users[] | select(.name == "smores") | .homeDir' units/hosts/server/state/ignition/smortress.ign
test "$(jq -r '.passwd.users[] | select(.name == "smores") | .homeDir' units/hosts/server/state/ignition/smortress.ign)" \
  = "$(uv run --locked --all-packages homelab-tooling home-layout path smores)" \
  && echo smores-homeDir-matches-layout
```

Expect `root`, `false`, `2`, `/var/home/smores` and `smores-homeDir-matches-layout`:
**a `true`, a second device name, another threshold or a mismatched `homeDir`
means a secret, a weaker binding or an installer-default assumption entered the
config — stop, do not install.** The renderer sets the owner's `homeDir` from the
shared home layout rather than relying on the base OS `useradd` default. The
file carries the account password hash: keep it `0600` and remove it afterwards.

Write the live media (Fedora CoreOS `live` at the `VERSION_ID` of
`units/platform/state/pins.env`'s tag), verify the read-back hash, then install:

```sh
iso=$(ls "$HOME"/Downloads/fedora-coreos-*-live.x86_64.iso | tail -n1)
expected=$(grep -oE '[0-9a-f]{64}' "${iso}.sha256" | head -n1)
test "$expected" = "$(sha256sum "$iso" | cut -d' ' -f1)" && echo iso-matches-published-sha256
read -r media    # the /dev/disk/by-id/usb- path of the stick, never the 980
case "$media" in /dev/disk/by-id/usb-*) ;; *) echo "not a usb by-id path" >&2; exit 1 ;; esac
sudo dd if="$iso" of="$media" bs=4M status=progress oflag=direct
sudo head -c "$(stat -c %s "$iso")" "$media" | sha256sum
sudo coreos-installer install "$(cat units/hosts/server/state/ignition/operator/disk)" \
  --ignition-file units/hosts/server/state/ignition/smortress.ign \
  --append-karg ip=dhcp --append-karg rd.neednet=1
sudo systemctl reboot
```

```sh
lsblk -o NAME,SIZE,PARTLABEL "$(cat units/hosts/server/state/ignition/operator/disk)"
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
uv run --locked --all-packages homelab-tooling verify-image "$(cat units/hosts/server/state/ignition/operator/derived-image)"   # from another machine
homelab-tooling home-layout check smores agent assistant
```

Expect both markers and `disabled` twice. `homelab-tooling verify-image` must print
`verified <ref>` with a matching registry digest and a legacy `.sig` lookaside
tag. `home-layout check` must print one `ok <user> /var/home/<user>` row for
`smores`, `agent` and `assistant`.

If the owner's live record disagrees with `/var/home/smores`, repair it once as
root without `-m` (`/home` resolves to `/var/home`), then reboot so greetd/PAM
and the user manager start with the new record:

```sh
sudo usermod --home /var/home/smores smores
sudo systemctl reboot
```

From a fresh owner login, prove the passwd record, session `HOME`, user-manager
environment and live layout, then refresh state and audit stale symlinks:

```sh
getent passwd smores | cut -d: -f6
echo "$HOME"
systemctl --user show-environment | grep '^HOME='
homelab-tooling home-layout check smores agent assistant
mise bootstrap --prune-dotfiles --yes
find "$HOME" -type l -lname '/home/smores/*' -print
```

Expect `/var/home/smores` and `HOME=/var/home/smores`; `find` prints nothing on
a clean conversion. No boot-time unit mutates accounts.

**The image ships its runtime plane directly.** The boot contract, host units,
programs and configs, storage, the decrypted secrets, the tailnet, greenboot,
the update units and the Materia controller are image content. The application
runtime workloads — the collectors, backup services and timers, the tailnet
Serve reconciler, the Immich dump, the GitHub capture, the pre-update snapshot
and every workload Quadlet and component config — are native Materia component
state under `units/materia/state/`, applied by `materia-update.service`. The image
ships no runtime layer (the shared `sysext-support` trust anchor, signed drop-in,
updater and empty layer configuration are harmless no-ops); there is no
first-boot layer fetch. Prove the plane after the first boot:

```sh
systemctl list-timers 'agent-collect-*' --all --no-pager
systemctl is-active tailscale-serve.service
```

`list-timers` naming the three collector timers proves the component units
Materia installed are live.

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

The Ignition render staged the encrypted boot bundle at
`/var/lib/homelab/boot-secrets`; stage the machine age identity from the
recovery kit and restart the decrypt unit:

```sh
sudo stat -c '%a %U:%G %n' /var/lib/homelab/boot-secrets   # 600 root:root
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo systemctl restart sops-decrypt.service
sudo test -s /run/homelab/secrets/restic-password.yaml && echo decrypt-ok
```

The identity file must be the unwrapped `AGE-SECRET-KEY-…` identity, not the
kit container: `stat -c '%a %U'` prints `600 root`. `sops-decrypt` reads
`/var/lib/homelab/boot-secrets` and `/usr/share/homelab/secrets.manifest`,
decrypts with that identity, and writes the exact manifest set under
`/run/homelab/secrets` with `root:root 0400` modes. A missing key, bundle or
manifest or a bundle/manifest set mismatch fails closed.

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
  `units/hosts/server/state/ignition/smortress.bu`, re-run `uv run --locked --all-packages pytest units/hosts/server/tests`.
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

Nothing written yet is nothing to roll back (`rm units/hosts/server/state/ignition/smortress.ign`). An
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
image (`units/hosts/server/src/homelab/server/check.py`, design #767), so the new key is live only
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

**A hand switch by tag stages whatever the tag points at**, verified only by the
signature policy: nothing compares the image the tag moved to with the one the host
ran. **`bootc rollback` reverts the deployment only** — `/var`, the ZFS datasets
and a database migration are not restored.

### 1.13 Move the shared state into the homelab namespace

The paths the fleet shares are named `homelab` now (`/run/homelab`,
`/var/lib/homelab`, `/usr/share/homelab`, `/etc/homelab`, and
`/etc/pki/containers/homelab.pub`), and one cosign key serves every host. `/run` is
tmpfs, so the decrypt target needs no step. The boot ciphertext is the single
root-only file `/var/lib/homelab/boot-secrets`; the machine age identity,
`hdd-device` and agent state under `/etc/homelab` are state, and the image
reads them at the new paths from first boot. Render and install a fresh
bundle from the central vault, move only the non-ciphertext state, and prove
the decrypt:

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
uv run --locked --all-packages homelab-tooling boot-secrets render --force
sudo install -d -m 0711 /var/lib/homelab
sudo install -d -m 0700 /var/lib/homelab/age
sudo install -m 0600 -o root -g root units/hosts/server/state/ignition/operator/boot-secrets \
  /var/lib/homelab/boot-secrets
sudo systemctl stop sops-decrypt.service
sudo install -d -m 0755 /etc/homelab
sudo mv /etc/smortress/hdd-device /etc/homelab/
sudo mv /etc/smortress/agent /etc/homelab/
sudo rm -f /etc/tmpfiles.d/smortress.conf
sudo systemctl start sops-decrypt.service
sudo test -s /run/homelab/secrets/restic-password.yaml && echo decrypt-ok
```

Once `decrypt-ok` prints, remove the retired `/var/lib/smortress` and
`/etc/smortress` state and any `/var/lib/homelab/secrets` or
`/etc/homelab/secrets` copies; the host reads only the staged bundle and the
image manifest. The machine age identity stays at
`/var/lib/homelab/age/keys.txt`; stage it from the kit if missing.

**`hdd-device` moves with the rest of the old `/etc` tree.** `open-hdd` reads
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
nothing starts twice. Sweep them by hand:

```sh
sudo find /etc/systemd/system -xtype l -delete
```

**The image is the SELinux policy source now.** The build installs
`homelab.cil` at priority 400 and labels the Materia scripts directory `bin_t` in
the image's `/etc/selinux` store, then links it with `semodule -N --refresh`
(the selected modules under `units/platform/state/modules/` and server host fragments). bootc generates `/usr/etc` from that store, so a
fresh deployment's default and a healthy host's `/etc/selinux` are the same
bytes. ostree's deployment finalizer has nothing to rebuild, though it relinks
`policy.35` while it finalizes a staged deployment: the mtime moves and the
sha256 does not.
`selinux-nvidia-map.service` no longer writes on
every boot: it invokes `/usr/libexec/selinux-policy-converge`, which reads the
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
`units/hosts/server/state/rootfs/usr/share/selinux/homelab/` and ships through the build, not
in this host's `/etc`. When a store is already missing a piece or still differs,
§5.21 has the exact recovery commands.

### 1.14 Rename the ZFS pool to `tank`

The pool is named `tank` now. Datasets, mountpoints and every snapshot path stay
exactly as they are, so nothing below the pool changes: `raw/*` and `state/*` keep
their names and `/var/srv` and `/var/lib` keep their trees. The pool is the
storage table's (`units/boot-helper/src/homelab/boot_helper/storage.py`), and the image's scrub
instance and the boot check are the only other places that spell it.

Do the rename on the **current** image, in one window with nothing holding a
dataset, and boot the image whose table says `tank` afterwards. `init-zpool`
imports only `tank` and refuses to create over a labelled device, so a host that
skipped the import fails the pool unit and the greenboot check instead of coming
up on an empty pool.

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

### 2.5 The coding agent's GitHub access

The coding agent holds no GitHub PAT and has no `gh` CLI or local `git push`
credential. On both `agent-coding` hosts it uses local Git only to clone, edit,
diff and commit, and uses the `agent-tools` MCP broker for GitHub repository,
file, branch, pull-request and issue actions (`http://10.89.79.2:18014/mcp` on
smortress and `https://agent-tools.stonecat-jazz.ts.net/mcp` on smorespro). The
broker holds the separate `agent-coding-github-token` PAT; for the initial
rollout the owner approved temporarily reusing the existing
`dotfiles.engine.github.personal_pat` value, to be replaced with a dedicated
fine-grained PAT when practical. `host-jobs-github-token` remains capture-only
and is never reused. A dedicated replacement PAT needs only the repository
contents, pull-request and issue permissions the allowlisted MCP tools need: no
administration, no workflows, no ruleset edit. A classic PAT is too broad.

Homelab changes are reviewed and merged on `main` under the repository's normal
PR/owner rule. The old standalone dotfiles deploy branch and gate are retired.
The owner's hourly `git-fetch-all` fast-forwards clean checkouts from
their upstream (never a dirty tree or local commit) and runs unattended
`mise dot apply --prune` across the grouped dotfiles engine and selected profile
live roots, failing closed on errors. Apply from the homelab checkout by hand
when needed:

```sh
cd ~/Repos/github.com/smores56/homelab
git pull --ff-only
mise dot apply --prune
```

## 3. Secrets and rotation

A container that already mounts a rotated file keeps the old value until it
restarts.

### 3.1 Rotate the R2 backup credential

The backup R2 pair lives under `hosts.server.r2` in the central vault and is
the single copy (there is no derived operator duplicate):

```sh
uv run --locked --all-packages homelab-tooling secrets-operator edit r2-credentials.yaml
uv run --locked --all-packages homelab-tooling secrets-operator stage r2-credentials.yaml
uv run --locked --all-packages homelab-tooling secrets-operator verify
```

`secrets-operator stage` projects the indexed leaves from the central vault,
installs the fresh age-encrypted bundle atomically at
`/var/lib/homelab/boot-secrets` (root:root `0600`), and restarts
`sops-decrypt.service`; it names the consumers to restart. A value rotation
therefore needs no `bootc` rebuild or image publish. For an explicit input
workflow, or to render locally before installing by hand:

```sh
uv run --locked --all-packages homelab-tooling boot-secrets render
# or: boot-secrets render --input /path/to/operator-input.json --force --out /tmp/boot-secrets
sudo install -m 0600 -o root -g root units/hosts/server/state/ignition/operator/boot-secrets \
  /var/lib/homelab/boot-secrets
sudo systemctl restart sops-decrypt.service
sudo test -s /run/homelab/secrets/restic-password.yaml && echo decrypt-ok
```

`boot-secrets render` refuses an existing output without `--force` and refuses
symlinks; the operator output under `state/ignition/operator/` is gitignored
and is never committed. The machine age identity remains staged from the kit
at `/var/lib/homelab/age/keys.txt`; losing the bundle never requires an image
rollback, only re-rendering and restarting the decrypt unit. Before an image
cutover, reconcile any old host-staged rotation into
`units/materia/state/secrets/vault.yml` first, then render and stage the new
bundle.

### 3.2 Add an output the index does not name

An output the index already names is `edit` and `stage`, nothing else. A new one
is an index line plus its key in a bundle, in one commit.

```sh
uv run --locked --all-packages homelab-tooling secrets-index list | grep notifications     # bundle and consumer
uv run --locked --all-packages homelab-tooling secrets-operator edit notifications.yaml      # hosts.server.notifications.smortress-deploy
uv run --locked --all-packages homelab-tooling secrets-operator stage notifications.yaml
uv run --locked --all-packages homelab-tooling secrets-operator verify                       # policy, index and bundles agree
uv run --locked --all-packages homelab-tooling secrets-check --shadow      # manifest matches the index
```

Only a secret whose *manifest line* changes needs a new image and reboot. The
manifest is image content at `/usr/share/homelab/secrets.manifest`, rendered
from the index; there is no `/etc/homelab/secrets.manifest` copy or seed. A
value-only or rotation change edits the central vault, stages the boot bundle
at `/var/lib/homelab/boot-secrets` and restarts the decrypt/consumers without a
`bootc` rebuild.

### 3.3 Rotate the smores account password

```sh
read -rsp 'smores account password: ' password; echo
printf '%s\n' "$password" | openssl passwd -6 -stdin   # the hash to paste
unset password
uv run --locked --all-packages homelab-tooling secrets-operator edit smores-password-hash.yaml     # hosts.server.smores.password_hash
uv run --locked --all-packages homelab-tooling secrets-operator stage smores-password-hash.yaml
uv run --locked --all-packages homelab-tooling secrets-operator verify
```

Commit the vault, put the password in the recovery kit, then apply it and prove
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
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): rotate the Immich database password'
git push
```

After the pull request merges and the host has run `materia-update.service`:

```sh
pw=$(sudo podman secret inspect --showsecret --format '{{.SecretData}}' materia-immich-db-password)
sudo podman exec -i immich-postgres psql -U immich -d immich \
  -v pw="$pw" -c "ALTER USER immich WITH PASSWORD :'pw'" >/dev/null
unset pw
sudo systemctl restart immich-postgres.service immich-server.service
```

### 3.5 Rotate the assistant and gateway credentials

The personal assistant, gateway broker, config seed and collectors read their
credentials from the Materia runtime vault, under `components.agent`. Each
rotation edits the vault as the operator, verifies the ciphertext and commits:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(agent): rotate the agent runtime credential'
git push
```

After the pull request merges and the host applies it, restart the readers whose
mounted secret or container environment changed:

```sh
sudo systemctl start materia-update.service
```

- `components.agent.agent-coding-github-token`: the vault key currently holds
  the owner-approved temporary reuse of the existing
  `dotfiles.engine.github.personal_pat` value, distinct from
  `host-jobs-github-token`. Replace it with a dedicated fine-grained GitHub PAT
  with only the repository/file/branch/pull-request/issue scopes the coding
  agent needs when practical. Never print the value; edit it with the SOPS
  editor, check the ciphertext metadata, let the host apply it, then restart the
  coding-agent broker:

  ```sh
  sops --config .sops.yaml units/materia/state/secrets/vault.yml
  mise run check
  sudo systemctl restart agentgateway-agents.service
  ```

  The broker remounts the 0400 file and injects the new Authorization Bearer.
  `agentgateway-agents-egress.service` is secret-free and does not restart, and
  the coding-agent container, home and config never hold the token.
- `components.agent.agent-tinyfish-api-key`: the personal assistant receives the
  key directly as the `TINYFISH_API_KEY` Podman environment secret in
  `agent-local`, and the coding-agent broker `agentgateway-agents` mounts the
  same 0400 secret to inject it for TinyFish `search` only. Restart both
  readers to reload it:

  ```sh
  sudo systemctl restart agent-local.service agentgateway-agents.service
  ```

  `service.json` holds no key in either container, `agentgateway-egress.service`
  and `agentgateway-agents-egress.service` are secret-free and do not restart.
  The coding agent has no direct key: its config uses the `agent-tools` MCP
  `search` tool. Owner desktop service settings still use
  `opencode service set env TINYFISH_API_KEY '<value>'` on personal machines,
  outside homelab; never print the value.
- `components.agent.agent-assistant-password`: `agent-config.service`
  rewrites `$HOME/.config/opencode/service.json` at every start and
  `agent-local` reads it at start. Restart the writer before the reader:

  ```sh
  sudo systemctl restart agent-config.service
  sudo systemctl restart agent-local.service
  ```

  `service.json` is `0600`, owned by the assistant uid/gid `967`; it sits
  inside a restorable dataset, gates only the personal deployment, and is not
  the TinyFish key. The user dotfiles output
  `~/.config/opencode/assistant-password` binds to this same key with no
  duplicate leaf; apply a rotated value on personal machines with
  `sh units/dotfiles/engine/state/scripts/decrypt-secrets.sh --refresh`.
- `components.agent.agent-immich-api-key`: mint the replacement key in Immich,
  edit the vault, let the host apply it, then restart the broker:

  ```sh
  sudo systemctl restart agentgateway.service
  ```

  The broker remounts the 0400 file and injects the new `x-api-key`.
  `agentgateway-egress.service` is secret-free and does not restart;
  `agent-jmap.service` mounts no secret.
- `components.agent.agent-fastmail-api-token`: revoke the old Fastmail JMAP
  Email-scope API token in Fastmail Settings → Privacy & Security, mint a
  replacement JMAP token with Email scope for the broker, edit the vault without
  printing it, let the host apply it, then restart the broker:

  ```sh
  sops --config .sops.yaml units/materia/state/secrets/vault.yml
  mise run check
  sudo systemctl restart agentgateway.service
  ```

  The broker remounts the 0400 file and injects the new `x-fastmail-api-token`
  header to the secret-free-at-rest `agent-jmap` adapter, which converts it to
  `Authorization: Bearer` per request against the pinned `https://api.fastmail.com`
  session origin and its validated session-selected regional API origin.
  `agent-jmap.service` mounts no secret and does not restart;
  `agentgateway-egress.service` is secret-free and does not restart.
- `components.agent.agent-fastmail-app-password`: the collectors-only Fastmail
  app password (Mail and Calendars access) is held only by
  `agent-mail-stream` and `agent-collect-calendar`; the broker and `agent-jmap`
  adapter mount no copy. To rotate it, remove or reissue the app password in
  Fastmail, edit the vault without printing it, let the host apply it, then
  restart the long-running mail collector and run the lazy calendar collector:

  ```sh
  sops --config .sops.yaml units/materia/state/secrets/vault.yml
  mise run check
  sudo systemctl restart agent-mail-stream.service
  sudo systemctl start agent-collect-calendar.service
  ```

  `agent-collect-calendar.service` is a lazy oneshot, so its next timer run (or
  the explicit start above) mounts the updated secret. `agent-jmap.service`
  mounts no secret and does not restart — it receives the broker's Fastmail API
  token per request. `agentgateway-egress.service` is secret-free and does not
  restart.
- `components.agent.agent-simplefin-access-url`: reissue the access URL at SimpleFIN
  and let the next `agent-collect-finance.service` timer run read it; no
  long-running container holds it.

### 3.6 Change the SOPS policy

`homelab-tooling sops-policy` is canonical in this repository. Its one profile
and creation rule cover only `units/materia/state/secrets/vault.yml` with the
canonical five age recipients. `homelab-tooling check-sops-drift` renders
`.sops.yaml` from it and runs the keyless policy check, so CI fails when the
committed config or the ciphertext's recipient block drifts. There is no
separate user-domain policy copy; a human checkout audits the machine, never the
reverse. Change the recipients in
`units/tooling/src/homelab/tooling/secrets.py`, then render and rekey:

```sh
uv run --locked --all-packages homelab-tooling sops-policy render --profile platform >.sops.yaml
uv run --locked --all-packages homelab-tooling secrets-operator rekey --rotate
uv run --locked --all-packages homelab-tooling secrets-operator verify
```

## 4. Deploy

### 4.1 Create the fleet check

One check covers the public edge and the tailnet names: `homelab.tooling.cli verify-fleet`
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

The check needs a tailnet node for the names class and DNS plus TLS for the edge
class, so it is also the operator's tool during an outage; `--dry-run` prints the
plan without contacting anything:

```sh
PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli verify-fleet --dry-run                     # the nine entries and the CAA row
PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli verify-fleet                               # one verdict
FLEET_CERT_MIN_DAYS=100000 PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli verify-fleet     # every certificate leg, red
CAA_ZONE=example.com PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli verify-caa            # a zone with no CAA, a notice
```

`verify-caa` prints a `note` and exits 0 until the zone's `CAA` records exist;
its exit status folds into the fleet verdict.

### 4.3 Create the deploy plane's check

One dead-man check covers the deploy plane: a clean image update pings it, and
a run of a deploy unit that fails pages it. The URL is the `smortress-deploy:`
line of `hosts.server.notifications` in the central vault, which
`secrets-operator stage` projects into the host-staged bundle; the decrypt unit
writes it to `/run/homelab/secrets/notifications.yaml`, and `deploy-page` reads
that key from there. Give the check a period and grace that outlast one update
window, and seed the secret the way 3.2 seeds any other:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml  # hosts.server.notifications: smortress-deploy: <ping url>
uv run --locked --all-packages homelab-tooling secrets-operator stage notifications.yaml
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
server keeps no repo tree in `/srv`: the raw root is `smores:smores 0751`, so
the operator owns the trees directly while other accounts get traverse-only
access, and the operator's clones are the only working trees. No `git` service
is in the backup set.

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
(`units/hosts/edge/runbook.md`, `units/hosts/tang/runbook.md`).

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
for every unit in `/usr/share/homelab/greenboot-units.txt` to be active, and the
healthcheck's drop-in raises the unit's timeout to 600 s so a slow boot is not a
failed one. (`deploy-units.txt` is the deploy ordering and wait list and also
names data units, whose faults are asserted non-fatally and cannot be fixed by
a rollback.) The counter is the net under a boot that never reaches userspace
at all.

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
the image update is pull-only, so a restored host reaches the same state on its
next window.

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
unit from `/usr/share/homelab/greenboot-units.txt` (`sudo systemctl mask
firewalld.service`) and rebooting; unmask it before the host is left alone.
Either way, the rehearsal is done only when a green boot has put
`boot_success=1 boot_counter=3` back (the observation step above) — that is the
arm unit proving it ran, which is the half a red boot cannot show.

### 4.11 Notifications

One plane, declared in `units/platform/state/notify/checks.tsv` and gated by
`uv run --locked --all-packages homelab-tooling check-notify`: every ping goes
through the `homelab.tooling.notify` helper, and a check's name is its key in the
`notifications` document, its row in that file, and its name in the account. A
pinger that dies fails the pull request instead of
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
table above — `uv run --locked --all-packages homelab-tooling notify-sync --assert`
compares them.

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
uv run --locked --all-packages homelab-tooling notify-sync --assert     # HEALTHCHECKS_API_KEY in the environment
```

`--assert` fails on a declared check the account lacks, and on a period or grace
that drifted; a check in the account that the declaration does not name is a
`note` (delete it, or add the row) and fails only under `--strict`. The daily
workflow runs it beside the fleet probe, and an assert failure pings
`smoresnet-fleet`'s `/fail` so the assertion pages rather than only reddening a run.

Rotating anything here is one edit plus one stage: the check urls are
`hosts.server.notifications` in `units/materia/state/secrets/vault.yml` (§3.2), the edge's copy is staged by hand
and must carry `smoresnet-boot:` (§ its own runbook), and the account is compared by
`--assert`. The table declares `smortress-data` and `data-health` probes it,
but no URL key exists in the vault yet; provisioning that URL is an operator
follow-up, and the undeclared `smortress-restic` key was pruned. Prove the plane
once a host is deployed: stop a planned app and read the push inside five
minutes (§4.3 does exactly that), then start a backup service whose target
mount or source path is unavailable and read the second.

## 5. Applications and agents

Component local checks and per-application state, network and backup notes are
in [`units/materia/README.md`](../materia/README.md); this runbook keeps the live apply,
upgrade and proof steps.

### 5.1 Publish the images this repository builds

Third-party applications run from their exact upstream references through the
local Zot cache. The policy accepts each exact repository without a signature,
and nothing is copied or signed for them. Only the four images this repository
builds ride the signed publish path:

```sh
gh workflow run publish.yml --repo smores56/homelab
gh run watch --repo smores56/homelab
```

A green run prints each built image's row for `homelab-tooling quadlet-images`.
**Make each GHCR package public and confirm the unauthenticated inspect answers
before the host image that names it is deployed**: a private package is a failed
pull on the first boot.

The Zot cache is the only place an upstream tag is rechecked. Its config is
`units/materia/state/components/zot/config.json`, its storage is `/var/lib/cache/zot`, and its
listener is loopback only. It is a cache, not a registry of record: a failed Zot
makes the next pull fall back to the primary registry, and losing the cache costs
a slower pull, never a boot.

**Immich moves to the upstream `release` tag with the direct path**: server and
machine learning follow that tag, and the Postgres row is held at
`17-vectorchord1.5.0` because the extension set is the database format. The live
cutover updates `vector` and `vchord`, upgrades Immich, and keeps the old v3.0.3
tags and the `17-vectorchord0.4.3-pgvector0.8.1` image for rollback until it
passes (5.12).

### 5.2 Deploy a Quadlet or unit change

Application Quadlets, component services and timers, component configs and
backup profiles are native Materia component state under
`units/materia/state/components/`, not image content. A change there lands by merging
it; `materia-update.service` applies it on the next timer run or on demand
(`sudo systemctl start materia-update.service`), and the component manifest's
`RestartedBy` rows restart only the resources that changed. A boot-plane systemd
unit or image-shipped config is image content: publish it, let the 03:00 window
stage it (or run `sudo systemctl start image-update.service`), and reboot into
the deployment. On the host after an apply or boot:

```sh
sudo systemctl start image-update.service    # run the image update window now
sudo systemctl reboot
```

The boot recreates the image units whose files changed; Materia recreates a
component network whose file changed with its `NetworkDeleteOnStop=true`
contract. `agent-jmap.container` sets `Pull=always`, so starting or restarting
the adapter resolves the published `ghcr.io/smores56/homelab/agent-jmap:latest`
tag instead of reusing a stale local image until the next `podman auto-update`;
`AutoUpdate=registry` remains alongside it. Confirm the generated unit carries
the pull:

```sh
systemctl show agent-jmap.service -p ExecStart | grep -q -- '--pull always'
```

Read the generator and the containers:

```sh
journalctl -b | grep -i quadlet-generator
systemctl list-units --all 'immich-*' 'opdshelf*' 'syncthing*' 'navidrome*'
sudo podman ps --format '{{.Names}} {{.Status}}'
```

Read the generator's own errors first: a container whose network file is missing
is dropped with `requested Quadlet unit <name>.network was not found`.
`immich-server`, `immich-postgres`, `immich-valkey`,
`immich-machine-learning`, `opdshelf`, `syncthing` and `navidrome` should all be
`Up`.

`/etc/containers/systemd` is mutable and survives a `bootc` update, and Quadlet
reads it before `/usr/share/containers/systemd`; Materia installs each component
under `/etc/containers/systemd/<component>/`. Never leave a whole `.container`
in `/etc` for a component name: the generator reads `/etc` first, so a stale
copy shadows the component's unit without a word. A per-host boot-plane
change is a `<name>.container.d/20-*.conf` drop-in. The new `syncthing` recovery
group has no backup snapshot until its first run:

```sh
sudo systemctl start files-backup-ssd.service files-backup-hdd.service files-backup-r2.service
```

The Immich dump is the photos backup service's snapshot hook, so each
`photos-backup-<target>.service` writes a fresh dump before taking its snapshot;
the standalone `immich-dump.timer` still writes one at 21:00. **A failed dump
leaves the previous one in place** and fails the photos backup before its
snapshot, so a red dump unit means the repositories carry a stale database; the
dump is root-only and is in no other copy.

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

The gateway broker and egress proxy are digest-pinned third-party Quadlets whose
image is not in Zot, so the bootc server image carrying the
`cr.agentgateway.dev/agentgateway` trust entry must be deployed before either
starts. Deploy that image first (§5.2), reboot into it, and prove the entry:

```sh
jq -e '.transports.docker["cr.agentgateway.dev/agentgateway"][0].type == "insecureAcceptAnything"' \
  /etc/containers/policy.json
```

Expected output is `true`. Confirm the signed `agent-jmap`, `assistant` and
`agent-runtime` images have been published by `publish.yml` (§5.1).

Preflight the dedicated bridge subnets before Materia creates them; every
existing Podman network and every container address must avoid the blocks and
fixed addresses:

```sh
sudo podman network ls
sudo podman network inspect --format '{{.Name}} {{range .Subnets}}{{.Subnet}} {{end}}' \
  $(sudo podman network ls -q)
sudo podman inspect --format '{{.Name}} {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' \
  $(sudo podman ps -aq) 2>/dev/null |
  grep -E '10\.89\.(75\.[0-3]|76\.[0-3]|77\.[2-3]|78\.[2-3]|79\.[2-3]|80\.[2-3])( |$)' || true
```

The network inspect output must not contain `10.89.75.0/24`, `10.89.78.0/24`,
`10.89.76.0/24`, `10.89.77.0/24`, `10.89.79.0/24` or `10.89.80.0/24`, and the
address filter must print nothing. If a block is occupied, stop, move the
constants and tests to the next free blocks, and merge that change before
applying the component; do not reuse a live subnet.

Validate the units and generated services:

```sh
systemd-analyze verify units/hosts/server/state/systemd/nvidia-cdi.service
sudo /usr/lib/systemd/system-generators/podman-system-generator -dryrun -v 2>&1 |
  grep -E 'agent(config|gateway|jmap|local|model|proxy|immich|egress|-tools)'
```

Both Fastmail collector units are enabled after the cutover:
`agent-mail-stream.service` runs the stream against `imap.fastmail.com:993` as
`sam.mohr@fastmail.com` with `--password-file
/run/secrets/agent-fastmail-app-password`, and `agent-collect-calendar.service`
runs the `calendar` subcommand against the discovery root
`https://caldav.fastmail.com/dav/` with the same collectors-only secret at
`/run/secrets/agent-fastmail-app-password`. Only those two units mount
`materia-agent-fastmail-app-password`; only `agentgateway` mounts
`materia-agent-fastmail-api-token`. Prove the rendered definitions:

```sh
for unit in agent-mail-stream.service agent-collect-calendar.service; do
  sudo grep -E 'imap\.fastmail\.com|caldav\.fastmail\.com|agent-fastmail-app-password' \
    "/etc/containers/systemd/agent/$unit"
done
```

Expected: the mail stream names `imap.fastmail.com:993` and
`/run/secrets/agent-fastmail-app-password`; the calendar service names
`https://caldav.fastmail.com/dav/` and the same secret path. The collectors stay
on the public `systemd-agent-collect` bridge, so this adds no nftables rule;
`agent-mail-stream.service` and `agent-collect-calendar.timer` are enabled, and
`agent-collect-calendar.service` remains a lazy oneshot.

Recreate the image-shipped `agent-local.network` after a change to its options,
then start the component services in dependency order. `agentgateway` starts
first, then the secret-free egress proxy, the JMAP adapter, the model and the
assistant; the coding-agent MCP pair starts its two sealed bridges, the
secret-free egress adapter, and then the credential-holding broker:

```sh
sudo systemctl stop agent-local agent-model
sudo systemctl stop agent-local-network.service
sudo podman network rm systemd-agent-local
sudo systemctl start agent-local-network.service
sudo systemctl start zfs-ready@state-agent-local.service nvidia-cdi.service
sudo nvidia-ctk cdi list                                     # nvidia.com/gpu=all
sudo systemctl start agent-gateway-network.service agent-proxy-network.service \
  agent-immich-network.service agent-jmap-network.service agent-egress-network.service
sudo systemctl start agentgateway.service
sudo systemctl start agentgateway-egress.service
sudo systemctl start agent-jmap.service
sudo systemctl start agent-model.service
sudo systemctl start agent-config.service
sudo systemctl start agent-local.service
sudo systemctl start agent-tools-network.service agent-tools-egress-network.service
sudo systemctl start agentgateway-agents-egress.service
sudo systemctl start agentgateway-agents.service
systemctl is-active agentgateway.service agentgateway-egress.service \
  agent-jmap.service agent-model.service agent-local.service \
  agentgateway-agents.service agentgateway-agents-egress.service
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
```

Every `is-active` row prints `active`; the model server and the personal
assistant answer `Up`. The assistant is an OpenCode server serving its session
API and WebUI from the entrypoint's volume-resident binary; the image bootstrap
is the fallback. The data plane is `smores:smores` and the assistant state is
`assistant:assistant`; the assistant host home is `0700 assistant:assistant` and the state dataset root is `0750`, while the app-owned feeds stay `1000:1000`.
A `Permission denied` under `/opt/data` means a restore left the
tree root-owned: `chown -R assistant:assistant` it, never widen the mode.

A template change reaches an already-seeded deployment at the next boot: the
seed installs `opencode.json` and `AGENTS.md` `0444` every time, replacing an
edit to the live copy. `service.json` is refreshed the same way. The
local model authenticates nothing, so the OpenCode login shell is the proof.

The agent component template also fixes the assistant's surface: policies
deny every provider except `local`, every MCP server except `gateway`, every
skill, the browser, rune, subagent and `webfetch` tools; built-in `websearch`
with provider `tinyfish` is enabled; the built-in build, plan, general and
explore agents are disabled. Policies apply after a client's session approvals,
so the desktop app cannot grant the browser to an assistant session.

```sh
sudo rm /var/lib/state/agent/local/.config/opencode/opencode.json
sudo systemctl restart agent-config.service agent-local.service
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
```

Inspect the listening sockets inside each container's network namespace; the
broker image has no shell, so use the host's `ss` in the container namespace.
The assistant broker must expose only `10.89.75.2:18011`, the assistant egress
proxy only `10.89.78.2:18012`, the JMAP adapter only `10.89.77.3:18013`, the
coding-agent broker only `10.89.79.2:18014` and `10.89.79.2:18015`, and the
coding-agent egress adapter only `10.89.80.3:18016` and `10.89.80.3:18017` — no
`0.0.0.0`, no admin/readiness/stats port, and no port-443 socket (the egress
config's port-443 TLS bind is `mode: internal`, routing-only, and opened
in-process by CONNECT):

```sh
for name in agentgateway agentgateway-egress agent-jmap \
  agentgateway-agents agentgateway-agents-egress; do
  pid=$(sudo podman inspect -f '{{.State.Pid}}' "$name")
  printf '== %s listeners\n' "$name"
  sudo nsenter -t "$pid" -n ss -ltnH
done
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = 10.89.75.2:18011
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-egress)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = 10.89.78.2:18012
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agent-jmap)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = 10.89.77.3:18013
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-agents)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = "$(printf '%s\n%s\n' \
  10.89.79.2:18014 10.89.79.2:18015)"
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-agents-egress)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = "$(printf '%s\n%s\n' \
  10.89.80.3:18016 10.89.80.3:18017)"
```

All five `test` commands print nothing and exit 0; each container has exactly
its fixed listening sockets. Check the IPv4 and IPv6 routing
tables in the broker and proxy namespaces. The broker has no default route on
any of its three dedicated no-default-route bridges; the egress proxy's only
default route exits the `agent-egress` bridge and its `agent-proxy.network`
interface has no default route; neither namespace has a default or unfiltered
IPv6 route:

```sh
for name in agentgateway agentgateway-egress agentgateway-agents agentgateway-agents-egress; do
  pid=$(sudo podman inspect -f '{{.State.Pid}}' "$name")
  printf '== %s IPv4 routes\n' "$name"
  sudo nsenter -t "$pid" -n cat /proc/net/route
  printf '== %s IPv6 routes\n' "$name"
  sudo nsenter -t "$pid" -n cat /proc/net/ipv6_route
done
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway)" \
  -n cat /proc/net/route | awk '$2 == "00000000" && $8 == "00000000"' # no output
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-egress)" \
  -n cat /proc/net/route | awk '$2 == "00000000" && $8 == "00000000" {print $1, $3}'
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-agents)" \
  -n cat /proc/net/route | awk '$2 == "00000000" && $8 == "00000000"' # no output
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-agents-egress)" \
  -n cat /proc/net/route | awk '$2 == "00000000" && $8 == "00000000" {print $1, $3}'
sudo podman inspect -f '{{range $name, $net := .NetworkSettings.Networks}}{{$name}} {{$net.IPAddress}} {{$net.Gateway}}{{"\n"}}{{end}}' \
  agentgateway-egress agentgateway-agents-egress
for name in agentgateway agentgateway-egress agentgateway-agents agentgateway-agents-egress; do
  if sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' "$name")" \
    -n cat /proc/net/ipv6_route | grep -E '^0{32} 00' | grep -qv ' lo$'; then
    echo "unexpected IPv6 default route: $name"
  fi
done
```

The assistant and coding-agent brokers' `/proc/net/route` list only their
connected bridge routes and no `00000000 00000000` line; each egress container
lists its internal connected routes and one default whose interface maps to
`agent-egress.network` in the inspect output (its gateway is that bridge's
gateway), never to `agent-proxy.network` or `agent-tools-egress.network`.
Neither `/proc/net/ipv6_route` output has a default route on a non-loopback
interface (the kernel's unreachable `lo` entry is ignored); the final loop
prints nothing unless an IPv6 default route exists.

Prove every dedicated-bridge member holds its assigned fixed address; the
dynamic bridges keep their allocated addresses:

```sh
for name in agentgateway agentgateway-egress agentgateway-agents \
  agentgateway-agents-egress agent-jmap agent-local agent-model immich-server; do
  printf '== %s addresses\n' "$name"
  sudo podman inspect -f '{{range $name, $net := .NetworkSettings.Networks}}{{$name}} {{$net.IPAddress}}{{"\n"}}{{end}}' "$name"
done
sudo podman network inspect systemd-agent-gateway systemd-agent-proxy \
  systemd-agent-tools systemd-agent-tools-egress \
  systemd-agent-immich systemd-agent-jmap |
  jq -r '.[] | [.name, (.subnets | map(.subnet) | join(",")),
    (.ipv6_enabled | tostring), (((.options // {}) | .no_default_route) // "")] | @tsv'
```

Expected fixed address rows: `systemd-agent-gateway 10.89.75.2`,
`systemd-agent-immich 10.89.76.2` and `systemd-agent-jmap 10.89.77.2` for
`agentgateway`; `systemd-agent-proxy 10.89.78.2` for `agentgateway-egress`;
`systemd-agent-jmap 10.89.77.3` for `agent-jmap`; `systemd-agent-gateway
10.89.75.3` and `systemd-agent-proxy 10.89.78.3` for `agent-local`;
`systemd-agent-immich 10.89.76.3` for `immich-server`; `systemd-agent-tools
10.89.79.2` and `systemd-agent-tools-egress 10.89.80.2` for
`agentgateway-agents`; `systemd-agent-tools-egress 10.89.80.3` for
`agentgateway-agents-egress`. The final `jq` prints one row per dedicated
bridge with its exact subnet, `false` for `ipv6_enabled`, and `true` for
`no_default_route`.

Prove bridge isolation from peers, the host and the rootless coding sandbox,
and between the broker and proxy. `agent-gateway-network.service`,
`agent-proxy-network.service` and `agent-tools-network.service` load the
`agent_gateway_guard`, `agent_proxy_guard` and `agent_tools_guard` nftables
tables in `ExecStartPost`, dropping host-originated and non-assistant routed
traffic to the fixed listeners; the coding-agent direct listener admits only
host uid 968 and the loopback-published Serve listener admits only host root.
Every probe below must fail; the shell prints an `unexpected reachability` line
only if one succeeds, a `probe failed` line if a container, namespace,
temporary peer or probe command could not run, and a `guard table missing` line
if a network unit's table is absent. Temporary peers use the signed
`agent-runtime` image with `--pull=never` on the named bridge:

```sh
peer_refused() {
  local name=$1 target=$2 pid out
  pid=$(sudo podman inspect -f '{{.State.Pid}}' "$name")
  if [ -z "$pid" ] || [ "$pid" = 0 ]; then
    echo "probe failed: $name has no running pid"
    return
  fi
  if ! out=$(sudo nsenter -t "$pid" -n python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$target" 2>&1); then
    if [ "$out" = connected ]; then
      echo "unexpected reachability: $name -> $target"
    else
      echo "probe failed: $name -> $target: $out"
    fi
  fi
}
network_refused() {
  local network=$1 target=$2 out
  if ! out=$(sudo podman run --rm --pull=never --network "$network" \
    ghcr.io/smores56/homelab/agent-runtime:latest \
    python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$target" 2>&1); then
    if [ "$out" = connected ]; then
      echo "unexpected reachability: $network -> $target"
    else
      echo "probe failed: $network -> $target: $out"
    fi
  fi
}
host_refused() {
  local target=$1 out
  if ! out=$(python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$target" 2>&1); then
    if [ "$out" = connected ]; then
      echo "unexpected reachability: host -> $target"
    else
      echo "probe failed: host -> $target: $out"
    fi
  fi
}
coding_refused() {
  local target=$1 out
  if ! out=$(sudo -u agent -H env -C /var/home/agent HOME=/var/home/agent \
    XDG_RUNTIME_DIR="/run/user/$(id -u agent)" podman exec agent-coding python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$target" 2>&1); then
    if [ "$out" = connected ]; then
      echo "unexpected reachability: agent-coding -> $target"
    else
      echo "probe failed: agent-coding -> $target: $out"
    fi
  fi
}
for table in agent_gateway_guard agent_proxy_guard agent_tools_guard; do
  sudo nft list table inet "$table" >/dev/null ||
    echo "guard table missing: $table"
done
for target in 10.89.75.2:18011 10.89.78.2:18012; do
  host_refused "$target"
  coding_refused "$target"
done
for target in 10.89.79.2:18014 10.89.79.2:18015; do
  coding_refused "$target"
done
for target in 10.89.75.2:18011 10.89.78.2:18012 10.89.76.2:18011 10.89.77.2:18011; do
  for name in agent-model immich-server agent-jmap; do
    peer_refused "$name" "$target"
  done
done
for target in 10.89.79.2:18014 10.89.79.2:18015; do
  for name in agent-model immich-server agent-jmap agent-local; do
    peer_refused "$name" "$target"
  done
done
for net in systemd-agent-egress systemd-immich systemd-agent-immich systemd-agent-jmap \
  systemd-agent-tools systemd-agent-tools-egress; do
  for target in 10.89.75.2:18011 10.89.78.2:18012 10.89.76.2:18011 10.89.77.2:18011 \
    10.89.79.2:18014 10.89.79.2:18015; do
    network_refused "$net" "$target"
  done
done
broker_pid=$(sudo podman inspect -f '{{.State.Pid}}' agentgateway)
proxy_pid=$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-egress)
if [ -z "$broker_pid" ] || [ "$broker_pid" = 0 ]; then
  echo "probe failed: agentgateway has no running pid"
elif ! out=$(sudo nsenter -t "$broker_pid" -n python3 -c '
import socket
try:
    socket.create_connection(("10.89.78.2", 18012), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' 2>&1); then
  if [ "$out" = connected ]; then
    echo "unexpected reachability: broker -> proxy"
  else
    echo "probe failed: broker -> proxy: $out"
  fi
fi
if [ -z "$proxy_pid" ] || [ "$proxy_pid" = 0 ]; then
  echo "probe failed: agentgateway-egress has no running pid"
elif ! out=$(sudo nsenter -t "$proxy_pid" -n python3 -c '
import socket
try:
    socket.create_connection(("10.89.75.2", 18011), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' 2>&1); then
  if [ "$out" = connected ]; then
    echo "unexpected reachability: proxy -> broker"
  else
    echo "probe failed: proxy -> broker: $out"
  fi
fi
```

From the assistant, the Immich and JMAP bridge addresses are unreachable, and
direct arbitrary egress fails because it has no default route:

```sh
sudo podman exec -i agent-local python3 - <<'PYEOFLOCAL'
import socket
for host, port in (("10.89.76.3", 2283), ("10.89.77.3", 18013)):
    try:
        socket.create_connection((host, port), 3)
    except OSError as error:
        print(f"refused {host}:{port}: {type(error).__name__}")
    else:
        raise SystemExit(f"unexpected reachability: {host}:{port}")
for host, port in (("1.1.1.1", 443), ("2606:4700:4700::1111", 443)):
    try:
        socket.create_connection((host, port), 3)
    except OSError as error:
        print(f"refused {host}:{port}: {type(error).__name__}")
    else:
        raise SystemExit(f"unexpected direct egress: {host}:{port}")
PYEOFLOCAL
```

Expected four `refused` lines and exit 0. The adapter's only listener was proved
above; from the broker namespace its health probe answers:

```sh
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway)" -n \
  curl -fsS http://10.89.77.3:18013/healthz
```

Expected `{"status": "ok"}`. The assistant's loopback published port and bridge
DNS still work on the no-default-route bridges:

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
sudo podman exec agent-local python3 -c \
  'import socket; print(socket.gethostbyname("agent-model"))'
sudo podman exec agent-local curl -fsS http://agent-model:8080/v1/models |
  jq -e '.data[0].id == "local-agent"'
```

Expected `200`, an IPv4 address, and `true`.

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

### 5.6 Check the agent Serve route, gateway tools and search

The personal assistant is an OpenCode server in the `agent-local` container:
`svc:assistant` fronts `127.0.0.1:49376`, and `svc:agent` is the coding server
on 49374. The agentgateway MCP broker and egress proxy publish no host port: a
tailnet path would let any device spend the brokered credentials or search key.
The retired general Services (`127.0.0.1:18007`) and the hosted proxy on 18003
are gone; `tailscale-serve` prunes them on its next run.

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://assistant.<tailnet>.ts.net/
cfg=$(umask 077; mktemp)
sudo podman secret inspect --showsecret --format '{{.SecretData}}' \
  materia-agent-assistant-password |
  sed 's/^/user = "opencode:/; s/$/"/' >"$cfg"
curl -fsS -K "$cfg" -o /dev/null https://assistant.<tailnet>.ts.net/api/info
rm -f "$cfg"
```

The first call answers `200` with the OpenCode login shell; `/api/info` answers
only with the password the seed wrote into `service.json`, and the config file
keeps it out of curl's argv.

The assistant's config names only the `gateway` remote MCP server at
`http://10.89.75.2:18011/mcp` with OAuth and codemode off, enables built-in
`websearch` with provider `tinyfish`, and denies `webfetch`. `agent-local`
carries the TinyFish key directly as the environment secret
`Secret=materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY` and the
egress proxy environment `HTTPS_PROXY=http://10.89.78.2:18012` and
`NO_PROXY=agent-model,localhost,127.0.0.1,::1,agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2`.
The search key belongs to the assistant process, not `service.json`: prove the
file still holds only the port, password and `SHELL`, the config and
instructions are read-only, and the container environment carries the key
without printing it:

```sh
sudo stat -c '%a' /var/lib/state/agent/local/.config/opencode/opencode.json
sudo stat -c '%a' /var/lib/state/agent/local/.config/opencode/AGENTS.md
sudo stat -c '%u:%g %a' /var/lib/state/agent/local/.config/opencode/service.json
sudo jq -e '(.port == 49376) and
  ((keys | sort) == ["env", "password", "port"]) and
  (.password | type == "string" and length > 0) and
  (.env | keys == ["SHELL"]) and .env.SHELL == "/bin/bash"' \
  /var/lib/state/agent/local/.config/opencode/service.json
sudo jq -e '.websearch == {"provider": "tinyfish"} and
  (.mcp.servers | keys == ["gateway"]) and
  .mcp.servers.gateway.type == "remote" and
  .mcp.servers.gateway.url == "http://10.89.75.2:18011/mcp" and
  .mcp.servers.gateway.oauth == false and
  .mcp.servers.gateway.codemode == false and
  (.policies | any(.action == "tool.use" and .resource == "webfetch:*" and .effect == "deny"))' \
  /var/lib/state/agent/local/.config/opencode/opencode.json
sudo podman exec agent-local sh -c '
  test -n "$TINYFISH_API_KEY" &&
  test "$HTTPS_PROXY" = http://10.89.78.2:18012 &&
  test "$NO_PROXY" = agent-model,localhost,127.0.0.1,::1,agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2 &&
  printf "env-ok\n"'
```

Expected: `444`, `444`, `967:967 600`, then two `true` lines and `env-ok`
(never print the key). `AGENTS.md` limits built-in websearch to public or
general terms and forbids putting `/srv` content, paths, emails or private notes
in a query.

The gateway broker serves one MCP endpoint at
`http://10.89.75.2:18011/mcp`. From the assistant container, list tools and run
safe read/write probes. All scratch names carry a timestamp; the script prints
only counts and field names, never mail content.

```sh
sudo podman exec -i agent-local python3 - <<'PYMCP'
import http.client
import json
import time

HOST = "10.89.75.2"
PORT = 18011
IMMICH = [
    "immich_album_list", "immich_album_create", "immich_album_rename",
    "immich_album_delete", "immich_album_add_asset", "immich_album_remove_asset",
    "immich_asset_search",
]
MAIL = [
    "mail_folder_list", "mail_folder_create", "mail_folder_rename",
    "mail_folder_delete",
]
BASE = IMMICH + MAIL
stamp = str(int(time.time()))
session = None
counter = 0
conn = http.client.HTTPConnection(HOST, PORT, timeout=60)

def post(payload):
    global session, counter
    counter += 1
    if "id" in payload and payload["id"] is None:
        payload["id"] = counter
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    conn.request("POST", "/mcp", body=json.dumps(payload), headers=headers)
    response = conn.getresponse()
    body = response.read().decode()
    session = response.getheader("Mcp-Session-Id") or session
    if response.status >= 300:
        if response.getheader("Content-Type", "").startswith("application/json") and body:
            rejected = json.loads(body)
            if isinstance(rejected, dict) and "error" in rejected:
                return rejected
        raise SystemExit(f"MCP HTTP {response.status}: {body[:200]}")
    if not body:
        return {}
    if response.getheader("Content-Type", "").startswith("text/event-stream"):
        messages = [
            json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")
        ]
        return messages[-1] if messages else {}
    return json.loads(body)

def rpc(method, params=None):
    return post({
        "jsonrpc": "2.0", "id": None, "method": method, "params": params or {},
    })

def content_text(result):
    return "\n".join(
        item.get("text", "") for item in result.get("content", []) if isinstance(item, dict)
    )

def payload_of(result):
    text = content_text(result)
    if text:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    structured = result.get("structuredContent")
    if isinstance(structured, (dict, list)):
        return structured
    return None

def error_message(value):
    if isinstance(value, dict):
        error = value.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str):
                return message
        message = value.get("message")
        if isinstance(message, str):
            return message
    return ""

def call(name, arguments=None):
    reply = rpc("tools/call", {"name": name, "arguments": arguments or {}})
    if "error" in reply:
        raise SystemExit(f"{name} failed: {reply['error']}")
    result = reply.get("result", {})
    text = content_text(result)
    data = payload_of(result)
    if result.get("isError"):
        raise SystemExit(f"{name} returned isError: {text[:200]}")
    if isinstance(data, dict) and "error" in data:
        raise SystemExit(f"{name} returned error: {error_message(data)[:200]}")
    return data

def list_data(value, label):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and set(value) == {"data"} and isinstance(value["data"], list):
        return value["data"]
    raise SystemExit(f"{label} did not return a list")

def expect_refused(name, arguments, fragment):
    reply = rpc("tools/call", {"name": name, "arguments": arguments or {}})
    if "error" in reply:
        if fragment is None:
            return
        raise SystemExit(
            f"{name} failed with a protocol error, not {fragment!r}: {reply['error']}"
        )
    result = reply.get("result", {})
    text = content_text(result)
    data = payload_of(result)
    message = error_message(data) if isinstance(data, dict) else ""
    if result.get("isError"):
        shown = f"{message}\n{text}"
        if fragment is None or fragment in shown:
            return
        raise SystemExit(
            f"{name} refused with unexpected error, not {fragment!r}: {shown[:200]}"
        )
    if isinstance(data, dict) and "error" in data:
        if fragment is not None and fragment in message:
            return
        raise SystemExit(
            f"{name} refused with unexpected error, not {fragment!r}: {message[:200]}"
        )
    raise SystemExit(f"{name} was not refused: {text[:200]}")

post({
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "homelab-proof", "version": "0.1"},
    },
})
post({"jsonrpc": "2.0", "method": "notifications/initialized"})
listing = rpc("tools/list")
if "error" in listing:
    raise SystemExit(f"tools/list failed: {listing['error']}")
names = sorted(item["name"] for item in listing.get("result", {}).get("tools", []))
expected = sorted(BASE)
if names != expected:
    raise SystemExit(f"unexpected tools: {names!r} != {expected!r}")
if any("asset_delete" in name or "delete_asset" in name for name in names):
    raise SystemExit("asset deletion tool is exposed")
if any("sieve" in name or "calendar" in name for name in names):
    raise SystemExit("Sieve or calendar tool is exposed")
print("tools", len(names))
print("no-sieve-calendar-tools")
expect_refused("immich_asset_delete", {}, None)
print("unlisted-tool-refused")

albums = list_data(call("immich_album_list"), "immich_album_list")
search = call("immich_asset_search", {"body": {"query": "homelab"}})
print("immich-list-search", len(albums), type(search).__name__)
scratch_album = f"homelab-gateway-proof-{stamp}"
created_album = call("immich_album_create", {"body": {"albumName": scratch_album}})
album_id = created_album.get("id") if isinstance(created_album, dict) else None
if not isinstance(album_id, str) or not album_id:
    raise SystemExit("immich_album_create returned no id")
renamed_album = call("immich_album_rename", {
    "path": {"album_id": album_id},
    "body": {"albumName": scratch_album + "-renamed"},
})
if not isinstance(renamed_album, dict) or renamed_album.get("id") != album_id:
    raise SystemExit("immich_album_rename did not return the album")
call("immich_album_delete", {"path": {"album_id": album_id}})
print("immich-album-lifecycle")

folders = list_data(call("mail_folder_list"), "mail_folder_list")
inbox = next(
    (
        folder for folder in folders
        if isinstance(folder, dict) and folder.get("role") == "inbox"
    ),
    None,
)
if inbox is None:
    raise SystemExit("no inbox role folder found")
expect_refused(
    "mail_folder_delete",
    {"path": {"id": inbox["id"]}},
    "cannot delete a system or role mail folder",
)
non_system_non_empty = next((
    folder for folder in folders
    if isinstance(folder, dict)
    and folder.get("role") is None
    and folder.get("totalEmails", 0) > 0
), None)
if non_system_non_empty is not None:
    expect_refused(
        "mail_folder_delete",
        {"path": {"id": non_system_non_empty["id"]}},
        "still has",
    )
scratch_mail = f"homelab-gateway-proof-{stamp}"
created_folder = call("mail_folder_create", {"body": {"name": scratch_mail}})
folder_id = created_folder.get("id") if isinstance(created_folder, dict) else None
if not isinstance(folder_id, str) or not folder_id:
    raise SystemExit("mail_folder_create returned no id")
renamed_folder = call("mail_folder_rename", {
    "path": {"id": folder_id},
    "body": {"name": scratch_mail + "-renamed"},
})
if not isinstance(renamed_folder, dict) or renamed_folder.get("id") != folder_id:
    raise SystemExit("mail_folder_rename did not return the folder")
call("mail_folder_delete", {"path": {"id": folder_id}})
print("mail-folder-lifecycle", len(folders))

PYMCP
```

The script passes OpenAPI path parameters under `path` and JSON request bodies
under `body` (the nested schema agentgateway v1.8.1 exposes for OpenAPI tools),
unwraps array results from `{"data": ...}`, and treats an HTTP 4xx JSON
`{"error": ...}` body as a failed call even when the gateway returns it as a
normal MCP result.

Expected output: `tools 11`, `no-sieve-calendar-tools`,
`unlisted-tool-refused`, `immich-list-search ...`, `immich-album-lifecycle`, and
`mail-folder-lifecycle ...`. The script refuses asset-deletion names, any Sieve
or calendar tool name, and system-role mail folder deletion with the expected
refusal text, and leaves no scratch album or folder behind. The 11 tools are
exactly the seven Immich tools plus the four Fastmail mail-folder tools;
calendar reads stay on the collector feed and filtering stays in Fastmail's web
UI.

The `agent-jmap` adapter is secret-free at rest and listens only on
`10.89.77.3:18013`; its only listener and broker health probe were proved in
§5.5. Run the authenticated, read-only Fastmail JMAP session probe before
relying on the mail folder tools. It reads the token from the file named by
`FASTMAIL_API_TOKEN_FILE` when set, or from the existing
`materia-agent-fastmail-api-token` Podman secret otherwise, without printing
it; it checks the fixed session origin, mail capability, primary mail account,
the allowed `apiUrl` host, `Mailbox/get` and advertised mailbox roles. If mail
JMAP is unavailable, stop before retiring the old media state or completing
cutover and re-plan.

```sh
sudo python3 - <<'PYJMAP'
import http.client
import json
import os
import re
import subprocess
import urllib.parse

SESSION_ORIGIN = "https://api.fastmail.com"
SESSION_HOST = "api.fastmail.com"
REGIONAL_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.api\.fastmail\.com$")
MAIL = "urn:ietf:params:jmap:mail"
token_file = os.environ.get("FASTMAIL_API_TOKEN_FILE")
if token_file:
    with open(token_file, encoding="utf-8") as handle:
        token = handle.read().strip()
else:
    token = subprocess.check_output(
        [
            "podman", "secret", "inspect", "--showsecret", "--format", "{{.SecretData}}",
            "materia-agent-fastmail-api-token",
        ],
        text=True,
    ).strip()
if not token:
    raise SystemExit("Fastmail API token is empty")

def request(host, method, path, body=None):
    conn = http.client.HTTPSConnection(host, 443, timeout=30)
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    payload = response.read()
    status = response.status
    conn.close()
    return status, payload

session_path = "/jmap/session"
status, body = request(SESSION_HOST, "GET", session_path)
if status == 404:
    session_path = "/.well-known/jmap"
    status, body = request(SESSION_HOST, "GET", session_path)
print("session_http_status", status)
if status != 200:
    raise SystemExit("Fastmail JMAP session failed; stop before the gateway cutover")
session = json.loads(body)
print("session_url", SESSION_ORIGIN + session_path)
capabilities = session.get("capabilities", {})
primary = session.get("primaryAccounts", {})
accounts = session.get("accounts", {})
print("capabilities", sorted(capabilities))
print("primary_accounts", {
    key: value for key, value in primary.items() if key in (MAIL,)
})
def account_for(capability):
    if capability not in capabilities:
        return None
    account = primary.get(capability)
    if not isinstance(account, str) or not account:
        return None
    raw_account = accounts.get(account)
    if not isinstance(raw_account, dict):
        return None
    account_capabilities = raw_account.get("accountCapabilities")
    if not isinstance(account_capabilities, dict):
        return None
    if capability not in account_capabilities:
        return None
    return account
raw_api_url = session.get("apiUrl")
if not isinstance(raw_api_url, str) or not raw_api_url:
    raise SystemExit("session apiUrl missing; stop before the gateway cutover")
if raw_api_url.startswith("/") and not raw_api_url.startswith("//"):
    api_candidate = SESSION_ORIGIN + raw_api_url
else:
    api_candidate = raw_api_url
api_url = urllib.parse.urlsplit(api_candidate)
allowed_host = api_url.hostname == SESSION_HOST or (
    isinstance(api_url.hostname, str)
    and REGIONAL_HOST.fullmatch(api_url.hostname) is not None
)
if (
    any(
        ord(char) <= 0x20 or ord(char) == 0x7F or char == "\\"
        for char in api_candidate
    )
    or "#" in api_candidate
    or api_url.scheme != "https"
    or not allowed_host
    or api_url.netloc not in (api_url.hostname, f"{api_url.hostname}:443")
    or api_url.username is not None
    or api_url.password is not None
    or not api_url.path.startswith("/")
):
    raise SystemExit("session apiUrl left the allowed Fastmail API origins; stop before the gateway cutover")
api_host = api_url.hostname
api_path = urllib.parse.urlunsplit(("", "", api_url.path, api_url.query, ""))
print("api_url_origin", f"https://{api_host}", "api_url_path", api_url.path)
account = account_for(MAIL)
if account is None:
    raise SystemExit("missing primary mail account; stop before the gateway cutover")
payload = json.dumps({
    "using": ["urn:ietf:params:jmap:core", MAIL],
    "methodCalls": [["Mailbox/get", {"accountId": account}, "0"]],
})
status, body = request(api_host, "POST", api_path, body=payload)
print("Mailbox/get", "http_status", status)
if status != 200:
    raise SystemExit("Mailbox/get failed; stop before the gateway cutover")
method_name, arguments, _call_id = json.loads(body)["methodResponses"][0]
if method_name == "error":
    print("Mailbox/get", "error_type", arguments.get("type"))
    raise SystemExit("Mailbox/get rejected; stop before the gateway cutover")
print("Mailbox/get", "response_fields", sorted(arguments.keys()))
roles = sorted({
    mailbox["role"]
    for mailbox in arguments.get("list", [])
    if isinstance(mailbox, dict)
    and isinstance(mailbox.get("role"), str)
    and mailbox["role"]
})
print("Mailbox/get", "roles", roles)
PYJMAP
```
Expected `session_http_status 200`, a `capabilities` list containing the mail
capability, a primary account for it, an `api_url_origin` on `api.fastmail.com`
or one regional `*.api.fastmail.com` label, and `Mailbox/get http_status 200`
with its response fields and advertised mailbox `roles`. The script never prints
the token or message content.

The egress proxy admits only TLS SNI `agent.tinyfish.ai` pinned to
`agent.tinyfish.ai:443` on CONNECT `10.89.78.2:18012`; the internal TLS 443 bind
is routing-only and opens no OS socket. From inside `agent-local`, prove the
allowed tunnel and the wrong-SNI refusal on the same allowed host:

```sh
sudo podman exec agent-local sh -c 'timeout 10 openssl s_client \
  -proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443 \
  -servername agent.tinyfish.ai </dev/null 2>&1' |
  grep -E '^(subject=|Verify return code)'
if sudo podman exec agent-local sh -c 'timeout 10 openssl s_client \
  -proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443 \
  -servername other.example </dev/null 2>&1' |
  grep -q '^subject=CN=agent.tinyfish.ai$'; then
  echo 'unexpected: wrong SNI was accepted'
fi
```

The first block must print `subject=CN=agent.tinyfish.ai` and
`Verify return code: 0 (ok)`; the second block prints nothing. The proxy refuses
wrong SNI by closing before a certificate is presented, and OpenSSL's bare
`Verify return code: 0 (ok)` on that EOF is not a success signal without the
allowed subject. Then prove each bypass fails: an unlisted host, another port, an
absolute-form HTTP request, IP-literal CONNECT targets, and following a redirect
from the allowed host to another host. The allowed host root answers a 307 to
another hostname, so inspect its `Location` first and then confirm the followed
redirect is refused; each loop probe must exit non-zero (`0` is a failure):

```sh
sudo podman exec agent-local curl -sS --max-time 10 -D - -o /dev/null \
  -x http://10.89.78.2:18012 https://agent.tinyfish.ai/ | grep -i '^location:'
for probe in \
  "curl -fsS --max-time 5 -o /dev/null -x http://10.89.78.2:18012 https://example.com/" \
  "curl -fsS --max-time 5 -o /dev/null -x http://10.89.78.2:18012 https://agent.tinyfish.ai:8443/" \
  "curl -fsS --max-time 5 -o /dev/null -x http://10.89.78.2:18012 http://example.com/" \
  "curl -fsS --max-time 5 -o /dev/null -x http://10.89.78.2:18012 https://1.1.1.1/" \
  "curl -fsS --max-time 5 -o /dev/null -x http://10.89.78.2:18012 https://[2606:4700:4700::1111]/" \
  "curl -fsS --max-time 10 -L -o /dev/null -x http://10.89.78.2:18012 https://agent.tinyfish.ai/"; do
  sudo podman exec agent-local sh -c "$probe" >/dev/null 2>&1
  printf '%s exit=%s\n' "$probe" "$?"
done
```

The `Location` is a different hostname (`https://tinyfish.ai/...`), and every
probe line prints a non-zero `exit=` (the unlisted host, wrong port, absolute
form, IPv4/IPv6 literal and redirected second host are all refused; `-f` makes
the proxy's HTTP 405 absolute-form refusal a non-zero curl exit). The direct
socket to `1.1.1.1:443` in §5.5 also fails, so only the pinned TinyFish tunnel
remains reachable. The assistant's `webfetch` deny is part of the config proof
above.

The TinyFish key is a Materia component secret (`components.agent.agent-tinyfish-api-key`).
`agent-local` carries it directly as `TINYFISH_API_KEY` and reaches the public
internet only through `agentgateway-egress` at `http://10.89.78.2:18012`.
Prove the key authenticates OpenCode's `X-API-Key` MCP request form through that
proxy using the container environment, without printing the key or placing it in
argv:

```sh
sudo podman exec -i agent-local python3 - <<'PYKEY'
import json
import os
import urllib.request

payload = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "homelab-proof", "version": "0.1"},
    },
}
request = urllib.request.Request(
    "https://agent.tinyfish.ai/mcp",
    data=json.dumps(payload).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "X-API-Key": os.environ["TINYFISH_API_KEY"],
    },
    method="POST",
)
with urllib.request.urlopen(request, timeout=30) as response:
    body = response.read().decode("utf-8", "replace")
    print("status", response.status, "has_result", '"result"' in body)
PYKEY
```

Expected `status 200 has_result True`; an authentication failure is a stop, and
the key value is never printed. Then ask the assistant, from a paired session or
the WebUI, to run a built-in `websearch` for a public term and prove the live
assistant used it through the egress proxy:

```sh
sudo podman logs agent-local --since 5m 2>&1 | grep -iE 'websearch|tinyfish' | tail -5
sudo podman logs agentgateway-egress --since 5m 2>&1 | tail -5
```

The logs show the built-in websearch call and the egress proxy connection with
no error or refused line; the policies still deny `webfetch`. The search key is
a Materia component secret; a host whose rendered component predates it fails
the controller's vault check before any service changes. Merge the vault entry
and component declaration together, then run:

```sh
sudo systemctl start materia-update.service
sudo systemctl restart agent-local.service
```

After every check in §5.5 and §5.6 passes, remove the retired live media
directory and forget its old snapshots as §6.1 gives. Surviving backup profiles
tag their forget filters by their own unit, so no scheduled retention forgets
snapshots tagged `unit:agent-media`; the operator forgets and prunes every
snapshot carrying that tag from both local and R2 repositories after the live
directory is gone and confirms none remain.

#### Prove the coding-agent agent-tools MCP broker

The coding agent has a separate `agent-tools` remote MCP server on
`http://10.89.79.2:18014/mcp` on smortress and
`https://agent-tools.stonecat-jazz.ts.net/mcp` on smorespro. The broker
`agentgateway-agents` mounts `agent-coding-github-token` and
`agent-tinyfish-api-key` as 0400 files and listens only on
`10.89.79.2:18014` and `10.89.79.2:18015`; `agentgateway-agents-egress` is
secret-free and forwards exact `/mcp` requests from `10.89.80.3:18016` and
`10.89.80.3:18017` to `api.githubcopilot.com` and `agent.tinyfish.ai`. The
coding container, home and config contain neither secret, no `gh` binary and no
legacy token file. Tailscale Serve advertises `svc:agent-tools` on 443 targeting
`http://127.0.0.1:18015` for smorespro; smortress uses its guarded direct
listener.

On smortress prove the listeners, fixed addresses and guard are loaded; the
listener/address proof in §5.5 must show `systemd-agent-tools 10.89.79.2`,
`systemd-agent-tools-egress 10.89.80.2` and `systemd-agent-tools-egress
10.89.80.3` and no host/default route on the broker or egress adapter:

```sh
sudo nft list table inet agent_tools_guard
sudo systemctl is-active agent-tools-network.service agent-tools-egress-network.service \
  agentgateway-agents.service agentgateway-agents-egress.service
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-agents)" \
  -n ss -ltnH
sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-agents-egress)" \
  -n ss -ltnH
tailscale serve status --json | jq '.Services["svc:agent-tools"]'
```

The listener output is exactly `10.89.79.2:18014` and `10.89.79.2:18015` for
the broker and exactly `10.89.80.3:18016` and `10.89.80.3:18017` for the
adapter; the Serve entry names `http://127.0.0.1:18015`. Prove the guard's
negative paths on smortress: host owner and host root must not reach the direct
listener, and routed peers must not reach either listener (the network probes in
§5.5 cover the sealed bridges):

```sh
agent_tools_probe() {
  out=$("$@" 2>&1)
  status=$?
  if [ "$status" -ne 0 ]; then
    printf 'probe failed: %s: %s\n' "$label" "$out" >&2
  elif [ "$out" = refused ]; then
    printf '%s\n' "$label"
  else
    printf 'unexpected reachability: %s\n' "$label" >&2
  fi
}
for target in 10.89.79.2:18014 10.89.79.2:18015; do
  label=agent-tools-host-refused
  agent_tools_probe sudo -u smores -- python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    print("refused")
else:
    print("connected")
' "$target"
done
label=agent-tools-host-refused
agent_tools_probe sudo python3 -c '
import socket
try:
    socket.create_connection(("10.89.79.2", 18014), 3)
except OSError:
    print("refused")
else:
    print("connected")
'
for name in agent-model immich-server agent-jmap agent-local; do
  for target in 10.89.79.2:18014 10.89.79.2:18015; do
    label=agent-tools-routed-refused
    agent_tools_probe sudo podman exec "$name" python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    print("refused")
else:
    print("connected")
' "$target"
  done
done
```

The script prints `agent-tools-host-refused` and `agent-tools-routed-refused`
lines only; any `unexpected reachability` or `probe failed` line, or a missing
`agent_tools_guard` table, is a stop.

From inside `agent-coding` on either host, prove the configured endpoint
answers MCP, lists exactly 34 reviewed tools (the 33 GitHub tools plus TinyFish
`search`), performs a safe GitHub read and TinyFish search, and refuses
unlisted tools. The script prints only tool counts and fixed status lines, never
credentials or response bodies:

```sh
case $(uname -n) in
  smortress) agent_tools_url=http://10.89.79.2:18014/mcp ;;
  smorespro) agent_tools_url=https://agent-tools.stonecat-jazz.ts.net/mcp ;;
*) echo 'unknown host' >&2; exit 1 ;;
esac
sudo -u agent -H env -C /var/home/agent HOME=/var/home/agent \
  XDG_RUNTIME_DIR="/run/user/$(id -u agent)" \
  podman exec -i agent-coding python3 - "$agent_tools_url" <<'PYAGENTMCP'
import http.client
import json
import sys
import urllib.parse

url = urllib.parse.urlsplit(sys.argv[1])
if url.scheme not in ("http", "https") or not url.hostname or url.path != "/mcp":
    raise SystemExit("unexpected agent-tools MCP URL")
conn_cls = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
conn = conn_cls(url.hostname, url.port or (443 if url.scheme == "https" else 80), timeout=60)
EXPECTED = sorted([
    "get_me", "get_file_contents", "search_code", "search_commits",
    "search_repositories", "search_issues", "search_pull_requests",
    "get_commit", "list_commits", "list_branches", "create_branch",
    "push_files", "create_or_update_file", "delete_file", "create_pull_request",
    "update_pull_request", "update_pull_request_branch", "pull_request_read",
    "list_pull_requests", "pull_request_review_write",
    "add_comment_to_pending_review", "add_reply_to_pull_request_comment",
    "merge_pull_request", "issue_read", "issue_write", "list_issues",
    "add_issue_comment", "update_issue_comment", "update_issue_status",
    "sub_issue_write", "get_label", "list_issue_fields", "list_issue_types",
    "search",
])
session = None
counter = 0

def post(payload):
    global session, counter
    counter += 1
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    conn.request("POST", "/mcp", body=json.dumps(payload), headers=headers)
    response = conn.getresponse()
    body = response.read().decode()
    session = response.getheader("Mcp-Session-Id") or session
    if not body:
        if response.status >= 300:
            raise SystemExit(f"MCP HTTP {response.status}")
        return {}
    if response.getheader("Content-Type", "").startswith("text/event-stream"):
        messages = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
        reply = messages[-1] if messages else {}
    else:
        try:
            reply = json.loads(body)
        except json.JSONDecodeError:
            reply = None
    if response.status >= 300:
        if isinstance(reply, dict) and "error" in reply:
            return reply
        raise SystemExit(f"MCP HTTP {response.status}: {body[:200]}")
    return reply if reply is not None else {}

def rpc(method, params=None):
    return post({"jsonrpc": "2.0", "id": counter + 1, "method": method, "params": params or {}})

def is_refused(reply):
    if "error" in reply:
        return True
    result = reply.get("result", {})
    return bool(result.get("isError"))

post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-03-26", "capabilities": {},
    "clientInfo": {"name": "homelab-agent-mcp-proof", "version": "0.1"},
}})
post({"jsonrpc": "2.0", "method": "notifications/initialized"})
listing = rpc("tools/list")
if "error" in listing:
    raise SystemExit(f"tools/list failed: {listing['error']}")
names = sorted(item["name"] for item in listing.get("result", {}).get("tools", []))
if names != EXPECTED:
    raise SystemExit(f"unexpected tools: {names!r} != {EXPECTED!r}")
print("agent-tools", len(names), "tools")
github = rpc("tools/call", {"name": "get_me", "arguments": {}})
if is_refused(github):
    raise SystemExit(f"GitHub get_me failed: {github}")
print("agent-tools-github-ok")
search = rpc("tools/call", {"name": "search", "arguments": {"query": "homelab"}})
if is_refused(search):
    raise SystemExit(f"TinyFish search failed: {search}")
print("agent-tools-search-ok")
for name, arguments in (
    ("fetch_content", {"url": "https://example.com/"}),
    ("create_repository", {"name": "homelab-agent-tools-proof"}),
):
    reply = rpc("tools/call", {"name": name, "arguments": arguments})
    if not is_refused(reply):
        raise SystemExit(f"{name} was not refused: {reply}")
print("agent-tools-unlisted-refused")
PYAGENTMCP
```

On smortress expected output is `agent-tools 34 tools`,
`agent-tools-github-ok`, `agent-tools-search-ok` and
`agent-tools-unlisted-refused`; on smorespro the same output proves the
`svc:agent-tools` Tailscale Serve route from the laptop. Then prove the
credential boundary on both hosts:

```sh
sudo units/dotfiles/engine/state/scripts/check-agent-boundary.sh
sudo jq -e '(.env | keys) == ["SHELL"]' \
  /var/home/agent/.config/opencode/service.json
sudo test ! -e /var/home/agent/.config/gh/token
sudo test ! -e /var/home/agent/.config/opencode/.env
sudo test ! -e /var/home/agent/.config/shell/env.sh
sudo -u agent -H env -C /var/home/agent HOME=/var/home/agent \
  XDG_RUNTIME_DIR="/run/user/$(id -u agent)" \
  podman exec agent-coding sh -c 'command -v gh >/dev/null 2>&1 && exit 1;
    test -z "${GH_TOKEN:-}" && test -z "${TINYFISH_API_KEY:-}" &&
    test ! -e /run/secrets/agent-coding-github-token &&
    test ! -e /run/secrets/agent-tinyfish-api-key'
```

Expected: `check-agent-boundary: all checks passed on <host>`, `true` from the
`jq` check, and no output from the `test`/container commands. Never print either
secret; rotation of `agent-coding-github-token` restarts only
`agentgateway-agents.service`, while `agent-tinyfish-api-key` rotation restarts
`agent-local.service` and `agentgateway-agents.service`. Keep
`agentgateway-agents-egress.service` secret-free and do not add a host port to
either new container.

### 5.7 Collector sign-ins

Two collectors need a credential this repository cannot invent: the SimpleFIN
access URL, entered in the application's own UI, and the Mozilla account's Sync
session, created once inside a container because its reader has no UI. **The
SimpleFIN access URL embeds the account credentials**: never paste it into a
shell that logs. The mail and calendar collectors hold no session at all: both
read Fastmail with the collectors-only app password that the `agent` component's
Materia secret mount (`agent-fastmail-app-password`) delivers, dialling
`imap.fastmail.com:993` and the CalDAV discovery root
`https://caldav.fastmail.com/dav/` as `sam.mohr@fastmail.com`.

**Every collector is personal-only**: the personal deployment is the only one,
and no collector runs anywhere else. `uidvalidity changed` or `folders
disappeared` is a refusal and not a deletion — the collector exits non-zero and a
human reconciles it.

#### Prepare the mail and calendar feed epoch before cutover

The provider switch is a new feed epoch: Fastmail renumbers IMAP UIDVALIDITY and
may change CalDAV collections, so old folder and calendar ledgers must not be
mixed with Fastmail's. Run this operator procedure immediately before the final
cutover commit that enables `agent-mail-stream.service` and
`agent-collect-calendar.timer` applies on smortress. A missing or failed
snapshot, a failed stop, or a non-empty cleared tree stops the cutover.

Take fresh snapshots of the `feeds` profile sources (`/raw/email`,
`/raw/calendar`, `/state/agent/feeds`) on each repository now:

```sh
sudo bash -c '
set -euo pipefail
for target in ssd hdd r2; do
  systemctl start "feeds-backup-$target.service"
done
'
```

Verify the latest verified `unit:feeds,verified` snapshot in all three
repositories has exactly those three recorded paths; record only its ID, time
and path list:

```sh
sudo bash -c '
set -euo pipefail
check_feeds_snapshot() {
  local repository=$1 snapshot
  snapshot=$(restic -r "$repository" \
    --password-file /run/homelab/secrets/restic-password.yaml \
    snapshots --json --no-lock --host smortress --tag unit:feeds,verified |
    jq -r "sort_by(.time) | last
      | select((.paths | sort) == [\"/raw/calendar\", \"/raw/email\", \"/state/agent/feeds\"])
      | [.short_id, .time, (.paths | join(\",\"))] | @tsv")
  test -n "$snapshot"
  printf "%s\t%s\n" "$repository" "$snapshot"
}
for target in ssd hdd; do
  check_feeds_snapshot "/var/lib/restic/$target/restic"
done
set -a
. /run/homelab/secrets/r2-credentials.yaml
set +a
check_feeds_snapshot s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress
'
```

Stop both collectors, then clear the contents of the old live ledger and page
trees while keeping the dataset mount directories, with no on-host archive: a
path under `/srv` falls outside the `feeds` backup sources and a path under
`feeds` would stay agent-visible and repeatedly backed up. The verified
pre-cutover snapshots under the existing profile retention are the only record
of the retired pre-Fastmail epoch:

```sh
sudo systemctl stop agent-mail-stream.service \
  agent-collect-calendar.timer agent-collect-calendar.service
sudo bash -c '
set -euo pipefail
for directory in /var/lib/state/agent/feeds/mail \
  /var/lib/state/agent/feeds/calendar /srv/email /srv/calendar; do
  find "$directory" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
  test -z "$(find "$directory" -mindepth 1 -print -quit)"
done
'
```

After the cutover commit applies and both Fastmail collectors run their first
passes, prove the new epoch: the mail folder ledger and calendar ledger name
`fastmail.mail` and `fastmail.calendar`, and the mailbox document is whole:

```sh
sudo jq -r '.source_id' /var/lib/state/agent/feeds/mail/INBOX/state.json
sudo jq -r '.source_id' /var/lib/state/agent/feeds/calendar/state.json
sudo jq -e '.ok == true' /var/lib/state/agent/feeds/mail/state.json
```

Expected: `fastmail.mail`, `fastmail.calendar`, and `true` (the mailbox
document is derived and carries no source id; its `INBOX` folder ledger does).
**Recovery caveat:** pre-cutover `feeds` snapshots hold the retired pre-Fastmail
provider epoch; restore one only to a scratch `--target` location as in §6.1 for
inspection, never in place over `/srv/email`, `/srv/calendar` or
`/var/lib/state/agent/feeds` while Fastmail feeds are live.

After the cutover commit applies, prove the collector units and live feed trees:

```sh
sudo systemctl is-active agent-mail-stream.service agent-collect-calendar.timer
sudo systemctl is-enabled agent-mail-stream.service agent-collect-calendar.timer
sudo test -s /var/lib/state/agent/feeds/mail/recent.jsonl && echo recent-ok
sudo test -n "$(sudo find /srv/email -type f -print -quit)" && echo mail-pages-ok
sudo test -s /var/lib/state/agent/feeds/calendar/state.json && echo calendar-ledger-ok
sudo test -n "$(sudo find /srv/calendar -type f -name '*.ics' -print -quit)" && echo calendar-pages-ok
sudo jq -e '.ok == true' /var/lib/state/agent/feeds/mail/state.json
```

Expected: `active` and `active`, `enabled` and `enabled`, `recent-ok`,
`mail-pages-ok`, `calendar-ledger-ok`, `calendar-pages-ok`, and `true`.
Collector service recovery uses `sudo systemctl restart agent-mail-stream.service`
and `sudo systemctl start agent-collect-calendar.service`; a refusal such as
`uidvalidity changed` or `folders disappeared` is a stop for human
reconciliation, never permission to delete or mix feed ledgers.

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
the password stored at `components.agent.agent-assistant-password` in the
central vault.

The personal side has no default route.
The workspace is `/opt/data/workspace`, deliberately: it keeps sessions and the
assistant's scratch files out of the trees the collector owns. The data plane is
mounted, not a project folder: `/srv/files` read-only with `todos/` and `notes/`
writable. Never make a Syncthing tree the workspace -- the assistant writes its
own workspace, and a Syncthing folder is the operator's tree.

### 5.9 Fetch the pinned model

The model is in no backup: it is a blob a checksum re-derives. Fetch it once
into the cache root, `tank/cache` at `/var/lib/cache`, which the pool unit and
`zfs-ready@cache.service` must have mounted.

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
`units/materia/state/components/agent/agent-model.container` starts the server with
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
(`limit.context: 196608`) and uses the default 15% compaction buffer (compacting
at 167,117 tokens). A llama.cpp context collision is not recoverable in OpenCode
2.5.1 (it arrives as an HTTP 500, not a classified overflow), so this headroom
is the protection.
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
PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli agent-runtime-drill --dry-run mounts        # plan only, unprivileged
sudo systemctl stop agent-collect-finance.timer \
  agent-collect-calendar.timer agent-collect-sync.timer
sudo systemctl stop agent-mail-stream.service syncthing.service
sudo systemctl stop agent-local.service
sudo env PYTHONPATH="$PWD/units/boot-helper/src:$PWD/units/tooling/src" python3 -m homelab.tooling.cli agent-runtime-drill mounts
sudo env PYTHONPATH="$PWD/units/boot-helper/src:$PWD/units/tooling/src" python3 -m homelab.tooling.cli agent-runtime-drill credentials
sudo env PYTHONPATH="$PWD/units/boot-helper/src:$PWD/units/tooling/src" python3 -m homelab.tooling.cli agent-runtime-drill restore agent-local --backend all
```

The stopped writers include the Fastmail mail stream and calendar timer; the
drill restores the `feeds` profile's `/raw/email`, `/raw/calendar` and
`/state/agent/feeds` trees beside the other agent data. A restored pre-cutover
`feeds` tree is the retired pre-Fastmail epoch and is for scratch inspection,
never an in-place restore over live Fastmail feeds.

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

The templates live in the agent component under
`units/materia/state/components/agent/templates/` and are mounted read-only at
`/var/lib/materia/components/agent/templates/`. Each seed refreshes
`opencode.json`, `AGENTS.md` and `service.json`; the hledger account mapping is
copied once and an edited copy is kept. Nothing in the seeded documents is
migrated in place.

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
replaced by the assistant password in the central vault
(`components.agent.agent-assistant-password`); backup snapshots that still carry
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
`homelab-tooling quadlet-images`. A built row needs `publish.yml`; a
third-party row moves on the next pull through Zot. If the image must stay where
it is, put the version in the row beside the reason -- that is what a hold is
for:

```sh
# homelab-tooling quadlet-images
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
### 5.17 The laptop's runtime layers

The server has no runtime layer. Every host image now carries the shared
`sysext-support` module (trust anchor, signed drop-in, updater timer/service,
first-boot template and generated empty layer config), which is a no-op here.
The only layers today are the laptop's `laptop-desktop-runtime`,
`laptop-session-apps`, `laptop-credential-apps` and `laptop-network`: their key
staging is
`units/hosts/laptop/runbook.md`, "Stage the sysext verity key", and its operator
surface, verification, upgrade and rollback are that runbook's "7. The
compositor's extension". The general design is `docs/conventions.md` and
`units/hosts/laptop/README.md`.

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
the image bakes the local `homelab` module at priority 400 and the Materia
scripts directory `bin_t` label and links the store before it ships. The image
default under `/usr/etc` and a healthy host's `/etc` are then byte-identical.
The boot unit `selinux-nvidia-map.service` only invokes
`/usr/libexec/selinux-policy-converge`, whose own transaction is conditional: it
writes only a missing module, logs why, and reloads the policy before the
container starts, so a converged host adds nothing. The first deployment that
carries this change still takes one full reboot, because the policy the old host
booted differs from the new image default; after that boot the two copies must
match (§1.13).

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
`uv run --locked --all-packages homelab-tooling reboot-report --since <date> --host server --restarts <dump>` with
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

### 5.21 Apply the OPDShelf state with Materia

OPDShelf is the Materia pilot: the hand-maintained component under
`units/materia/state/components/opdshelf/` is the source, and the host reads the
`units/materia/state` repository tree over Git. These are the live steps. The controller
is part of the image, so it lands with an ordinary image update; after that,
application and network changes need no bootc image build or reboot.

```sh
sudo systemctl status materia-update.timer
# The old static network predated NetworkDeleteOnStop and had no NetworkName,
# so its bridge was systemd-opdshelf; the component network names it opdshelf.
# The first apply removed the old consumer and bridge; the component files own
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

Materia installs `/etc/containers/systemd/opdshelf/`. The old static
`opdshelf.container` and `opdshelf.network` and their rows are retired,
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

Change the `Options=mtu=` line in
`units/materia/state/components/opdshelf/opdshelf.network`, commit, merge, then:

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

The host key in `units/materia/state/MANIFEST.toml` (`[Hosts.smortress]`) must match
Materia's hostname; the controller unit takes it from the host
(`--env MATERIA_HOSTNAME=smortress`), so if the host's static hostname ever
differs, the manifest is the side to change.

### 5.22 Prepare the Beszel host plane

Beszel is the next Materia component. The hub needs the exact-repository policy
and the Zot prefixes that ship in the server image, and the agent needs the
cache and socket directories that ship in the image's tmpfiles and its state
row in the storage table. This is the boot-plane landing; the hub and agent
components are the next subsections.

Wait for the host-plane pull request to be green and for
`publish.yml` to finish, then:

```sh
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

The hub is the first Beszel component under `units/materia/state/components/beszel/`.
It publishes only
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

The first boot is interactive:

1. Open `https://dashboard.stonecat-jazz.ts.net` and create the admin account.
2. Add System: name `smortress`, Host/IP `/beszel_socket/beszel.sock`.
3. Copy the public key shown there. Create a token at `/settings/tokens`
   (name it `smortress`). Neither value goes into Git or chat.
4. Leave the system pending until the agent's secret plane lands (§5.24).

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
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
git add units/materia/state/secrets/vault.yml
git commit -m "feat(beszel): add the agent key and token"
git push
```

After the pull request is green and `publish.yml` has finished, on the
host:

```sh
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
/usr/libexec/storage-layout service_paths_for beszel  # /state/beszel
/usr/libexec/storage-layout path_backed_up /var/lib/cache/beszel-agent; echo "exit $?"  # 1
```

The dashboard shows the ZFS pools, the NVMe SMART data, and the container
stats. The agent also mounts the host's system D-Bus socket with
`SERVICE_PATTERNS=*.service`, so it reports systemd unit health. The live
dashboard proof is in task:operator-runtime-validation.

### 5.26 Apply Navidrome as a Materia component

Navidrome is the last stateless application off the image's static Quadlets.
Its source is `units/materia/state/components/navidrome/`; the repository now assigns
`opdshelf`, `beszel`, and `navidrome` to smortress. The image and the
backup plane are unchanged: the `music` unit still snapshots `/raw/music` and
`/state/navidrome`, and `AutoUpdate=registry` still moves the upstream tag.
The OPDShelf static units retire in the same change, so no image copy can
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

Apply the image that carries the retirement (`publish.yml` on the merge
commit) before the pruning proof, so the old
`/usr/share/containers/systemd/navidrome.*` copies are gone as well.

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

To prove native pruning, remove the Navidrome component entry from
`units/materia/state/MANIFEST.toml` and delete `units/materia/state/components/navidrome/`,
commit and merge, then:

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

### 5.28 Shared-network recovery

#### Recovery matrix for the shared networks

The shared networks use `NetworkDeleteOnStop=true`: stopping a network's
Quadlet unit deletes its bridge, and a failed or interrupted apply can leave
the bridge absent. Every consumer is listed in its component manifest's
`RestartedBy`, so a Materia apply recreates the network and restarts only those
consumers:

| Network file | Unit | Bridge | Expected dependent restarts |
| --- | --- | --- | --- |
| `agent-local.network` | `agent-local-network.service` | `systemd-agent-local` | `agent-local`, `agent-model` |
| `agent-gateway.network` | `agent-gateway-network.service` | `systemd-agent-gateway` | `agent-local`, `agentgateway` |
| `agent-proxy.network` | `agent-proxy-network.service` | `systemd-agent-proxy` | `agent-local`, `agentgateway-egress` |
| `agent-tools.network` | `agent-tools-network.service` | `systemd-agent-tools` | `agentgateway-agents` |
| `agent-tools-egress.network` | `agent-tools-egress-network.service` | `systemd-agent-tools-egress` | `agentgateway-agents`, `agentgateway-agents-egress` |
| `agent-immich.network` | `agent-immich-network.service` | `systemd-agent-immich` | `agentgateway`, `immich-server` |
| `agent-jmap.network` | `agent-jmap-network.service` | `systemd-agent-jmap` | `agentgateway`, `agent-jmap` |
| `agent-egress.network` | `agent-egress-network.service` | `systemd-agent-egress` | `agentgateway-egress`, `agentgateway-agents-egress`, `agent-jmap` |
| `agent-collect.network` | `agent-collect-network.service` | `systemd-agent-collect` | `agent-egress-proxy`, `agent-collect-calendar`, `agent-collect-finance`, `agent-mail-stream` |
| `agent-ffs.network` | `agent-ffs-network.service` | `systemd-agent-ffs` | `agent-egress-proxy`, `agent-collect-sync`, `agent-collect-calendar` |
| `immich.network` | `immich-network.service` | `systemd-immich` | `immich-postgres`, `immich-valkey`, `immich-machine-learning`, `immich-server` |

The public-egress collectors on `agent-collect.network` include the Fastmail mail
stream (`agent-mail-stream`) and calendar collector (`agent-collect-calendar`),
which dial `imap.fastmail.com:993` and `https://caldav.fastmail.com/dav/` with
the collectors-only `agent-fastmail-app-password`; `agent-collect-calendar` and
`agent-collect-sync` also appear on the `agent-ffs.network` consumer row.
Recreating either bridge restarts only the consumers named in the table and
keeps the Fastmail collector mounts at `/run/secrets/agent-fastmail-app-password`.

#### Clear stale netavark sysctl drop-ins

netavark writes a per-bridge sysctl file at
`/run/sysctl.d/10-netavark-<bridge>.conf`. Older netavark leaves that file
behind when an internal network is deleted and skips overwriting it when a
later network reuses the bridge name, so the leaked `forwarding = 0` can
disable forwarding on the reused bridge. `agent-ffs-network.service` is the
component's internal `NetworkDeleteOnStop` network; its image-shipped drop-in
runs `/var/lib/materia/scripts/agent-netavark-cleanup.sh` in `ExecStartPre` and
after Quadlet's `podman network rm` in `ExecStopPost`. The script removes every
`/run/sysctl.d/10-netavark-*.conf` whose bridge is absent from
`/sys/class/net`, leaving active bridges untouched.

Audit and clear stale files without touching a live bridge's drop-in:

```sh
for dropin in /run/sysctl.d/10-netavark-*.conf; do
  [ -e "$dropin" ] || continue
  bridge=${dropin##*/10-netavark-}
  bridge=${bridge%.conf}
  test -e "/sys/class/net/$bridge" || echo "stale $dropin"
done
sudo /var/lib/materia/scripts/agent-netavark-cleanup.sh
for dropin in /run/sysctl.d/10-netavark-*.conf; do
  [ -e "$dropin" ] || continue
  bridge=${dropin##*/10-netavark-}
  bridge=${bridge%.conf}
  test -e "/sys/class/net/$bridge" || echo "stale $dropin"
done
```

Expected: the first loop lists only a pre-fix stale file; the cleanup prints
the removed rows (or nothing); and the second loop prints nothing. An active
internal `agent-ffs` bridge keeps its `forwarding = 0` drop-in; an active
non-internal bridge keeps `forwarding = 1` in
`/proc/sys/net/ipv4/conf/<bridge>/forwarding`.

#### Recover a missing shared network

Audit every attachment first, including stopped containers and foreign
containers another owner started. Start the network unit before its consumers,
and do not touch services outside the matrix row. The variables shown are for
`agent-local`; replace them with the row of the network being recovered.

<!-- network-recovery:missing -->
```sh
net=systemd-agent-local
unit=agent-local-network.service
consumers="agent-local.service agent-model.service"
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
consumers="agent-local.service agent-model.service"
containers="agent-local agent-model"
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

### 5.29 Verify the local mise build-cache storage

The `build-cache` component's `mbx-cache` runs `--storage filesystem` with its
container data directory at `/var/lib/mbx-cache`, backed by
`/var/lib/cache/mbx-cache` on `tank/cache`. The host directory is
`65532:65532` mode `0750`, and its blobs follow
`blobs/<algorithm>/<hash[..2]>/<hash>/<size>`. It is rebuildable cache on the
`tank/cache` lifecycle root and never a backup path.

Prove the storage state after the image that carries these rules boots:

```sh
sudo stat -c '%u:%g %a %n' /var/lib/cache/mbx-cache /var/lib/cache/mbx-cache/blobs
sudo zfs get -H -o property,value atime tank/cache
sudo systemd-tmpfiles --cat-config | grep -E '/var/lib/cache/mbx-cache'
sudo /usr/libexec/apply-cache-quota
sudo /usr/libexec/apply-cache-quota --check
sudo zfs project -d /var/lib/cache/mbx-cache
sudo zfs get -H -p -o property,value projectquota@7003 tank/cache
```

Expected: both directories are `65532:65532 750`; `atime on`; the rules are
`d /var/lib/cache/mbx-cache 0750 65532 65532 -` and
`d /var/lib/cache/mbx-cache/blobs 0750 65532 65532 aA:30d -`; the check prints
`apply-cache-quota: all 2 cache paths match`; the project is `7003 P`; and the
quota is `projectquota@7003 53687091200` bytes (50 GiB) with no reservation.
On an older host before the new image boots, set access-time tracking once with
`sudo zfs set atime=on tank/cache`; `init-zpool` reasserts it on every create
and import.

The storage helpers (`storage-layout`, `init-zpool`, `zfs-ready`,
`apply-cache-quota`, `init-data-luks`, `open-hdd` and `fix-crypttab`) are
`homelab.boot_helper.cli` commands; the image installs only the tiny
`homelab-boot-helper` package in `/usr/libexec/homelab/venv` and keeps each
historical `/usr/libexec/<command>` path as a tiny shim that runs
`exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli <command> "$@"`
so existing systemd units and host-jobs scripts keep their contracts. The
image carries no `check*.py` module, no `/usr/lib/homelab/tooling-src`, and no
full `homelab-tooling` CLI.

Blob cleanup is the `blobs` tmpfiles rule: `systemd-tmpfiles-clean.timer` runs
`systemd-tmpfiles --clean` daily, and the age-by selector `aA:30d` considers
only last access (`atime`) for files and directories. A file older than 30 days
by atime is removed even when its mtime is newer; a fresh-atime file survives
old mtime/ctime; a non-empty directory cannot be removed, so fresh children
keep the hash directory; stale empty hash directories are removed; symlinks are
unlinked without following them, and mount points are never crossed.

The metadata sweep timer runs daily at 04:30 with
`--sweep-metadata-older-than-days 35` (N+5 for N=30), and its service runs the
same blob cleanup before the sweep so blobs are culled before metadata rows are
dropped. Upstream sweep ages metadata rows by `created_at`, not
`last_accessed_at` (accepted residual): blob culling is last-access-based while
metadata keeps the longer creation-age bound. A deleted blob whose row remains
is a cache miss that self-heals on the next lookup: the server forgets the
stale row and the client re-uploads.

Prove the cleanup selection with the committed rule before letting it run on
the live tree, then inspect the timers and service:

```sh
sudo systemd-tmpfiles --clean --dry-run --prefix=/var/lib/cache/mbx-cache
sudo systemd-tmpfiles --clean --prefix=/var/lib/cache/mbx-cache
sudo systemctl list-timers systemd-tmpfiles-clean.timer build-cache-sweep.timer --no-pager
sudo systemctl cat build-cache-sweep.service
sudo find /var/lib/cache/mbx-cache/blobs -type f -printf '%A@ %T@ %p\n' | head
sudo journalctl -u systemd-tmpfiles-clean.service -b --no-pager
```

The dry run reports entries old by atime, including an old-atime directory
that still holds fresh children; the real clean refuses to remove a non-empty
directory and is idempotent. `systemctl cat build-cache-sweep.service` shows
`ExecStartPre=/usr/bin/systemd-tmpfiles --clean --prefix=/var/lib/cache/mbx-cache`
above `ExecStart=` and `--sweep-metadata-older-than-days 35`; the cleanup
journal line precedes `swept metadata` in the sweep service log.

The committed `aA:30d` selector is also exercised on a fixture without root:
`uv run --locked --all-packages pytest units/hosts/server/tests` deterministically parses and
exercises the committed rule (and runs the real `systemd-tmpfiles` binary when
it is on `PATH` or `SYSTEMD_TMPFILES` names it). When the host tool is absent,
the runbook's `--dry-run` command above is the on-host verification obligation:

```sh
uv run --locked --all-packages pytest units/hosts/server/tests
uv run --locked --all-packages pytest units/tooling/tests/test_storage_*.py -q
```

### 5.30 Deploy the Warpgate component on smortress

Warpgate is the temporary host-access broker. Its image is pinned by immutable
OCI index digest,
`ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b`,
resolved from the reviewed upstream release tag `v0.32.0` (the GHCR tag is
`0.32.0`, upstream commit `6e9188430b8f71f48b7e0d5183a8c7f594236a91`) on
2026-12-20. The same immutable digest is recorded in the catalog comment,
`warpgate.container`, `warpgate-bootstrap.service`, `warpgate-gitops.service`
and their tests; changing any copy alone is a failed review. The catalog row lives in
`units/tooling/src/homelab/tooling/_catalog.py`; the server policy accepts only
the exact `ghcr.io/warp-tech/warpgate` repository, and `state/warpgate` maps to
`/var/lib/state/warpgate` owned `1000:1000` at `0750`. The digest is a
deliberate hold — there is no `AutoUpdate=registry` — because database
migrations and access-control behavior make automatic updates inappropriate.

First roll out the server bootc image carrying the catalog row, policy entry and
storage row, and prove it before applying any Warpgate component state:

```sh
gh workflow run publish.yml
gh run watch --repo smores56/homelab
read -r ref     # the `pin: ` line from the run summary
printf '%s\n' "$ref" > units/hosts/server/state/ignition/operator/derived-image
```

On smortress, stage and boot the deployment, then prove the booted image and
layout:

```sh
sudo systemctl start image-update.service
sudo bootc upgrade --apply
sudo systemctl reboot
# after reboot
sudo bootc status --json
jq -e '."transports"."docker"["ghcr.io/warp-tech/warpgate"][0].type == "insecureAcceptAnything"' /etc/containers/policy.json
uv run --locked --all-packages homelab-tooling quadlet-images app-image-ref warpgate
sudo /usr/libexec/init-zpool
sudo stat -c '%u:%g %a %n' /var/lib/state/warpgate
sudo zfs list tank/state
```

Expected: `bootc status` reports the booted image from the published
`server:latest` digest, the policy entry prints `true`, `app-image-ref warpgate`
prints `ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b`,
`stat` prints `1000:1000 750 /var/lib/state/warpgate`, and `zfs list tank/state`
shows no separate `tank/state/warpgate` dataset.

Warpgate's SQLite database, generated TLS pair, SSH keys and recordings live
under `/var/lib/state/warpgate`; the committed
`/var/lib/materia/components/warpgate/warpgate.yaml` is mounted read-only at
`/etc/warpgate/warpgate.yaml`. The component declares the three runtime-vault
secrets `components.warpgate.warpgate-encryption-key` (base64 32-byte
`openssl rand -base64 32`), `warpgate-admin-password` and
`warpgate-admin-token` (`openssl rand -hex 32`). Edit the vault as the operator
and apply component state:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): add Warpgate runtime secrets'
sudo systemctl start materia-update.service
```

`warpgate-bootstrap.service` is a root oneshot gated by the marker
`/var/lib/state/warpgate/.bootstrap-complete`, never by database existence. It
removes any stale throwaway `bootstrap.yaml`, runs the pinned image as uid 1000
with `--pull=always --network none --read-only`, the state mount labelled `:z`,
and the admin-password and encryption-key Podman environment secrets, then
runs `unattended-setup` with session recording on and target host-key
verification `auto-reject`. After setup it verifies `db/db.sqlite3`,
`tls.certificate.pem` and `tls.key.pem` are nonempty and owned by uid 1000,
atomically writes the marker owned `1000:1000` mode `0600`, and removes the
throwaway config. Any failure leaves the marker absent so the next start
retries; retrying is safe because `create_user` logs an existing admin without
replacing its credentials, existing SSH keys are preserved, and `install_tls`
rewrites the TLS pair. The admin password is read from the Podman secret
`WARPGATE_ADMIN_PASSWORD`, never from argv. The steady container then runs the
same pinned digest with `--skip-securing-files --config
/etc/warpgate/warpgate.yaml run --enable-admin-token`, the encryption-key and
admin-token environment secrets, read-only rootfs, host network, no published
ports, and loopback-only HTTP/SSH listeners (`127.0.0.1:18020`/`18021`).
`--pull=always` lets a cold or restored host pull the digest without a local
copy.

Prove the bootstrap, container boundary and loopback listener:

```sh
systemctl is-active warpgate.service
journalctl -u warpgate-bootstrap.service -b --no-pager
sudo stat -c '%u:%g %a %n' /var/lib/state/warpgate/.bootstrap-complete \
  /var/lib/state/warpgate/db/db.sqlite3 /var/lib/state/warpgate/tls.certificate.pem \
  /var/lib/state/warpgate/tls.key.pem
sudo podman inspect warpgate --format '{{.Config.Image}} {{.Config.User}} {{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{json .HostConfig.PortBindings}}'
curl --cacert /var/lib/state/warpgate/tls.certificate.pem \
  https://localhost:18020/@warpgate/api/info
ss -ltnH | grep -E ':(18020|18021)\b'
```

Expected: `warpgate.service` is `active`; the bootstrap journal shows one
unattended setup and the marker exists owned `1000:1000` mode `0600` with
nonempty DB/TLS artifacts; the inspect line shows the pinned image, uid
`1000:1000`, `host` network, `true` read-only rootfs, and no port bindings;
the loopback `/api/info` probe answers and `ss` shows HTTP/SSH bound only on
`127.0.0.1`. A later start skips the bootstrap once the marker exists. To
prove the marker gate and interrupted-run retry, keep a copy of the state
aside, remove only `.bootstrap-complete`, start the bootstrap again and confirm
it succeeds while the admin user row remains; on a cold state directory remove
the local image with `sudo podman rmi <digest>` and confirm the next bootstrap
pulls the digest with `--pull=always`. The SQLite parameters seeded by
bootstrap are readable with `sudo python3 -m sqlite3
/var/lib/state/warpgate/db/db.sqlite3 'select * from parameters;'`; they show
recording enabled and `auto_reject` host-key verification.

**The static admin token is full admin-API authority independent of any user
session.** `--enable-admin-token` reads `WARPGATE_ADMIN_TOKEN` from the
`materia-warpgate-admin-token` Podman environment secret; every admin API
permission is granted without a session or TOTP. It stays inside smortress
root's accepted blast radius, is never placed in git, argv, logs or the agent
context, and is rotated by editing `components.warpgate.warpgate-admin-token`
ciphertext in `units/materia/state/secrets/vault.yml`, committing, running
`sudo systemctl start materia-update.service` to restage the
`materia-warpgate-admin-token` Podman secret, and restarting
`warpgate.service`; the old token stops working after the restart.

Read Warpgate's generated SSH client keys from the admin UI or the pinned
image (the private halves stay encrypted in Warpgate's database; only public
lines leave). The bootstrap initially marks `client-ed25519`, `client-rsa` and
`client-mldsa44-ed25519` default; §5.34 selects `client-ed25519` as the single
default before targets are applied:

```sh
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume /var/lib/state/warpgate:/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b \
  --skip-securing-files --config /etc/warpgate/warpgate.yaml client-keys
```

**Recovery from empty state.** Stop `warpgate.service`, `warpgate-bootstrap.service`
and `warpgate-gitops.service`, move `/var/lib/state/warpgate` aside, and let
the component recreate the empty state with the three vault secrets in place:

```sh
sudo systemctl stop warpgate-gitops.service warpgate.service warpgate-bootstrap.service
sudo mv /var/lib/state/warpgate "/var/lib/state/warpgate.unrecoverable-$(date -u +%Y%m%dT%H%M%SZ)"
sudo systemctl start warpgate-bootstrap.service warpgate.service warpgate-gitops.service
```

A fresh bootstrap regenerates Warpgate's SSH host and client keys. Complete the
empty-state rebuild in this order after the supervisor and marker are up:
rotate the bootstrap admin password and enroll TOTP with the Password+Totp
policy (§5.31); let `agent-home-seed.service` or `warpgate-agent-key.service` register
the `agent` SSH public-key user and replace the broker `known_hosts` entry
(§5.32); clear the RSA and ML-DSA client-key defaults so
`client-ed25519` is the only default; recommit the newly generated
`client-ed25519` public line as
`units/platform/state/ssh/authorized-keys.d/warpgate` and redeploy the
smortress image, edge Ignition/live keys and laptop image before any grants
(§5.34–§5.36); re-seed every target host key through `known-host` or the admin
UI; and verify the committed GitOps state is applied
(`warpgate-gitops.service` journal). The committed public-key line is a valid placeholder until the first
live bootstrap and its private half was discarded, so compare it with the live
`client-keys` output and replace it before grants; never publish a non-live
placeholder as the target key. The `WARPGATE_ENCRYPTION_KEY` in SOPS must
accompany a restored database or stored target credentials are undecryptable;
the key and state backups share custody and are never stored in plaintext in
git. Restoring the state requires the matching encryption key, and a new key
means re-entering target credentials. The full cold-restore and rebuild
command sequence is in §5.33; the pinned release upgrade procedure is §5.37; the
accepted residuals are §5.38 and the live acceptance matrix is §5.39.

### 5.31 Expose the Warpgate admin UI and require password plus TOTP

Warpgate's admin UI is reachable only at
`https://access.stonecat-jazz.ts.net/@warpgate/admin` from an owner device or
the phone on the tailnet. The Service `svc:access` is advertised only on
`svc:access:443` and forwards to `https+insecure://127.0.0.1:18020`; the
`group:owner` grant is the only grant, there is no Funnel, no public exposure
and no host port. Never add another tag's grant to `svc:access`, and never
publish the loopback admin listener directly.

Apply the Tailscale policy and Serve component, then prove the route from an
owner device and observe the absence of broader access:

```sh
# On smortress after the Tailscale policy and host-jobs Serve component apply:
sudo tailscale serve status --json | jq '.Services["svc:access:443"]'
# From an owner device on the tailnet:
curl -fsS -o /dev/null -w '%{http_code}\n' https://access.stonecat-jazz.ts.net/@warpgate/admin
```

The status row shows `svc:access:443` forwarding to
`https+insecure://127.0.0.1:18020`, and the owner request reaches the UI over
the tailnet certificate. From a non-owner tagged device, `svc:access` is not
reachable; there is no Funnel or public listener.

On first login use the bootstrap `admin` account and the current
`warpgate-admin-password` value from the vault (read it as the operator, never
paste it into a ticket, shell history or log), then immediately rotate it in the
admin UI. Update `components.warpgate.warpgate-admin-password` in
`units/materia/state/secrets/vault.yml` to the same new value and commit the
ciphertext, so a future recovery uses the current password rather than the
bootstrap one. Enroll the admin account's TOTP credential from the account
settings and store no TOTP secret in git or logs.

Set the `admin` user's HTTP credential policy in the admin user settings to
require both `Password` and `Totp`. Leave the global MFA switch off: enabling
global MFA would block Warpgate's key-only SSH agent path, while the per-user
HTTP policy is what gates the admin UI. Prove the policy by logging out and
attempting an admin login with the password alone: it is refused/stopped at the
TOTP challenge and grants no session; logging in with password and the enrolled
TOTP reaches the admin UI. The phone's tailnet browser is the owner's emergency
admin path and receives the same owner-only Service, password and TOTP gates.
The initial bootstrap password works only until rotated; changing the vault
afterward does not change the database password until this rotation or recovery
step is applied.

**Recover admin access if the password or TOTP is lost.** Stop
`warpgate.service`, run Warpgate's own interactive `recover-access admin` on the
pinned digest with the state and committed config mounted, then start the
service again. The command adds a new password credential and temporarily sets
the admin HTTP policy to password-only; it does not silently weaken the agent
user or global MFA. Keep the owner-only Service limit in place and repair the
policy immediately after logging in:

```sh
sudo systemctl stop warpgate.service
sudo podman run -it --rm --pull=always --network none --read-only \
  --user 1000:1000 --cap-drop=all --security-opt no-new-privileges \
  --tmpfs /tmp:rw,size=1g \
  --volume /var/lib/state/warpgate:/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b \
  --skip-securing-files --config /etc/warpgate/warpgate.yaml recover-access admin
sudo systemctl start warpgate.service
```

Immediately log in over the owner-only Service, remove any stale TOTP
credential and enroll a fresh TOTP credential if the old one is unavailable,
reset the admin HTTP credential policy to require both `Password` and `Totp`,
repeat the password-only refusal proof, and update
`components.warpgate.warpgate-admin-password` in the vault to the new password
ciphertext. Never paste the password, TOTP secret or recovery transcript into a
ticket, shell history or log.

### 5.32 Give the coding sandbox the broker path and operator grant control

Warpgate's access Service carries both owner-only admin HTTPS on 443 and the
coding sandbox's static SSH broker path on raw TCP 2222. The tailnet policy has
exactly two grants on `svc:access`: `group:owner -> svc:access:443` (the admin
UI) and `tag:smortress -> svc:access:2222` (the broker). No other tag reaches
either port, there is no Funnel, and no public or host port is opened. The
sandbox shares `tag:smortress` with smortress and therefore has direct TCP
reach to edge/laptop port 22 once those future target grants exist; that tag
is the shared host/sandbox identity, not a network boundary against future
target grants. Targets accept only Warpgate's single client public key, the
agent holds no target key, and the agent never receives a target key or the
Warpgate admin token.

The Serve reconciler declares both Service routes on smortress: the admin
route `https+insecure://127.0.0.1:18020` on HTTPS 443 and the SSH broker route
`tcp://127.0.0.1:18021` on TCP 2222:

```sh
tailscale serve --bg --service=svc:access --https=443 https+insecure://127.0.0.1:18020
tailscale serve --bg --service=svc:access --tcp=2222 tcp://127.0.0.1:18021
```

The Serve script's
`declared_services` list includes `svc:access`; stale Services it does not name
are cleared, and neither declared route is Funnel. After applying the
Tailscale policy and host-jobs component, verify on smortress:

```sh
sudo tailscale serve status --json | jq '.Services | with_entries(select(.key | startswith("svc:access")))'
```

The output shows `svc:access:443` forwarding to
`https+insecure://127.0.0.1:18020` and `svc:access:2222` forwarding to
`tcp://127.0.0.1:18021`. The policy's admitted set keeps `tag:vps`,
`tag:probe` and `tag:untrusted` off both ports and gives `tag:smortress` only
the 2222 broker port.

The grant wrapper's Python module is baked into the server bootc image, not
delivered by Materia component state. Publish the updated server image and
upgrade/reboot smortress before the live wrapper proof:

```sh
gh workflow run publish.yml
gh run watch --repo smores56/homelab
# update units/hosts/server/state/ignition/operator/derived-image from the run summary
sudo systemctl start image-update.service
sudo bootc upgrade --apply
sudo systemctl reboot
```

The Materia `agent` component owns the smortress broker keypair and SSH
host-alias config. `agent-home-seed.service` creates or reuses
`/var/home/agent/.ssh/id_ed25519_warpgate` as the `agent` user (the directory is
`0700`, the private key is `0600`, and its public half is derived from the
private key and installed `0644`), then installs the component's managed
`templates/coding/ssh-config.txt` as `/var/home/agent/.ssh/config`. The private
key never leaves the agent account or enters git, logs or the Warpgate admin
token context. The managed config maps each Warpgate target hostname to the
broker URL:

```sh
ssh smortress
ssh smoresnet
ssh smorespro
```

Each alias resolves to `HostName access.stonecat-jazz.ts.net`, `Port 2222`,
`User agent:%n`, `IdentityFile ~/.ssh/id_ed25519_warpgate`,
`IdentitiesOnly yes`, `UserKnownHostsFile ~/.ssh/known_hosts` and
`StrictHostKeyChecking yes`; `%n` substitutes the target name. Inside the
coding container, OpenSSH expands `~` from the image passwd entry (`/opt/data`)
rather than `HOME`, so the smortress `agent-coding` Quadlet also mounts
`/var/home/agent/.ssh` at `/opt/data/.ssh`; `ssh -G smortress` inside the
container resolves the same managed config, broker key and `known_hosts`.
`check-agent-boundary.sh` proves that mount and resolution on smortress
alongside the credential checks. Check the resolved config with
`ssh -G smortress`; the underlying full connection shape remains equivalent to:

```sh
ssh -i ~/.ssh/id_ed25519_warpgate -p 2222 agent:<target>@access.stonecat-jazz.ts.net
```

On smortress the Warpgate component's root `warpgate-agent-key.service` registers
the public key automatically after `warpgate-bootstrap.service`,
`warpgate.service` and `warpgate-gitops.service` at boot, and
`agent-home-seed.service` starts it after key creation or rotation. Its manifest row sets
`Type = "unit"` and `Oneshot = true` to match the unit's non-`RemainAfterExit`
handling; omitting `Oneshot = true` makes Materia treat the successful exit as
a failed apply and roll back. It calls
`warpgate-access.sh sync-agent-key`, which ensures Warpgate user `agent` exists
with only that matching SSH public-key credential, SSH credential policy
`PublicKey` only, and no password or TOTP fallback, no admin role and no access
role, while leaving operator-managed role assignments untouched and ensuring no
default role grants a target. Run or inspect the sync explicitly with:

```sh
sudo systemctl start warpgate-agent-key.service
sudo journalctl -u warpgate-agent-key.service --no-pager
sudo /var/lib/materia/scripts/warpgate-access.sh sync-agent-key /var/home/agent/.ssh/id_ed25519_warpgate.pub
```

The Warpgate admin UI may still be used to inspect the `agent` user and manage
grants; no manual public-key copy-paste is required. To rotate the broker key,
remove `/var/home/agent/.ssh/id_ed25519_warpgate` and its `.pub`, then rerun the
installer as root. It generates a new pair, rewrites the config and starts the
sync service, which replaces the stale Warpgate credential.

The sandbox's only broker path is that `svc:access:2222` Service path. Seed its
`~/.ssh/known_hosts` line for `[access.stonecat-jazz.ts.net]:2222` only after
comparing smortress's loopback `ssh-keyscan -p 18021 127.0.0.1` output with the
Service-path scan from the sandbox; both must carry the same Warpgate host key:

```sh
ssh-keyscan -T 5 -p 18021 127.0.0.1
ssh-keyscan -T 5 -p 2222 access.stonecat-jazz.ts.net
sudo -u agent -H sh -c 'ssh-keyscan -T 5 -p 2222 access.stonecat-jazz.ts.net > ~/.ssh/known_hosts.tmp && grep -v "^#" ~/.ssh/known_hosts.tmp > ~/.ssh/known_hosts && chmod 0600 ~/.ssh/known_hosts && rm -f ~/.ssh/known_hosts.tmp'
```

The seeded entry must have the `[access.stonecat-jazz.ts.net]:2222` host
pattern. On a broker rebuild, its generated host key changes: re-compare the
loopback and Service scans, replace the agent's `known_hosts` line, and expect
a mismatch to fail closed. Never disable `StrictHostKeyChecking` or
`known_hosts`; an unknown broker key must fail rather than prompt.

The root-only wrapper lives at `/var/lib/materia/scripts/warpgate-access.sh`.
It refuses non-root callers, reads `materia-warpgate-admin-token` from the
Podman secret `--showsecret` into a pipe (never argv, a file, an environment
variable or a log), and runs the explicit image venv command
`/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli warpgate-access`
with the token on stdin. The CLI validates inputs, fails closed on non-2xx or
malformed API responses, and talks HTTPS to `https://localhost:18020` using
`/var/lib/state/warpgate/tls.certificate.pem` as the trust anchor with
hostname verification enabled. Use it as root:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --ttl 30m
sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --ttl 2h
sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --permanent
sudo /var/lib/materia/scripts/warpgate-access.sh revoke agent smortress-root
sudo /var/lib/materia/scripts/warpgate-access.sh status agent
sudo /var/lib/materia/scripts/warpgate-access.sh known-host HOST PORT KEY_TYPE KEY_BASE64
```

`grant` defaults to `--ttl 30m`, accepts any positive simple duration such as
`30m` or `2h` with no hard maximum, and rejects zero, negative, invalid and
mutually exclusive `--ttl`/`--permanent` combinations. An active assignment's
re-grant updates its `expires_at` through the admin API; an absent, expired or
revoked assignment is created/re-activated. `revoke` deletes the assignment
(soft revocation) and closes the sessions admitted by that role synchronously.
`status [USER]` resolves names to IDs and prints one line per assignment with
user, role, expiry and `active`/`expired`/`inactive` state. For a user with no
assignments, `status agent` prints an empty assignment list and no token.

**One grant is a time window, not a per-session approval.** Warpgate's
role-assignment `expires_at` lets the user open multiple sessions and reconnect
while the window is open; there is no per-session approval. The TTL is soft
discipline, not a hard maximum: keep it short for routine work and use
`revoke` immediately when finished. Warpgate's sweep closes live proxied SSH
sessions once `expires_at` passes and denies new logins; root persistence or
target-side processes are not undone or killed by expiry or revocation.

**Operator quick reference.** Both paths operate the same runtime role
assignments, SSH known hosts and audit/recordings; GitOps never contains a
user-role assignment.

| Action | Password+TOTP admin UI (`https://access.stonecat-jazz.ts.net/@warpgate/admin`) | Root wrapper on smortress (from the operator laptop: `ssh -A smortress` then `sudo`) |
| --- | --- | --- |
| Grant a role for a window | Users page: assign `smortress-root`, `smoresnet-root` or `smorespro-root` to `agent` with an expiry | `sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --ttl 30m` (or `--ttl 2h` / `--permanent`; no hard maximum) |
| Extend/change an active expiry (PUT) | Edit the active assignment's expiry so it moves forward | Re-run `grant agent <role> --ttl ...`; an active assignment is updated through PUT |
| Revoke immediately (DELETE) | Delete/revoke the assignment | `sudo /var/lib/materia/scripts/warpgate-access.sh revoke agent <role>` |
| Check assignments | Users page or `status` wrapper | `sudo /var/lib/materia/scripts/warpgate-access.sh status agent` |
| Add or replace a target host key | SSH known-hosts page: delete old, add verified `ssh-ed25519` line | `sudo /var/lib/materia/scripts/warpgate-access.sh known-host HOST PORT KEY_TYPE KEY_BASE64` |
| Observe sessions/recordings | Sessions, audit and recordings pages | Admin UI audit/recording views; `journalctl -u warpgate-bootstrap.service warpgate-gitops.service` on smortress |

**Approval paths and touch.** The admin UI at
`https://access.stonecat-jazz.ts.net/@warpgate/admin` is always available from
the owner device or phone after password and TOTP, and can grant, revoke,
change expiry and pre-seed known hosts directly. The sudo wrapper is the
hardware-touch path: forward the SSH agent (`ssh -A`) so the existing
`pam_rssh` sudo rule can ask for a YubiKey touch. Sudo PAM also falls back to a
password and caches a sudo ticket for 30 minutes per TTY, so touch is the
preferred factor, not a strict requirement; the admin UI password+TOTP path
remains the fallback and can perform every operation itself. The static admin
token used by the wrapper holds every admin API permission independent of any
user session and is inside smortress root's accepted blast radius. A smortress
root grant can read the token, encryption key, SQLite DB, recordings and stored
target client keys, including keys that reach the edge/laptop outside Warpgate's
TTL (the accepted smortress collapse).

Pre-seed target host keys before granting, because the bootstrap sets target
host-key verification to `AutoReject`: an unknown or wrong target key is
rejected rather than prompting the agent. Obtain the target's public host key
from the target's own `/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a
verified `ssh-keyscan -p 22 HOST` line, verify it out-of-band, and add the
public line with `known-host HOST PORT ssh-ed25519 KEY_BASE64` (for the local
smortress target, `HOST=127.0.0.1 PORT=22`; edge and laptop use their tailnet
names and port 22). To replace a changed or rebuilt target key, delete the old
known-host entry in the admin UI SSH known-hosts page (or admin API), add the
verified new line with `known-host`, and retry the connection; never switch
verification to `prompt` or `ignore`.

Live wrapper proof after the image rollout and component apply: run the
wrapper as a non-root login user and confirm it refuses and cannot read the
Podman secret; as root via sudo (preferred touch, with password/cached-ticket
fallback documented) run `status agent` and confirm an empty assignment list
with no token in output; check that no token appears in shell history, process
argv or logs. A test/unknown target host key must be rejected under
`AutoReject`, never turned into an agent prompt; `known-host` itself posts
public key material only.

### 5.33 Back up and restore Warpgate state

Warpgate state is on the standard three-repository backup plane. The component
owns `profiles.toml` with the same `ssd`, `hdd` and `r2` mixins as the other
services and the `warpgate-ssd`, `warpgate-hdd` and `warpgate-r2` profiles,
each with `UNIT = "warpgate"` and `source = ["/state/warpgate"]`.
`warpgate-backup-{ssd,hdd,r2}.service` snapshot `tank/state` at
`tank/state@resticprofile-warpgate-<repo>` and mount
`/var/lib/state/.zfs/snapshot/resticprofile-warpgate-<repo>/warpgate` read-only
at `/state/warpgate`; the shared `warpgate-backup@.timer` template drives one
concrete timer instance per profile, with no concrete timer files. The
backup plane's repositories are:

- `ssd`: `/var/lib/restic/ssd/restic`, cache and local repository mount,
  `--network none`;
- `hdd`: `/var/lib/restic/hdd/restic`, cache and local repository mount,
  `--network none`;
- `r2`: `s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`,
  `--network host`, the read-only R2 credentials file and resolver mount.

Each profile reads `/run/homelab/secrets/restic-password.yaml`, sets
`one-file-system = true` and `host = "smortress"`, tags snapshots
`unit:warpgate`, `verified` and `host:smortress`, runs check-after, retains
daily 14 / weekly 8 / monthly 12 with prune after backup, and checks a
`1/30` read-data subset. These are three of the shared 33 resticprofile
profiles and 33 concrete backup services across eight backup components; the
eight `<component>-backup@.timer` templates produce 33 concrete timer
instances, and `storage.py` declares 11 restore-layout services including
`warpgate` (`units/recovery/README.md` has the `warpgate` row).
`test_resticprofile.py`, `test_backups.py`, `test_repository_contract.py`,
`test_secrets.py` and `test_recovery_paths.py` assert those counts, the
repository mixins and the restore row.

The concrete service fields match the `beszel` pattern exactly: `User=root`,
`CacheDirectory=restic`, `UMask=0077`, `Requires=zfs-ready@state.service
sops-decrypt.service` plus `var-lib-restic-ssd.mount`/`var-lib-restic-hdd.mount`
for the local repositories, `OnFailure=deploy-page@%n.service`, and `podman run
--rm --pull=always --read-only --cap-drop=all --cap-add=DAC_OVERRIDE
--security-opt label=disable --security-opt no-new-privileges` with read-only
password/profile/snapshot mounts and a writable cache mount.
`warpgate-backup-ssd.service` and `warpgate-backup-hdd.service` use
`--network none`; `warpgate-backup-r2.service` uses `--network host` with
read-only `r2-credentials.yaml` and `/run/systemd/resolve/resolv.conf`. Each
manifest row carries `Type = "unit"`, `State = "lazy"`, `Disabled = true`,
`Oneshot = true`; the timer instance rows carry only Service/Type/RestartedBy.
`/var/lib/materia/components/warpgate` is git-tracked configuration and is not
in the backup; only `/var/lib/state/warpgate` is backed up. That tree contains the encrypted SQLite database (including stored
target credentials wrapped by `WARPGATE_ENCRYPTION_KEY`), TLS material,
generated SSH keys, the bootstrap completion marker and session recordings.
Recordings are sensitive and share the same state backup custody as the
database; treat backups as secrets.

Publish the server bootc image that carries the updated restore table, stage
it and reboot smortress before live backup/restore verification:

```sh
gh workflow run publish.yml
gh run watch --repo smores56/homelab
# update units/hosts/server/state/ignition/operator/derived-image from the run summary
sudo systemctl start image-update.service
sudo bootc upgrade --apply
sudo systemctl reboot
```

Enable and prove the three backup timer instances, or run the oneshots now:

```sh
sudo systemctl start warpgate-backup-ssd.service
sudo systemctl start warpgate-backup-hdd.service
sudo systemctl start warpgate-backup-r2.service
sudo systemctl list-timers --all 'warpgate-backup@*'
```

For each repository, verify the newest snapshot carries
`unit:warpgate,verified` and includes the state tree before relying on it:

```sh
restic -r /var/lib/restic/ssd/restic --password-file /run/homelab/secrets/restic-password.yaml \
  snapshots --host smortress --tag 'unit:warpgate,verified'
restic -r /var/lib/restic/ssd/restic --password-file /run/homelab/secrets/restic-password.yaml \
  ls latest --host smortress --tag 'unit:warpgate,verified' | grep '^/state/warpgate/'
```

For `hdd`, replace the repository with `/var/lib/restic/hdd/restic`; for `r2`,
source `/run/homelab/secrets/r2-credentials.yaml` first and use the R2
repository URI.

**Cold restore.** Stop Warpgate and all three timer writers before restoring:
stop `warpgate.service`, `warpgate-bootstrap.service`,
`warpgate-gitops.service` and
`warpgate-backup@warpgate-backup-{ssd,hdd,r2}.timer`, then restore the newest
`unit:warpgate,verified` snapshot into a scratch directory on the same host:

```sh
sudo systemctl stop warpgate-gitops.service warpgate.service warpgate-bootstrap.service
sudo systemctl stop warpgate-backup@warpgate-backup-ssd.timer \
  warpgate-backup@warpgate-backup-hdd.timer warpgate-backup@warpgate-backup-r2.timer
drill=/var/lib/restic/ssd/drill/warpgate
sudo rm -rf "$drill"
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  restore latest --host smortress --tag 'unit:warpgate,verified' \
  --exclude-xattr security.selinux --target "$drill"
sudo chown -R 1000:1000 "$drill/state/warpgate"
sudo chmod 0750 "$drill/state/warpgate"
sudo chcon -R -t container_file_t "$drill/state/warpgate"
sudo test -s "$drill/state/warpgate/db/db.sqlite3"
sudo stat -c '%u:%g %a %n' "$drill/state/warpgate/.bootstrap-complete" \
  "$drill/state/warpgate/db/db.sqlite3" "$drill/state/warpgate/tls.certificate.pem" \
  "$drill/state/warpgate/tls.key.pem"
```

Verify `db/db.sqlite3`, `tls.certificate.pem`, `tls.key.pem`,
`.bootstrap-complete` and the recordings are present; preserve ownership
`1000:1000` and mode `0750` for `/var/lib/state/warpgate`, relabel the restored
tree `chcon -R -t container_file_t` if it will be mounted from a restored path,
and move the old live state aside to
`/var/lib/state/warpgate.unrecoverable-$(date -u +%Y%m%dT%H%M%SZ)` before
moving `$drill/state/warpgate` into `/var/lib/state/warpgate`. The default copy
mechanism is the ZFS snapshot; do not install `sqlite3` on the host or in the
image — if an operator needs a manual database copy, use the host's `python3
-m sqlite3`.

**The SOPS `WARPGATE_ENCRYPTION_KEY` must accompany a restored database.**
Restoring `db/db.sqlite3` without the matching runtime-vault
`components.warpgate.warpgate-encryption-key` leaves stored target credentials
undecryptable and target logins fail closed; restoring with a different key is
equally destructive. Keep the key in SOPS custody with the state backup and
never store it in plaintext in git or beside the backup. Decrypt and confirm
the matching key is staged in the `materia-warpgate-encryption-key` Podman
secret before starting `warpgate.service`; then start `warpgate.service`, check
the loopback admin endpoint and admin UI, and verify an existing target
connection uses the stored credentials. If the key is lost or mismatched,
target credentials must be re-entered after a fresh setup.

**Rebuild when backups are unavailable.** Stop Warpgate and its writers, move
`/var/lib/state/warpgate` aside, put or restore all three runtime-vault secrets
(especially a new `WARPGATE_ENCRYPTION_KEY`, `warpgate-admin-password` and
`warpgate-admin-token`), commit the vault ciphertext, and let
`materia-update.service` stage the Podman secrets. Then start
`warpgate-bootstrap.service`, `warpgate.service` and `warpgate-gitops.service`
so the existing component and pinned image recreate empty state:

```sh
sudo systemctl stop warpgate-gitops.service warpgate.service warpgate-bootstrap.service
sudo mv /var/lib/state/warpgate "/var/lib/state/warpgate.unrecoverable-$(date -u +%Y%m%dT%H%M%SZ)"
sudo systemctl start materia-update.service
sudo systemctl start warpgate-bootstrap.service warpgate.service warpgate-gitops.service
```

A fresh bootstrap generates new SSH host and client keys: clear the RSA and
ML-DSA client-key defaults so `client-ed25519` is the only default, recommit
the newly generated `client-ed25519` public line as
`units/platform/state/ssh/authorized-keys.d/warpgate` and redeploy the
smortress image, edge Ignition/live keys and laptop image before any grants;
re-seed every target host key through `known-host` or the admin UI, update the
agent's broker `known_hosts` line for the new Warpgate host key, recreate the
admin password/TOTP policy, let `agent-home-seed.service` or `warpgate-agent-key.service` register
the `agent` SSH public-key user, and re-apply Warpgate GitOps
roles/targets. Recordings from before the rebuild are gone if
the state backup is unavailable.

### 5.34 Make smortress the first Warpgate root target and prove the grant window

After the bootstrap runs, Warpgate has three default SSH client keys:
`client-ed25519`, `client-rsa` and `client-mldsa44-ed25519`. A target with
`auth: {kind: publickey}` and no `key_id` is offered every default key, so trim
the set first: in the admin UI SSH Keys page (or the admin API) clear
`is_default` on or delete `client-rsa` and `client-mldsa44-ed25519`, leaving
`client-ed25519` as the sole default. Read the `client-ed25519` public line with
the pinned `warpgate client-keys` command in §5.30 (or copy it from the admin
UI) and commit that single OpenSSH Ed25519 public-key line as
`units/platform/state/ssh/authorized-keys.d/warpgate`. The private half stays
only in Warpgate's encrypted database: no private key, admin token, password or
operator key enters git or this file. The committed line must be the live
bootstrap's `client-ed25519` key; compare it with the live output and replace
any pre-bootstrap line before publishing the server image. A fresh bootstrap
regenerates host and client keys, so a rebuilt state requires recommitting the
new `client-ed25519` public line and redeploying the smortress image plus the
edge Ignition/live keys and laptop image before any grants.

The smortress image now uses per-user authorized keys:
`/etc/ssh/authorized_keys.d/root` is the shared Warpgate public key file
(`units/platform/state/ssh/authorized-keys.d/warpgate`) and
`/etc/ssh/authorized_keys.d/smores` is the existing operator key file. The
drop-in sets `AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u`,
`PermitRootLogin prohibit-password` and `AllowUsers smores root`, keeps
passwords and keyboard-interactive off everywhere, and keeps the loopback Match
block last re-denying passwords. The build fails if either key file is missing,
empty, wrong type, FIDO, or contains private material, and if root's file does
not match the shared Warpgate public file. Publish the updated server image,
upgrade and reboot smortress, then prove the booted image before any target
proof:

```sh
ssh smortress 'sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1' \
  | tr '[:upper:]' '[:lower:]' \
  | grep -E '^(permitrootlogin|allowusers|authorizedkeysfile) '
sudo ss -ltnp | grep -E ':(18020|18021)\b'
sudo sha256sum /etc/ssh/authorized_keys.d/root
sha256sum units/platform/state/ssh/authorized-keys.d/warpgate
sudo grep -c . /etc/ssh/authorized_keys.d/smores
ssh -i "$HOME/.ssh/id_ed25519" -o IdentitiesOnly=yes -o BatchMode=yes \
  root@smortress true   # expected: Permission denied (publickey)
```

The expected policy lines are `permitrootlogin prohibit-password` (or the
equivalent normalized `permitrootlogin without-password`), `allowusers smores`
and `allowusers root` (sshd prints one line per allowed user), and
`authorizedkeysfile /etc/ssh/authorized_keys.d/%u`; the root file checksum matches the committed
Warpgate public line and the smores file is unchanged. The negative check
proves the smores login key cannot authenticate root. Never weaken the loopback
password denial or point root at the smores file.

The committed GitOps files under
`units/materia/state/components/warpgate/gitops/` define the non-default
`smortress-root` role and the `smortress` target (`roles: [smortress-root]`,
`host: 127.0.0.1`, `port: 22`, `username: root`, `auth: {kind: publickey}`,
with no `ignore`/prompt host-key setting). `warpgate-gitops.service` is a
manifest `Type = "unit"` host oneshot enabled at multi-user, requiring and
ordered after `zfs-ready@state.service`, `warpgate-bootstrap.service` and
`warpgate.service`; it has the bounded healthcheck readiness gate (30 attempts
at 2-second intervals), retries apply at most 3 attempts 5 seconds apart,
pulls the pinned image on every invocation, and mounts state read-write and
config/GitOps read-only with SELinux labels and the encryption-key environment
secret. Validate and inspect it on smortress; `config apply` writes roles and
targets into the database and changes take effect without restarting the
broker:

```sh
sudo systemctl status warpgate-gitops.service --no-pager
sudo journalctl -u warpgate-gitops.service -b --no-pager
sudo podman run --rm --pull=always --network host --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume /var/lib/state/warpgate:/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --volume /var/lib/materia/components/warpgate/gitops:/etc/warpgate/gitops:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b \
  --skip-securing-files --config /etc/warpgate/warpgate.yaml \
  config validate /etc/warpgate/gitops
```

The bootstrap sets target host-key verification to `AutoReject`, never
`ignore`, `auto_accept` or `prompt`. Pre-seed the smortress target host key
before granting by reading the target's
`/etc/ssh/ssh_host_ed25519_key.pub` (second field is the base64 key) or a
verified `ssh-keyscan -p 22 127.0.0.1`, and posting that public line through the
root-only wrapper or the admin UI SSH known-hosts page:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host 127.0.0.1 22 ssh-ed25519 BASE64_KEY
```

An unknown target host key is refused under `AutoReject` and never becomes an
agent prompt. If the smortress host key changes after a rebuild or reinstall,
delete the old known-host entry in the admin UI (or admin API), add the
verified new public line with `known-host`, and retry; never switch verification
to prompt or ignore.

Run the full smortress grant-window proof from the agent sandbox as the
operator (using the password+TOTP admin UI or the sudo wrapper with the
YubiKey touch; the documented password/30-minute cached-sudo-ticket fallback is
acceptable). Record observed UTC timestamps and screenshots/audit references
without secrets. Confirm `client-ed25519` is the only default client key, the
target host key is pre-seeded, and `/etc/ssh/authorized_keys.d/root` matches the
committed public key. Then:

1. With no role assignment (`warpgate-access.sh status agent` shows an empty
   list), `ssh -i ~/.ssh/id_ed25519_warpgate -p 2222
   agent:smortress@access.stonecat-jazz.ts.net` from `agent-coding` is denied /
   has no authorized target.
2. Grant `smortress-root` for 30 minutes (`warpgate-access.sh grant agent
   smortress-root --ttl 30m` or the admin UI). From `agent-coding` the same
   command opens a root shell on smortress (`id -u` prints `0`); open a second
   session and reconnect while the window remains open, proving one grant allows
   multiple/reconnected sessions and is not a per-session approval.
3. While the assignment is active, update its expiry with `grant ... --ttl 2h`
   (or the admin UI); the active assignment is updated through PUT and `status
   agent` shows the new `expires_at`.
4. Wait for `expires_at`; Warpgate's sweep closes the live proxied SSH sessions
   within the sweep window and new logins fail. Record the expiry and close
   times. Target-side processes are not killed and root persistence is not
   undone by expiry.
5. Grant freshly, open a session, then run `warpgate-access.sh revoke agent
   smortress-root`; the live session closes immediately and new logins fail.
6. Inspect Warpgate's audit log and session recordings for the grant, update,
   expiry close, revoke and session events. Recordings are sensitive and share
   state backup custody.
7. Confirm the agent holds no target key: a direct unbrokered SSH attempt from
   `agent-coding` to smortress root (and the smores-key-as-root negative check
   above) fails or has no usable key. Never move Warpgate's private client key,
   admin token or encryption key into the agent context.

### 5.35 Add the smoresnet edge as a Warpgate root target

The edge's root sshd accepts two public keys through Ignition's
`ssh_authorized_keys_local`: the existing operator login key and the shared
Warpgate public key `units/platform/state/ssh/authorized-keys.d/warpgate`.
The rendered public `units/hosts/edge/state/ignition/edge.json` carries both in
root's authorized keys and no secret or private key; a fresh install consumes
it from first boot. An existing edge does not re-read Ignition, so install the
same shared Warpgate public key into both paths its sshd reads
(`/root/.ssh/authorized_keys` and `/root/.ssh/authorized_keys.d/ignition`) over
the tailnet in the same reviewed change that lands the public key file,
preserving the existing operator key and following
`units/hosts/edge/runbook.md` ("Rotate keys on a running edge"). Verify a new
root session before closing the old one. Never put an operator or Warpgate
private key in Ignition or git.

The edge sshd policy (`05-edge-hardening.conf`) keeps `PermitRootLogin
prohibit-password`, `PasswordAuthentication no`, `PermitEmptyPasswords no`,
`KbdInteractiveAuthentication no` and no agent forwarding, so root logs in by
key only; the public firewalld zone still carries no `ssh` service and the
edge remains public TLS with tailnet-only sshd. The tailnet policy adds exactly
one edge grant for Warpgate: `src = ["tag:smortress"]`, `dst = ["tag:vps:22"]`;
the owner grant and the edge's admitted Services stay unchanged, and
`tag:vps`, `tag:probe` and `tag:untrusted` gain nothing. Because the coding
sandbox shares `tag:smortress`, it can TCP-connect to the edge's port 22
directly; the edge accepts only Warpgate's single `client-ed25519` key and the
sandbox holds no target key, so the direct authentication proof below fails.
That shared host-tag direct reach is an accepted residual.

GitOps now has the non-default `smoresnet-root` role and the `smoresnet` target
(`roles: [smoresnet-root]`, `host: smoresnet.stonecat-jazz.ts.net`, `port: 22`,
`username: root`, `auth: {kind: publickey}`, no host-key `ignore`/prompt
setting); the smortress target and role are unchanged. Apply the component
update, restart `warpgate-gitops.service` (or let Materia's `RestartedBy` do
it), confirm `client-ed25519` is still the only default client key, and check
the service's journal for a clean apply. Pre-seed the edge target host key
through `known-host` or the admin UI after verifying it against the edge's
`/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a verified `ssh-keyscan -p
22 smoresnet.stonecat-jazz.ts.net`, and record the entry:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host \
  smoresnet.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY
```

An unknown edge target host key is refused under `AutoReject`, never turned
into an agent prompt. If the edge is reinstalled or its host key changes,
delete the old known-host entry in the admin UI (or admin API), add the
verified new public line with `known-host`, and retry; never switch
verification to prompt or ignore.

Run the edge grant-window proof from `agent-coding` after `warpgate-access.sh
status agent` shows no standing assignment. Confirm no grant denies the agent
session / reports no authorized target. Grant `smoresnet-root` for a short
window (for example `--ttl 2m`) through the admin UI or the sudo wrapper and
open a root shell on smoresnet; open a second session and reconnect before
expiry to prove the window permits multiple sessions. While active, update the
expiry with a PUT via re-grant (or the admin UI) and observe the new
`expires_at`; wait for expiry and confirm live sessions close within Warpgate's
sweep window and new logins fail; then grant freshly, open a session and
`revoke` it to confirm immediate live-session close. Inspect audit and
recordings for the grant/update/expiry/revoke/session events without committing
contents, and record UTC timestamps and the known-host entry.

Prove the negative direct path from `agent-coding`: TCP 22 to
`smoresnet.stonecat-jazz.ts.net` is reachable because the sandbox shares
`tag:smortress`, but `ssh -o BatchMode=yes -o ConnectTimeout=5 root@smoresnet.stonecat-jazz.ts.net true`
fails authentication because the sandbox has no target key. Confirm the agent
never receives edge private keys, Warpgate's private client key, the admin
token or the encryption key. Expiry and revoke close only the proxied session;
target-side root persistence is not undone.

### 5.36 Add the smorespro laptop as a Warpgate root target

The laptop image now installs `openssh-server` always and enables
`sshd.service` at multi-user. Its shipped drop-in
`units/hosts/laptop/state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf`
sets `PermitRootLogin prohibit-password`, `PasswordAuthentication no`,
`KbdInteractiveAuthentication no`, `PermitEmptyPasswords no`,
`PubkeyAuthentication yes`, `AllowUsers root`, `X11Forwarding no`,
`AllowAgentForwarding no`, `AllowTcpForwarding no`,
`AllowStreamLocalForwarding no`, `PermitUserRC no`, `MaxAuthTries 10`,
`LoginGraceTime 60` and
`AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate`, with the loopback
`Match Address 127.0.0.1,::1` re-denial of password and keyboard-interactive
auth last. The drop-in keeps the `05-` name because sshd's second parse
re-reads only matching Match blocks with first-obtained-value semantics, so a
later base drop-in such as `90-enable-localhost-passwords.conf` cannot re-enable
password login. The image copies only the shared Warpgate public key
`units/platform/state/ssh/authorized-keys.d/warpgate` to
`/etc/ssh/authorized_keys.d/warpgate`, root-owned 0644, with no operator key
and no private material; its build runs `sshd -t`, asserts the installed key is
the same single Ed25519 line, and checks `sshd -T -C` from a public
`203.0.113.7` address and loopback `127.0.0.1` for every effective directive
above. The build also proves the effective listeners are the default wildcard
pair (`listenaddress [::]:22` and `listenaddress 0.0.0.0:22`) with no
`ListenAddress` in any drop-in: sshd itself listens wildcard, and firewalld
plus the tailnet ACL own the network gate.

The laptop's public firewalld zone
(`units/hosts/laptop/state/rootfs/usr/share/homelab/firewalld/zones/public.xml`)
removes the base's `ssh` service, so while firewalld is healthy the wired and
wireless LAN and public interfaces admit no port 22; the zone keeps
`mdns`, `dhcpv6-client` and Syncthing's `22000/tcp` and `22000/udp`.
`tailscale0` remains in no firewalld zone: firewalld classifies source zones
before interface/default zones and applies the default public zone to unzoned
interfaces, so the shipped source-bound `tailnet.xml` zone admits only `ssh`
from Tailscale's IPv4 range `100.64.0.0/10` without binding `tailscale0`, while
the tailnet ACL limits port 22 to `tag:smortress` and sshd accepts only
Warpgate's root key. Rebuild, publish, stage and reboot the laptop bootc image
before any live proof, following the laptop runbook §11 and §12; do not leave
unrecorded hand edits on the running laptop:

```sh
gh workflow run publish.yml --ref main
# on smorespro:
sudo bootc upgrade --check
sudo systemctl start image-update.service
rpm-ostree status
sudo systemctl reboot
```

After the reboot, prove the effective policy and firewall on the laptop:

```sh
systemctl is-active sshd.service
sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1 \
  | tr '[:upper:]' '[:lower:]' \
  | grep -E '^(permitrootlogin|passwordauthentication|kbdinteractiveauthentication|permitemptypasswords|pubkeyauthentication|allowusers|authorizedkeysfile|allowtcpforwarding|allowstreamlocalforwarding|allowagentforwarding|x11forwarding|permituserrc|maxauthtries|logingracetime) '
sudo sshd -T | tr '[:upper:]' '[:lower:]' | grep -E '^listenaddress '
stat -c '%U:%G %a' /etc/ssh/authorized_keys.d/warpgate
sudo sha256sum /etc/ssh/authorized_keys.d/warpgate
sha256sum units/platform/state/ssh/authorized-keys.d/warpgate
sudo firewall-cmd --state
sudo firewall-cmd --zone=public --list-services   # omits ssh; keeps mdns dhcpv6-client
sudo firewall-cmd --zone=public --list-ports      # 22000/tcp 22000/udp
sudo firewall-cmd --zone=tailnet --list-all       # sources 100.64.0.0/10, only ssh, no interfaces
sudo firewall-cmd --get-active-zones              # public owns wlp0s20f3/etc; tailnet has sources, no interface
sudo nft list chain inet firewalld filter_INPUT_dispatch
```

The effective policy must report `permitrootlogin prohibit-password` (or
`without-password`), `passwordauthentication no`,
`kbdinteractiveauthentication no`,
`permitemptypasswords no`, `pubkeyauthentication yes`, `allowusers root`,
`authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate`, and the forwarding,
X11, user-rc, MaxAuthTries and LoginGraceTime values above; the listener lines
are the two wildcard addresses; the key file is root-owned 0644, one line, and
its checksum matches the committed Warpgate public key (and the live
`client-ed25519` line from §5.34 — replace the committed placeholder with the
live bootstrap key and redeploy the target key material before grants if a
fresh Warpgate bootstrap regenerated it). Never add an operator key to that
path. With firewalld healthy, a direct LAN or public connection to the
laptop's port 22 is refused (`nc -vz <laptop-lan-ip> 22` from another LAN host
fails, as does a public probe); if firewalld is stopped or its public zone is
changed, stop `sshd` or restore the zone immediately and record the exposure.

The tailnet policy adds a `hosts` alias `smorespro = "100.66.148.78"` (the
laptop's current tailnet IPv4) and exactly one grant `src = ["tag:smortress"]`,
`dst = ["smorespro:22"]` in `units/tofu/state/tailscale.tf`. The laptop stays
in `group:owner` and gains no Tailscale tag, so existing owner grants are
unchanged; `tag:vps`, `tag:probe` and `tag:untrusted` cannot reach the laptop
alias port 22, and no other laptop port is granted. Apply the reviewed
tailnet-policy change before grants. On a laptop reinstall or any address
change, read the new address with `tailscale ip -4` on the laptop, update the
`hosts.smorespro` value in `units/tofu/state/tailscale.tf`, the matching
assertion in `units/tofu/tests/test_tailnet_policy.py` and this runbook, and
re-apply the policy immediately; audit for stale aliases so a reused old
address cannot inherit the `tag:smortress` port-22 grant. That old-IP reuse is
an accepted residual: a stale alias grants only TCP 22 to whatever later uses
the address, and authentication still requires Warpgate's key.

GitOps now adds the non-default `smorespro-root` role and the `smorespro`
target (`roles: [smorespro-root]`,
`host: smorespro.stonecat-jazz.ts.net`, `port: 22`, `username: root`,
`auth: {kind: publickey}`, with no `key_id` and no host-key `ignore`/prompt
setting); the smortress and smoresnet roles/targets are unchanged. Apply the
component update, restart `warpgate-gitops.service` (or let Materia's
`RestartedBy` do it), confirm `client-ed25519` is still the only default
client key, and check the service journal for a clean apply. Pre-seed the
laptop target host key through `known-host` or the admin UI after verifying it
against the laptop's `/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a
verified `ssh-keyscan -p 22 smorespro.stonecat-jazz.ts.net`, and record the
entry:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host \
  smorespro.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY
```

An unknown laptop target host key is refused under `AutoReject`, never turned
into an agent prompt. If the laptop is reinstalled or its host key changes,
delete the old known-host entry in the admin UI (or admin API), add the
verified new public line with `known-host`, and retry; never switch
verification to prompt or ignore.

Run the laptop grant-window proof from `agent-coding` after
`warpgate-access.sh status agent` shows no standing assignment. With no grant,
the agent session reports no authorized target / is denied. Grant
`smorespro-root` for a short window (for example `--ttl 2m`) through the admin
UI or the sudo wrapper and open a root shell when the laptop is awake; open a
second session and reconnect before expiry to prove the window permits
multiple sessions and reconnects. While active, update the expiry with a PUT
via re-grant (or the admin UI) and observe the new `expires_at`; wait for
expiry and confirm live sessions close within Warpgate's sweep window and new
logins fail; then grant freshly, open a session and `revoke` it to confirm
immediate live-session close. Inspect Warpgate's audit log and recordings for
the grant/update/expiry/revoke/session events without committing contents, and
record UTC timestamps and the known-host entry. The laptop sleeps and can be
unreachable: a grant works only while it is awake, and expiry still closes
proxied sessions within the sweep once Warpgate runs.

Prove the negative direct path from `agent-coding`: TCP 22 to the laptop is
reachable because the sandbox shares `tag:smortress`, but
`ssh -o BatchMode=yes -o ConnectTimeout=5 root@smorespro.stonecat-jazz.ts.net true`
fails authentication because the sandbox has no target key. Confirm the agent
never receives laptop private keys, Warpgate's private client key, the admin
token or the encryption key. Expiry and revoke close only the proxied session;
target-side root persistence is not undone, and root on smortress can still
reach Warpgate's DB, encryption key, admin token and stored target keys.

The accepted laptop residuals and responses are: the always-on sshd is
additional surface, accepted for remote access; the laptop must be awake for a
grant and may be unreachable while asleep; personal data is reachable during a
root grant; a laptop root grant can compromise the owner's admin device and
pivot to Warpgate admin or other owner assets (response: revoke the grant,
rotate the Warpgate admin password/TOTP/static token as indicated, and
rebuild or reimage the laptop if compromise is suspected); a stopped or changed
firewalld would expose the key-only sshd on LAN/public interfaces (response:
stop `sshd` or restore the firewall zone, check `firewall-cmd` and unit health
after laptop updates and on suspicion; this is not prevented and not a tested
network boundary); a stale hosts alias can follow a reused old address
(response: update the alias on reinstall/address change and audit stale
aliases); and the smortress-root/Warpgate-admin collapse reaches the laptop
target. The phone (`smoresphone`) is not a root target.

### 5.37 Upgrade the pinned Warpgate release

The image is a deliberate digest hold with no `AutoUpdate`. Every release bump
is a reviewed commit, a restore-based migration dry-run and only then a
maintenance rollout; never replace the digest with a moving tag. The current
reviewed release is upstream tag `v0.32.0` (GHCR tag `0.32.0`, commit
`6e9188430b8f71f48b7e0d5183a8c7f594236a91`) resolved to OCI index digest
`sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b` on
2026-12-20.

Prepare the bump in a branch by resolving the new release’s immutable OCI
index digest from its reviewed upstream tag and updating every copy together:

- `units/tooling/src/homelab/tooling/_catalog.py` — the `warpgate|...` row and
  its release/date/commit provenance comment;
- `units/materia/state/components/warpgate/warpgate.container`,
  `warpgate-bootstrap.service` and `warpgate-gitops.service` — the pinned
  image in every podman command;
- `units/hosts/server/tests/test_warpgate.py`,
  `units/hosts/server/tests/test_quadlets.py` and
  `units/materia/tests/test_components.py` — the exact digest assertions;
- this runbook — the digest shown in the §5.30–§5.39 commands and provenance.

Run the focused component checks and `mise run check` on a clean tree before
asking for merge. On smortress, take fresh verified backups and test the new
image against a restored copy before it ever touches the live database:

```sh
sudo systemctl start warpgate-backup-ssd.service warpgate-backup-hdd.service warpgate-backup-r2.service
drill=/var/lib/restic/ssd/drill/warpgate-upgrade
sudo rm -rf "$drill"
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  restore latest --host smortress --tag 'unit:warpgate,verified' \
  --exclude-xattr security.selinux --target "$drill"
sudo chown -R 1000:1000 "$drill/state/warpgate"
sudo chmod 0750 "$drill/state/warpgate"
sudo chcon -R -t container_file_t "$drill/state/warpgate"
new=ghcr.io/warp-tech/warpgate@sha256:<new-oci-index-digest>
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume "$drill/state/warpgate":/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  "$new" --skip-securing-files --config /etc/warpgate/warpgate.yaml \
  migrate-database 1000
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume "$drill/state/warpgate":/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --volume /var/lib/materia/components/warpgate/gitops:/etc/warpgate/gitops:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  "$new" --skip-securing-files --config /etc/warpgate/warpgate.yaml \
  config plan /etc/warpgate/gitops
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume "$drill/state/warpgate":/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  "$new" --skip-securing-files --config /etc/warpgate/warpgate.yaml client-keys
```

`migrate-database 1000` applies all pending migrations to the scratch copy
(the positive step count bounds how many pending migrations may run); `config
plan` proves the new schema, committed GitOps and encryption key agree, and
`client-keys` proves the restored database opens with the SOPS key. A scratch
failure stops the upgrade. Do not run a destructive down migration as a test or
routine rollback: `migrate-database -1` requires `--destructive`; the rollback
is restoring the pre-upgrade verified snapshot with the matching
`WARPGATE_ENCRYPTION_KEY` (§5.33) and reverting the release commit.

After the scratch dry-run passes, merge the reviewed digest change. Publish the
server bootc image carrying the updated catalog/tooling, stage it and reboot
smortress as in §5.30, then let `materia-update.service` apply the updated
component state. Startup runs the pending migrations on the live DB; verify the
new digest in `podman inspect warpgate`, `systemctl is-active warpgate.service
warpgate-gitops.service`, the bounded `warpgate-gitops.service` journal and
loopback `/api/info`, then log in through the owner-only Service, confirm the
existing targets and recordings are present, and run a short grant/revoke check
through §5.39. If startup or GitOps apply fails, stop the services and restore
the pre-upgrade verified snapshot using §5.33 rather than improvising schema
rollback.

### 5.38 Accepted Warpgate residuals and responses

These are design boundaries, not claims that the estate prevents them. Each
must stay documented in the runbook and feature; do not weaken checks or
safeguards to make a proof pass.

- **Smortress co-location collapse (accepted).** Root on smortress can read
  Warpgate’s SQLite database, encryption key, static admin token, recordings
  and stored target client keys, including edge/laptop keys usable outside
  Warpgate’s TTL. Response: the trusted-but-fallible model; revoke/rotate and
  rebuild if compromise is suspected, or move the broker to a non-grantable
  host if the threat model changes.
- **Host-tag direct reach (accepted).** The `agent-coding` sandbox shares
  `tag:smortress`, so edge/laptop port 22 is directly TCP-reachable once those
  grants exist. Targets accept only Warpgate’s single `client-ed25519` key and
  the agent holds no target key. Response: keep the single-default key policy,
  run the negative direct-auth proofs for both targets, and add a dedicated
  broker identity if the trust model changes.
- **Root persistence and target-side daemons (accepted).** Expiry and revoke
  close Warpgate’s proxied SSH sessions and deny new logins; they do not kill
  target daemons or undo files, units, users or key changes written during the
  window. Response: short TTLs, prompt revoke, and explicit target review after
  unusual grants.
- **Prompt injection is out of scope (accepted).** Repositories, issues, mail
  or web content that steer the agent into destructive root commands are
  outside the trusted-but-fallible model. Response: change the trust model
  before relying on host-root-with-TTL against hostile instructions.
- **Admin UI or static admin token compromise (accepted).** The password+TOTP
  admin login and the static admin token hold broad admin API authority; the
  static token has every admin API permission independent of a user session and
  can grant durable access. Response: revoke role assignments, rotate the
  admin password/TOTP/static token through the vault and admin UI, restart
  Warpgate, and review audit/recordings; never expose `svc:access` beyond
  owner-only 443 / `tag:smortress` 2222 or publish Funnel/public access.
- **Sudo touch fallback (accepted).** YubiKey touch via `pam_rssh` is preferred
  for the wrapper, but sudo PAM can fall back to a password and caches a ticket
  for 30 minutes per TTY; the TOTP admin UI can always grant as well. Response:
  treat the wrapper as a convenience/approval preference, keep the admin UI
  owner-only and password+TOTP protected, and clear cached sudo tickets when
  finishing sensitive work.
- **Edge public TLS with tailnet-only sshd (accepted).** The edge serves
  public TLS web routes from its public image, while sshd is tailnet-only with
  no public firewalld `ssh` service and root key login allows only Warpgate’s
  key. Response: keep the public zone without `ssh`, verify the key-only sshd
  policy and negative public/host/direct-sandbox auth proofs after every edge
  change, and treat edge restart/reinstall as a target host-key replacement.
- **Always-on laptop sshd, sleep and public-zone policy (accepted).** The
  laptop ships an always-on root-key-only sshd; it is reachable only over the
  tailnet from smortress while awake, and sleep/reboot can make grants
  temporarily unusable. Its public firewalld zone removes `ssh` and keeps
  `mdns`, `dhcpv6-client` and Syncthing ports; `tailscale0` stays
  interface-unbound while the source-bound `tailnet` zone admits only `ssh` from
  Tailscale's IPv4 range. Response: check `sshd.service`, `firewall-cmd --state`,
  `--zone=public --list-services`/`--list-ports` and `--zone=tailnet --list-all`
  after updates; stop `sshd` or restore the zones if firewalld fails; record the
  wake proof separately when a proof run catches the laptop asleep.
- **Laptop root grant can pivot to Warpgate admin (accepted).** Root on the
  owner’s laptop can read browser sessions, Tailscale material and admin
  credentials and can forge approval actions. Response: revoke the grant,
  rotate the Warpgate admin password/TOTP/static token as indicated, and
  rebuild or reimage the laptop if compromise is suspected.
- **Laptop firewalld failure exposes key-only sshd (accepted).** If firewalld
  stops, fails or its public zone changes, port 22 is reachable on LAN/public
  interfaces without the tailnet gate, still key-only and requiring Warpgate’s
  key. This is not a tested network boundary. Response: stop `sshd` or restore
  the zone immediately, check `firewall-cmd` and unit health, and record the
  exposure.
- **Hosts-alias old-IP reuse (accepted).** `smorespro = "100.66.148.78"` is a
  static tailnet `hosts` alias; if the laptop is reinstalled or changes address
  without updating the alias and policy tests, an old address keeps the
  `tag:smortress` port-22 grant and could be reused by another device (still
  requiring authentication). Response: read `tailscale ip -4` on reinstall or
  any address change, update `units/tofu/state/tailscale.tf`,
  `units/tofu/tests/test_tailnet_policy.py` and this runbook immediately, and
  audit stale aliases.
- **Backup, upgrade and key-change caveats (accepted).** Backups contain
  recordings and stored target credentials; without the matching SOPS
  `WARPGATE_ENCRYPTION_KEY` restored credentials are unusable. A pinned release
  bump runs future SQLite migrations and needs the §5.37 scratch restore test.
  A target rebuild/reinstall changes its SSH host key: delete the old
  `known-host` entry and add the verified new one; never change verification to
  `prompt` or `ignore`. A fresh Warpgate bootstrap regenerates `client-ed25519`,
  requiring recommit and target redeploy per §5.34–§5.36; the boot
  `warpgate-agent-key.service` re-registers the agent public key automatically,
  while the agent broker `known_hosts` replacement remains manual per §5.32.

### 5.39 Three-target live acceptance matrix and proof status

Run this matrix as the operator after the server dependency rollout, vault
secrets, GitOps apply and target image/key deployments. Record UTC dates and
redacted command output/audit references; never record passwords, tokens,
private keys, TOTP seeds or recording contents. The live matrix below was
executed on 2026-12-21 from the operator-authorized smortress temporary
SSH/sudo session and the agent-coding sandbox; every live cell passed with the
timestamps and redacted evidence in the proof record after the table. The sudo
wrapper ran as root through that operator-authorized temporary smortress
session; the interactive `pam_rssh` YubiKey touch path was not separately
re-touched in this automated run, while the password+TOTP admin UI path was
exercised directly. No second laptop-LAN host was available for a direct LAN
port-22 probe, so laptop LAN closure is recorded from live firewalld/nft
interface-zone evidence plus public probes, honestly rather than invented.

| Acceptance row | smortress | edge | laptop |
| --- | --- | --- | --- |
| Admin password rotated, TOTP enrolled, HTTP policy Password+Totp, password-only admin login refused; owner-only `svc:access` 443/no Funnel | pass 04:02–04:05Z: password-only HTTP 401/`OtpNeeded`, password+TOTP 200, admin `http=Password+Totp`; live Serve 05:42Z owner-only 443/no Funnel | n/a (shared `svc:access`; non-owner tags denied) | n/a (shared `svc:access`; `group:owner` only) |
| `svc:access` ACL: owner-only 443, `tag:smortress`-only 2222, no Funnel/public; `tag:vps`/`tag:probe`/`tag:untrusted` no new access | pass 05:42Z: live Serve status + ACL tests (owner 443, `tag:smortress` 2222, no Funnel/public) | pass static ACL/tests: no new `svc:access` or target grant from `tag:vps`/`tag:probe`/`tag:untrusted` | pass static ACL/tests: `group:owner` unchanged, no `tag:laptop`, only `tag:smortress` -> alias:22 |
| `status agent` empty; ungranted agent session denied/no authorized target | pass: no active assignment at 06:28Z; no-grant probe 04:37:38Z rc 255 | pass 04:39:12Z rc 255; no active grant at 06:28Z | pass 06:26:18Z rc 255; revoked probe 06:26:14Z rc 255; no active grant 06:28Z |
| TOTP admin UI and sudo wrapper both grant `*-root`; root shell `id -u` = 0 from `agent-coding` | pass: TOTP grant 04:25:48Z root; wrapper matrix 04:37:43Z root uid=0 | pass: TOTP 04:39:03Z root; wrapper matrix 04:39:17Z root uid=0 | pass: TOTP 06:26:08Z root; wrapper matrix 06:26:23Z root uid=0; awake/uptime 06:27:28Z |
| Second session and reconnect inside the grant window | pass 04:37:43Z: live1/live2/reconnect all uid=0 host=smortress | pass 04:39:17Z: live1/live2/reconnect all uid=0 host=smoresnet | pass 06:26:23Z: live1/live2/reconnect all uid=0 host=smorespro |
| Active re-grant updates `expires_at` via PUT | pass 04:37:44Z -> 06:37:44Z, PUT observed 04:37:48Z | pass 04:39:18Z -> 06:39:18Z, PUT observed 04:39:22Z | pass 06:26:24Z -> 08:26:24Z, PUT observed 06:26:28Z |
| Expiry: live session closes within Warpgate sweep window; new logins fail; root persistence not undone | pass: expires 04:38:03Z, closed 04:38:08Z (5s), denied 04:38:09Z; target-side `sleep 120` processes survived | pass: expires 04:39:38Z, closed 04:39:43Z (5s), denied 04:39:44Z | pass: expires 06:26:44Z, closed 06:26:47Z (3s), denied 06:26:48Z |
| Fresh grant then `revoke`: live session closes immediately; new logins fail | pass: grant 04:38:11Z, session 04:38:14Z, revoke 04:38:14Z, closed 04:38:14Z, denied 04:38:17Z, inactive | pass: grant 04:39:46Z, session 04:39:49Z, revoke 04:39:49Z, closed 04:39:50Z, denied 04:39:52Z, inactive | pass: grant 06:26:50Z, session 06:26:53Z, revoke 06:26:53Z, closed 06:26:54Z, denied 06:26:56Z, inactive |
| Audit/recordings show grant, update, expiry close, revoke and session events | pass 06:28Z metadata: 6 target sessions, 6 `Terminal` recording rows; log families grant/expiry-change/revoke/session/recording | pass: 6 target sessions, 6 recording rows; same log families | pass: 8 target sessions, 8 recording rows; 3 AutoReject unknown-key events overall; no recording contents read |
| Agent has no target credentials/keys; broker `known_hosts` seeded; target host key pre-seeded through `known-host`, unknown key refused under `AutoReject` | pass: broker `known_hosts` verified; target `127.0.0.1:22` seeded; AutoReject 04:25:39–53Z unknown rejected empty, readd root, revoke denied | pass: target `smoresnet:22` seeded; AutoReject 04:39:01–09Z unknown rejected empty, readd root, revoke denied | pass: target `smorespro:22` seeded 06:25:54Z; AutoReject 06:26:05–14Z unknown rejected empty, readd root, revoke denied; all 3 known-hosts at 06:28Z |
| Negative direct path: smortress root reachable only via per-user root key, smores login key refused as root; edge public/host path closed; laptop LAN/public port 22 closed while firewalld healthy; from `agent-coding` direct TCP 22 to edge/laptop reachable via shared `tag:smortress` but direct SSH refused without a target key | pass 05:44:21Z: root key file 1 line sha256 `737b9f54…` matches Warpgate key; direct agent key and smores/operator key as root both rc255 denied; smores control uid 1001; sshd key-only | pass 04:40:20Z/04:41:22Z: tailnet TCP22 reachable 63ms; direct agent SSH auth rc255 denied; public `:443` open control vs `:22` closed/timeout; firewalld public no ssh, active zones public eth0 vs tailscale tailscale0 | pass 06:28:23Z: tailnet TCP22 reachable 34ms; direct default and agent Warpgate key auth rc255 denied; public `71.234.13.78:22` timeout from sandbox+smortress; firewalld public wlp0s20f3 services `dhcpv6-client mdns` ports only 22000/no ssh, tailnet source `100.64.0.0/10` only ssh/no interfaces, `tailscale0` no zone; no second LAN host available |
| GitOps service on running host exercised bounded healthcheck readiness, retry/start-limit, `Requires=zfs-ready`, `--pull=always` and SELinux mounts; clean `warpgate-gitops.service` apply journal | pass 05:42:33–34Z/05:44:41Z: Requires zfs-ready+bootstrap+warpgate, StartLimit 120/3, Timeout 180, 30x2s healthcheck + 3x5s apply loops, `--pull=always`/network host/read-only/`:z` mounts/encryption secret; journal `6 unchanged, 0 errors`/`Nothing to apply`/Finished success; active/exited Result=success ExecMainStatus=0 | n/a | n/a |
| All three backup repositories contain verified `/state/warpgate`; cold restore drill opens DB/TLS with SOPS `WARPGATE_ENCRYPTION_KEY` and reaches stored target credentials | pass 05:33–05:42Z: ssd `925ba627` 05:33:34Z, hdd `5384861d` 05:34:08Z, r2 `3db3254d` 05:35:43Z (30 files/4.773 MiB, tags `unit:warpgate,verified,host:smortress`, path `/state/warpgate`), tree includes marker/DB+WAL/TLS/12 recordings; cold restore scratch + `migrate-database 1000`/`config plan` 6 unchanged/`client-keys` exit 0; scratch stored-credential root shell `uid=0 host=smortress` 05:42:06Z; live restarted healthy, timers active | n/a | n/a |
| Required focused test suite and `test_backups.py`, `test_resticprofile.py`, `test_repository_contract.py`, `test_secrets.py`, `test_recovery_paths.py` counts pass (33 profiles/services, 8 templates/33 instances, 11 layout services, 38 vault leaves at final main — 37 at approval plus the concurrent Fastmail JMAP leaf) | pass: focused pytest command exit 0; final `mise run check` exit 0; structural assertions 33 profiles/services, 8 templates/33 instances, 11 layout services, 38 vault leaves; current main expects 38 leaves in both `test_warpgate.py` and `test_secrets.py` | n/a | n/a |

**Proof record (2026-12-21 UTC):**

- **Images and rollout.** Server image `sha256:6ae8ee99…` (published from
  `3ddf7d4e`) booted on smortress at 04:24Z with policy true, exact Warpgate
  catalog digest `ghcr.io/warp-tech/warpgate@sha256:0105e9c3…` v0.32.0,
  `/var/lib/state/warpgate` `1000:1000 750`, and `init-zpool` success. Materia
  `warpgate-bootstrap.service` marker skip is `inactive/dead Result=success
  ExecMainStatus=0` and `warpgate.service`/`warpgate-gitops.service` active;
  `materia-update.service` after the `Oneshot = true` manifest fix finished
  success 04:35:53–04:35:58Z at source `b2ea27fb`, caught up 04:36:42–04:36:45Z,
  and `materia-update.timer` is active next 2026-12-22T04:34:39Z. Rotated
  `warpgate-admin-password` Podman secret matches the root-only file by hash;
  live wrapper sha256 `1ba0372f…`. The 04:24–04:27Z `materia-update.service`
  attempt found the `Oneshot` omission and rolled back source to `6c1fd053`
  before the fix; after the 04:35Z forward apply the fixed wrapper and secret
  were restored and the failed rollback did not recur. The laptop image
  `sha256:71f76b6515ed3842c4256c0c81f44c630711902297813a56e3e60283b2dc83c6`
  (commit `47280ac8`) completed publish run `50736779827` at 05:48Z; `bootc
  status` on smorespro at 06:28Z shows that booted `imageDigest`, rollback
  `sha256:0beeae39…`, and uptime 3 min.
- **Admin/auth and ACL.** At 04:02–04:05Z admin password was rotated, TOTP
  enrolled, admin HTTP policy set to `Password+Totp` with `mfa_enforcement=Off`
  for the key-only agent SSH path, password-only login returned HTTP 401
  (`OtpNeeded`), password+TOTP returned 200, and agent user is SSH `PublicKey`
  with one public key, zero roles/admin roles/default roles. Warpgate parameters
  at 06:28Z are recordings enabled, `AutoReject`, MFA off; GitOps has the three
  default-false roles (`smortress-root`, `smoresnet-root`, `smorespro-root`) and
  no standing user-role assignments. `tailscale serve status` at 05:42Z shows
  only tailnet-only `svc:access` HTTPS 443 -> `https+insecure://127.0.0.1:18020`
  and TCP 2222 -> `127.0.0.1:18021`, with no Funnel/public listener; ACL tests
  keep owner-only 443, `tag:smortress`-only 2222, and deny/unchanged sets for
  `tag:vps`/`tag:probe`/`tag:untrusted`.
- **TOTP + AutoReject proofs.** Smortress at 04:25:39–04:25:53Z: deleted its
  known-host, TOTP admin session granted `smortress-root` active to 04:28:11Z,
  unknown-known-host probe returned rc 255 empty output, wrapper re-added the
  host key, the same grant opened a root shell `uid=0 host=smortress`, TOTP
  revoke set status inactive, and the post-revoke probe returned rc 255
  Permission denied. Edge at 04:38:54–04:39:09Z: deleted known-host, TOTP grant
  active to 04:41:27Z, unknown probe rc 255 empty, re-added, same grant root
  shell `uid=0 host=smoresnet`, revoke inactive, post-revoke rc 255 denied.
  Laptop at 06:25:58–06:26:14Z: deleted known-host, TOTP grant active to
  06:28:31Z, unknown probe rc 255 empty, re-added, same grant root shell
  `uid=0 host=smorespro`, revoke inactive, post-revoke rc 255 denied.
- **Grant-window matrices.** Smortress 04:37:37–04:38:19Z: no-grant probe 04:37:38Z
  rc 255 denied; wrapper 30m grant expires 05:07:38Z; live1/live2 both opened
  root at 04:37:43Z and reconnect returned root; active 2h re-grant updated
  `expires_at` to 06:37:44Z (PUT observed 04:37:48Z); shorten to 15s updated to
  04:38:03Z; expiry closed both sessions at 04:38:08Z (5s sweep), after-expiry
  probe 04:38:09Z rc 255 denied, status expired; fresh grant 04:38:11Z, revoke1
  session 04:38:14Z root, revoke 04:38:14Z closed it client rc 0, post-revoke
  probe 04:38:17Z rc 255 denied, inactive. Edge 04:39:11–04:39:54Z: no-grant
  probe 04:39:12Z rc 255; 30m grant expires 05:09:13Z; live1/live2/reconnect
  04:39:17Z root; 2h update to 06:39:18Z (PUT observed 04:39:22Z); shorten to
  04:39:38Z, both sessions closed 04:39:43Z (5s), after-expiry denial 04:39:44Z;
  fresh grant 04:39:46Z, revoke1 session 04:39:49Z root, revoke 04:39:49Z
  closed 04:39:50Z, denial 04:39:52Z, inactive. Laptop 06:26:17–06:26:59Z:
  no-grant probe 06:26:18Z rc 255; 30m grant expires 06:56:18Z; live1/live2/
  reconnect 06:26:23Z root; 2h update to 08:26:24Z (PUT observed 06:26:28Z);
  shorten to 06:26:44Z, both sessions closed 06:26:47Z (3s), denial 06:26:48Z;
  fresh grant 06:26:50Z, revoke1 session 06:26:53Z root, revoke 06:26:53Z
  closed 06:26:54Z, denial 06:26:56Z, inactive. An earlier aborted smortress
  helper run at 04:37:13Z created a 30m grant before the clean rerun; it was
  revoked at 04:37:31Z (state inactive) and left no active grant. After the
  smortress expiry proof, three target-side root `sleep 120` processes from
  proxied sessions remained, confirming the documented residual that expiry
  closes sessions but does not kill target-side work.
- **Audit, recordings and known hosts.** Final admin metadata at 06:28Z:
  parameters `recordings_enable=true`, `ssh_host_key_verification=AutoReject`,
  `mfa_enforcement=Off`; admin HTTP `Password+Totp`; agent SSH `PublicKey` only
  with 1 public key, 0 admin roles, 0 default roles; 3 default-false access
  roles; known-hosts `127.0.0.1:22`, `smoresnet.stonecat-jazz.ts.net:22`,
  `smorespro.stonecat-jazz.ts.net:22` (all `ssh-ed25519`); no active grant
  (`smorespro-root` inactive, `smoresnet-root`/`smortress-root` expired). The
  400-row log capture contains 11 `Granted access role`, 9 `Revoked access role`,
  6 `Changed access role expiry`, 3 `Rejected untrusted host key (auto-reject
  is enabled)`/`Host key is unknown`, and target-session/recording events; the
  sessions API reports 20 target sessions (smortress 6, smoresnet 6, smorespro
  8) and 20 `Terminal` recording metadata rows (smortress 6, smoresnet 6,
  smorespro 8). Only metadata/counts were read; no recording contents were
  inspected.
- **Laptop firewall incident and fix.** The first live laptop image
  (`sha256:0beeae39…`) had sshd active and key-only but tailnet TCP 22 was
  refused because firewalld applies the default public zone to unzoned
  `tailscale0` traffic even though tailscaled's `ts-input` chain accepted it;
  `filter_INPUT_dispatch` jumped unzoned traffic to `filter_IN_public_to_HOST`
  and rejected it. Commit `47280ac8` kept `tailscale0` interface-unbound and
  added a source-bound `tailnet.xml` zone for `100.64.0.0/10` admitting only
  `ssh`, installed with `public.xml` before firewalld; `laptop/check.py`,
  `Containerfile` build asserts, tests and both runbooks were updated. After
  the new image booted, live 06:27–06:28Z evidence shows active zones `public`
  (`wlp0s20f3`, services `dhcpv6-client mdns`, ports only `22000/tcp 22000/udp`,
  no rich rules) and `tailnet` (source `100.64.0.0/10`, service `ssh`, no
  interfaces), `firewall-cmd --get-zone-of-interface=tailscale0` = `no zone`,
  nft dispatch `ip saddr 100.64.0.0/10 jump filter_IN_tailnet_to_HOST` before
  public, public allow only mDNS/dhcpv6/Syncthing, tailnet TCP 22 reachable
  from sandbox (34–39ms), public `71.234.13.78:22` timed out from sandbox and
  smortress, sshd listeners `0.0.0.0:22`/`[::]:22`, effective key-only policy
  above, key file root:root 0644 1 line sha256 `737b9f54…` with no private
  marker. Tailnet ACL restricts the source to `tag:smortress`; no second LAN
  host was available for a direct LAN probe.
- **Negative direct auth.** Smortress 05:44:21Z: direct root SSH to
  `100.122.171.11` with the agent Warpgate user key rc 255 `Permission denied`;
  direct root SSH with the operator smores key rc 255 `Permission denied`;
  same operator key as `smores` control succeeded `uid=1001`; on-host root key
  file is 1 line root:root 0644 sha256 `737b9f54…` and effective sshd policy is
  `permitrootlogin prohibit-password`, password/kbd-interactive no, pubkey yes,
  `authorizedkeysfile /etc/ssh/authorized_keys.d/%u`, `allowusers smores`/`root`.
  Edge 04:40:20Z/04:41:22Z: tailnet TCP 22 reachable in 63ms; direct agent root
  SSH with verified known_hosts rc 255 `Permission denied`; from smortress
  public `192.236.188.99:443` OPEN control vs `:22` CLOSED_OR_TIMEOUT, edge
  firewalld public services empty/ports `443/tcp 41641/udp`, active zones public
  eth0 and tailscale tailscale0. Laptop 06:28:23Z: tailnet TCP 22 reachable in
  34ms; direct default agent auth and direct agent Warpgate key auth both rc 255
  `Permission denied`; public `71.234.13.78:22` timeout from sandbox and
  smortress; live public/tailnet zone/nft evidence above.
- **GitOps running service.** `systemctl show` at 05:44:41Z:
  `Requires=...zfs-ready@state.service warpgate-bootstrap.service
  warpgate.service`, `StartLimitIntervalSec=120`, `StartLimitBurst=3`,
  `TimeoutStartSec=180`, `ActiveState=active SubState=exited Result=success
  ExecMainStatus=0`; unit executes bounded 30x2s `healthcheck` and 3x5s
  `config apply --yes` loops with `podman run --rm --pull=always --network host
  --read-only --user 1000:1000 --cap-drop=all --security-opt
  no-new-privileges`, state/config/gitops `:z` mounts and encryption-key
  secret; live journal 05:42:33–34Z `6 unchanged, 0 errors`/`Nothing to
  apply`/Finished success. Live container inspect confirms pinned digest, state
  mount RW and config mount RO.
- **Backup and cold restore drill.** On smortress 05:33–05:37Z all three
  backup oneshots exited 0: SSD snapshot `925ba627` 05:33:34Z, HDD `5384861d`
  05:34:08Z, R2 `3db3254d` 05:35:43Z, each 30 files/4.773 MiB with paths
  `/state/warpgate` and tags `unit:warpgate,verified,host:smortress`; `ls
  latest` trees include `.bootstrap-complete`, `db/db.sqlite3` + WAL/SHM, TLS
  cert/key and 12 recording pairs (R2 listing 59 lines). Cold drill
  05:40:30–05:42:43Z stopped gitops/warpgate/bootstrap and the three backup
  timers, restored latest SSD snapshot to scratch `/var/lib/restic/ssd/drill/
  warpgate` (58 files/dirs, 4.773 MiB), fixed `1000:1000 0750` +
  `container_file_t`, verified marker 0600, DB+WAL nonempty, TLS cert/key
  hashes match live, 12 recordings; pinned-image checks `migrate-database 1000`
  exit 0, `config plan` `6 unchanged, 0 errors`, `client-keys` exit 0 with
  `client-ed25519` default; started scratch container `warpgate-restore-drill`
  against restored state with the same config/secrets, wrapper status/grant
  read restored DB/TLS, agent SSH through Warpgate at 05:42:06Z returned
  `uid=0 host=smortress` proving stored target credentials decrypt and connect
  with the SOPS `WARPGATE_ENCRYPTION_KEY`, revoked inactive, removed scratch
  container and directory, restarted live services/GitOps and all three backup
  timers plus `materia-update.timer` active; live wrapper status retained only
  the older expired rows (scratch grant absent), GitOps 6 unchanged 0 errors.
- **Agent broker provisioning and auto-registration.** On 2026-12-21 the
  smortress installer from merged `main` (`cbc74425`) provisioned the managed
  agent broker setup: `/var/home/agent/.ssh` `agent:agent 700`, config and
  `id_ed25519_warpgate` `600`, public key `644`, `known_hosts` `640`, the
  `agent-coding` Quadlet `Volume=/var/home/agent/.ssh:/opt/data/.ssh:rw`
  mount, and the pinned `[access.stonecat-jazz.ts.net]:2222` broker entry in
  `known_hosts`. Inside `agent-coding`, `ssh -G smortress` resolved
  `agent:smortress`, `access.stonecat-jazz.ts.net:2222`,
  `IdentityFile ~/.ssh/id_ed25519_warpgate`, `IdentitiesOnly yes`,
  `StrictHostKeyChecking true` and `/opt/data/.ssh/known_hosts`. The booted
  server image provides `warpgate-access sync-agent-key`; the 09:03–09:04Z
  component apply logged `agent public key synced` but rolled back because the
  manifest row omitted `Oneshot = true`. After the manifest fix (`0a53525a`,
  PR #486) and regression test, the 19:45:00–19:45:02Z apply exited 0 and
  installed/enabled `warpgate-agent-key.service`, which logged `agent public key
  synced` at 19:45:01Z; `materia_last_run_success` is 1, `materia_last_run_rollback`
  is 0, and a second apply exited 0. With the operator's temporary UI-granted
  `smortress-root` assignment active, `ssh smortress` from `agent-coding`
  returned `uid=0 root host=smortress`, while `ssh smoresnet` without a grant
  returned rc 255 `Permission denied`; role grants stayed operator-managed and
  touched only by the UI, and broker `known_hosts` stays manually seeded and
  fail-closed.
- **Final static checks.** The task's focused pytest command passed exit 0 on
  the final tree; `mise run check` exited 0 with platform 73 passed, server 182
  passed/1 skipped, tooling 603 passed and guards 138 passed (the runbook-only
  proof commit's affected selection; the earlier full feature gate on the
  laptop firewall-fix tree published as `47280ac8` also passed laptop 128
  passed/5 skipped and homelab 209 passed alongside its server 180 passed/1
  skipped run). Structural counts 33
  profiles/services, 8 templates/33 instances, 11 layout services, 38 vault
  leaves; current main's `test_warpgate.py` and `test_secrets.py` both expect
  38 leaves matching the concurrent Fastmail JMAP token already present on
  main; no check or firewall/sshd/ACL assertion was weakened.

Use this timestamped sequence for each target. From the operator laptop, open
`ssh -A smortress` so the sudo wrapper runs on smortress and `pam_rssh` can
request the YubiKey touch, with the documented password/30-minute cached-ticket
fallback. Record a UTC timestamp beside each step and keep session output free
of secrets:

```sh
# On agent-coding: TARGET is smortress, smoresnet or smorespro; ROLE is
# smortress-root, smoresnet-root or smorespro-root.
date -u +%FT%TZ                         # no-grant probe
ssh -i ~/.ssh/id_ed25519_warpgate -p 2222 "agent:${TARGET}@access.stonecat-jazz.ts.net"
# Expect denial/no authorized target; then on smortress (via operator laptop
# `ssh -A smortress`) run the wrapper as root and record UTC timestamps:
#   sudo /var/lib/materia/scripts/warpgate-access.sh status agent
#   sudo /var/lib/materia/scripts/warpgate-access.sh grant agent "${ROLE}" --ttl 30m
date -u +%FT%TZ                         # open root shell; repeat for second session/reconnect
#   sudo /var/lib/materia/scripts/warpgate-access.sh grant agent "${ROLE}" --ttl 2h
#   sudo /var/lib/materia/scripts/warpgate-access.sh status agent   # new expires_at (PUT)
date -u +%FT%TZ                         # wait for expires_at; record close within sweep + new login refused
#   sudo /var/lib/materia/scripts/warpgate-access.sh grant agent "${ROLE}" --ttl 2m
date -u +%FT%TZ                         # fresh root shell open
#   sudo /var/lib/materia/scripts/warpgate-access.sh revoke agent "${ROLE}"
date -u +%FT%TZ                         # live session closed immediately; new login refused
```

The negative and inspection commands to timestamp alongside the matrix are:

```sh
# smortress as the operator from a checkout: smores key cannot authenticate root
ssh -i "$HOME/.ssh/id_ed25519" -o IdentitiesOnly=yes -o BatchMode=yes root@smortress true
sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1 | tr '[:upper:]' '[:lower:]' | grep -E '^(permitrootlogin|allowusers|authorizedkeysfile) '
# Broker known_hosts and target host keys: compare loopback and Service scans,
# then inspect the seeded [access.stonecat-jazz.ts.net]:2222 and target entries;
# unknown target keys reject under AutoReject, never prompt.
ssh-keyscan -T 5 -p 18021 127.0.0.1
ssh-keyscan -T 5 -p 2222 access.stonecat-jazz.ts.net
# Edge/laptop direct sandbox probes: TCP reach may succeed via shared tag, auth must fail.
ssh -o BatchMode=yes -o ConnectTimeout=5 root@smoresnet.stonecat-jazz.ts.net true
ssh -o BatchMode=yes -o ConnectTimeout=5 root@smorespro.stonecat-jazz.ts.net true
# Laptop port 22 refusal from another LAN host and a public probe while
# firewalld is healthy; firewall state is checked on the laptop itself:
nc -vz <laptop-lan-ip> 22
# On the laptop:
sudo firewall-cmd --state
sudo firewall-cmd --zone=public --list-services
sudo firewall-cmd --zone=public --list-ports
sudo firewall-cmd --zone=tailnet --list-all
# Backup/restore drill plus ACL and live GitOps evidence are the commands in
# §5.31–§5.37 and §5.39; no secrets or recording contents are printed.
```

## 6. Recover

### 6.1 Restore an application by hand

Stop every writer of the unit's datasets first, including `immich-dump.timer`,
and stop that service's three backup timer instances
(`<component>-backup@<service>-backup-{ssd,hdd,r2}.timer`) so no snapshot runs
while you restore.

Each service has one resticprofile profile per repository, `<service>-ssd`,
`<service>-hdd` and `<service>-r2`, all reading the same
`/run/homelab/secrets/restic-password.yaml`. Restore a verified snapshot with
the host's restic binary; `ssd` and `hdd` differ only in the repository path,
and `r2` reads the dotenv output with `set -a; . /run/homelab/secrets/r2-credentials.yaml; set +a` before the command.

```sh
drill=/var/lib/restic/ssd/drill
for unit in files photos books beszel music wallpapers github feeds agent-local home warpgate; do
  sudo restic -r /var/lib/restic/ssd/restic \
    --password-file /run/homelab/secrets/restic-password.yaml \
    restore latest --host smortress --tag "unit:$unit,verified" \
    --exclude-xattr security.selinux --target "$drill/$unit"
done
# The table's owners: smores for the data plane and capture archive, the
# assistant for its state, uid 1000 for the app-owned feeds and the Warpgate
# broker, and root for the root-running Beszel hub.
sudo chown -R smores:smores "$drill"/{files,photos,books,music,wallpapers,github}
sudo chown -R assistant:assistant "$drill/agent-local"
sudo chown -R 1000:1000 "$drill"/{feeds,warpgate}
sudo chcon -R -t container_file_t "$drill"
```

For `hdd`, replace the repository with `/var/lib/restic/hdd/restic`; for `r2`,
export the dotenv output and use the repository URI in the profiles
(`s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`).
The restore lands each recorded path under the target: `/raw/<group>` becomes
`$drill/<unit>/raw/<group>` and `/state/<path>` becomes
`$drill/<unit>/state/<path>`.

**The mail and calendar feeds now belong to Fastmail.** The collectors dial
`imap.fastmail.com:993` and `https://caldav.fastmail.com/dav/` with the
collectors-only `agent-fastmail-app-password`; the broker holds only
`agent-fastmail-api-token` for the JMAP mail-folder tools. A pre-cutover `feeds`
snapshot restores the retired pre-Fastmail epoch, not current mail or calendar
state: restore such a snapshot only to a scratch `--target` location (as in the
drill loop above), never in place over `/srv/email`, `/srv/calendar` or
`/var/lib/state/agent/feeds` while the Fastmail collectors are live.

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

**The retired media state is removed only after the gateway proof.**
`/var/lib/state/agent/media` has no restore unit and no restore path. Delete the
live directory on smortress only after confirming the full gateway live proof
succeeded and no restore of the old snapshots is needed. The retired media
backup profiles no longer run, and each surviving profile's retention forget
filter names its own `unit:<service>` and `verified` tags, so no scheduled
retention forgets snapshots tagged `unit:agent-media`: the operator forgets and
prunes every snapshot carrying that tag—including any without `verified`—from
the `ssd`, `hdd` and `r2` repositories once the live directory is gone, then
confirms the tag query returns `[]` for each repository. Make sure no recovery
reader download is in progress before pruning. There is no boot-time cleanup:
the removal and forget below are operator steps after the proof, never a unit
or tmpfiles rule.

```sh
sudo rm -rf /var/lib/state/agent/media
test ! -e /var/lib/state/agent/media
sudo bash -c '
set -euo pipefail
for repository in /var/lib/restic/ssd/restic /var/lib/restic/hdd/restic; do
  restic -r "$repository" \
    --password-file /run/homelab/secrets/restic-password.yaml \
    forget --prune --host smortress --tag unit:agent-media --unsafe-allow-remove-all
  restic -r "$repository" \
    --password-file /run/homelab/secrets/restic-password.yaml \
    snapshots --json --no-lock --host smortress --tag unit:agent-media
done
set -a
. /run/homelab/secrets/r2-credentials.yaml
set +a
repository=s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress
restic -r "$repository" \
  --password-file /run/homelab/secrets/restic-password.yaml \
  forget --prune --host smortress --tag unit:agent-media --unsafe-allow-remove-all
restic -r "$repository" \
  --password-file /run/homelab/secrets/restic-password.yaml \
  snapshots --json --no-lock --host smortress --tag unit:agent-media
'
```

The two local snapshot queries and the R2 snapshot query each print `[]` after
the forget and prune complete; the tag query isolates only the retired unit and
leaves every surviving profile's snapshots untouched. restic 0.19.1 refuses a
policy-less forget unless `--unsafe-allow-remove-all` is given; it is required
here because every snapshot carrying the retired tag is being removed.

Every recorded path belongs to a live mountpoint named by the storage table: for
`books` the two restored trees are `$drill/books/raw/books` and
`$drill/books/state/opdshelf`, so copy each tree over its live mountpoint; never
copy `$drill` itself.

### 6.1b Prove a restore keeps the feeds absence markers

`feeds` is its own restore unit (`/raw/email`, `/raw/calendar`,
`/state/agent/feeds`), not part of a gateway's state: it is the only copy of the
calendar, finance, browsing and mail sources, and
`units/boot-helper/src/homelab/boot_helper/storage.py` says why. Those sources supply no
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
After the Fastmail cutover, a current `feeds` backup's folder and calendar
ledgers name `fastmail.mail` and `fastmail.calendar`; a pre-cutover snapshot
keeps the retired pre-Fastmail provider epoch and is scratch-only, never an
in-place restore over Fastmail feeds.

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
counter is installed. `/usr/share/homelab/greenboot-units.txt` is what
"serving" means for this host for the boot verdict; `/usr/share/homelab/deploy-units.txt`
is the deploy ordering and wait list and also names the data units checked
non-fatally. A boot that never reaches userspace spends one of the three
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
nothing from smortress. `units/recovery/README.md` is the design and the at-rest
guarantees, and `units/hosts/edge/runbook.md` is the procedure on the box. Plain restic
with the kit's password remains the fallback when the edge itself is gone.

### 6.3 Capture and restore the GitHub archive

`github-capture.timer` starts the capture every Saturday at 21:00, three
hours before the R2 run, and writes `smores56`'s repositories, issues, pull
requests, releases, discussions, wikis and gists into `/var/srv/github/github`.
The dataset is the `github` restore unit, so its history is already in the
three backup repositories. A capture runs as the dataset's owner -- `smores`, the account
`units/boot-helper/src/homelab/boot_helper/storage.py` names and `init-zpool` applies -- reads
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
  into the wreck either: it exits rather than repairing it. The mirror check
  runs inside the same pinned `agent-runtime` image as the capture, as the
  dataset's owner, in a read-only no-network container, so the host image needs
  no `git` or `setpriv`. Remove that one directory under
  `github/repositories/<name>/` and re-run.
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
(`units/boot-helper/src/homelab/boot_helper/storage.py`). Watch the first run and correct the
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

A backup service runs one resticprofile profile for one service and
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

The single declarative backup spec is the source:
`units/tooling/src/homelab/tooling/backups.py` declares components, services,
dataset roots, `ssd`/`hdd`/`r2` targets, hooks, timer template and retention.
Regenerate the checked-in native `profiles.toml`, concrete service units,
timer templates and manifest backup blocks with:

```sh
uv run --locked --all-packages homelab-tooling backups render
uv run --locked --all-packages homelab-tooling backups check
```

`backups check` and `units/materia/tests/test_backups.py` fail on byte drift or
stale generated files; edit the spec, never the generated files. One
`<service>-<target>` profile per service and repository lives in
`/var/lib/materia/components/<component>/profiles.toml`. Validate a profile
with `resticprofile --config <profiles.toml> --name <profile> show` or preview
a run with `resticprofile --dry-run --config <profiles.toml> --name <profile> backup`;
no host driver, lifecycle record or freshness verifier exists beside it.

### 6.5 Back up, verify and retain the services

Each component with backups owns one daily timer template,
`<component>-backup@.timer` (eight components: `agent`, `host-jobs`, `beszel`,
`immich`, `navidrome`, `opdshelf`, `syncthing`, `warpgate`). The template sets
`Unit=%i.service`, `OnCalendar=daily`, `Persistent=true`,
`RandomizedDelaySec=900` and `WantedBy=timers.target`. Each profile still has
its concrete oneshot service `<service>-backup-<target>.service` and a concrete
timer instance `<component>-backup@<service>-backup-<target>.timer`, where
`<target>` is `ssd`, `hdd` or `r2`; the instance activates the matching service
through `Unit=%i.service` without renaming any service. Each service requires
the readiness probes its snapshot paths need (`zfs-ready@raw-<group>.service` or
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
[profiles.photos-ssd.backup]
check-after = true

[profiles.photos-ssd.retention]
after-backup = true
prune = true
keep-daily = 14
keep-weekly = 8
keep-monthly = 12
host = "smortress"
tag = "unit:photos,verified"

[profiles.photos-ssd.check]
read-data-subset = "1/30"
```

A failed backup service pages `deploy-page@%n.service`; read the journal above
and the service's own failure body. To clear a snapshot a killed service left
behind, use the exact name in §6.4; never remove a `resticprofile-*` snapshot by
wildcard. Independent repositories mean one failing destination never blocks
another: `r2` does not `copy` from `ssd` or `hdd`, and the three are independent
jobs.

**Roll out the timer templates and prove them on the host.** After this change
merges and `materia-update.service` has applied it, stop the old concrete timers
(names without `@`) and remove their enabled `timers.target.wants` links, then
prove the 33 new template instances are enabled and none of the old concrete
timers remains:

```sh
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -60

# Stop only the old concrete timers (exclude the new @ instances) and unlink them.
systemctl list-units --type=timer --all --plain --no-legend '*-backup-*.timer' |
  awk '$1 !~ /@/ {print $1}' | xargs -r sudo systemctl stop
sudo find /etc/systemd/system/timers.target.wants -maxdepth 1 -type l \
  -name '*-backup-*.timer' ! -name '*@*' -delete
sudo systemctl daemon-reload

systemctl list-timers --all --no-pager '*-backup@*.timer'
systemctl list-timers --all --no-pager --no-legend '*-backup@*.timer' |
  grep -c '@.*-backup-'   # 33
systemctl list-timers --all --no-pager --no-legend '*-backup@*.timer' |
  grep -oE '[a-z-]+-backup@[a-z-]+\.timer' | xargs -r systemctl is-enabled   # 33 enabled
systemctl list-timers --all --no-pager '*-backup-*.timer' | grep -v '@'   # no output: old timers absent
```

`list-timers` must show 33 rows naming
`<component>-backup@<service>-backup-<target>.timer`, each enabling its matching
`<service>-backup-<target>.service` in the ACTIVATES column, with no old concrete
timer loaded. At the next daily window, prove a
sample instance fired its concrete service on time (a manual `systemctl start`
is not this proof):

```sh
systemctl list-timers --all --no-pager 'immich-backup@photos-backup-ssd.timer'
sudo journalctl -u photos-backup-ssd.service -b --no-pager | tail -40
```

The timer's LAST column must show the run within the daily window plus
`RandomizedDelaySec=900`, and the service journal must show the resticprofile run
it triggered. If the template instance does not trigger its service, revert the
timer-template change; do not add a wrapper or helper script.

## 7. Tailnet and access

### 7.1 The web terminal

`https://terminal.<tailnet>.ts.net/` is zellij's own web client.
`dev.mise.zellij-web.service` and `dev.mise.zellij-main-timer.timer` are
mise-managed user units declared in `units/dotfiles/personal/state/mise.personal.toml`.
Zellij is the owner's mise-installed tool (`aqua:zellij-org/zellij` in the
global Linux mise config), and both units run it through the owner's shim at
`%h/.local/share/mise/shims/zellij`; the server image ships no `/usr/bin/zellij`
and no Zellij pin. The image's tmpfiles fragment lingers the owner so the
manager starts at boot with no login. `mise bootstrap` writes the units under
`~/.config/systemd/user` and owns their enablement, restarts, removal and drift
status; the systemd directives the mise schema has no key for
(`ConditionUser=smores`, `KillMode=process`, and the start-limit pair for the
web unit) live in mise-managed drop-ins beside them. Serve terminates TLS for
`svc:terminal` and forwards to `127.0.0.1:8082`, so the unit rename has no route
impact.

The owner's `smortress` session is not this unit's: a zellij session ends with its
last pane or with a quit, and creating it only when the web server started left
a box with nothing for a remote session manager to list — the pane shows
sessions that exist, so an empty box has nothing to attach to.
`dev.mise.zellij-main-timer.timer` runs the owner's mise shim
(`%h/.local/share/mise/shims/zellij attach smortress --create-background`) every
30 seconds whether or not anything is attached, so `smortress` exists from boot
and comes back after it is closed. Both units carry the same
`Environment=PATH=` declaration, because a session server inherits the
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
sudo -u smores -H ~smores/.local/share/mise/shims/zellij web --create-token --token-name operator
sudo -u smores -H ~smores/.local/share/mise/shims/zellij web --list-tokens
```

A token does not expire, so rotation is a revoke and a mint:

```sh
sudo -u smores -H ~smores/.local/share/mise/shims/zellij web --revoke-token operator
```

The host-local proof is the server, its owner, the session list and the
Service, in that order. `zellij web --status` is not the probe: it exits 0
whether the server is running or not.

```sh
sudo -u smores -H XDG_RUNTIME_DIR=/run/user/$(id -u smores) \
  systemctl --user is-active dev.mise.zellij-web.service
curl -fsS http://127.0.0.1:8082/info/version
sudo -u smores -H ~smores/.local/share/mise/shims/zellij list-sessions    # smortress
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
sudo -u smores -H ~smores/.local/share/mise/shims/zellij web --create-token --token-name operator
sudo -u smores -H ~smores/.local/share/mise/shims/zellij web --list-tokens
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
(`units/platform/state/sudoers/11-agent-socket`) is what lets `pam_rssh` find the agent at all**:
sudo drops the variable before the PAM stack runs, and without the keep every
escalation silently falls back to the password.

Agent forwarding also needs the server's local SELinux module. OpenSSH 10.6's
`agent_listener_user()` creates `~/.ssh/agent` with `mkdir_path()`, which opens
each existing path component with `O_RDONLY|O_DIRECTORY`; with
`selinux-policy-45.26-1.fc45`, `sshd_session_t` lacks `read` on `home_root_t`
(`/var/home`), so sshd logs `mkdir_path: open("/var/home"): Permission denied`
and `agent_listener_user: failed to create agent socket parent directory`,
then never exports `SSH_AUTH_SOCK`. `pam_rssh` logs
`SSH agent socket address not configured` and sudo falls back to the password.
`homelab.cil` carries upstream's `files_list_home(sshd_session_t)` rule
(selinux-policy 45.29 / rhbz#2584565). When an SSH login still prompts for the
password, check the forwarding failure and its AVC:

```sh
journalctl -u sshd -b --no-pager | grep -E 'mkdir_path|agent_listener_user'
sudo ausearch -m avc -ts recent
```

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
for the agent so it cannot start a second listener. The Materia `agent`
component's `agent-home-seed.service` installs the rootless
`agent-coding.container`, the root-owned `mise-agent.toml` profile
(`units/dotfiles/engine/state/global/mise.agent.toml`), and the pinned tools
through mise: OpenCode `2.6.6` to
`~/.local/share/mise/installs/github-sst-opencode/2.6.6/opencode` and
agent-browser `0.45.0` to
`~/.local/share/mise/installs/github-vercel-labs-agent-browser/0.45.0/agent-browser`.
The seed links `~/.local/bin/opencode` and `~/.local/bin/agent-browser` to
those pinned paths, seeds the one-coordinator plugin and shell wrapper from the
component's `templates/coding/`, and writes the coding password from the
`agent-coding-password` Podman secret into 600 `service.json` without putting
the value in argv. The Quadlet mounts the agent home into the generic runtime
image, so the dynamically linked binary finds its libc. A weekly timer runs
`podman auto-update` in the agent's rootless store, and the Quadlet's
`AutoUpdate=registry` restarts the container when the runtime tag moves.
`serve --service` reads `~/.config/opencode/service.json` for the port and
password; the agent service carries no provider environment. Serve terminates
TLS for `svc:agent` and forwards to `127.0.0.1:49374`. The agent's
`opencode.json` has no built-in websearch provider and names only the
host-specific `agent-tools` remote MCP server
(`http://10.89.79.2:18014/mcp` on smortress and
`https://agent-tools.stonecat-jazz.ts.net/mcp` on smorespro). On smortress only,
`agent-home-seed.service` also provisions the coding agent's Warpgate broker
SSH key and managed host-alias config (`ssh smortress`, `ssh smoresnet`, `ssh
smorespro`), and `warpgate-agent-key.service` registers its public key on
Warpgate user `agent`; see §5.32. Its unit also runs the agent CDP system
socket `browser-cdp-proxy.socket` on the podman bridge `10.88.0.1:9223`. The
proxy service runs `systemd-socket-proxyd` through `/bin/sh` so SELinux places
it in `initrc_t`, whose domain can bind the podman-bridge port and exec the
pinned proxy binary.

The Quadlet sets `RunInit=true`, so Podman's minimal init runs as the
container's PID 1 and reaps orphaned grandchildren from hooks and tool
commands. Without it, `opencode serve` is PID 1 and does not reap them; zombies
accumulate against Podman's default 2048-task cgroup limit until ordinary
commands fail with `EAGAIN`. Prove the init and a zero zombie count after a
burst of tool commands:

```sh
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  podman inspect -f '{{.HostConfig.Init}}' agent-coding
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  podman exec agent-coding sh -c \
  '(sleep 0.2 &); sleep 0.5; cat /sys/fs/cgroup/pids.current /sys/fs/cgroup/pids.max; ps -eo stat= | grep -c "^Z" || true'
```

The inspect prints `true`; the probe prints the task count and ceiling followed
by `0`. The root boundary proof covers both checks as well.

The container runs with SELinux separation disabled. The server executes a
binary from the agent's home and writes its rootless store there; relabelling
either tree to `container_file_t` would reach the whole home and the Podman
store itself. The user split and the two mounts are the boundary, and the
sandbox claim is not one this host makes.

Rootless podman needs a subordinate UID/GID range for the agent; the
`principals` component's `principals-subuid.sh` adds the next free 65536 block
after every existing range when `/etc/subuid`/`/etc/subgid` have no `agent`
entry, adopts a valid existing block, and fails closed on a malformed or
overlapping row so the agent never shares the owner's mapping. If the agent's
rootless store was created under a different graph driver (the `overlay
overwritten by vfs` warning), reset that empty store once:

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

The Service is declared in `units/tofu/state/tailscale.tf`; apply the tailnet policy before
the host's reconciler runs, or the first advertise fails until the Service
exists.

The image no longer defines the `agent` or `assistant` accounts. The Materia
`principals` component declares `agent` (uid/gid 968) on both hosts and
`assistant` (uid/gid 967) on smortress with private groups and homes;
`principals-apply.service` runs `systemd-sysusers`, `principals-subuid.sh`,
`systemd-tmpfiles --create` for the homes and named ACLs, `principals-acl.sh`
and the read-only `principals-check.sh`. `agent-home-seed.service` is ordered
after it and installs the coding agent's config, pinned mise tools, Quadlet and
rootless password. The owner's `~/Repos` is not shared. Verify live state and
drift after `materia update` with:

```sh
getent passwd agent assistant
id agent
stat -c '%a %U:%G %n' /var/home/agent /var/home/assistant /var/home/smores /var/home/smores/Documents
sudo /var/lib/materia/scripts/principals-check.sh
sudo systemctl status principals-apply.service agent-home-seed.service --no-pager
```

A manual re-seed or migration stops the coding container first and then checks
for a manually started `opencode serve`: the unit stop does not catch a
hand-started process, and the Quadlet cannot publish `49374` while any process
holds it. `ss -ltn | grep 49374` must print nothing first.

```sh
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  systemctl --user stop agent-coding.service
ss -ltn | grep 49374 || true
```

### 7.3.1 Principal adoption, retire, rename and UID/GID migration

`systemd-sysusers` is create/add-only. `principals-check.sh` fails closed on a
wrong UID/GID, home owner or mode, missing or extra ACL, unexpected
supplementary group, missing linger file or malformed subuid range; it never
mutates an account. Adopt an existing account once before landing its row by
stopping dependent services, backing up state, and recording the live values.
For any change, stop `agent-coding.service` in the agent manager and
`agent-home-seed.service`/`agent-home-seed` dependents, and back up
`/var/home/agent`, `/var/home/assistant` and `/var/lib/state/agent/local` (see
the recovery sections above). Then:

- **Wrong primary or supplementary group:** `sudo usermod -g agent agent` and
  `sudo usermod -G "" agent`; the check rejects extra groups.
- **Wrong home path:** use `sudo usermod --home /var/home/agent agent` only
  (never `-m`; `/home` resolves to `/var/home`); repair the owner with
  `sudo usermod --home /var/home/smores smores` only after verifying
  `homelab-tooling home-layout check smores agent assistant`.
- **Retire a principal:** remove its row from the component, stop its services,
  back up its home and state, then remove the account with `sudo userdel` and
  the reviewed home tree; removal is never automatic on component pruning.
- **Rename or change UID/GID:** stop every dependent service and user manager,
  back up the home/state, update ownership recursively with
  `chown -R -h`/`usermod -u` or `groupmod -g`, update component pins, re-run
  `sudo systemctl start principals-apply.service` through `materia update`, and
  prove with `principals-check.sh` and the boundary script. Do not let the
  apply service silently rewrite an existing identity.

`units/boot-helper/src/homelab/boot_helper/storage.py` declares the dataset owners and the assistant's read ACLs
and re-applies them at every boot. The boundary is the Unix user split, not a
data UID.


The agent's `service.json` is written by `agent-home-seed.service` from the
`agent-coding-password` Podman secret (mirrored from the central vault's
`components.agent.agent-coding-password`), with only the port, password and
`SHELL=/bin/bash` environment. It renders the key-free `opencode.json` with the
host-specific `agent-tools` MCP endpoint from the component templates, removes
legacy GitHub/TinyFish credential files and the old `.bashrc` `GH_TOKEN`
loader, and installs the pinned mise tools. Never put a provider key in the
agent service; the coding agent has no `gh`, GitHub PAT or TinyFish key.
GitHub and web search come only through the brokered `agent-tools` MCP server.
Do not run `opencode service set env TINYFISH_API_KEY '<value>'` for the agent
service; that command remains only for an owner desktop service outside the
coding agent. A template or pin change is applied by updating the component
and letting `materia update` restart `agent-home-seed.service`, not by curling
another binary by hand.

The owner's desktop service may carry the TinyFish provider key in the owner's
own account and password manager; the agent service never does. The
password is the second gate after the tailnet, and a paired app stays signed in
until it changes, so store it in the password manager. The dotfiles shim reads
the password from `~/.config/opencode/remote-password` on the laptops; after
changing the service password, update the dotfiles vault binding that feeds
that file, run
`sh units/dotfiles/engine/state/scripts/decrypt-secrets.sh --refresh`, and
re-pair any device that already held the old password.

Pair the phone from the agent's account. The link is one-time and expires in
five minutes; `--url` makes it name the Service instead of localhost, so the app
stores the tailnet URL.

```sh
sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent) \
  /var/home/agent/.local/bin/opencode pair \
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
merged dotfiles change still runs as `smores` through the owner's apply, and
that is the accepted residual: the owner's review and merge are the
authorization.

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
cd ~/Repos/github.com/smores56/homelab
sudo units/dotfiles/engine/state/scripts/check-agent-boundary.sh
```
