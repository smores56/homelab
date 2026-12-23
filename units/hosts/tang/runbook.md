# smorespi: the Tang server

A Raspberry Pi 3 running this repository's `units/hosts/tang` image: Fedora IoT on
arm64, serving Tang on `10.0.0.193:7654` for one of the two shares in
smortress's LUKS `sss` policy (Tang + TPM2 on PCR 7, threshold 2).

The machine name is `smorespi`; the host unit is named by role, `units/hosts/tang`,
the way `units/hosts/server` is `smortress`.

The board runs Debian today. This page is the first install of the image, in the
order an operator runs it, and then the way back: the rollback is software and
needs no old SD card. The Debian card is the abort while it is still in the
board, and it is retired once the drill in §11 passes. Every `sudo` step below
is run by a person at a console or an interactive SSH session; nothing on the Pi
runs this page.

## What must not change

- The URL, the port and the two JWK files. The Clevis token in smortress's LUKS
  header is bound to the key's thumbprint and to `http://10.0.0.193:7654`; a new
  address, a new port or a regenerated key is a re-bind, not an update.
- The threshold and the TPM2 PCR policy. They belong to smortress's header.
- The offline passphrase keyslot. It is the fallback for the whole policy; prove
  it exists before touching anything (step 1).

## 1. Before the change

The Debian Pi is not this repository's system: its account and its keys are the
operator's. Reach it at its console, or over SSH with an account and password it
admits; do not count on the repository's keys there. The reads below change
nothing.

```sh
# at the Debian Pi's console
cat /etc/os-release
dpkg -l tang | tail -1
sudo sh -c 'sha256sum /var/db/tang/*.jwk /var/db/tang/.[!.]*.jwk 2>/dev/null'
sudo tang-show-keys 7654
lsblk -dno NAME,SERIAL,SIZE,TRAN
```

Record every `sha256sum` line -- a retired key keeps a leading `.` and the glob
hides it, so the set is every attachment, not two -- the thumbprint from
`tang-show-keys`, and the Debian card's serial (or, if the reader reports none,
its model and size). The serial is what step 3 refuses to write. Compare the
thumbprint with the value smortress was installed with, on the operator machine:

```sh
# on the operator machine
homelab=$HOME/Repos/github.com/smores56/homelab
cd "$homelab"
cat units/hosts/server/state/ignition/operator/tang-thumbprint
```

They must match. If they do not, stop: the binding and the server disagree
about which key is the estate's, and copying either one forward would break an
unattended boot.

Then prove smortress still has its way in without Tang. The keyslot listing
alone is not the proof; the passphrase has to open the volume:

```sh
# on smortress
sudo cryptsetup luksDump /dev/disk/by-partlabel/root | sed -n '/^Keyslots:/,/^Tokens:/p'
sudo cryptsetup open --test-passphrase /dev/disk/by-partlabel/root
```

A passphrase keyslot has to be there beside the Clevis token, and
`--test-passphrase` has to exit 0. If the keyslot is missing, add it first
(`units/hosts/server/runbook.md` §1.6) -- without it this change has no fallback. If
the passphrase does not open the volume, stop and restore it from the kit.

### Export the key set to the kit

The Debian card is a spare, not a backup, and the card that replaces it carries
no key. Copy the set to the **homelab core recovery** Bitwarden item as file
attachments before the Debian card leaves the board, and put the advert
thumbprint in a custom field. Attach every `.jwk` (a rotation leaves more than
two until the old key is retired), never print a key, and keep each file's name:
a leading `.` marks a key rotated and keeps it out of the advert.

The archive is made as root on the Debian Pi, written to a file so the binary
tar stream never crosses a TTY, then read by the operator account. `ssh -t` is
what lets `sudo` prompt; no step here assumes passwordless sudo. Record the set
and the advert again from the Pi side before the archive is made:

```sh
# at the Debian Pi's console: the file names are the set, retired keys included
sudo sha256sum /var/db/tang/*.jwk
sudo sh -c 'cd /var/db/tang && sha256sum -- .[!.]*.jwk 2>/dev/null'   # rotated out of the advert
sudo tang-show-keys 7654
```

```sh
# on the operator machine, from the Debian Pi
(
  set -euo pipefail
  umask 077
  trap 'ssh -t smorespi "sudo shred -u /run/jwk-set.tar 2>/dev/null || true"' EXIT
  ssh -t smorespi 'sudo sh -c "tar -C /var/db/tang -cf - . > /run/jwk-set.tar && chown $(id -un) /run/jwk-set.tar && chmod 0400 /run/jwk-set.tar"'
  install -d -m 0700 /tmp/tang-export
  scp smorespi:/run/jwk-set.tar /tmp/tang-export/jwk-set.tar
  ssh -t smorespi 'sudo shred -u /run/jwk-set.tar'
  tar -C /tmp/tang-export -xf /tmp/tang-export/jwk-set.tar
  shred -u /tmp/tang-export/jwk-set.tar
)
```

Then compare the local copies with the values recorded above and attach every
`.jwk` to the kit item under exactly the names `ls -A` prints:

