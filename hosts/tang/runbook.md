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

Record every `sha256sum` line — a retired key keeps a leading `.` and the glob
hides it, so the set is every attachment, not two — and the thumbprint from
`tang-show-keys`. Compare the thumbprint with the value smortress was installed
with:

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

Stage the operator inputs the renderer reads -- gitignored, and read from
`hosts/tang/ignition/operator/`. The PIV 9a public keys are the same ones that
open smores, the PSK is the SmoresNet one, and the hash is the `smores`
account's sha512crypt hash (the value `smores.password_hash` holds in
`secrets/boot.json`):

```sh
install -d -m 0700 hosts/tang/ignition/operator
$EDITOR hosts/tang/ignition/operator/piv-9a-key     # one `ssh-ed25519 ...` per line
printf '%s\n' '<SmoresNet PSK>' > hosts/tang/ignition/operator/wifi-psk
(umask 077; openssl passwd -6 > hosts/tang/ignition/operator/password-hash)
hosts/tang/scripts/render-ignition.sh --check
```

`--check` renders the document with butane and writes nothing. The write itself
is one command, run as root because `arm-image-installer` refuses a non-root
caller: it downloads the URL pinned in `hosts/tang/pins.env`, verifies the
bytes with `sha256sum -c`, renders the ignition, and only then opens the card. A
checksum mismatch exits before `arm-image-installer` runs:

```sh
sudo hosts/tang/scripts/provision-sd.sh --media /dev/sdX
```

To fetch and verify the image without a card (the download pre-flight), omit
`--media`. `arm-image-installer` is the Fedora package; the script refuses if it
is not on PATH. The installer embeds the rendered document at
`/ignition/config.ign` and adds `ignition.config.file=/ignition/config.ign` to
the boot arguments, so first boot needs no network server.

## 4. First boot

The Ignition document is the rendered one from §3: the hostname, the `smores`
user with the PIV 9a public keys and the account hash, the `SmoresNet` WiFi
keyfile with `zone=lan`, and sshd enabled. It is embedded in the card; there is
no server and no `ignition.config.url=` step.

`arm-image-installer` wrote `ignition.firstboot=1
ignition.config.file=/ignition/config.ign` into the boot partition, so U-Boot
needs no added kernel argument. If the card was written by hand instead, embed
the rendered document at `/ignition/config.ign` and use the same
`ignition.config.file`, or serve it for exactly one boot and point first boot at
it with `ignition.config.url=http://<operator>:<port>/tang.ign`; remove the
served or embedded document after the first boot.

Confirm the board boots, the WiFi associates, and `ssh smores` works. Keep the
LAN SSH open: it is the break-glass path when the tailnet is down.

## 5. The Tang keys

The image carries none, and the socket serves nothing until they arrive.

```sh
# on the old Pi, stream the two files (never print them)
sudo tar -C /var/db/tang -cf - . | ssh smores@<new-host> 'sudo tar -C /var/db/tang -xf -'
# then, on the new host
sudo chown -R tang:tang /var/db/tang
sudo chmod 0440 /var/db/tang/*.jwk
sudo restorecon -R /var/db/tang
sha256sum /var/db/tang/*.jwk       # must equal step 1, line for line
sudo tang-show-keys 7654           # must equal step 1's thumbprint
```

Copy names as well as bytes: `tangd-keygen` names each file after its
thumbprint, and a second key under another name would join the advert.

If the thumbprint is the expected one, stage it so greenboot checks it after
every future boot:

```sh
sudo install -d -m 0755 /etc/homelab
echo '<thumbprint from step 1>' | sudo tee /etc/homelab/expected-thumbprint
sudo chmod 0644 /etc/homelab/expected-thumbprint
```

### Export the key set to the kit

The cards are a spare, not a backup, and without the key set every Clevis-bound
disk falls back to the passphrase added in §1.6 at a console. Copy the set to the
**homelab core recovery** Bitwarden item as file attachments, and put the advert
thumbprint in a custom field. Attach every `.jwk` (a rotation leaves more than two
until the old key is retired), never print a key, and keep each file's name: a
leading `.` marks a key rotated and keeps it out of the advert.

```sh
# on the Pi: the file names are the set, retired keys included
sudo sha256sum /var/db/tang/*.jwk
sudo sh -c 'cd /var/db/tang && sha256sum -- .[!.]*.jwk 2>/dev/null'   # rotated out of the advert
sudo tang-show-keys 7654
```

Attach every `.jwk` and record the thumbprint from the second command. The
restore below copies the files back under exactly those names; the kit item's
acceptance is the attachment names and the advert thumbprint, line for line.

### Restore the key set from the kit

A fresh card carries the image and no key, so the socket serves nothing until
the kit's attachments arrive. Download every `.jwk` from the
**homelab core recovery** item; the names are the thumbprints, so keep them,
including a leading `.` on a key retired out of the advert.

