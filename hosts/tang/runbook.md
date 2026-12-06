# smorespi: the Tang server

A Raspberry Pi 3 running this repository's `hosts/tang` image: Fedora IoT on
arm64, serving Tang on `10.0.0.193:7654` for one of the two shares in
smortress's LUKS `sss` policy (Tang + TPM2 on PCR 7, threshold 2).

The machine name is `smorespi`; the host tree is named by role, `hosts/tang`,
the way `hosts/server` is `smortress`.

## What must not change

- The URL, the port and the two JWK files. The Clevis token in smortress's LUKS
  header is bound to the key's thumbprint and to `http://10.0.0.193:7654`; a new
  address, a new port or a regenerated key is a re-bind, not an update.
- The threshold and the TPM2 PCR policy. They belong to smortress's header.
- The offline passphrase keyslot. It is the fallback for the whole policy; prove
  it exists before touching anything (step 1).

## 1. Before the change

On this machine:

```sh
homelab=/srv/git/github.com/smores56/homelab-platform
ssh smorespi -o User=root 'sh -c "cat /etc/os-release; dpkg -l tang | tail -1"'
ssh smorespi -o User=root 'sha256sum /var/db/tang/*.jwk'
ssh smorespi -o User=root 'tang-show-keys 7654'
```

Record the two lines of `sha256sum` and the thumbprint from `tang-show-keys`.
Compare the thumbprint with the value smortress was installed with:

```sh
cat /srv/git/github.com/smores56/homelab-platform/hosts/server/ignition/operator/tang-thumbprint
```

They must match. If they do not, stop: the binding and the server disagree
about which key is the estate's, and copying either one forward would break an
unattended boot.

Then prove smortress still has its way in without Tang:

```sh
sudo cryptsetup luksDump /dev/disk/by-partlabel/root | sed -n '/^Keyslots:/,/^Tokens:/p'
```

A passphrase keyslot has to be there beside the Clevis token. If it is not, add
it first (`hosts/server/runbook.md` §1.6) — without it this change has no
fallback.

## 2. Build and publish

```sh
cd "$homelab"
git switch main && git pull --ff-only
scripts/build-image.sh tang          # local proof; needs podman and binfmt for arm64
```

CI publishes on any change under `hosts/tang/`, or by hand:

```sh
gh workflow run publish-tang-image.yml
gh run watch
```

The run summary names the signed digest and the tag it moved. It builds on an
arm64 runner because the base is arm64 by tag, and it moves `:latest` only after
the digest is signed and verified -- and `:latest` is what this host tracks.

## 3. The SD card

Two cards, never one: the old card is the rollback and is never written.

```sh
podman run --rm --privileged -v /dev:/dev -v "$PWD:/work" -w /work \
  registry.fedoraproject.org/fedora:45 \
  sh -c 'dnf -y install arm-image-installer && arm-image-installer \
    --image=Fedora-IoT-raw-45-*.aarch64.raw.xz --target=rpi3 --media=/dev/sdX --resizefs'
```

## 4. First boot

The Ignition document carries the hostname, the `smores` user with the PIV 9a
public keys, the `SmoresNet` WiFi keyfile with `zone=lan`, and sshd enabled.
`hosts/tang/ignition/tang.bu` is the template; the PSK and the account hash are
the operator's, are substituted on the machine that writes the card, and are
never committed.

```sh
butane --pretty --strict hosts/tang/ignition/tang.bu >/tmp/tang.ign
python3 -m http.server 8000 --directory /tmp    # served once, from the LAN
```

At the U-Boot prompt, add the kernel argument (the extlinux entry on the boot
partition carries the same line for later boots):

```
ignition.config.url=http://10.0.0.2:8000/tang.ign
```

Confirm the board boots, the WiFi associates, and `ssh smores` works. Keep the
LAN SSH open: it is the break-glass path when the tailnet is down.

## 5. The Tang keys

The image carries none, and the socket serves nothing until they arrive. The
keys live only on the Pi, so the recovery kit has to carry them: without a copy a
dead Pi loses the second factor and unattended boot until the Clevis token is
re-bound at a console.