```sh
# on the operator machine
ls -A /tmp/tang-export
shopt -s nullglob dotglob
keys=(/tmp/tang-export/*.jwk)
shopt -u nullglob dotglob
((${#keys[@]})) || { echo "no .jwk exported"; exit 1; }
sha256sum "${keys[@]}"
```

A missing or extra line is a failed export: stop, do not attach a partial set,
and do not shred the local copies until Bitwarden reports every attachment
uploaded. The kit item's acceptance is the attachment names, the `sha256sum`
lines and the advert thumbprint, line for line.

```sh
# on the operator machine, after the uploads are confirmed
find /tmp/tang-export -type f -exec shred -u {} +
rmdir /tmp/tang-export
```

### Escrow the rebuild inputs

The renderer reads three operator files from `units/hosts/tang/state/ignition/operator/`
(gitignored), and a rebuilt card needs all three before `provision-sd` will
write it. The PIV 9a public keys are the ones that open smores and can be
re-derived from the YubiKeys. The WiFi PSK and the `smores` account hash cannot:
the PSK is the SmoresNet one, and the hash is
`hosts.server.smores.password_hash` in the central vault
`units/materia/state/secrets/vault.yml`. Attach both files to the **homelab core
recovery** item now, names unchanged, so the rebuild path in §11 does not depend
on a working `units/materia/state/` checkout:

```sh
# on the operator machine, in the repository
ls -l units/hosts/tang/state/ignition/operator/piv-9a-key \
  units/hosts/tang/state/ignition/operator/wifi-psk \
  units/hosts/tang/state/ignition/operator/password-hash
sha256sum units/hosts/tang/state/ignition/operator/wifi-psk \
  units/hosts/tang/state/ignition/operator/password-hash
```

Attach `wifi-psk` and `password-hash` from that directory to the kit item, and
record the two `sha256sum` lines with the advert thumbprint. Never print either
value; §11 compares the kit copies against those hashes before the card is wiped.

### Restore the key set from the kit

The rebuilt Pi has the image and no key, and the attachments are on the
operator machine, so the set has to cross the wire before the install. Download
every `.jwk` from the **homelab core recovery** item; the names are the
thumbprints, so keep them, including a leading `.` on a key retired out of the
advert. Prove the kit copy cold, before it crosses the wire: the checker derives
each thumbprint from the file and requires one advertised signing key to carry
the recorded value.

```sh
# on the operator machine, after downloading the attachments
(
  set -euo pipefail
  umask 077
  trap 'shred -u /tmp/jwk-set.tar 2>/dev/null || true' EXIT
  install -d -m 0700 /tmp/tang-restore
  cp -a /path/to/attachments/. /tmp/tang-restore/
  printf '%s\n' '<thumbprint from §1>' >/tmp/tang-restore.expected
  units/hosts/tang/state/rootfs/usr/libexec/expected-thumbprint \
    --keys-dir /tmp/tang-restore --expected /tmp/tang-restore.expected
  tar -C /tmp/tang-restore -cf - . >/tmp/jwk-set.tar   # the set, names unchanged
  scp /tmp/jwk-set.tar smores@10.0.0.193:/tmp/jwk-set.tar
  shred -u /tmp/jwk-set.tar
)
```

On the Pi, extract the archive as root into a private directory, install only
the `.jwk` files with Tang's ownership, and prove the names, checksums and
advert:

```sh
# on the Pi
sudo sh -c 'umask 077; install -d -m 0700 /tmp/tang-restore && tar -C /tmp/tang-restore -xf /tmp/jwk-set.tar && shred -u /tmp/jwk-set.tar'
sudo install -d -o tang -g tang -m 0750 /var/db/tang
sudo find /tmp/tang-restore -maxdepth 1 -type f -name '*.jwk' \
  -exec install -o tang -g tang -m 0440 {} /var/db/tang/ \;
sudo restorecon -R /var/db/tang
ls -A /var/db/tang                    # every attachment, names unchanged
sudo sh -c 'sha256sum /var/db/tang/*.jwk /var/db/tang/.[!.]*.jwk 2>/dev/null'   # every line from §1
sudo tang-show-keys 7654              # the thumbprint in the custom field
```

When both checks match, stage the thumbprint for greenboot and prove it from
the files before the next boot. The checker ships in the Tang image as
`/usr/libexec/expected-thumbprint`, so run it on the Pi after staging the file;
it must print `<thumbprint> matches <file>.jwk`.

```sh
# on the Pi
sudo install -d -m 0755 /etc/homelab
echo '<thumbprint from the kit>' | sudo tee /etc/homelab/expected-thumbprint
sudo chmod 0644 /etc/homelab/expected-thumbprint
sudo /usr/libexec/expected-thumbprint
sudo find /tmp/tang-restore -type f -exec shred -u {} +
sudo rmdir /tmp/tang-restore
```

```sh
# on the operator machine
find /tmp/tang-restore -type f -exec shred -u {} +
rm -f /tmp/tang-restore.expected
rmdir /tmp/tang-restore
```

