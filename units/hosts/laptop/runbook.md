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

The mapping is public credential data, committed at
`units/hosts/laptop/state/rootfs/etc/u2f_mappings` and shipped to `/etc/u2f_mappings`.
All three 5C Nanos are registered. To rotate it, or
to add a replaced key, plug in one 5C Nano at a time and register on the laptop
itself, from the repository root. The first key prints the username; every further
key uses `-n`, which prints only its credential, because a second `smores:` inside
the line would be read as a key handle. `pamu2fcfg -n` already prints the leading
`:`, so the `printf` adds no separators of its own:

```sh
first=$(pamu2fcfg -u smores)      # key 1 in the port
second=$(pamu2fcfg -n -u smores)  # key 2
third=$(pamu2fcfg -n -u smores)   # key 3, the spare
printf '%s%s%s\n' "$first" "$second" "$third" >units/hosts/laptop/state/rootfs/etc/u2f_mappings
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
sudo tailscale up --ssh=false --operator=smores
```

On a host that is already joined, set it without `up`, which would re-apply the full
preference set and reset options such as exit nodes and accepted routes:

```sh
sudo tailscale set --operator=smores
```

## Tailscale version and the PQ handshake

The `laptop-network` layer stages Tailscale 1.106.4 because Fedora 45 ships
1.102.5, and v1.106 is the first release whose WireGuard handshake adds
ML-KEM-768. The layer's `tailscale.env` pins the tarball and the publish stages
`/usr/bin/tailscale` and `/usr/bin/tailscaled`; the layer authors
`tailscaled.service` with `TS_DEBUG_FIREWALL_MODE=nftables` beside firewalld and
the source-bound tailnet zone, plus the operator-grant oneshot, and enables both
from its manifest. There is no Tailscale RPM in the image, so `rpm -V tailscale`
has nothing to report. After the layer updates, prove the version and, on a
connection to a peer that is also v1.106+, the hybrid protocol:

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

Syncthing is a mise user tool (`aqua:syncthing/syncthing`) rather than an image
package. The `desktop-linux` mise profile declares the user service
`dev.mise.syncthing.service`; `mise bootstrap` installs the binary and renders
the unit, which runs
`~/.local/share/mise/shims/syncthing serve --no-browser --no-restart --logflags=0`
at login with `STNOUPGRADE=1`. The image no longer carries the package or a
global enablement. The GUI is loopback only: `http://127.0.0.1:8384`.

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
systemctl --user status dev.mise.syncthing.service
ls -ld ~/Sync ~/Sync/todos   # ~/Sync is drwx------, not group-traversable
```

The LAN is the path that works. The image's public zone opens 22000/tcp and
22000/udp and owns the wired and wireless interfaces; `tailscale0` is
interface-unbound, and the source-bound `tailnet` zone admits only `ssh` from
Tailscale's IPv4 range (firewalld applies the default public zone to unzoned
interfaces, so without that source zone the tailnet path is rejected). The ACL
does not admit smortress → laptop on 22000 today, so an off-LAN laptop syncs
through a relay — slower, and still correct.
Both ends dialing out is what made a closed port look healthy: the phone's
connections are `tcp-client`, so only the LAN rule ever mattered.

A laptop that still serves the folder from `/var/srv/files` moves it once. Both
paths are on `/var` (check that `findmnt -T /var/srv/files` and
`findmnt -T ~/Sync` name the same source, or the `mv` copies), and `~/Sync` must
not exist yet, so remove the empty dir dotfiles made:

```sh
systemctl --user stop dev.mise.syncthing.service
rmdir ~/Sync
sudo mv /var/srv/files ~/Sync
~/.local/share/mise/shims/syncthing cli config folders files path set ~/Sync
systemctl --user start dev.mise.syncthing.service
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
the servers pass `--apply`.

## 7. The compositor's extension

