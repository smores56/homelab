# Laptop runbook

The steps only a hand at the keyboard can do, in order, once per machine, from the
running laptop. The image ships the mechanism and the public half of the token
mapping — key handles and public keys, which are not secrets — and nothing else.

## 1. Enrol the key for disk unlock

FIDO2 is added beside the passphrase keyslot, so a lost or blocked token costs the
passphrase, not the volume. Find the volume and the token first:

```sh
lsblk -o NAME,FSTYPE,UUID,MOUNTPOINTS
systemd-cryptenroll --fido2-device=list
```

The volume is the `crypto_LUKS` line whose child is `/`. `--fido2-device=list` must
print the plugged-in token and its `/dev/hidraw` node; an empty list means the token
is not in a working port and the rest of this procedure cannot work.

Then enrol it, replacing the device with the one `lsblk` showed. The command prompts
for the token's FIDO2 PIN — **set it first if the token has none** — and then for a
touch. **A lost PIN is a token reset, which erases every resident credential on the
token**:

```sh
sudo systemd-cryptenroll --fido2-device=auto --fido2-with-client-pin=yes /dev/nvme0n1p3
```

Prove the new keyslot works before rebooting. `attach` prints nothing when it
succeeds and asks for the PIN and a touch:

```sh
uuid=$(lsblk -no UUID /dev/nvme0n1p3)
sudo systemd-cryptsetup attach fido2test "/dev/disk/by-uuid/$uuid" none fido2-device=auto
sudo systemd-cryptsetup detach fido2test
```

Now make boot ask for the token. The image builds one generic initramfs, so the
option goes on the kernel command line rather than in a crypttab:

```sh
sudo rpm-ostree kargs --append="rd.luks.options=$uuid=fido2-device=auto"
```

If this host does have a `/etc/crypttab` carrying the root entry, the option belongs
in that line's third field instead, and nothing else changes:

```
luks-<uuid> UUID=<uuid> none,fido2-device=auto
```

Both matches must appear: the `fido2` module is what puts the library and systemd's
cryptsetup token plugin in the initramfs.

```sh
lsinitrd | grep -E 'libfido2|cryptsetup-token-systemd-fido2'
```

Record the keyslots, then reboot:

```sh
sudo cryptsetup luksDump "/dev/disk/by-uuid/$uuid" | grep -A6 Tokens
sudo systemctl reboot
```

At the next boot the prompt wants the FIDO2 PIN and a touch before it offers
anything else. Two checks that it is a fallback and not a new lock:

- Pull the key out and reboot: boot must stop at the passphrase prompt.
- With the key in, type the wrong PIN: boot must reach the passphrase prompt after
  the retries.

If either one fails, `Ctrl+Alt+F2` on a booted system is the way back in; the
passphrase keyslot was never touched.

## 2. The key for sudo, polkit and the lock screen

`/etc/pam.d/login` and `/etc/pam.d/sudo` both run `pam_u2f` from the shipped
`/etc/u2f_mappings` ahead of the password stack. Login asks for the token's FIDO2
PIN and a touch; sudo and polkit ask for a touch only. **The sudo and polkit
prompts never ask for the FIDO2 PIN: eight wrong PINs block the token and wipe
every credential on it, the disk keyslot from step 1 included.** The login prompt
does ask for that PIN, so do not type the account password there.

The mapping is public credential data, committed at `rootfs/etc/u2f_mappings` and
shipped to `/etc/u2f_mappings`. All three 5C Nanos are registered. To rotate it, or
to add a replaced key, plug in one 5C Nano at a time and register on the laptop
itself, from the repository root. The first key prints the username; every further
key uses `-n`, which prints only its credential, because a second `smores:` inside
the line would be read as a key handle. `pamu2fcfg -n` already prints the leading
`:`, so the `printf` adds no separators of its own:

```sh
first=$(pamu2fcfg -u smores)      # key 1 in the port
second=$(pamu2fcfg -n -u smores)  # key 2
third=$(pamu2fcfg -n -u smores)   # key 3, the spare
printf '%s%s%s\n' "$first" "$second" "$third" >rootfs/etc/u2f_mappings
```

Then commit the file and `bootc upgrade`; neither command needs root. Compare the
deployment's copy before trusting the running one — bootc's `/etc` merge keeps a
mapping this host wrote by hand:

```sh
diff /usr/etc/u2f_mappings /etc/u2f_mappings
sudo cp /usr/etc/u2f_mappings /etc/u2f_mappings && sudo chmod 644 /etc/u2f_mappings
sudo -k; sudo true      # one touch, no PIN
```

A stale mapping falls through to the password at login, or asks for the FIDO2 PIN
at a sudo prompt that `pinverification=0` exists to keep touch-only. `bootc
rollback` brings the previous deployment's copy back the same way. The `printf` is
not decoration: `pamu2fcfg` ends its line without a newline.

Leave the origin alone: `pamu2fcfg` and `pam_u2f.so` both default the relying party
to `pam://$HOSTNAME`, so **registering on another machine or renaming this one
invalidates the mapping** — no PAM line may gain an `origin=` option.
**Register without `-N`**: it writes `+pin`, and `pam_u2f` turns that into a PIN
request even where a stack says `pinverification=0`. The login stack's
`pinverification=1` already asks for the PIN; the mapping does not need the flag.