### Re-bind a host when the key set is lost

A lost key set is not a lost disk: the token stays bound and the offline
passphrase is the way in. The host's root token is the SSS policy Ignition wrote
(`units/hosts/server/state/ignition/smortress.bu`): Tang and TPM2, threshold 2, with the Tang
key's thumbprint pinned. Re-binding must rebuild that policy and the pin, not a
bare Tang token.

Regenerate the server's keys first. `tangd-keygen` names each file after its
thumbprint; the directory's current advert is the thumbprint to pin:

```sh
# on the Pi
sudo install -d -o tang -g tang -m 0750 /var/db/tang
sudo tangd-keygen /var/db/tang
sudo chown tang:tang /var/db/tang/*.jwk
sudo chmod 0440 /var/db/tang/*.jwk
sudo restorecon -R /var/db/tang
sudo tang-show-keys 7654
```

Two pins move with a regenerated key set, and a host that misses either fails
closed: this Pi's greenboot check reads `/etc/homelab/expected-thumbprint`, and
smortress's next install renders `units/hosts/server/state/ignition/operator/tang-thumbprint`
into the Ignition config. Update both to the new thumbprint.

Then, at a console on the host (the token needs the network to Tang), replace the
slot. Options must precede the pins: `-k -` reads the existing passphrase from
stdin, `-y` accepts the advert. Unbind the old slot first, then bind the SSS
policy with the same threshold and the new thumbprint:

```sh
# at smortress's console
sudo clevis luks list -d /dev/disk/by-partlabel/root
sudo clevis luks unbind -d /dev/disk/by-partlabel/root -s <slot>
sudo clevis luks bind -y -k - -d /dev/disk/by-partlabel/root sss \
  '{"t":2,"pins":{"tang":[{"url":"http://10.0.0.193:7654","thp":"<new thumbprint>"}],"tpm2":{}}}'
# prove it without a reboot; the volume key never lands in a world-readable file
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
test -n "$slot"
sudo sh -c "clevis luks pass -d /dev/disk/by-partlabel/root -s $slot >/run/root-clevis.key && chmod 0400 /run/root-clevis.key"
sudo test -s /run/root-clevis.key
sudo shred -u /run/root-clevis.key
```

`clevis luks regen` is not used here: it re-encrypts the config `luks list`
prints, which drops the `thp` pin, so a regen silently downgrades the binding.

## 2. Build and publish

```sh
# on the operator machine, in the repository
cd "$homelab"
git switch main && git pull --ff-only
PYTHONPATH=units/hosts/tang/src:units/platform/src:units/tooling/src:units/boot-helper/src python3 -m homelab.tang.check
uv run --locked --all-packages pytest units/hosts/tang/tests
uv run --locked --all-packages homelab-tooling build-image tang          # local proof; needs podman and binfmt for arm64
```

The rendered Fedora IoT image has no Python runtime, `uv`, venv, `jq` or
workspace tooling. Build-context staging renders the boot-plane units and
signature policy before the build, so the image only copies the rendered files
and the two standalone shell helpers (`firewall-bind` and
`expected-thumbprint`). The static check is also runnable inside the workspace
environment as `uv run --locked --all-packages python -m homelab.tang.check`.

CI publishes on any change under `units/hosts/tang/`, or by hand:

```sh
# on the operator machine
gh workflow run publish.yml
gh run watch
```

The run summary names the signed digest, `:latest`, and a dated tag
(`ghcr.io/smores56/homelab/tang:YYYYMMDDTHHMMSSZ`) as the immutable
rollback handle (`.github/workflows/publish-bootc.yml`). Record the dated tag
with the thumbprint; §5 uses it to make the rollback target a Tang image, and
§7 switches back to it. The run builds on an arm64 runner because the base is
arm64 by tag, and it moves `:latest` only after the digest is signed and verified
-- and `:latest` is what this host tracks.

Roll the rebuilt image out to the Pi by staging `:latest` and rebooting a person's
window, never on a timer: either wait for `image-update.timer` (§9) or run:

```sh
# on the Pi
sudo systemctl start image-update.service
sudo bootc status                  # the staged deployment over the booted one
sudo systemctl reboot             # only when smortress is not due
```

The shared `sysext-support` module also installs the verity trust anchor,
signed drop-in, updater entry point and an empty layer configuration. Tang
ships no layers and no runtime Python, so no sysext units are rendered or
enabled and the Pi still stages only its bootc update.

The rendered `image-update.service` runs `bootc upgrade` with no `--apply`, so
this stages and returns; §9 and §10 cover the window and boot verdict.

## 3. The SD card

One card is written, and it is a spare. The Debian card stays in the powered-off
board as the abort and is never written. Do not put the Debian card in the
operator machine's reader, and do not remove it from the board until the spare
has been written and is ready to take its place.