### Export the keys to the recovery kit

Take the two `.jwk` files and the thumbprint while the Pi still answers, and add
them to the **homelab core recovery** item. Bitwarden encrypts attachments at
rest, so the item is the escrow and the files never ride the repository.

```sh
# on the operator machine, from the running Pi (never print the files)
umask 077
install -d -m 0700 /tmp/tang-export
ssh smorespi -o User=root 'tar -C /var/db/tang -cf - .' |
  tar -C /tmp/tang-export -xf -
ssh smorespi -o User=root 'sha256sum /var/db/tang/*.jwk' >/tmp/tang-export/SHA256SUMS
ssh smorespi -o User=root 'tang-show-keys 7654' >/tmp/tang-export/thumbprint
```

Attach both `.jwk` files, `SHA256SUMS` and `thumbprint` to the item, record the
value of `thumbprint` as its custom field, then shred the local copy:

```sh
shred -u /tmp/tang-export/*
rmdir /tmp/tang-export
```

Copy names as well as bytes: `tangd-keygen` names each file after its
thumbprint, and a second key under another name would join the advert.

### Restore the keys from the kit

A fresh card carries the image and no key, so the socket serves nothing until
the escrowed files arrive. The names are the thumbprints, so keep them.

```sh
# on the operator machine, after downloading the attachments
umask 077
install -d -m 0700 /tmp/tang-restore
cp /path/to/<thumbprint>.jwk /tmp/tang-restore/    # both .jwk files

# on the new host
sudo install -d -o tang -g tang -m 0755 /var/db/tang
sudo install -o tang -g tang -m 0440 /tmp/tang-restore/*.jwk /var/db/tang/
sudo restorecon -R /var/db/tang
sha256sum /var/db/tang/*.jwk       # must equal SHA256SUMS, line for line
sudo tang-show-keys 7654           # must equal the escrowed thumbprint
```

If the thumbprint is the expected one, stage it so greenboot checks it after
every future boot:

```sh
sudo install -d -m 0755 /etc/homelab
sudo install -m 0644 /tmp/tang-restore/thumbprint /etc/homelab/expected-thumbprint
shred -u /tmp/tang-restore/*
rmdir /tmp/tang-restore
```

Streaming the directory between two live Pis is the same restore without the
detour through the kit:

```sh
sudo tar -C /var/db/tang -cf - . | ssh smores@<new-host> 'sudo tar -C /var/db/tang -xf -'
sudo chown -R tang:tang /var/db/tang
sudo chmod 0440 /var/db/tang/*.jwk
sudo restorecon -R /var/db/tang
sha256sum /var/db/tang/*.jwk
sudo tang-show-keys 7654
```

### Re-bind if the key is lost

When no JWK survives, the key cannot be restored. Generate a new pair, record its
thumbprint, and re-bind smortress's token at a console. This is the §8 exception,
not the routine path.

On the Pi:

```sh
sudo tangd-keygen /var/db/tang
sudo chown -R tang:tang /var/db/tang
sudo chmod 0440 /var/db/tang/*.jwk
sudo restorecon -R /var/db/tang
sudo tang-show-keys 7654           # the new thumbprint: record it
```

Stage the new thumbprint in the repository and on the Pi:

```sh
thumbprint=$(sudo tang-show-keys 7654 | head -n 1)
sudo install -d -m 0755 /etc/homelab
printf '%s\n' "$thumbprint" | sudo tee /etc/homelab/expected-thumbprint >/dev/null
sudo chmod 0644 /etc/homelab/expected-thumbprint
printf '%s\n' "$thumbprint" > hosts/server/ignition/operator/tang-thumbprint
```

On smortress, from a console with the offline passphrase, replace the token:

```sh
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
sudo clevis luks unbind -d /dev/disk/by-partlabel/root -s "$slot"
sudo clevis luks bind -d /dev/disk/by-partlabel/root sss \
  '{"t":2,"pins":{"tpm2":{"pcr_ids":"7"},"tang":{"url":"http://10.0.0.193:7654"}}}'
```