Lock the session (`Super+Alt+L`) and unlock it. The image's login line names
`/etc/u2f_mappings`, so a stock host asks for the FIDO2 PIN and a touch; there is
no per-user `~/.config/Yubico/u2f_keys` to create:

- With the key in: type the FIDO2 PIN, then touch. A touch alone fails.
- That PIN prompt is the token's, not the account's: **whatever is typed there goes
  to the key, and a wrong entry burns one of its attempts**. Never type the account
  password into it.
- Noctalia 5.7.0's lock screen supplies a single answer per attempt. With a
  matching key inserted, the PIN prompt consumes it and the password prompt cannot
  follow; remove the key (or use the fingerprint reader) for the password path. A
  TTY asks twice and always falls back:

```sh
# Ctrl+Alt+F2, then log in as smores
# the first prompt is pam_u2f asking for the FIDO2 PIN: press Enter with
# nothing typed, let it fail, and answer the password prompt that follows
```

If the token is removed — lost or PIN-blocked — `pam_u2f` does not prompt and the
lock screen opens with the account password. A blocked token that is still inserted
must be unplugged first. A replaced key is a rotation of the mapping above.

## 3. Prove the sudo gate

```sh
sudo -k; sudo true      # touch
sudo true               # no prompt: the same TTY, inside 30 minutes
```

```sh
sudo -k; sudo true      # key unplugged: password prompt, then in
sudo -k; sudo true      # key in, tap refused: password prompt, then in
```

A docked key holding no credential for this user is the slow case: `pam_u2f` runs
one `fido_dev_get_assert` per credential in the mapping behind a single `cue`, each
waiting out libfido2's device timeout. Plug the key in when you mean to tap.

- The ticket lasts 30 minutes and only on the TTY that earned it
  (`timestamp_timeout=30`, `timestamp_type=tty` in
  `/etc/sudoers.d/10-human-gate`).
- A tap and a password both clear the tally; only password failures reach
  `authfail`, so five refused taps lock nothing while five wrong passwords do.
- faillock counts one row per PAM transaction and sudo makes three per invocation,
  so **five wrong prompts**, not five invocations, are what cost five minutes. While
  the lock stands the correct password is refused too. Clear it from a root shell
  reached without sudo: `faillock --user smores --reset`.

**Before relying on the gate, make sure a way to root exists that is not sudo**:
`su -` on root's password if one is set, or a rescue boot.

## 4. Grant the Tailnet widget operator access

Noctalia's Tailnet widget drives the Tailscale CLI as `smores`. A fresh join passes
the grant in the command that creates the profile:

```sh
sudo tailscale up --operator=smores
```

On a host that is already joined, set it without `up`, which would re-apply the full
preference set and reset options such as exit nodes and accepted routes:

```sh
sudo tailscale set --operator=smores
```

## Tailscale version and the PQ handshake

The image vendors Tailscale 1.106.4 because Fedora 45's package is 1.102.5, and
v1.106 is the first release whose WireGuard handshake adds ML-KEM-768. The
package stays installed for `tailscaled.service`, whose firewall-mode default
this host runs; the pinned tarball replaces only the two binaries in `/usr/bin`,
so `rpm -V tailscale` reporting them as modified is expected. After
`bootc upgrade`, prove the version and, on a connection to a peer that is also
v1.106+, the hybrid protocol:

```sh
tailscale version
tailscale status --json | grep -F 'wg-v1-ts-pqh-v1'
```

The marker appears only when both ends negotiated the hybrid handshake; an older
peer falls back to classical WireGuard. smortress and the edge already run 1.106.

Verify the stored grant. It prints `"OperatorUser": "smores"` once the grant is
persisted; opening the panel and disconnecting is the end-to-end check:

```sh
tailscale debug prefs | grep OperatorUser
```

Operator is Tailscale's whole LocalAPI write permission — `tailscale serve`,
`tailscale ssh` and preference changes without the FIDO2 sudo gate — which is why
the grant belongs to `smores` alone.

## 5. Join the Syncthing cluster

The image ships the package and enables the user unit globally, so the service
starts at the first login with nothing to type. The GUI is loopback only:
`http://127.0.0.1:8384`.

1. Add smortress as a device by the ID its own GUI shows under Actions → Show ID,
   with the address `tcp://smortress:22000`. The identity is
   `/var/lib/state/syncthing/config` on the server: if that dataset is not the
   mount there, Syncthing generates a fresh ID and every peer silently stops
   matching, so check `findmnt -T /var/lib/state/syncthing/config` before adding
   the device.
2. Accept the laptop on the smortress GUI and share the one folder with it as
   Send & Receive: ID `files` (`/srv/files` there), holding `todos/`, `notes/`
   and `vault/`. Accept it on the laptop at `~/Sync`, the directory dotfiles
   creates at mode 0700 so the `agent` account cannot read the notes or vault.
3. Check it without the GUI. The first sync is about 5.1G; subsequent ones are
   incremental.

```sh
systemctl --user status syncthing
ls -ld ~/Sync ~/Sync/todos   # ~/Sync is drwx------, not group-traversable
```

The LAN is the path that works. The image's public zone opens 22000/tcp and
22000/udp, so a peer on the same network dials in directly; `tailscale0` is in no
zone because tailscaled runs with `netfilter-mode=on` and its own rules accept
the tailnet, gated by the ACL. The ACL does not admit smortress → laptop on 22000
today, so an off-LAN laptop syncs through a relay — slower, and still correct.
Both ends dialing out is what made a closed port look healthy: the phone's
connections are `tcp-client`, so only the LAN rule ever mattered.