Stage the operator inputs the renderer reads -- gitignored, and read from
`units/hosts/tang/state/ignition/operator/`. On a rebuild these come from the kit; on the
first install they are the files §1 escrowed. The PIV 9a public keys are the same
ones that open smores, the PSK is the SmoresNet one, and the hash is the `smores`
account's sha512crypt hash (the value `hosts.server.smores.password_hash` holds
in `units/materia/state/secrets/vault.yml`):

```sh
# on the operator machine, in the repository
install -d -m 0700 units/hosts/tang/state/ignition/operator
$EDITOR units/hosts/tang/state/ignition/operator/piv-9a-key     # one `ssh-ed25519 ...` per line
cp /path/to/kit/wifi-psk units/hosts/tang/state/ignition/operator/wifi-psk
cp /path/to/kit/password-hash units/hosts/tang/state/ignition/operator/password-hash
chmod 0600 units/hosts/tang/state/ignition/operator/wifi-psk \
  units/hosts/tang/state/ignition/operator/password-hash
uv run --locked --all-packages homelab-tooling tang-render-ignition --check
```

`--check` renders the document with butane and writes nothing. Name the card
first; the installer wants the block device, not a partition. The write refuses
a card with no serial and a card whose serial is the Debian card's, so the abort
path cannot be the target:

```sh
# on the operator machine
lsblk -dno NAME,SERIAL,MODEL,SIZE,TRAN
debian_serial='<serial recorded in §1>'
target=/dev/sdX
case $debian_serial in *'<'*|*'>'*)
  echo "fill in the serial recorded in §1"; exit 1;; esac
test -n "$debian_serial"
test -n "$(lsblk -dno SERIAL "$target" | tr -d '[:space:]')" ||
  { echo "no serial on $target: stop, use a reader that reports one"; exit 1; }
test "$(lsblk -dno SERIAL "$target" | tr -d '[:space:]')" != "$debian_serial" ||
  { echo "refusing to write the Debian abort card"; exit 1; }
sudo env PATH="$PATH" uv run --locked --all-packages homelab-tooling provision-sd --media "$target"
```

The command downloads the URL pinned in `units/hosts/tang/state/pins.env`, verifies the bytes
against the pinned sha256, renders the ignition, and only then opens the card. A
checksum mismatch exits before `arm-image-installer` runs. To fetch and verify
the image without a card (the download pre-flight), omit `--media`.
`arm-image-installer` is the Fedora package; the command refuses if it is not on
PATH. The installer embeds the rendered document with `--ignition`, so first
boot needs no network server.

## 4. First boot

Power the Debian Pi off and put the new card in the same board: the MAC, the
DHCP reservation and `10.0.0.193` follow the board, not the card.

The Ignition document is the rendered one from §3: the hostname, the `smores`
user with the PIV 9a public keys and the account hash, the `SmoresNet` WiFi
keyfile with `zone=lan`, and sshd enabled. It is embedded in the card; there is
no server and no `ignition.config.url=` step.

The stock Fedora IoT image boots with no Tang: the package and the repository's
configuration arrive with the derived image in §5, and the ignition's
`tangd.socket` enable is a dangling link until then. A board that does not reach
this point has touched nothing in the estate; put the Debian card back and read
the console.

A fresh card makes its own SSH host key, so drop the old entries before the
first session:

```sh
# on the operator machine
ssh-keygen -R smorespi
ssh-keygen -R 10.0.0.193
ssh smores@10.0.0.193
```

Then, on the Pi:

```sh
# on the Pi
hostnamectl --static                              # smorespi
nmcli -t -f NAME,DEVICE connection show --active  # SmoresNet on wlan0
ip -4 addr show wlan0                             # 10.0.0.193
```

Keep the LAN SSH open: it is the break-glass path when the tailnet is down.

## 5. The image and the Tang keys

The stock image is the base; this repository's image is the Tang server. The
first switch has one trap: `bootc switch --enforce-container-sigpolicy` uses the
running host's `/etc/containers/policy.json`, and stock Fedora IoT ships a policy
whose default is `insecureAcceptAnything`. Stage this repository's policy, its
key and the registries.d entry first, then switch.

### Stage the signature policy

Render the policy on the operator machine from the same halves the image build
uses, and copy it, the public key and the registries.d entry to the Pi:

```sh
# on the operator machine, in the repository
(
  set -euo pipefail
  tmp=$(mktemp -d)
  units/platform/state/containers/render-policy.sh tang >"$tmp/policy.json"
  install -m 0644 units/platform/state/containers/cosign.pub "$tmp/homelab.pub"
  install -m 0644 units/platform/state/containers/registries.d/ghcr.io-homelab.yaml "$tmp/ghcr.io-homelab.yaml"
  # The image carries no jq; the policy is proved here, on the operator
  # machine, and the Pi only compares bytes.
  jq -e '.default[0].type == "reject"' "$tmp/policy.json" >/dev/null
  jq -e --arg k "$tmp/homelab.pub" \
    '.transports.docker["ghcr.io/smores56/homelab"][0]
     | .type == "sigstoreSigned" and .keyPath == $k
       and .signedIdentity.type == "matchRepository"' \
    "$tmp/policy.json" >/dev/null
  grep -q 'use-sigstore-attachments: true' "$tmp/ghcr.io-homelab.yaml"
  scp "$tmp/policy.json" "$tmp/homelab.pub" "$tmp/ghcr.io-homelab.yaml" \
    smores@10.0.0.193:/tmp/
  rm -rf "$tmp"
)
```