`clevis luks bind` asks for the existing passphrase; the data it writes is the
new binding. Prove it before rebooting:

```sh
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
sudo clevis luks pass -d /dev/disk/by-partlabel/root -s "$slot" >/tmp/k
sudo shred -u /tmp/k
```

Then run the export again, so the kit carries the key that is actually bound.

## 6. The image

```sh
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab-platform/tang:latest
sudo systemctl reboot
```

That one line is also the migration for a Pi whose deployment was pinned to a
digest: after it, `bootc upgrade` follows `:latest` and nothing has to be resolved
by hand again.

After the reboot: `bootc status` names the new deployment, `systemctl status
tangd.socket` is active, and `tang-show-keys 7654` is unchanged. The host now
updates itself: the platform update timer stages a deployment every Sunday at
04:30, and nothing reboots on its own.

### Moving the state into the homelab namespace

The paths the fleet shares are named `homelab` now. Tang's files are the operator's
and never image content, so they move by hand: the key and the thumbprint live under
`/etc/homelab`, the enrolment marker under `/var/lib/homelab`, and the stage-only
updater's state under `/var/lib/homelab/update`. Move them in the switch window,
before the first boot that runs the new units:

<!-- names:legacy -->
```sh
sudo install -d -m 0755 /etc/homelab /var/lib/homelab
sudo mv /etc/tang/. /etc/homelab/           # tailscale-authkey, expected-thumbprint
sudo rmdir /etc/tang                        # fails if a file was left behind: read `ls -A`
sudo mv /var/lib/tang/tailscale-enrolled /var/lib/homelab/tailscale-enrolled
sudo rmdir /var/lib/tang
sudo mv /var/lib/tang-update /var/lib/homelab/update
sudo systemctl restart tailscale-up.service firewall-tailscale.service
tailscale status
```

**The thumbprint file is what greenboot reads after every boot**, at
`/etc/homelab/expected-thumbprint`: a move that misses it turns a healthy Tang into a
failed boot. The Tang keys themselves are not in any of these directories -- they stay
in `/var/db/tang`, where `tangd` reads them.

**The WiFi profile's zone is `lan` now.** firewalld names a zone after the file
the image ships, so the profile the ignition wrote has to be re-pointed in the
same window: a profile bound to a zone the image no longer ships lands `wlan0`
in Fedora's default zone, and Tang is unreachable at the first unattended boot.

<!-- names:legacy -->
```sh
# the saved profile said zone=tang, which this image no longer has
sudo nmcli connection modify SmoresNet connection.zone lan
sudo nmcli connection up SmoresNet
sudo firewall-cmd --get-active-zones       # wlan0 under lan
```

**The units the previous image enabled are still linked in `/etc`.** A
deployment replaces `/usr` and keeps `/etc`, so `/etc/systemd/system/*.wants/`
holds one dangling symlink per unit the new image no longer ships -- a renamed
unit under `multi-user.target.wants/`, a retired timer under
`timers.target.wants/`. systemd skips a dangling symlink, so nothing fails and
nothing starts twice, and the operator may sweep them in the same window:

```sh
sudo find /etc/systemd/system -xtype l -delete
```

## 7. The cutover

1. Power the old Pi off; swap the new card into the same board (the MAC, the
   DHCP reservation and `10.0.0.193` follow it).
2. From smortress: `curl -fsS http://10.0.0.193:7654/adv` returns the advert and
   carries the thumbprint.
3. Prove the existing binding without rebooting:

```sh
sudo clevis luks pass -d /dev/disk/by-partlabel/root -s <slot> >/tmp/k
sudo shred -u /tmp/k
```

4. Reboot smortress inside the window. It must unlock through Clevis. A
   passphrase prompt means Tang did not answer: unlock by hand and roll back.
5. Keep the old card for at least one successful boot cycle.

## 8. Rollback

Power off, put the old card back, power on. The MAC and the address follow the
board, so Tang returns with the same key and the same binding, and smortress
boots unattended again. Do not re-bind smortress to a new key: that is a console
operation with the passphrase and it is only the answer when the old card is
gone.

## 9. The tailnet

Management only; Tang never listens there.