A laptop that still serves the folder from `/var/srv/files` moves it once. Both
paths are on `/var` (check that `findmnt -T /var/srv/files` and
`findmnt -T ~/Sync` name the same source, or the `mv` copies), and `~/Sync` must
not exist yet, so remove the empty dir dotfiles made:

```sh
systemctl --user stop syncthing
rmdir ~/Sync
sudo mv /var/srv/files ~/Sync
syncthing cli config folders files path set ~/Sync
systemctl --user start syncthing
```

**Never run the old per-directory layout (`notes` and `vault` as two folders) on one
device in the same window as this one**: Syncthing does not support nesting folders.
A phone that should not hold the vault can ignore `/vault` in its own `.stignore`.

**After smortress has restored the vault's Syncthing identity, do not connect this
laptop until smortress has designated a primary**: a peer that syncs first writes
over a tree whose identity was just replaced.

## 6. Reboot for a staged update

Nothing reboots this laptop for you. The image follows
`ghcr.io/smores56/homelab/laptop:latest` and stages what the tag names; the
reboot is the update, and it is yours to ask for. The updater is the rendered
`image-update.timer` -> `image-update.service`, whose `bootc upgrade` takes no
argument on this host: one daily window, persistent, so a window missed while the
laptop was off runs at the next resume. The vendor
`bootc-fetch-apply-updates.timer` is masked at build time -- it would run `bootc
upgrade --apply` an hour after boot and every 8h with jitter, which is a laptop
that reboots mid-session and stalls at the disk's FIDO2 prompt.

A staged update is announced at the start of every session and written down at

```
~/.local/state/bootc-update-pending
```

which holds `version=<staged version>` and `command=sudo systemctl reboot`. The
reminder derives it from `rpm-ostree status` on each session start and removes it
when nothing is staged, so a prompt that reads it never asks for a reboot that
would do nothing.

Check what is waiting, then reboot and check what came back:

```sh
bootc status                        # the deployment names laptop:latest
sudo bootc upgrade --check          # read-only: has the tag moved?
systemctl list-timers image-update.timer   # the window the stage runs in
systemctl cat image-update.service         # one ExecStart, and no --apply
rpm-ostree status                             # a deployment marked "Staged: yes"
sudo systemctl reboot
rpm-ostree status                             # that version is now booted
```

This host stages and a person reboots, which is the one update rule the fleet
shares: the laptop's rendered `image-update.service` passes no argument while
the servers pass `--apply`. A deployment pinned to a digest does not move on its
own -- `bootc upgrade` re-resolves the digest forever -- so a laptop installed
before the rule takes the one-time switch below.

### Switch a host that still tracks a digest

Run this on the laptop only: every host trusts its own repository under the one
fleet key, so running the policy edit elsewhere changes that host's trust.

```sh
[ "$(hostname)" = smorespro ] || { echo "wrong host: $(hostname)"; exit 1; }
```

The GHCR package is readable. If it is private, log root in first, because
`bootc` pulls with root's auth:

```sh
sudo podman login ghcr.io -u smores56
```

`bootc switch` always pulls under the running host's `/etc/containers/policy.json`.
A plain Fedora Atomic host has none, so containers/image's built-in default
accepts the pull; a host already on the old image does have one, and it names
only the old repository -- the switch would be rejected. Open the running
policy first:

```sh
# Only when this host already runs the old image and has a policy file.
sudo cp /etc/containers/policy.json /etc/containers/policy.json.pre-rename
sudo jq --arg k /etc/pki/containers/homelab.pub \
  '.transports.docker["ghcr.io/smores56/homelab/laptop"] = [{"type":"sigstoreSigned","keyPath":$k,"signedIdentity":{"type":"matchRepository"}}]' \
  /etc/containers/policy.json >/tmp/policy.json
sudo mv /tmp/policy.json /etc/containers/policy.json
```

The running host also needs the registries.d entry for the new namespace:
without `use-sigstore-attachments`, containers/image never looks at the `.sig`
tag and the policy answers "a signature was required, but no signature
exists". The new image ships this file, but the switch's pull uses the running
host's copy.

```sh
sudo curl -fsSLo /etc/containers/registries.d/ghcr.io-homelab.yaml \
  https://raw.githubusercontent.com/smores56/homelab/main/infra/lib/containers/registries.d/ghcr.io-homelab.yaml
```

Then verify the pull before switching: the policy below is the one the image
ships, and the switch names the published tag under that policy, so the image it
pulls is the one that was just verified. The deployment tracks the tag from the
first boot onward, and the image's own policy enforces every upgrade after it.