```sh
# on the Pi, through a TTY so sudo can prompt
sudo install -d -m 0755 /etc/pki/containers /etc/containers/registries.d
sudo install -o root -g root -m 0644 /tmp/homelab.pub /etc/pki/containers/homelab.pub
sudo install -o root -g root -m 0644 /tmp/ghcr.io-homelab.yaml /etc/containers/registries.d/ghcr.io-homelab.yaml
sudo install -o root -g root -m 0644 /tmp/policy.json /etc/containers/policy.json
# The installed files must be the bytes just verified on the operator machine.
sudo cmp /tmp/policy.json /etc/containers/policy.json &&
  sudo cmp /tmp/ghcr.io-homelab.yaml /etc/containers/registries.d/ghcr.io-homelab.yaml &&
  sudo cmp /tmp/homelab.pub /etc/pki/containers/homelab.pub &&
  echo policy-in-force
rm -f /tmp/policy.json /tmp/homelab.pub /tmp/ghcr.io-homelab.yaml
```

The operator block's jq and grep were the proof that this policy rejects by
default and names this key and repository; `policy-in-force` on the Pi proves
those exact bytes are in place. Anything less means the stock policy is still in
effect and `bootc switch --enforce-container-sigpolicy` would not enforce a
signature.

### Switch the image, and make the rollback target a Tang image

The first switch's rollback target is the Tang-less stock image. Do not restore
the keys yet. Switch to `:latest` once, then to the run's dated tag and back, so
the deployment under the booted one is a Tang image before any key exists:

```sh
# on the Pi
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/tang:latest
sudo systemctl reboot
```

After the reboot `bootc status` names the new deployment and
`systemctl status tangd.socket` is active; the socket serves an empty advert.
Now make the dated tag the deployment below it:

```sh
# on the Pi
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/tang:<dated-tag>
sudo systemctl reboot
sudo bootc status
```

`bootc status` must show the dated tag booted and the `:latest` Tang deployment
below it. Then stage `:latest` again, but do not reboot yet; the keyed reboot
after the restore boots it, leaving the dated Tang deployment as the rollback
target:

```sh
# on the Pi
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/tang:latest
sudo bootc status
```

Do not restore keys unless the booted deployment is a Tang image and the switch
to `:latest` is staged. A stock deployment under the booted one is the state
that can strand the Pi with no `tangd` and no `image-update.timer`.

### Restore the key set from the kit

The image carries no key and the socket serves an empty advertisement until the
set arrives. The kit is the transfer: the set was exported in §1. Follow
"Restore the key set from the kit" above, then reboot to prove the keyed state:

```sh
# on the Pi
sudo systemctl reboot
```

After the reboot, §10's green verdict is the proof; then `tang-show-keys 7654`
and the advert answer from the booted `:latest` deployment.

### Re-bind a host when the key set is lost

See the re-bind procedure in §1. It applies after §5 has switched the image and
before the cutover; it is the only path that changes the estate's Tang key.

## 6. The cutover

The board is the new Pi and the Debian card is out. The cutover is smortress's
next boot: prove the Pi from smortress, and only then reboot. §11 is the
rehearsal; run it before this section.

1. The advert answers and carries the thumbprint smortress was installed with:

```sh
# on smortress
curl -fsS http://10.0.0.193:7654/adv -o /tmp/adv.json
jose fmt -j /tmp/adv.json -g payload -y -o - | jose jwk thp -i - -a S256 | head -n1
rm -f /tmp/adv.json
cat ~/Repos/github.com/smores56/homelab/units/hosts/server/state/ignition/operator/tang-thumbprint
```

Both lines must print the same thumbprint. A different one is a key-set error,
not a cutover error: restore from the kit (§5) and repeat §11.

2. Prove the existing binding without rebooting. The recovered volume key is
   root-only while it exists and is destroyed immediately:

```sh
# on smortress
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
test -n "$slot"
sudo sh -c "clevis luks pass -d /dev/disk/by-partlabel/root -s $slot >/run/root-clevis.key && chmod 0400 /run/root-clevis.key"
sudo test -s /run/root-clevis.key
sudo shred -u /run/root-clevis.key
```

3. Reboot smortress inside the window. It must unlock through Clevis, with no
   passphrase prompt. A prompt means Tang did not answer: unlock by hand with
   the offline passphrase (§1), and fix the Pi before the next boot. Do not
   re-bind smortress.

4. Keep the Debian card until §11 has passed and this boot has come up; then it
   is retired (§7). The boot after the cutover is greenboot's to judge (§10).

## 7. Rollback

The way back is software, and it needs neither the Debian card nor a second Pi.
Three levers, in the order to try them: the deployment the host boots, the dated
tag for a named build, and the pinned card plus the kit for a rebuild.