The runtime plane is four system-extension layers, not image content
(SDLC #1265), so desktop, session, credential and network payloads update
without an image build or a reboot: `laptop-desktop-runtime.sysext.raw` (the
desktop/session runtime stack, shared Fedora closure, application PipeWire and
speech sockets, loop-hide udev rule and tmpfiles), `laptop-session-apps.sysext.raw`
(Umbriel, its portal, Noctalia, Ghostty, Luciole, `adw-gtk3-theme`, the session
terminals and the fallback config), `laptop-credential-apps.sysext.raw` (native
1Password under `/opt` from `state/sysext/layers/laptop-credential-apps/1password.env`,
and Zen under `/opt/zen` from `.../zen.env` with its launcher, desktop entry,
icons, policy and native-messaging manifests), and `laptop-network.sysext.raw`
(Tailscale only, from `.../layers/laptop-network/tailscale.env`, with its daemon
and operator units). The image ships the login contract (greetd,
`start-session`) and the boot/network/firmware boundary. Every host carries the
shared `sysext-support` module (trust anchor, signed drop-in, updater
timer/service, first-boot unit and generated layer config); the laptop is the
only host with layers today and the other three are harmless no-ops until a
layer manifest is added under `units/hosts/<host>/state/sysext/layers/`. The
image keeps 1Password's PAM/polkit/sysusers contract, policy and browser
allowlist. Section 9 covers both apps and their policy, manifests and allowlist;
the design is in `README.md`.

#### Stage the sysext verity key

The shared `publish-sysext.yml` definition signs each named layer (the laptop's
four layers) with `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` in the
`server-image` environment.
Generate the pair once, stage both, and keep the private half in the recovery
kit:

```sh
openssl req -x509 -newkey rsa:4096 -keyout sysext-key.pem -out sysext-cert.pem \
  -days 3650 -nodes -subj '/CN=homelab sysext'
gh secret set SYSEXT_VERITY_KEY --env server-image < sysext-key.pem
gh secret set SYSEXT_VERITY_CERT --env server-image < sysext-cert.pem
```

The certificate's public half ships in every host image's verity trust store
through the shared `sysext-support` module
(`/usr/lib/verity.d/homelab-sysext.crt`); rotating it is a bootc change, not a
sysext change. The publish job refuses an empty pair with this heading as the
pointer back to the staging step.

### Prove it is merged and current

```sh
systemd-sysext status
#   laptop-desktop-runtime  /var/lib/extensions/laptop-desktop-runtime.sysext.raw
#   laptop-session-apps     /var/lib/extensions/laptop-session-apps.sysext.raw
#   laptop-credential-apps  /var/lib/extensions/laptop-credential-apps.sysext.raw
#   laptop-network          /var/lib/extensions/laptop-network.sysext.raw
#   the merged tree also carries /usr/bin/start-umbriel (SYSEXT_REQUIRED)
rpm -qa | grep -E 'umbriel|portal-umbriel|ghostty|luciole|adw-gtk3-theme|noctalia'
#   none is an RPM install: they live in the DDIs, so this prints nothing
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
applies to a device at boot or on the next trigger. The loop-hide rule belongs
to `laptop-desktop-runtime`; the updater reloads udev and retriggers block
devices after a changed desktop-runtime merge, so this is already done for you.
After a manual install or to re-check by hand:

```sh
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=block
```

### The boot fetched it, or the boot gave a shell

`sysext-first-boot.service` is conditioned on `/usr/bin/start-umbriel`:
a boot whose merged tree lacks it runs `/usr/libexec/sysext-update --first-boot`
before greetd, bounded to five minutes, fetching and probing all four required
layer capabilities before the login. A boot before the extensions have ever
landed is the normal case for a fresh install; a boot after a bad DDI is the
failure case. Either way a fetch that cannot finish gives `start-session`'s
fallback, a login shell as `smores`, and the 04:00 timer retries.

```sh
systemctl status sysext-first-boot.service
#   inactive (dead) is success for a oneshot; failed means the fetch or the
#   capability check gave up, and greetd started the shell
journalctl -u sysext-first-boot.service -b
systemctl status sysext-update.timer         # the retry
```

### Roll back a bad extension

Each layer has its own `.prev`; a fetch that replaces an installed layer keeps
its previous copy beside it as `<host>-<layer>.sysext.raw.prev`. During a timer or
first-boot update the updater probes each changed layer after one signed
refresh, and automatically restores only a failing layer's `.prev`, refreshes
and probes again; no reboot and no deployment is involved. A healthy layer is
left at its new version. For example, roll back only the desktop runtime layer:

```sh
ls -l /var/lib/extensions/laptop-desktop-runtime.sysext.raw*
# with the SAME policy the updater uses: the default accepts an image whose
# signature could not be validated, which would gate nothing
sudo cp /var/lib/extensions/laptop-desktop-runtime.sysext.raw.prev \
  /var/lib/extensions/laptop-desktop-runtime.sysext.raw
sudo systemd-sysext refresh --image-policy=root=signed
sudo systemctl restart greetd     # or log out and in
```

The same steps work for `laptop-session-apps`, `laptop-credential-apps` and
`laptop-network`, independently. A layer that has only ever had one image
installed has no `.prev` -- the fetch that put it there replaced nothing. There
is no earlier image to go back to: delete it so the next first-boot/timer run
fetches a current one, and the timer installs the next publish regardless.

```sh
sudo rm /var/lib/extensions/laptop-desktop-runtime.sysext.raw
sudo systemctl restart sysext-first-boot.service
```

A DDI that fails to merge at boot is installed and not merged -- the shell is
what starts. `systemd-sysext status` shows it present, and the journal names the
reason (a signature, a `VERSION_ID`, an `ARCHITECTURE`); the updater's automatic
rollback or copying `.prev` back, or deleting the file, is the way out.
`bootc rollback` is for the image, never for the extension:
`/var/lib/extensions` is shared by every deployment.

### After a Fedora release upgrade

Each DDI's `extension-release.<host>-<layer>` names `ID=fedora`, `VERSION_ID=45` and
`ARCHITECTURE`, and systemd matches those as exact strings, so the old release's
extensions do not merge on the new one. The first boot of a new Fedora release reaches the shell until
`SYSEXT_RELEASE_IMAGE` (and the base in `units/hosts/laptop/state/pins.env`) names the new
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
| Session | the compositor starts; the first boot fetches all four required layers before greetd (`systemd-sysext status` lists `laptop-desktop-runtime`, `laptop-session-apps`, `laptop-credential-apps`, `laptop-network`) |
| Terminal | Mod+T or Mod+Return opens a Ghostty window; Mod+T launches the dotfiles Zellij session in it, and Zellij is a mise user tool |
| Passwordless keyring | see below, once |
| WiFi | connects on its own; `nmcli device status` |
| Bluetooth | Noctalia's control center toggles it; `bluetoothctl` |
| Audio | `wpctl status`; volume keys work; a browser tab plays, with its own stream in Noctalia's mixer |
| Video decode | Zen's `about:support` lists the hardware decoder; an x265 video plays instead of showing a black frame |
| Brightness | brightness keys work |
| Fingerprint | `fprintd-enroll` then lock and unlock |
| sudo gate | `sudo -k; sudo true` opens on a touch alone; with the key unplugged it asks for the account password instead |
| Suspend/resume | close the lid, reopen |
| External display | boot with the dock plugged in: the monitor comes up at its own mode, not 640x480; a mid-session plug is ordinary hotplug, not this boot probe |
| Flatpak | launch a flatpak app; check its file chooser |
| Screen share | start a call or `xdg-desktop-portal` test flow |
| Polkit | a privileged app shows Noctalia's auth prompt |
| Lock/idle | wait 10 minutes, or `noctalia msg session lock` |
| Tailscale | `sudo tailscale up --ssh=false --operator=smores` on a fresh node; if it is already joined, `sudo tailscale set --operator=smores` (no prefs reset); then `tailscale status` |
| Firmware | `fwupdmgr get-updates` |

Keyring, once, before any app stores a secret. Autologin gives no PAM
password, so the login keyring is provisioned empty; this is what keeps the
power-on prompt count at one.

```sh
printf '' | gnome-keyring-daemon --unlock --components=secrets
```

## Owner-home normalization

The laptop image does not create or repair `smores`. In a session, verify the
NSS record matches the shared layout:

```sh
homelab-tooling home-layout check smores    # ok smores /var/home/smores
```

If it reports `/home/smores`, repair it once as root. Never pass `-m`: `/home`
resolves to `/var/home`, so the directory is already the same inode.

```sh
sudo usermod --home /var/home/smores smores
```

There is no OS `agent` account: agent workloads are rootful system Quadlets
running as numeric UIDs with state under `/var/lib/state/agent/`.

A running session or systemd user manager keeps the old home copied from NSS.
Log out and back in, or reboot, then prove the new value from a fresh login,
refresh HOME-derived state and audit stale symlinks:

```sh
getent passwd smores | cut -d: -f6
echo "$HOME"
systemctl --user show-environment | grep '^HOME='
mise bootstrap --prune-dotfiles --yes
find "$HOME" -type l -lname '/home/smores/*' -print
```

Expect `/var/home/smores` and `HOME=/var/home/smores`; `find` prints nothing on
a clean conversion. Reinstall a tool that still links to `/home/smores` rather
than rewriting the link in place.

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

## If image pulls start failing

The shipped policy rejects anything without a valid signature for
`ghcr.io/smores56/homelab/laptop`, and `/etc/containers/policy.json` is a
machine-local file. From a TTY:

```sh
sudo cp /etc/containers/policy.json /etc/containers/policy.json.bak
sudo /usr/libexec/homelab/venv/bin/python - <<'POLICY_EOF'
import json
path = "/etc/containers/policy.json"
with open(path) as handle:
    policy = json.load(handle)
policy["transports"]["docker"]["ghcr.io/smores56/homelab/laptop"] = [
    {"type": "insecureAcceptAnything"}
]
with open("/tmp/p.json", "w") as handle:
    json.dump(policy, handle, indent=2)
POLICY_EOF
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
compositor rides the runtime layers, not the image (`## 7`), so a rollback
does not move it either: `bootc rollback` is never the answer to a bad DDI.

**The boot menu is hidden with a zero timeout**, so a deployment that does not
reach userspace cannot be escaped at the console; the way back is a live medium.
The drill rehearses the deployment that boots, which is the failure a rollback
is for.

## 9. 1Password, the YubiKey and Zen

The 1Password app and the browser are native, not Flatpaks: a Flatpak cannot use
system authentication, the browser link or the SSH agent. The 1Password app
rides `laptop-credential-apps.sysext.raw` under `/opt`, installed from the
hash-pinned vendor RPM in
`units/hosts/laptop/state/sysext/layers/laptop-credential-apps/1password.env`;
the image keeps the PAM/polkit/sysusers contract, the polkit action, the browser
allowlist and `laptop-desktop-runtime` owns the Fedora dependency closure. The
vendor auto-update repository is deliberately not shipped, so the sysext pin is
the update path. Zen is staged into the same credential layer under `/opt/zen`
from the release tarball pinned in
`units/hosts/laptop/state/sysext/layers/laptop-credential-apps/zen.env`;
`units/platform/state/sysext/zen-payload.sh` verifies and unpacks it, and the
image installs none of it.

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
and the key touch works. 1Password's own **Start at login** setting in Settings
> General is on by default and writes
`~/.config/autostart/com.onepassword.OnePassword.desktop`, which starts
`/opt/1Password/1password --silent` with the session; leave it on. Umbriel's
`[general] autostart` starts only Noctalia, so there is one instance.
`Mod+Shift+Space` runs `/usr/bin/1password --quick-access`. The prompt is the same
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

Fingerprint unlock remains enabled in Noctalia alongside the YubiKey policy;
no key-presence toggle service is installed.

### Zen

Launch the native browser as `zen` (or from the desktop entry). Zen uses its
`~/.zen` profile. It ships a force-install policy at
`/opt/zen/distribution/policies.json` for extension
`{d634138d-c276-4fc8-924b-40a0ea21d284}`; turn on **Integrate this extension
with the 1Password desktop app** in the extension's Settings > General. In the
1Password app, **Settings > Browser** must have **Connect with 1Password in the
browser** on.

The image ships `zen` and `zen-bin` in
`/etc/1password/custom_allowed_browsers` because 1Password's built-in list only
names Firefox, and the runtime layers ship native-messaging manifests under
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

### Moving a pin

Both pins are manual because neither vendor ships a Fedora package. On a release:

```sh
# 1Password: read the NVRA and sha256 from the stable repo metadata.
curl -fsSL https://downloads.1password.com/linux/rpm/stable/x86_64/repodata/repomd.xml
# Zen: download the release asset and hash it; no checksum file is published.
sha256sum zen.linux-x86_64.tar.xz
```

For 1Password set `ONEPASSWORD_VERSION`, `ONEPASSWORD_RPM_URL` and
`ONEPASSWORD_SHA256_AMD64` in
`units/hosts/laptop/state/sysext/layers/laptop-credential-apps/1password.env`;
the `publish.yml` timer publishes the credential layer with the new
RPM, so no image rebuild or reboot is needed. The RPM's own repository file is
never shipped on purpose: the sysext pin is the update path, never dnf. For Zen
set `ZEN_VERSION`, `ZEN_URL` and `ZEN_SHA256_AMD64` in
`units/hosts/laptop/state/sysext/layers/laptop-credential-apps/zen.env` and let
`publish.yml` republish the credential layer. Tailscale moves the
same way: set `TAILSCALE_VERSION` and `TAILSCALE_SHA256_AMD64` in
`units/hosts/laptop/state/sysext/layers/laptop-network/tailscale.env` and let the
timer republish `laptop-network`.

## 10. Fresh-install Flatpak cutover and verification

The desktop GUI apps are user Flatpaks installed by the `desktop-linux` mise
profile.

OpenCode desktop is the Flathub application `ai.opencode.opencode`, declared
in the `desktop-linux` mise profile, and the OpenCode CLI is the mise user tool
`github:sst/opencode`. The dotfiles apply retires the old AppImage launcher,
seed helper, desktop entry and custom icons through absent entries; there is no
pre-dotfiles AppImage hook any more.

After the image and runtime layers are current and `d` (or
`mise bootstrap --prune-dotfiles --yes`) has applied the dotfiles, run these
checks in the session and record their output in the feature review.

### Verify the Flatpak lane

```sh
flatpak remotes --user                     # flathub in the user installation
flatpak list --app --user                  # Bazaar, Steam, Discord, Krita, VLC,
                                           # Transmission, Evince, Obsidian, GIMP,
                                           # Fastmail, MuseScore Studio, OpenCode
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

- After the owner migration in `docs/secrets.md`, Noctalia's calendar has its
  CalDAV credential and syncs; before it, the renderer is disabled and the file
  is absent. Read the file metadata only, never print the secret:

  ```sh
  stat -c '%a %n' ~/.config/noctalia/fastmail-caldav-password  # 600 ...
  grep -A9 '^\[calendar\.account\.fastmail\]' ~/.config/noctalia/config.toml
  ```

- OpenCode desktop is the Flathub Flatpak and the CLI is the mise shim:

  ```sh
  flatpak info --show-permissions ai.opencode.opencode
  flatpak run ai.opencode.opencode   # or Mod+A; the OpenCode window opens
  ~/.local/share/mise/shims/opencode --version
  flatpak-spawn --host -- flatpak --version   # host tool from a sandboxed shell
  ```

  The Flathub manifest was verified in the migration spike: its `run.sh`
  prepends `~/.local/bin` to `PATH` and execs through the zypak wrapper; it
  shares network, home, `/media`, `/mnt` and `/run/media`, IPC, Wayland/X11,
  pulseaudio and DRI, and talks to `org.freedesktop.Flatpak`. App state lives
  under `~/.var/app/ai.opencode.opencode`. Shell commands started inside the
  app run in the sandbox, so host commands use `flatpak-spawn --host <command>`;
  disabling host commands is `flatpak override --user
  --no-talk-name=org.freedesktop.Flatpak ai.opencode.opencode`. Extra
  filesystem or environment needs use `flatpak override --user
  --filesystem=<path> ai.opencode.opencode` or `flatpak override --user
  --env=KEY=VALUE ai.opencode.opencode` (the manifest already sets
  `ELECTRON_TRASH=gio` and `XCURSOR_PATH`). The CLI on the host is
  `~/.local/share/mise/shims/opencode`. The laptop's rootful numeric
  `agent-coding.container` runs as `1000:1000` with its own state at
  `/var/lib/state/agent/coding`, Documents bind-mounted read-write, and the
  reviewed `agent-laptop` component config mounted read-only at
  `/opt/agent-config`. Its entrypoint installs the pinned mise profile
  (OpenCode `2.6.6`, agent-browser `0.45.0`) into that per-agent state and
  renders only the minimal runtime `service.json` from the
  `agent-laptop-coding-password` Podman secret. The owner's wrapper reads the
  shared password from `~/.config/opencode/server-password`, which
  `owner-secrets` renders once the owner migration adds the
  `components.owner-secrets.opencode-server-password` leaf. No OS agent
  account or user manager exists.

## 11. Rebuild, publish and stage the laptop image

The image builds from the repository root through the shared builder and
consumes the published `units/python-base` runtime plus the tiny
`homelab-boot-helper` package (`ARG
PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`, built in the
`python-runtime` stage into `/usr/libexec/homelab/venv`). The venv carries no
`check*.py` module and no full `homelab-tooling`; the boot helpers are static
shell or `homelab.boot_helper.cli`. When the shared python-base runtime or
boot-helper changed, make sure the matching python-base image is published
first. Then validate from the repository root:

```sh
uv run --locked --all-packages python3 -m homelab.laptop.check
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
uv run --locked --all-packages homelab-tooling build-image laptop   # local build; never pushes/signs
```

Publish from `main` with a push or a dispatched workflow; the caller delegates
the umbrella publish plan and bootc publish definition, signs the pushed digest and
moves `:latest`:

```sh
gh workflow run publish.yml --ref main
```

A host already tracking `ghcr.io/smores56/homelab/laptop:latest` stages the new
deployment without applying it. Stage now instead of waiting for the daily
window, inspect it, and reboot when ready:

```sh
sudo bootc upgrade --check                    # read-only: has the tag moved?
sudo systemctl start image-update.service     # stage a deployment; no --apply
rpm-ostree status                              # Staged: yes on the new deployment
cat ~/.local/state/bootc-update-pending        # version=<staged>, command=sudo systemctl reboot
sudo systemctl reboot                          # applies the staged update
```

A host still on another handle switches once to
`ghcr.io/smores56/homelab/laptop:latest` with
`sudo bootc switch ghcr.io/smores56/homelab/laptop:latest`. The daily timer
stages later publishes. The runtime layers have their own publish and fetch
path in section 7 (`gh workflow run publish.yml --ref main` for a
manual publish, then `systemd-sysext status`); the laptop sysext recipe and pins
stay under `units/hosts/laptop/state/sysext/`.

## 12. Warpgate root target

The laptop is Warpgate's third root target (`design:host-access`). The image
installs `openssh-server` always and enables `sshd.service` at multi-user; no
opt-in unit is needed, so the listener is up whenever the laptop is awake. Its
shipped drop-in
`units/hosts/laptop/state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf`
keeps root login key-only: `PermitRootLogin prohibit-password`,
`PasswordAuthentication no`, `KbdInteractiveAuthentication no`,
`PermitEmptyPasswords no`, `PubkeyAuthentication yes`, `AllowUsers root`,
`X11Forwarding no`, `AllowAgentForwarding no`, `AllowTcpForwarding no`,
`AllowStreamLocalForwarding no`, `PermitUserRC no`, `MaxAuthTries 10`,
`LoginGraceTime 60` and
`AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate`, with the loopback
`Match Address 127.0.0.1,::1` block last re-denying password and
keyboard-interactive login so a base drop-in sorting after `05-` cannot
re-enable it. The image copies only the shared Warpgate public key
`units/platform/state/ssh/authorized-keys.d/warpgate` to
`/etc/ssh/authorized_keys.d/warpgate` as root-owned 0644; no operator key and
no private key is added. The drop-in sets no `ListenAddress`: sshd keeps its
default wildcard listeners and firewalld plus the tailnet ACL own the network
path. The image build proves the file's single Ed25519 line, absence of private
material, `sshd -t` and the effective `sshd -T -C` policy from a public address
and loopback, including the wildcard listener pair.

The public firewalld zone
(`state/rootfs/usr/share/homelab/firewalld/zones/public.xml`) removes the
base's `ssh` service while keeping `mdns`, `dhcpv6-client` and Syncthing's
`22000/tcp` and `22000/udp`. `tailscale0` stays interface-unbound, but firewalld
classifies source zones before interface/default zones and applies the default
public zone to unzoned interfaces; the shipped source-bound tailnet zone
(`tailnet.xml`) admits only `ssh` from Tailscale's IPv4 range `100.64.0.0/10`
without binding `tailscale0`, while the tailnet ACL limits port 22 to
`tag:smortress` and sshd accepts only Warpgate's root key. Rebuild, publish,
stage and reboot the laptop bootc image with this change before any live proof,
using §11 above (do not leave unrecorded hand edits):

```sh
uv run --locked --all-packages python3 -m homelab.laptop.check
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
# publish from main, then on the laptop:
gh workflow run publish.yml --ref main   # from an operator checkout on main
sudo bootc upgrade --check
sudo systemctl start image-update.service
rpm-ostree status
cat ~/.local/state/bootc-update-pending
sudo systemctl reboot
```

After the reboot, prove the live sshd, key file and public-zone removal:

```sh
systemctl is-active sshd.service
sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1 \
  | tr '[:upper:]' '[:lower:]' \
  | grep -E '^(permitrootlogin|passwordauthentication|kbdinteractiveauthentication|permitemptypasswords|pubkeyauthentication|allowusers|authorizedkeysfile|allowtcpforwarding|allowstreamlocalforwarding|allowagentforwarding|x11forwarding|permituserrc|maxauthtries|logingracetime) '
sudo sshd -T | tr '[:upper:]' '[:lower:]' | grep -E '^listenaddress '
stat -c '%U:%G %a' /etc/ssh/authorized_keys.d/warpgate
sudo wc -l /etc/ssh/authorized_keys.d/warpgate
sudo sha256sum /etc/ssh/authorized_keys.d/warpgate
sha256sum units/platform/state/ssh/authorized-keys.d/warpgate
sudo firewall-cmd --state
sudo firewall-cmd --zone=public --list-services   # omits ssh; keeps mdns dhcpv6-client
sudo firewall-cmd --zone=public --list-ports      # 22000/tcp 22000/udp
sudo firewall-cmd --zone=tailnet --list-all       # sources 100.64.0.0/10, only ssh, no interfaces
sudo firewall-cmd --get-active-zones              # public owns wlp0s20f3/etc; tailnet has sources, no interface
sudo nft list chain inet firewalld filter_INPUT_dispatch
```

Expect `permitrootlogin prohibit-password` (or `without-password`),
`passwordauthentication no`, `kbdinteractiveauthentication no`,
`permitemptypasswords no`, `pubkeyauthentication yes`, `allowusers root`,
`authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate`, and the forwarding,
X11, user-rc, MaxAuthTries and LoginGraceTime values above; expect
`listenaddress [::]:22` and `listenaddress 0.0.0.0:22`; expect the key file
root-owned 0644 with one matching Warpgate public line (and no private key).
The committed key must be the live bootstrap's `client-ed25519` line from
server runbook §5.34; if a fresh Warpgate bootstrap regenerated it, replace
the committed placeholder with the live public line and redeploy this image
before grants. Never add an operator key to that path. With firewalld healthy,
a direct LAN or public connection to the laptop's port 22 is refused: from
another LAN host `nc -vz <laptop-lan-ip> 22` fails, and a public probe fails.
If firewalld is stopped, failed or its public zone is changed, the key-only
sshd is reachable on LAN/public interfaces (still no password); stop `sshd` or
restore the zone immediately, then check `firewall-cmd --state` and the public
zone after every update and on suspicion. This is an accepted residual, not a
tested network boundary.

The tailnet policy in `units/tofu/state/tailscale.tf` names the laptop through
a `hosts` alias `smorespro = "100.66.148.78"` and grants exactly
`src = ["tag:smortress"]`, `dst = ["smorespro:22"]`; the laptop stays in
`group:owner` and is not tagged, owner grants are unchanged, and `tag:vps`,
`tag:probe` and `tag:untrusted` cannot reach the alias port 22. Apply the
reviewed tailnet-policy change before grants. On a reinstall or address change,
read `tailscale ip -4` on the laptop, update the `hosts.smorespro` value in
`units/tofu/state/tailscale.tf`, the matching test assertion in
`units/tofu/tests/test_tailnet_policy.py` and the server runbook §5.36, and
re-apply the policy immediately; audit stale aliases so a reused old address
cannot inherit the grant. Old-IP reuse is an accepted residual: a stale alias
grants only TCP 22 to whatever later uses that address, and authentication
still requires Warpgate's key.

GitOps adds the non-default `smorespro-root` role and `smorespro` target
(`host: smorespro.stonecat-jazz.ts.net`, `port: 22`, `username: root`,
`auth: {kind: publickey}`, no host-key `ignore`/prompt setting); the other
targets and roles are unchanged. Apply the component update, restart
`warpgate-gitops.service`, confirm `client-ed25519` is still the only default
client key, and pre-seed the laptop host key through `known-host` or the admin
UI after verifying `/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a
verified `ssh-keyscan -p 22 smorespro.stonecat-jazz.ts.net`:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host \
  smorespro.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY
```

`AutoReject` refuses an unknown laptop host key and never prompts the agent. If
the laptop is reinstalled or its host key changes, delete the old known-host
entry in the admin UI (or admin API), add the verified new public line with
`known-host`, and retry; never switch verification to prompt or ignore.

Run the live proof from the agent sandbox (`agent-coding`), recording UTC
timestamps, audit references and the known-host entry but never recordings'
contents or secrets. With `warpgate-access.sh status agent` showing no standing
assignment, the agent session is denied / reports no authorized target. Grant
`smorespro-root` for a short window (for example `--ttl 2m`) through the admin
UI or the sudo wrapper; a root shell opens while the laptop is awake. Open a
second session and reconnect before expiry to prove the window allows multiple
sessions. While active, update the expiry with a PUT via re-grant (or the admin
UI) and observe the new `expires_at`; wait for expiry and confirm live sessions
close within Warpgate's sweep window and new logins fail; grant freshly, open a
session and `revoke` to confirm immediate live-session close. The laptop sleeps
and may be unreachable; a grant works only while it is awake, and expiry still
closes proxied sessions within the sweep once Warpgate runs. Inspect Warpgate's
audit log and recordings for grant/update/expiry/revoke/session events. Expiry
and revoke close only the proxied session; target-side root persistence is not
undone.

Prove the negative direct path from `agent-coding`: TCP 22 to the laptop is
reachable because the sandbox shares `tag:smortress`, but
`ssh -o BatchMode=yes -o ConnectTimeout=5 root@smorespro.stonecat-jazz.ts.net true`
fails authentication because the sandbox has no target key. Confirm the agent
never receives laptop private keys, Warpgate's private client key, the admin
token or the encryption key, and confirm `tag:vps`, `tag:probe` and
`tag:untrusted` cannot reach the laptop alias port 22.

Accepted laptop residuals and responses: the always-on sshd adds surface on the
daily driver; sleep/unreachable behavior means access waits for the laptop to
wake; personal data is reachable during a root grant; a laptop root grant can
compromise the owner's admin device and pivot to Warpgate admin or other owner
assets (response: revoke the grant, rotate the Warpgate admin password/TOTP/
static token as indicated, and rebuild or reimage the laptop if compromise is
suspected); firewalld failure or a changed public zone exposes the key-only
sshd on LAN/public interfaces (response: stop `sshd` or restore the firewall
zone, check `firewall-cmd` and unit health after updates and on suspicion;
never claim firewalld failure is prevented); a hosts-alias old-IP reuse can
grant TCP 22 to a later device at the old address (response: update/audit the
alias); and the smortress-root/Warpgate-admin collapse reaches the laptop
target (root on smortress can read Warpgate's DB, encryption key, admin token
and stored target keys; a compromised admin or static token grants access
until revoked/rotated). The phone is excluded and is not a root target.

**Operator control and recovery references.** Grants, revokes, status and
known-host changes are controlled on smortress through the owner-only
password+TOTP Warpgate admin UI or the root-only `warpgate-access.sh` wrapper
behind `ssh -A smortress` + `sudo` (YubiKey touch preferred via `pam_rssh`;
password and 30-minute cached sudo ticket fallback documented); the role is
`smorespro-root`, one grant is a window permitting multiple sessions and
reconnects, and TTL has no hard maximum. The exact wrapper commands, admin
password/TOTP recovery, pinned-digest upgrade dry-run, backup/restore, digest
provenance and accepted residuals are in `units/hosts/server/runbook.md`
§5.30–§5.39. On a laptop reinstall, bootc rebuild or host-key rotation, after
`tailscale ip -4` and any alias update, delete the stale Warpgate known-host
entry and pre-seed the verified new
`/etc/ssh/ssh_host_ed25519_key.pub` line with `known-host`; never switch
host-key verification to prompt or ignore. A fresh Warpgate bootstrap changes
`client-ed25519`, so recommit `units/platform/state/ssh/authorized-keys.d/warpgate`
and redeploy this laptop image before grants. The live laptop rows of the
three-target matrix in server runbook §5.39 are operator-run and must be
timestamped on the estate; static checks and the unrun matrix status are
recorded honestly in the feature proof note rather than claimed as live proof.

## 13. Materia host provisioning, first sync, health and drift

The laptop is a Materia host, not an exception. It runs the rootful Podman
socket, the `materia-update.service`/`materia-update.timer` controller and the
same central runtime vault as the server and edge; the `laptop` image selection
includes `materia-runtime` and `container-policy` and selects no
`boot-secrets`/boot-vault module. The machine age identity is operator-staged
outside the image, never baked into a build, and the tailnet join is manual
(`sudo tailscale up --ssh=false --operator=smores`) with no auth key file or
join unit. The `smorespro` Materia host runs `agent-laptop` and `owner-secrets`.
`owner-secrets` is prepared to render the five mode-0600 owner files under
`/var/home/smores` (`.config/gh/token`, `.ssh/id_smortress`,
`.config/opencode/server-password`,
`.config/noctalia/fastmail-caldav-password`, `.config/sops/keys.age`) once the
owner migration adds the five `components.owner-secrets.*` leaves documented in
`docs/secrets.md`; until then the manifest declares no secrets, the oneshot
service is disabled/lazy, and the renderer fails closed for missing Podman
secrets. The laptop's `agent-laptop` component
runs the rootful numeric `agent-coding`
Quadlet as `1000:1000` with state at `/var/lib/state/agent/coding`, Documents
mounted read-write, and shared config mounted read-only from the component;
the entrypoint installs the pinned mise profile (`mise-agent.toml`: OpenCode
2.6.6 and agent-browser 0.45.0) and one-coordinator plugin into that state.
The component also carries the secret-free agentgateway/MCP relay for the
reviewed GitHub and TinyFish MCP tools; it ships no server-only assistant,
local model or collector; no OS `agent` account, account installer, subuid
range or user manager exists.

### Stage the machine age identity

Stage the unwrapped `AGE-SECRET-KEY-PQ-…` machine identity from the recovery
kit root-only before the first sync. The controller mounts
`/var/lib/homelab/age` read-only at `/run/materia-age` and sets
`SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt`; the central vault is encrypted to
this shared machine recipient, so it can decrypt the runtime vault after
`network-online.target`:

```sh
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo stat -c '%a %U:%G %n' /var/lib/homelab/age /var/lib/homelab/age/keys.txt
```

If the first boot controller already failed before the key was staged, start
it by hand once the key is in place:

```sh
sudo systemctl start materia-update.service
sudo journalctl -b -u materia-update.service --no-pager -n 80
```

### Join the tailnet manually

The node persists its identity in `/var/lib/tailscale/tailscaled.state`; no
Tailscale auth key enters the image or a vault leaf. On a fresh install or
reinstall, join from the console as root (the laptop keeps the operator grant
for Noctalia's Tailnet widget):

```sh
sudo systemctl enable --now tailscaled.service
sudo tailscale up --ssh=false --operator=smores
tailscale status
```

If the node is already joined and only the operator grant drifted, use
`sudo tailscale set --operator=smores` (no preference reset). There is no join
unit: `materia-update.service` orders only after
`network-online.target tailscaled.service podman.socket`.

### First sync versus login

`materia-update.service` is enabled at multi-user and ordered after
`network-online.target`, `tailscaled.service` and `podman.socket`; it is not
ordered before or after `greetd.service`, so a slow
or offline network and a failed SOPS decrypt or git pull **does not block the local shell**.
The unit has no `OnFailure=deploy-page` target on this laptop, and a failure
writes no marker because `ExecStartPost` only runs after a
successful controller exit. `materia-update.timer` is persistent and runs daily
at 05:00 `America/New_York` with a 300-second delay, so a missed window while
asleep catches up and a failed sync is retried; `sudo systemctl start
materia-update.service` is the manual retry. The `agent-laptop` rootful
numeric `agent-coding` Quadlet and the gateway relay come up only after the
component has synced and require the network/first sync; local login and the
fallback shell remain usable before and without them. A successful first sync
writes
`/var/lib/materia/first-sync.complete`; never create that marker by hand.

### Health and drift checks

Run these read-only checks after provisioning, after a rebuild and during
troubleshooting:

```sh
systemctl is-active podman.socket materia-update.timer tailscaled.service
systemctl is-enabled podman.socket materia-update.service materia-update.timer tailscaled.service
systemctl status materia-update.service --no-pager -l
sudo journalctl -b -u materia-update.service --no-pager -n 80
sudo systemctl show -p Result -p ExecMainStatus materia-update.service
ls -l /var/lib/materia/first-sync.complete
sudo git -C /var/lib/materia/source rev-parse HEAD
sudo test -f /var/lib/materia/components/agent-laptop/MANIFEST.toml && echo synced
sudo stat -c '%a %U:%G %n' /var/lib/homelab/age/keys.txt
systemctl is-active agent-coding.service \
  agent-laptop-agentgateway.service agent-laptop-agentgateway-egress.service 2>/dev/null || true
systemctl is-active owner-secrets-render.service 2>/dev/null || true  # disabled/inactive until owner migration
sudo stat -c '%a %U:%G %n' /var/home/smores /var/home/smores/Documents \
  /var/lib/state/agent/coding
# Run only after the owner migration adds the five leaves and removes the gate:
sudo stat -c '%a %U:%G %n' /var/home/smores/.config/gh/token \
  /var/home/smores/.ssh/id_smortress /var/home/smores/.config/opencode/server-password \
  /var/home/smores/.config/noctalia/fastmail-caldav-password \
  /var/home/smores/.config/sops/keys.age
tailscale status
```

Expected health: every enabled unit is `active`/`enabled`, `podman.socket` is
`active`, the controller result is `success` with status `0`, both staged keys
are root-only (`0600`), `owner-secrets-render.service` is disabled/inactive and
the five owner files are absent until the owner migration lands (after it, the
service is active and all five files are `600 1000:1000`), the marker exists,
and the source HEAD is a commit that contains
`units/materia/state/components/agent-laptop/MANIFEST.toml`. A drift
check is a read-only comparison of the local applied revision with the remote
main branch and the central vault metadata:

```sh
remote=$(git ls-remote https://github.com/smores56/homelab refs/heads/main | cut -f1)
applied=$(sudo git -C /var/lib/materia/source rev-parse HEAD)
test "$applied" = "$remote" && echo source-current || echo "source-drift local=$applied remote=$remote"
sudo diff -ru /var/lib/materia/components/agent-laptop /var/lib/materia/source/units/materia/state/components/agent-laptop \
  >/dev/null && echo component-current || echo "component-drift (or not synced yet)"
```

On an operator checkout of this repository, the same static drift checks run:

```sh
uv run --locked --all-packages homelab-tooling materia-vault check
uv run --locked --all-packages python3 -m homelab.laptop.check
```

A failed first sync is a runtime fault, not a reason to reboot: fix the staged
key permissions, network/tailnet or repository reachability and run
`sudo systemctl start materia-update.service`. If the timer fired while offline,
the next boot or manual start is the retry. A unit that is failed while the
local shell is healthy is the expected degraded state; investigate its journal
rather than bypassing the marker.