```sh
# Stage the shipped policy against the committed key and pull in a scratch dir.
tmp=$(mktemp -d)
mkdir -p "$tmp/registries.d"
# The policy is two halves, exactly as infra/lib/containers/render-policy.sh renders
# them: policy.json is the base every host shares, policy.d/laptop.json is
# this host's registry map.
curl -fsSLo "$tmp/cosign.pub" \
  https://raw.githubusercontent.com/smores56/homelab/main/infra/lib/containers/cosign.pub
curl -fsSLo "$tmp/policy.json" \
  https://raw.githubusercontent.com/smores56/homelab/main/infra/lib/containers/policy.json
curl -fsSLo "$tmp/policy.d.laptop.json" \
  https://raw.githubusercontent.com/smores56/homelab/main/infra/lib/containers/policy.d/laptop.json
jq --slurpfile table "$tmp/policy.d.laptop.json" \
  '.transports = ({docker: $table[0]} + .transports)' \
  "$tmp/policy.json" >"$tmp/policy.rendered.json"
jq --arg k "$tmp/cosign.pub" \
  '.transports.docker["ghcr.io/smores56/homelab/laptop"][0].keyPath=$k' \
  "$tmp/policy.rendered.json" >"$tmp/policy.local.json"
curl -fsSLo "$tmp/registries.d/laptop.yaml" \
  https://raw.githubusercontent.com/smores56/homelab/main/infra/lib/containers/registries.d/ghcr.io-homelab.yaml
# As root: bootc pulls with root's auth, and a private package needs it.
sudo skopeo copy --policy "$tmp/policy.local.json" --registries.d "$tmp/registries.d" \
  docker://ghcr.io/smores56/homelab/laptop:latest "dir:$tmp/out"
sudo skopeo inspect --format '{{.Digest}}' docker://ghcr.io/smores56/homelab/laptop:latest
# note the digest: it is what the tag named when you verified it
```

A failure here means the signature or the key does not match; stop.

Then drop the layered packages. `bootc` refuses to touch a deployment with
local rpm-ostree modifications.

```sh
sudo rpm-ostree reset
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab/laptop:latest
sudo systemctl reboot
```

If `bootc switch` reports that this host is not bootc-managed, the equivalent
ostree-native command is:

```sh
sudo rpm-ostree rebase "ostree-unverified-image:registry:ghcr.io/smores56/homelab/laptop:latest"
```

The reset drops the layered packages from the booted deployment. `/etc`
three-way merges, `/var` and the LUKS/btrfs layout are untouched.

"The update landed" and "the laptop did not reboot itself" are two different
facts, and the second is what this image exists for. After a publish, leave the
laptop up across the window -- a day, or resume it after a missed one -- and
check that the deployment staged while the session kept running:

```sh
rpm-ostree status   # "Staged: yes", and the booted deployment unchanged
uptime -s           # the session that started before the window
```

`sudo bootc rollback` reverts a deployment that booted badly; it does not revert
`/var`.

## 7. The compositor's extension