### A deployment that booted badly

greenboot judges every boot of the image (§10). A red boot returns the previous
deployment. Because §5 put the dated Tang deployment below the booted one before
the keys were staged, that previous deployment is a Tang image: it has `tangd`,
the update timer and the same key set, so a rollback keeps the Tang role. A
deployment that boots but serves the wrong advert is the same lever, taken by
hand before the next boot:

```sh
# on the Pi
sudo bootc status                  # booted, staged and rollback deployments
sudo bootc rollback                # the previous Tang deployment becomes the default
sudo systemctl reboot
```

After the reboot:

```sh
# on the Pi
sudo bootc status
sudo tang-show-keys 7654           # unchanged: the keys are in /var, not the image
curl -fsS http://127.0.0.1:7654/adv >/dev/null && echo advert-answers
sudo test -s /etc/homelab/expected-thumbprint || echo "restore the thumbprint from the kit (§5)"
sudo test -e /var/lib/homelab/tailscale-enrolled || echo "join the tailnet and record enrollment (§8)"
```

`bootc rollback` boots the previous deployment, and `/etc` is reconciled against
that deployment's own defaults: a file an operator added after it was published
is not guaranteed to survive. The dated Tang deployment was published before §5
staged `/etc/homelab/expected-thumbprint` and before §8 recorded
`/var/lib/homelab/tailscale-enrolled`, so a rollback can leave the host unable
to prove its advert or with the marker gone; re-apply both after the reboot.
`/var/db/tang` and `/var/lib/tailscale` are host state and do survive. A later pin update leaves a stale thumbprint the same way — re-apply it
whenever the dated tag is first booted. If the advert is wrong because the keys
are wrong, a rollback does not fix it: restore the set from the kit (§5), do not
re-bind.

A fixed image is the way out of the loop: the Sunday window stages `:latest`
again, so a red boot that is not followed by a publish is a host that fails the
same boot next week. Publish the fix, then stage and reboot when smortress is
not due.

### A bad `:latest`

The publish run retains an immutable dated tag beside `:latest` (§2). Switch to
the last good one by name, prove it, and switch back to `:latest` when a good
build is published:

```sh
# on the Pi
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/tang:<dated-tag>
sudo systemctl reboot
sudo bootc status                  # the deployment names the dated tag
sudo tang-show-keys 7654
```

The switch verifies the signature through the policy, like every pull. The tag is
the run Summary's "dated rollback handle" line, recorded at publish time. A host
left on it follows that tag forever -- `bootc upgrade` re-resolves the
deployment's own reference -- so switch back once the fix lands:

```sh
# on the Pi
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/tang:latest
sudo bootc status
```

If that switch stages a different image, reboot and prove the advert again.

### A lost or destroyed card

The card carries no key and the image carries no key: the pinned media, the
signed image and the kit are the whole rebuild. Use the same card, or any card
large enough for the pinned image; do not reach for the Debian card.

```sh
# on the operator machine, with the Pi powered off
sudo env PATH="$PATH" uv run --locked --all-packages homelab-tooling provision-sd --media /dev/sdX
```

Then §4 (first boot), §5 (policy, the two switches, the key restore from the kit,
the expected thumbprint), and the adverts: `tang-show-keys` is §1's thumbprint and
`curl` answers on `7654`. §11 is this path run end to end before the cutover.

### The Debian card

The Debian card is not any of these. While it is still in the board it is the
abort for a first boot that does not reach the network: put it back and nothing
in the estate has changed. It is never the card §3 or §11 writes. After smortress
has booted through the new Pi once and §11 has passed, it is retired; it holds
nothing this page needs, because the kit holds the key set and the rebuild
inputs, and the repository holds the image.

## 8. The tailnet

Management only; Tang never listens there. The node is tagged `tag:pi`
(`units/tofu/state/tailscale.tf`), which admits `22` for the owner and nothing
else.

```sh
# on the Pi
sudo tailscale up --ssh=false
sudo install -d -m 0755 /var/lib/homelab
sudo touch /var/lib/homelab/tailscale-enrolled
sudo systemctl restart firewall-tailscale.service
tailscale status
```

Manual `tailscale up --ssh=false` is the only join path: no auth key file, join
unit or stdin secret is shipped or staged. `firewall-tailscale.service` binds
`tailscale0` only after the `tailscale-enrolled` marker exists.

Once `ssh smorespi` has survived a reboot, the LAN SSH may be closed; keep it
while the tailnet is being proved. A re-imaged card loses
`/var/lib/homelab/tailscale-enrolled` and `/var/lib/tailscale`: join again with
`sudo tailscale up --ssh=false`, touch the marker and restart
`firewall-tailscale.service`, then repeat the keyed reboot.

## 9. Updating

This host stages and a person reboots -- the fleet's update rule, stated once in
`docs/conventions.md` ("Delivery"). `image-update.timer` fires Sunday at
04:30, after smortress and the edge; its whole command is `bootc upgrade`, which
stages the deployment the tag names and stops.