```sh
sudo install -d -m 0755 /etc/homelab
sudo sh -c 'umask 077; cat > /etc/homelab/tailscale-authkey'   # paste the key, then Ctrl-D
sudo systemctl restart tailscale-up.service firewall-tailscale.service
tailscale status
```

The ACL entry is `tag:pi` with `22` for the owner and nothing else
(`tofu/tailscale.tf`). Once `ssh smorespi` has survived a reboot, the LAN SSH
may be closed; keep it while the tailnet is being proved.

## 10. Updating

This host stages and a person reboots -- the fleet's update rule, stated once in
`docs/conventions.md` ("Delivery").

```sh
sudo bootc upgrade --check     # read-only: has the tag moved?
sudo systemctl start platform-update.service
sudo bootc status             # the staged deployment
sudo systemctl reboot         # only when smortress is not due to come up
```

The signature is checked on that pull: `/etc/containers/policy.json` rejects by
default, so an unsigned build of the repository never reaches the staged slot.

After the reboot, greenboot runs `etc/greenboot/check/required.d/10-tang.sh`: an
empty key directory passes, and once keys exist the advert must answer and
carry `/etc/homelab/expected-thumbprint`. A failure rolls the deployment back.

## 11. The key-restore and cutover drill

Rehearse both halves on a second SD card before the old one is the only copy: a
card that boots this repository's image and serves the estate's key, and a
cutover that proves smortress's Clevis binding without touching its disk. The
card is the only thing that changes; the board, the MAC and `10.0.0.193` follow
it.

The drill card is flashed and provisioned as steps 3, 4 and 6 do. A card
straight from step 3 has no `smores` user, no WiFi profile and no repository
image, so it both cannot be reached and serves nothing; and a fresh card makes
its own SSH host key, which the old entry in `known_hosts` will reject:

```sh
ssh-keygen -R smorespi
```

### Key restore

A fresh card carries the image and no key, so the socket serves nothing until
the two files arrive. Take the archive off the running Pi first, while it still
answers, then put it on the card that booted in its place; the drill's
acceptance is the values recorded in step 1, compared line for line rather than
eyeballed.

```sh
# on the operator machine, from the running Pi (never print the files)
ssh smorespi -o User=root 'tar -C /var/db/tang -cf - .' | (umask 077; cat >/tmp/tang-keys.tar)
# after the swap, stream it to the booted drill host
ssh smorespi -o User=root 'tar -C /var/db/tang -xf -' </tmp/tang-keys.tar
shred -u /tmp/tang-keys.tar
```

Then, on the drill host (console or SSH), put the ownership, label and
checksums right before the socket is trusted again:

```sh
sudo chown -R tang:tang /var/db/tang
sudo chmod 0440 /var/db/tang/*.jwk
sudo restorecon -R /var/db/tang
sha256sum /var/db/tang/*.jwk       # the two lines recorded in step 1
sudo tang-show-keys 7654           # the thumbprint recorded in step 1
```

The thumbprint is a name as well as a value: `tangd-keygen` names each file
after its thumbprint, so a copy that renames a file changes the key set the
advert carries. Compare the names too.

Stage the thumbprint the boot checks against, as step 5 does:

```sh
sudo install -d -m 0755 /etc/homelab
echo '<thumbprint from step 1>' | sudo tee /etc/homelab/expected-thumbprint
sudo chmod 0644 /etc/homelab/expected-thumbprint
```

### Cutover rehearsal

With the restored card in the board and the old card kept aside, prove the
advert from smortress, then the binding, without a reboot:

```sh
curl -fsS http://10.0.0.193:7654/adv   # the advert answers and carries the thumbprint
sudo clevis luks pass -d /dev/disk/by-partlabel/root -s <slot> >/tmp/k
sudo shred -u /tmp/k
```

An advert that does not answer or a refused `clevis luks pass` is the drill
failing: power off and put the old card back (step 8). The reboot is the last step -- boot
smortress inside the window as step 7 does and confirm it unlocks through Clevis
with no passphrase prompt -- and the old card is kept for one full boot cycle
after that.