Umbriel and its portal ride the runtime system extension, not the image
(SDLC #1265), so the compositor updates without an image build or a reboot. The
image ships the login contract (greetd, `start-session`) and the Fedora
dependency closure; the single `laptop.sysext.raw` extension ships the
compositor, the portal, Ghostty, Luciole, the GTK3 dark base, the user units,
the fallback config, the pinned 1Password app under `/opt` from
`sysext/1password.env`, and native Waterfox under `/opt/waterfox` from the pin in
`hosts/laptop/sysext/waterfox.env`. The image keeps 1Password's
PAM/polkit/sysusers contract, policy and browser allowlist. Section 9 covers
both apps and their policy, manifests and allowlist; the design is in
`README.md`.

#### Stage the sysext verity key

`publish-sysext.yml` signs the laptop's runtime extension with
`SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` in the `server-image` environment.
Generate the pair once, stage both, and keep the private half in the recovery
kit:

```sh
openssl req -x509 -newkey rsa:4096 -keyout sysext-key.pem -out sysext-cert.pem \
  -days 3650 -nodes -subj '/CN=homelab sysext'
gh secret set SYSEXT_VERITY_KEY --env server-image < sysext-key.pem
gh secret set SYSEXT_VERITY_CERT --env server-image < sysext-cert.pem
```

The certificate's public half ships in the laptop image's verity trust store
(`/usr/lib/verity.d/homelab-sysext.crt`); rotating it is a bootc change, not a
sysext change. The publish job refuses an empty pair with this heading as the
pointer back to the staging step.

### Prove it is merged and current

```sh
systemd-sysext status
#   laptop        /var/lib/extensions/laptop.sysext.raw
#                 /usr/bin/start-umbriel  (the host fact SYSEXT_REQUIRED)
rpm -qa | grep -E 'umbriel|portal-umbriel|ghostty|luciole|adw-gtk3-theme'
#   none is an RPM install: they live in the DDI, so this prints nothing
journalctl -u sysext-update.service -b   # the last nightly run
```

Luciole is the file manager from the same extension: it handles
`inode/directory` (and `Mod+O`) and the dotfiles `portals.conf` makes it the
FileChooser portal backend with GTK fallback while keeping Umbriel's default
for the other interfaces. Check the handler and picker after login:

```sh
xdg-mime query default inode/directory   # dev.noctalia.luciole.desktop
grep -A2 '^\[preferred\]' ~/.config/xdg-desktop-portal/portals.conf
```

A nightly merge replaces `/usr` under the running session and does not touch it:
the session keeps the compositor it started with. Log out and in to run the new
one, or `sudo systemctl restart greetd` from a TTY.

A merge that adds a udev rule changes nothing until udev reads it: the rule
applies to a device at boot or on the next trigger. After this extension's
loop-volume rule lands, reload udev or reboot:

```sh
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=block
```

### The boot fetched it, or the boot gave a shell

`sysext-first-boot.service` is conditioned on `/usr/bin/start-umbriel`:
a boot whose merged tree lacks it runs `/usr/libexec/sysext-update` before
greetd, bounded to five minutes. A boot before the extension has ever landed is
the normal case for a fresh install; a boot after a bad DDI is the failure case.
Either way a fetch that cannot finish gives `start-session`'s fallback, a login
shell as `smores`, and the 04:00 timer retries.

```sh
systemctl status sysext-first-boot.service
#   inactive (dead) is success for a oneshot; failed means the fetch or the
#   capability check gave up, and greetd started the shell
journalctl -u sysext-first-boot.service -b
systemctl status sysext-update.timer         # the retry
```

### Roll back a bad extension

A fetch that replaces an installed image keeps the previous one beside it, as
`laptop.sysext.raw.prev`. No reboot and no deployment is involved.

```sh
ls -l /var/lib/extensions/laptop.sysext.raw*
# with the SAME policy the updater uses: the default accepts an image whose
# signature could not be validated, which would gate nothing
sudo cp /var/lib/extensions/laptop.sysext.raw.prev /var/lib/extensions/laptop.sysext.raw
sudo systemd-sysext refresh --always-refresh=yes --image-policy=root=signed
sudo systemctl restart greetd     # or log out and in
```

A host that has only ever had one image installed has no `.prev` -- the fetch
that put it there replaced nothing. There is no earlier image to go back to:
delete it so the next boot fetches a current one, and the timer installs the
next publish regardless.

```sh
sudo rm /var/lib/extensions/laptop.sysext.raw
sudo systemctl restart sysext-first-boot.service
```

A DDI that fails to merge at boot is installed and not merged -- the shell is
what starts. `systemd-sysext status` shows it present, and the journal names the
reason (a signature, a `VERSION_ID`, an `ARCHITECTURE`); copying `.prev` back or
deleting the file is the way out. `bootc rollback` is for the image, never for
the extension: `/var/lib/extensions` is shared by every deployment.

### After a Fedora release upgrade

The DDI names `ID=fedora`, `VERSION_ID=45` and `ARCHITECTURE`, and systemd matches
those as exact strings, so the old release's extension does not merge on the new
one. The first boot of a new Fedora release reaches the shell until
`SYSEXT_RELEASE_IMAGE` (and the base in `hosts/laptop/pins.env`) names the new
release, that push publishes the new release's extension, and the timer installs
it; that is expected, not a failure. Check `systemd-sysext status` -- an extension that is present but
skipped is this case.

```sh
systemd-sysext status                    # present but not merged
journalctl -u sysext-update.service -b   # the nightly run, not the timer
```

## First-boot and desktop checks

After the switch boots, check the deployment names the image:

```sh
bootc status                      # booted image names laptop:latest
```

Then, in the session:

| Check | Command / action |
| --- | --- |
| Power-on prompts | LUKS is the only one; no greeter, no keyring prompt |
| Session | the compositor starts; the first boot fetches its extension before greetd (`systemd-sysext status` lists `laptop`) |
| Terminal | Mod+T or Mod+Return opens a Zellij window whose pane runs fish |
| Passwordless keyring | see below, once |
| WiFi | connects on its own; `nmcli device status` |
| Bluetooth | Noctalia's control center toggles it; `bluetoothctl` |
| Audio | `wpctl status`; volume keys work; a browser tab plays, with its own stream in Noctalia's mixer |
| Video decode | Waterfox's `about:support` lists the hardware decoder; an x265 video plays instead of showing a black frame |
| Brightness | brightness keys work |
| Fingerprint | `fprintd-enroll` then lock and unlock |
| sudo gate | `sudo -k; sudo true` opens on a touch alone; with the key unplugged it asks for the account password instead |
| Suspend/resume | close the lid, reopen |
| External display | boot with the dock plugged in: the monitor comes up at its own mode, not 640x480; a mid-session plug is ordinary hotplug, not this boot probe |
| Flatpak | launch a flatpak app; check its file chooser |
| Screen share | start a call or `xdg-desktop-portal` test flow |
| Polkit | a privileged app shows Noctalia's auth prompt |
| Lock/idle | wait 10 minutes, or `noctalia msg session lock` |
| Tailscale | `sudo tailscale up --operator=smores` on a fresh node; if it is already joined, `sudo tailscale set --operator=smores` (no prefs reset); then `tailscale status` |
| NymVPN | `sudo nym-vpnc status` answers, `systemctl status nym-vpnd` is active; the daemon logs to `/var/log/nym-vpnd/nym-vpnd.log`, not the journal. A "DNS intercepted" warning with the tunnel down is worth a look at `resolvectl status` |
| Firmware | `fwupdmgr get-updates` |

Keyring, once, before any app stores a secret. Autologin gives no PAM
password, so the login keyring is provisioned empty; this is what keeps the
power-on prompt count at one.

```sh
printf '' | gnome-keyring-daemon --unlock --components=secrets
```

## If the session does not come up

- `Ctrl+Alt+F2` reaches a TTY (logind's autovt) even when VT1 is black.
- A session on 640x480 means the dock's EDID did not read at boot;
  `systemctl status dp-edid-reprobe` and `journalctl -u dp-edid-reprobe -b` say
  whether the re-probe gave up. Writing `detect` into the connector's status
  refreshes the kernel's mode list but sends no hotplug event, so a running session
  stays on 640x480: restart the session (`sudo systemctl restart greetd`, which
  pulls the probe again) or re-plug the hub.
- `systemctl status greetd` and `journalctl -u greetd -b` name the cause. There
  is no greeter and no second login, so the usual ones are a missing `smores`
  user, a PAM failure, or `start-session` having exec'd the login shell because
  the compositor's extension is not merged. `systemd-sysext status` and
  `journalctl -u sysext-first-boot.service -b` say which; the recovery is
  `runbook.md` section 7.
- `start-umbriel` run by hand from the TTY starts the session for debugging.
- `bootc rollback` returns to the previous deployment; the menu is hidden with a
  zero timeout, so a deployment that does not boot needs a live medium. Every
  upgrade can move the base: the laptop image tracks the `fedora-bootc:45` tag
  rather than a digest, because quay collects the manifests behind that tag
  within hours and a pinned digest fails the build outright. The price is that a
  new image may carry a different kernel, glibc and systemd than the one you
  booted; check `org.opencontainers.image.base.digest` with `podman inspect` if
  you need to know which base a build used, and the rollback is the answer to a
  base that misbehaves.

## If NymVPN wedges the network

A network wedge right after a NymVPN change is its daemon, not the routing
policy. Stop it and routing and DNS come back:

```sh
sudo systemctl stop nym-vpnd
```

Its config and state live in `/var/lib/nym-vpnd`, never in `/etc`, and a crash
loop shows up in `/var/log/nym-vpnd/nym-vpnd.log` rather than `journalctl`.

## If image pulls start failing

The shipped policy rejects anything without a valid signature for
`ghcr.io/smores56/homelab/laptop`, and `/etc/containers/policy.json` is a
machine-local file. From a TTY:

```sh
sudo cp /etc/containers/policy.json /etc/containers/policy.json.bak
sudo jq '.transports.docker["ghcr.io/smores56/homelab/laptop"] =
  [{"type":"insecureAcceptAnything"}]' \
  /etc/containers/policy.json >/tmp/p.json
sudo mv /tmp/p.json /etc/containers/policy.json
```

That accepts this repository without a signature until you restore the backup;
it is the escape hatch of last resort, not a normal operation. Do not clear
`transports.docker` wholesale: the shipped policy's `default` is `reject`, so
an empty transport map rejects every pull, including the image you are trying
to recover.

## 8. The staged-update drill

Two halves: what a session reads after every window (read-only), and a rollback
rehearsal that reboots twice. The first half is cheap enough to run at every
login; the second runs after anything that touches the updater, the bootloader
or the pinned base, and it is the only proof that the way back works.

### Observation — after every window

The window stages; the session keeps running. The marker, the staged state and
the booted deployment have to agree, and "the session survived the window" is
the second fact this image exists for.

```sh
systemctl list-timers image-update.timer   # NEXT the next window, LAST the last
systemctl cat image-update.service         # one ExecStart, and no --apply
cat ~/.local/state/bootc-update-pending       # version=<staged>, command=sudo systemctl reboot
rpm-ostree status                             # booted: unchanged, and one "Staged: yes"
uptime -s                                     # the session that started before the window
```

The reminder derives the marker from `rpm-ostree status` at every session start
and removes it when nothing is staged, so a marker that survives while
`rpm-ostree status` shows no staged deployment is stale: read it before
deleting it, because only the reminder writes it.

### Rollback rehearsal

**This reboots twice, once into the previous deployment and once back.** Nothing
in the image does it for you: there is no greenboot and no boot counter on this
host, so a deployment that boots badly is a person running the rollback below
from a working boot -- or, if it does not reach userspace, a live medium.

The mechanism: `bootc rollback` reorders the bootloader entries, so the
previous deployment is queued for the next boot and the booted one becomes the
rollback. It does not reboot by itself, and a staged upgrade that has not been
applied is discarded; booting the previous deployment and running it again
swaps back. Nothing re-applies the reverted deployment: the vendor applier is
masked and the image update timer only stages, so the drill may run at any hour,
though outside 04:00 no window stages in the middle of it.

```sh
sudo bootc status                    # record the booted version and digest first
sudo bootc rollback                  # the previous deployment becomes the default
sudo systemctl reboot
rpm-ostree status                    # the recorded version is booted again
sudo bootc rollback                  # swap back, and the newer one returns
sudo systemctl reboot
```

Three limits to notice before starting. `/etc` reverts to the previous
deployment's copy, so a PAM, sudoers or logind edit made since is not in effect
after the rollback. `/var` is not part of a deployment at all, so a rollback
does not undo anything written there -- the same split as the servers. The
compositor rides the runtime extension, not the image (`## 7`), so a rollback
does not move it either: `bootc rollback` is never the answer to a bad DDI.

**The boot menu is hidden with a zero timeout**, so a deployment that does not
reach userspace cannot be escaped at the console; the way back is a live medium.
The drill rehearses the deployment that boots, which is the failure a rollback
is for.

## 9. 1Password, the YubiKey and Waterfox

The 1Password app and the browser are native, not Flatpaks: a Flatpak cannot use
system authentication, the browser link or the SSH agent. The 1Password app
rides the single `laptop.sysext.raw` under `/opt`, installed from the
hash-pinned vendor RPM in `hosts/laptop/sysext/1password.env`; the image keeps
the PAM/polkit/sysusers contract, the polkit action, the browser allowlist and
the Fedora dependency closure. The vendor auto-update repository is deliberately
not shipped, so the sysext pin is the update path. Waterfox is staged into the
same runtime extension under `/opt/waterfox` from the release tarball pinned in
`hosts/laptop/sysext/waterfox.env`; `infra/lib/sysext/waterfox-payload.sh`
verifies and unpacks it, and the image installs none of it.

### Sign in and turn on system authentication

Unlock with the account password (or the Emergency Kit's Secret Key) once, then
let the vaults sync. In 1Password, open **Settings > Security** and turn on
**Unlock using system authentication**. Lock the app, unlock it once with the
account password, and the next lock screen offers the system method.

With the YubiKey plugged in, **touch it** when the polkit prompt appears. Turn
on **Keep 1Password in the system tray** in Settings > General; the
system-unlock secret is memory-only and is discarded when the app quits, so
without the tray the lock action exits 1Password and the next unlock falls back
to the account password (the app log says `Sys auth status NotReady`). With the
tray on, the app stays running while locked, reports `Sys auth status Ready`,
and the key touch works. Umbriel's `[general] autostart` starts
`/usr/bin/1password --silent` with the session, so the app's own **Start
1Password at login** XDG autostart is not relied on; `Mod+Shift+Space` runs
`/usr/bin/1password --quick-access`. The prompt is the same
`/etc/pam.d/polkit-1` stack sudo uses: a tap on a key in `/etc/u2f_mappings`
succeeds, and the account password remains the fallback.
The FIDO2 PIN is deliberately not requested on this path, so a prompt triggered
by any process running as smores cannot spend the PIN budget the disk keyslot
shares. The first unlock after a restart, an app update or 1Password's
"Confirm my account password" interval still asks for the account password;
that is 1Password's design, not a broken key.

Because the key sits in polkit's PAM service, every polkit action that asks for
authentication can accept the tap, not only 1Password. The password is always
behind it.

The lock screen's fingerprint option follows the YubiKey. With the dotfiles
applied, `dev.mise.yubikey-fingerprint.service` runs
`~/.local/bin/yubikey-fingerprint-policy`, which polls the world-readable
`HID_ID=0003:00001050:` line in the HID uevent files under
`/sys/bus/hid/devices` and sets Noctalia's `lockscreen.fingerprint` to `false`
while the key is present and `true` when it is absent. Inserting the key while
the lock screen is already showing may not take effect until the next lock.

### Waterfox

Launch the native browser as `waterfox` (or from the desktop entry). It uses the
same `~/.waterfox` profile the Flatpak used, so no profile migration is needed.
Waterfox ships a force-install policy at
`/opt/waterfox/distribution/policies.json` for extension
`{d634138d-c276-4fc8-924b-40a0ea21d284}`; turn on **Integrate this extension
with the 1Password desktop app** in the extension's Settings > General. In the
1Password app, **Settings > Browser** must have **Connect with 1Password in the
browser** on.

The image ships `waterfox` and `waterfox-bin` in
`/etc/1password/custom_allowed_browsers` because 1Password's built-in list only
names Firefox, and the runtime extension ships native-messaging manifests under
`/usr/lib64/waterfox/native-messaging-hosts/`,
`/usr/lib64/mozilla/native-messaging-hosts/` and
`/usr/lib/mozilla/native-messaging-hosts/`. If the extension says the app is
untrusted after an app update, confirm those files still name
`/opt/1Password/1Password-BrowserSupport` and restart both processes.

If the extension says it cannot see the desktop app at all, check the helper
groups and the app log:

```sh
getent group onepassword onepassword-mcp   # must be 1500 and 1501
grep 'invalid group attempted to connect' ~/.config/1Password/logs/1Password_rCURRENT.log
```

The app accepts the browser helper only when its effective GID is a normal group
(GID >= 1000); a system-range GID makes it reject the connection with
`PipeAuthError(NoCreds)`. The image fixes the groups at 1500/1501 for that
reason, so a host that reports anything else is running an older deployment:
switch to the current image rather than calling `groupmod`.

Once the native browser is verified, remove the old Flatpak so the two do not
race over the same profile:

```sh
flatpak uninstall --user net.waterfox.waterfox
```

### Moving a pin

Both pins are manual because neither vendor ships a Fedora package. On a release:

```sh
# 1Password: read the NVRA and sha256 from the stable repo metadata.
curl -fsSL https://downloads.1password.com/linux/rpm/stable/x86_64/repodata/repomd.xml
# Waterfox: download the release asset and hash it; the vendor publishes no checksum.
sha256sum waterfox-<version>.tar.bz2
```

For 1Password set `ONEPASSWORD_VERSION`, `ONEPASSWORD_RPM_URL` and
`ONEPASSWORD_SHA256_AMD64` in `hosts/laptop/sysext/1password.env`; the
`publish-laptop-sysext.yml` timer publishes the extension with the new RPM, so
no image rebuild or reboot is needed. The RPM's own repository file is never
shipped on purpose: the sysext pin is the update path, never dnf. For Waterfox
set `WATERFOX_VERSION`, `WATERFOX_URL` and `WATERFOX_SHA256_AMD64` in
`hosts/laptop/sysext/waterfox.env` and let `publish-laptop-sysext.yml`
republish the extension.

## 10. Fresh-install Flatpak cutover and verification

The desktop GUI apps are user Flatpaks installed by the `desktop-linux` mise
profile, so this is a fresh start rather than an automatic migration. The old
native app data and AppImage files named below stay in place until a person
confirms each replacement, and nothing in the repository or bootstrap deletes
them. The dotfiles apply removes the retired mail client's old dotfile-managed
config and desktop entries through its absent entries, while any old mail
profile directory outside the dotfiles is left untouched.

After the image and extension are current and `d` (or
`mise bootstrap --prune-dotfiles --yes`) has applied the dotfiles, run these
checks in the session and record their output in the feature review.

### Verify the Flatpak lane

```sh
flatpak remotes --user                     # flathub in the user installation
flatpak list --app --user                  # Bazaar, Steam, Discord, Krita, VLC,
                                           # Transmission, Evince, Obsidian, GIMP,
                                           # Fastmail
flatpak list --user --columns=application  # also shows the GTK3 dark extension
systemctl --user list-timers dev.mise.flatpak-update-timer.timer
systemctl --user status dev.mise.flatpak-update-timer.timer
systemctl --user status dev.mise.flatpak-update.service
```

The flatpak updater is rendered as the `dev.mise.flatpak-update-timer.timer`
user unit; its service runs `flatpak update --user --noninteractive --assumeyes`
daily. Launch Bazaar (from the launcher or `flatpak run io.github.kolunmi.Bazaar`)
and confirm the storefront opens with Flathub apps.

### Verify the desktop defaults

```sh
xdg-mime query default inode/directory          # dev.noctalia.luciole.desktop
xdg-mime query default x-scheme-handler/mailto  # com.fastmail.Fastmail.desktop
xdg-mime query default text/calendar            # com.fastmail.Fastmail.desktop
xdg-mime query default x-scheme-handler/webcal  # com.fastmail.Fastmail.desktop
grep -A2 '^\[preferred\]' ~/.config/xdg-desktop-portal/portals.conf
#   default=umbriel;gtk
#   org.freedesktop.impl.portal.FileChooser=luciole;gtk
```

- `Mod+O` opens Luciole, and an external directory open (`xdg-open "$HOME"`) lands
  there. Open a file dialog in a Flatpak app (for example Obsidian or GIMP) and
  confirm it is Luciole's picker with GTK as fallback.
- `Mod+E` and `Mod+C` both raise or launch the one Fastmail window; its desktop
  entry has no calendar-only switch. Exercise the three handlers:

  ```sh
  xdg-open 'mailto:verify@example.com?subject=desktop-check'
  printf 'BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n' >/tmp/verify.ics
  xdg-open /tmp/verify.ics
  xdg-open 'webcal://example.com/calendar.ics'  # any subscription URL exercises the handler
  ```

- Noctalia's calendar still has its CalDAV credential and syncs; read the file
  metadata only, never print the secret:

  ```sh
  stat -c '%a %n' ~/.config/noctalia/fastmail-caldav-password  # 600 ...
  grep -A9 '^\[calendar\.account\.fastmail\]' ~/.config/noctalia/config.toml
  ```

- OpenCode Rune still launches from its AppImage:

  ```sh
  ls -l ~/Applications/OpenCode-Rune.AppImage
  opencode-rune   # or Mod+A; the Rune window opens
  ```

### Old native data left in place

These old locations and AppImages are deliberately left untouched until the
replacement Flatpaks are verified; delete them by hand only after confirming
each app, never from a bootstrap or script. Flatpak apps keep their fresh data
under `~/.var/app`.

| App | Old native location / AppImage left in place | Flatpak location after confirmation | Manual sign-in or repoint |
| --- | --- | --- | --- |
| Obsidian | `~/Applications/obsidian.AppImage`, `~/.config/obsidian`, `~/.cache/obsidian`; vault folders stay where they are | `~/.var/app/md.obsidian.Obsidian/config/obsidian` | Launch the Flatpak, sign in if needed, and add existing vault folders with Open folder as vault without moving them. |
| GIMP | `~/Applications/gimp.AppImage`, `~/.config/GIMP`, `~/.cache/gimp` | `~/.var/app/org.gimp.GIMP/config/GIMP` | Launch the Flatpak; after confirming, copy or recreate settings under the Flatpak profile and open existing images through Luciole. |
| Krita | `~/.config/kritarc`, `~/.local/share/krita`, `~/.cache/krita` | `~/.var/app/org.kde.krita/config`, `~/.var/app/org.kde.krita/data/krita` | Launch the Flatpak; after confirming, copy settings/resources into the Flatpak profile or reconfigure, then open existing `.kra` files through Luciole. |
| Steam | `~/.local/share/Steam`, `~/.steam` | `~/.var/app/com.valvesoftware.Steam/.local/share/Steam`, `~/.var/app/com.valvesoftware.Steam/.steam` | Launch the Flatpak and sign in manually; add the old library folder in Settings > Storage only if wanted. |
| Discord | `~/.config/discord` | `~/.var/app/com.discordapp.Discord/config/discord` | Launch the Flatpak and sign in manually. |
| VLC | `~/.config/vlc` | `~/.var/app/org.videolan.VLC/config/vlc` | Launch the Flatpak and reconfigure or copy preferences after confirming. |
| Transmission | `~/.config/transmission` | `~/.var/app/com.transmissionbt.Transmission/config/transmission` | Launch the Flatpak and re-add torrents/settings after confirming. |

The moved GUI apps' native packages are gone from the image and extension; the
static checks keep the retired file manager and mail stack from returning. The
server-side mail/calendar feed remains on its current provider; moving that feed
to Fastmail is a separate feature.