```sh
# on the Pi
systemctl list-timers image-update.timer
sudo bootc upgrade --check      # read-only: has the tag moved?
sudo systemctl start image-update.service
sudo bootc status               # the staged deployment
sudo systemctl reboot           # only when smortress is not due to come up
```

The signature is checked on that pull: `/etc/containers/policy.json` rejects by
default, so an unsigned build of the repository never reaches the staged slot.
A host switched to a dated tag (§7) follows that tag until it is switched back
to `:latest`.

## 10. The boot verdict

The image installs the shared runner at
`/etc/greenboot/check/required.d/10-health.sh` and this host's assertion at
`/etc/greenboot/assertions.d/10-health.sh`; the assertion defines `assertions()`,
`check_name=10-tang-health` and a 60 s budget, so the shared runner executes it
inside the unit's 90 s default. An empty key directory passes -- the documented
first state -- and the journal carries `10-tang-health: no keys staged yet`.
Once an advertised signing key exists, the advert must answer on 7654 and carry
`/etc/homelab/expected-thumbprint`.

```sh
# on the Pi
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service
journalctl -b -u greenboot-healthcheck.service --no-pager
sudo bootc status
```

Green is `Result=success`, `ExecMainStatus=0` and the assertion's closing
`10-tang-health: advert answers`. Red is `Result=exit-code` and either
`10-tang-health: advert: did not answer on 7654` or
`10-tang-health: advert: does not carry the staged thumbprint <want>`, followed
by `10-health: this deployment is not serving; greenboot will roll it back`.
Then the previous deployment boots; §7 explains why that deployment is a Tang
image. This host pages nothing: the journal and the next boot are the record.

## 11. The key-restore and cutover drill

Run this before §6, with the Debian card still aside and smortress not yet
rebooted. The drill proves the facts the cutover rests on: the kit alone restores
the key set, a keyed reboot reaches green, the tailnet node can be re-joined
manually after the re-image, and the Pi answers smortress's binding. It writes the same
spare card §3 wrote, never the Debian card.

### Verify the kit before the card is wiped

Download the kit's attachments to the operator machine and prove them before
`provision-sd` wipes the card. The JWK set must derive the recorded
thumbprint, the WiFi PSK and password hash must be the files the renderer will
read, and the card's serial must not be the Debian card's.

```sh
# on the operator machine, after downloading the JWK attachments and the two
# rebuild inputs from the homelab core recovery item
(
  set -euo pipefail
  umask 077
  install -d -m 0700 /tmp/tang-restore /tmp/tang-kit
  cp -a /path/to/jwk-attachments/. /tmp/tang-restore/
  cp /path/to/wifi-psk /tmp/tang-kit/wifi-psk
  cp /path/to/password-hash /tmp/tang-kit/password-hash
  printf '%s\n' '<thumbprint from §1>' >/tmp/tang-restore.expected
  units/hosts/tang/state/rootfs/usr/libexec/expected-thumbprint \
    --keys-dir /tmp/tang-restore --expected /tmp/tang-restore.expected
  shopt -s nullglob dotglob
  keys=(/tmp/tang-restore/*.jwk)
  shopt -u nullglob dotglob
  ((${#keys[@]})) || { echo "no .jwk in the kit"; exit 1; }
  sha256sum "${keys[@]}"
  sha256sum /tmp/tang-kit/wifi-psk /tmp/tang-kit/password-hash
  cmp /tmp/tang-kit/wifi-psk units/hosts/tang/state/ignition/operator/wifi-psk
  cmp /tmp/tang-kit/password-hash units/hosts/tang/state/ignition/operator/password-hash
)
```

The JWK `sha256sum` lines must be §1's lines, the two rebuild-input hashes must
match the lines recorded in §1, and both `cmp` calls must exit 0. A missing
attachment or a mismatch stops the drill before the card is touched.

### Key restore

Re-run §3's card write on the same spare card, with the serial guard, then boot
it (§4) and switch it exactly as §5 does -- policy, `:latest`, the dated tag,
and `:latest` staged -- so the booted deployment is a Tang image and the dated
Tang deployment is the rollback target. Restore the set from the kit with the
same commands as §5. The drill's acceptance is §1's `sha256sum` lines,
`tang-show-keys 7654` and the staged thumbprint.

```sh
# on the operator machine: the export half, proving the card still serves the
# set before it is wiped
(
  set -euo pipefail
  umask 077
  install -d -m 0700 /tmp/tang-export
  trap 'ssh -t smorespi "sudo shred -u /run/jwk-set.tar 2>/dev/null || true"' EXIT
  ssh -t smorespi 'sudo sh -c "tar -C /var/db/tang -cf - . > /run/jwk-set.tar && chown $(id -un) /run/jwk-set.tar && chmod 0400 /run/jwk-set.tar"'
  scp smorespi:/run/jwk-set.tar /tmp/tang-export/jwk-set.tar
  ssh -t smorespi 'sudo shred -u /run/jwk-set.tar'
  tar -C /tmp/tang-export -xf /tmp/tang-export/jwk-set.tar
  shred -u /tmp/tang-export/jwk-set.tar
  # A set with no retired key has no hidden match; nullglob keeps that from
  # failing the block under set -e.
  shopt -s nullglob dotglob
  exported=(/tmp/tang-export/*.jwk)
  shopt -u nullglob dotglob
  ((${#exported[@]})) || { echo "no .jwk exported"; exit 1; }
  sha256sum "${exported[@]}"
)
```