```sh
# on the operator machine, after downloading the attachments
umask 077
install -d -m 0700 /tmp/tang-restore
cp -a /path/to/attachments/. /tmp/tang-restore/
```

The rebuilt Pi has the image and no key, and the attachments are on the
operator machine, so the set has to cross the wire before the install:

```sh
# on the operator machine, to the rebuilt Pi
tar -C /tmp/tang-restore -cf - . |
  ssh smorespi -o User=root 'umask 077; install -d -m 0700 /tmp/tang-restore &&
    tar -C /tmp/tang-restore -xf -'
```

On the rebuilt Pi:

```sh
sudo install -d -o tang -g tang -m 0750 /var/db/tang
sudo find /tmp/tang-restore -maxdepth 1 -type f -name '*.jwk' \
  -exec install -o tang -g tang -m 0440 {} /var/db/tang/ \;
sudo restorecon -R /var/db/tang
ls -A /var/db/tang                    # every attachment, names unchanged
sudo tang-show-keys 7654              # the thumbprint in the custom field
```

The two checks are the kit's acceptance: `/var/db/tang` holds the attachment
names, and the advertised thumbprint is the custom-field value. When both match,
stage the thumbprint for greenboot as step 5 does:

```sh
sudo install -d -m 0755 /etc/homelab
echo '<thumbprint from the kit>' | sudo tee /etc/homelab/expected-thumbprint
sudo chmod 0644 /etc/homelab/expected-thumbprint
find /tmp/tang-restore -type f -exec shred -u {} +
rmdir /tmp/tang-restore
```

`clevis luks pass` is the next proof on a host that is already bound; a rebuilt
Pi whose key set changed is the re-bind below, not this restore.

### Re-bind a host when the key set is lost

A lost key set is not a lost disk: the token stays bound and the offline
passphrase is the way in. The host's root token is the SSS policy Ignition wrote
(`hosts/server/ignition/smortress.bu`): Tang and TPM2, threshold 2, with the Tang
key's thumbprint pinned. Re-binding must rebuild that policy and the pin, not a
bare Tang token.

Regenerate the server's keys first. `tangd-keygen` names each file after its
thumbprint; the directory's current advert is the thumbprint to pin:

```sh
sudo install -d -m 0755 /var/db/tang
sudo tangd-keygen /var/db/tang
sudo chown tang:tang /var/db/tang/*.jwk
sudo chmod 0440 /var/db/tang/*.jwk
sudo restorecon -R /var/db/tang
sudo tang-show-keys 7654
```

Two pins move with a regenerated key set, and a host that misses either fails
closed: this Pi's greenboot check reads `/etc/homelab/expected-thumbprint`, and
smortress's next install renders `hosts/server/ignition/operator/tang-thumbprint`
into the Ignition config. Update both to the new thumbprint.

Then, at a console on the host (the token needs the network to Tang), replace the
slot. Options must precede the pins: `-k -` reads the existing passphrase from
stdin, `-y` accepts the advert. Unbind the old slot first, then bind the SSS
policy with the same threshold and the new thumbprint:

```sh
sudo clevis luks list -d /dev/disk/by-partlabel/root
sudo clevis luks unbind -d /dev/disk/by-partlabel/root -s <slot>
sudo clevis luks bind -y -k - -d /dev/disk/by-partlabel/root sss \
  '{"t":2,"pins":{"tang":[{"url":"http://10.0.0.193:7654","thp":"<new thumbprint>"}],"tpm2":{}}}'
# prove it without a reboot; the volume key must never reach the terminal
sudo clevis luks pass -d /dev/disk/by-partlabel/root -s <new slot> >/tmp/k
sudo shred -u /tmp/k
```

`clevis luks regen` is not used here: it re-encrypts the config `luks list`
prints, which drops the `thp` pin, so a regen silently downgrades the binding.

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

After the reboot, greenboot runs `/etc/greenboot/check/required.d/10-health.sh`: an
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
ssh smorespi 'sudo tar -C /var/db/tang -cf - .' | (umask 077; cat >/tmp/tang-keys.tar)
# after the swap, stream it to the booted drill host
ssh smorespi 'sudo tar -C /var/db/tang -xf -' </tmp/tang-keys.tar
shred -u /tmp/tang-keys.tar
```

SSH admits only `smores` (`10-hardening.conf`), so `tar` reaches the root-owned
`/var/db/tang` through `sudo` on each Pi.

Then, on the drill host (console or SSH), put the ownership, label and
checksums right before the socket is trusted again:

```sh
sudo chown -R tang:tang /var/db/tang
sudo sh -c 'chmod 0440 /var/db/tang/*.jwk /var/db/tang/.[!.]*.jwk 2>/dev/null'
sudo restorecon -R /var/db/tang
sudo sh -c 'sha256sum /var/db/tang/*.jwk /var/db/tang/.[!.]*.jwk 2>/dev/null'   # every line recorded in step 1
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