Only after that output matches §1, power the Pi off, insert the spare card in the
operator reader, re-check the serial guard from §3, and write it:

```sh
# on the operator machine
debian_serial='<serial recorded in §1>'
target=/dev/sdX
test -n "$debian_serial"
test -n "$(lsblk -dno SERIAL "$target" | tr -d '[:space:]')" ||
  { echo "no serial on $target: stop"; exit 1; }
test "$(lsblk -dno SERIAL "$target" | tr -d '[:space:]')" != "$debian_serial" ||
  { echo "refusing to write the Debian abort card"; exit 1; }
sudo env PATH="$PATH" uv run --locked --all-packages homelab-tooling provision-sd --media "$target"
```

Boot it (§4), stage the policy and switch as §5 does, then restore the key set
with the §5 commands. The checker is in the image at
`/usr/libexec/expected-thumbprint`, so the Pi proves the staged thumbprint the
same way §5 did. On the Pi, after the restore, the checks are the ones §5
required:

```sh
# on the Pi
ls -A /var/db/tang
sudo sh -c 'sha256sum /var/db/tang/*.jwk /var/db/tang/.[!.]*.jwk 2>/dev/null'   # every line from §1
sudo tang-show-keys 7654           # the thumbprint from §1
sudo install -d -m 0755 /etc/homelab
echo '<thumbprint from §1>' | sudo tee /etc/homelab/expected-thumbprint
sudo chmod 0644 /etc/homelab/expected-thumbprint
sudo /usr/libexec/expected-thumbprint
sudo find /tmp/tang-restore -type f -exec shred -u {} +
sudo rmdir /tmp/tang-restore
```

```sh
# on the operator machine
find /tmp/tang-restore -type f -exec shred -u {} +
rm -f /tmp/tang-restore.expected
rmdir /tmp/tang-restore
```

### Tailnet after the re-image

The re-image wiped `/var/lib/homelab/tailscale-enrolled` and
`/var/lib/tailscale`. Repeat §8 with a manual
`sudo tailscale up --ssh=false` join before the keyed reboot, so the drill
proves the management path the rebuilt host will use:

```sh
# on the Pi
sudo tailscale up --ssh=false
sudo install -d -m 0755 /var/lib/homelab
sudo touch /var/lib/homelab/tailscale-enrolled
sudo systemctl restart firewall-tailscale.service
tailscale status
```

### Keyed reboot and green

Reboot the rebuilt host and prove the keyed boot reaches green; this is the boot
the cutover depends on. The dated switch earlier already proved `bootc`, and this
reboot proves greenboot against the restored advert:

```sh
# on the Pi
sudo systemctl reboot
# after the reboot
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service
journalctl -b -u greenboot-healthcheck.service --no-pager
sudo bootc status
sudo tang-show-keys 7654
curl -fsS http://127.0.0.1:7654/adv >/dev/null && echo advert-answers
```

Green is §10's verdict, with `10-tang-health: advert answers` in the journal and
`bootc status` naming the booted `:latest` deployment over the dated Tang
deployment. A red verdict means the kit or the restore is wrong: stop, do not
reboot smortress, and fix the rebuild before repeating this section.

### Cutover rehearsal

With the restored card in the board and the old card kept aside, prove the
advert from smortress, then the binding, without a reboot:

```sh
# on smortress
curl -fsS http://10.0.0.193:7654/adv -o /tmp/adv.json
jose fmt -j /tmp/adv.json -g payload -y -o - | jose jwk thp -i - -a S256 | head -n1
rm -f /tmp/adv.json
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
test -n "$slot"
sudo sh -c "clevis luks pass -d /dev/disk/by-partlabel/root -s $slot >/run/root-clevis.key && chmod 0400 /run/root-clevis.key"
sudo test -s /run/root-clevis.key
sudo shred -u /run/root-clevis.key
```

The advert's thumbprint must be §1's, and `clevis luks pass` must exit 0 without
a prompt. A non-answering advert or a refused pass is the drill failing: keep the
Pi as it is, do not reboot smortress, and fix the rebuild before repeating this
section.

### Rollback rehearsal

The drill exercised the levers the cutover needs: the card was written from
pinned media and seeded from the kit, the two switches made the dated Tang
deployment the rollback target, and the keyed reboot proved greenboot against
the restored advert. Nothing above used the Debian card.

The one lever not exercised until the first update is greenboot's automatic
return of a red derived deployment. Rehearse it in a maintenance window after
the first staged update, on a Pi whose advert is already good: a red boot
returns the previous Tang deployment with the same key set, and the dated tag
remains the named handle if it does not.
