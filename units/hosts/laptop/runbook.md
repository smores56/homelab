# Laptop runbook

Operator steps for `smorespro`, in order: disk unlock, login/sudo gates, tailnet
operator, Syncthing/Stremio, updates, runtime layers, desktop apps, rebuild,
Warpgate target and Materia host. The image ships the mechanism and public
credential data; secrets stay in the vault or recovery kit.

## 1. Disk unlock candidate and fallback

The laptop root LUKS unlock is a **candidate, pending live proof**
(`task:proof-tang-wifi-initramfs`). The intended chain is:

1. **Tang over home Wi-Fi** in the initramfs with a short timeout (configs:
   `state/rootfs/etc/dracut.conf.d/90-luks-wifi-tang.conf`,
   `state/rootfs/usr/lib/bootc/kargs.d/20-luks-unlock.toml` and the root-only
   `home-wifi.nmconnection` profile; `state/luks/README.md` records the handoff
   and placeholder template).
2. **YubiKey FIDO2 PIN + touch**.
3. **offline recovery passphrase**.

No TPM2 token or package is configured. Do not claim the Wi-Fi Tang path is
proven until the live boot drill passes: contact smorespi Tang on TCP 80 from
the initramfs over the home Wi-Fi profile within the boot budget, unlock
without the recovery passphrase, then prove fallthrough with Tang unreachable
and with the key removed. Real SSID/PSK and Tang thumbprint are supplied from
the operator secret/recovery-kit handoff at proof time, staged root-only and
never committed.

If the proof fails or exceeds the boot budget, use the fallback: remove the
Tang enrollment/keyslot and candidate Wi-Fi dracut/NetworkManager pieces and
keep **FIDO2 PIN + touch, then offline recovery passphrase**.

FIDO2 is added beside the passphrase keyslot, so a lost or blocked token costs
the passphrase, not the volume. Find the volume and token:

```sh
lsblk -o NAME,FSTYPE,UUID,MOUNTPOINTS
systemd-cryptenroll --fido2-device=list
```

The volume is the `crypto_LUKS` line whose child is `/`. `--fido2-device=list`
prints the token and `/dev/hidraw` node; an empty list means the token is not in
a working port. Enroll it, setting a PIN first if none exists; **a lost PIN is a
token reset that erases resident credentials**:

```sh
sudo systemd-cryptenroll --fido2-device=auto --fido2-with-client-pin=yes /dev/nvme0n1p3
```

Prove the new keyslot before rebooting (`attach` prints nothing on success):

```sh
uuid=$(lsblk -no UUID /dev/nvme0n1p3)
sudo systemd-cryptsetup attach fido2test "/dev/disk/by-uuid/$uuid" none fido2-device=auto
sudo systemd-cryptsetup detach fido2test
```

Make boot ask for the token. The image builds one generic initramfs, so the
option goes on the kernel command line rather than in a crypttab:

```sh
sudo rpm-ostree kargs --append="rd.luks.options=$uuid=fido2-device=auto"
```

If the host has a `/etc/crypttab` root entry, put the option in that line's
third field instead. Both matches must appear:

```sh
lsinitrd | grep -E 'libfido2|cryptsetup-token-systemd-fido2'
```

Record keyslots, then reboot:

```sh
sudo cryptsetup luksDump "/dev/disk/by-uuid/$uuid" | grep -A6 Tokens
sudo systemctl reboot
```

At the next boot the prompt wants FIDO2 PIN and touch before offering anything
else. Two fallback checks: pull the key and reboot (stops at passphrase), and
with the key in type a wrong PIN (reaches passphrase after retries). If either
fails, `Ctrl+Alt+F2` reaches a booted TTY; the passphrase keyslot was untouched.

## 2. The key for sudo, polkit and the lock screen

`/etc/pam.d/login` and `/etc/pam.d/sudo` run `pam_u2f` from
`/etc/u2f_mappings` ahead of the password stack. Login asks for FIDO2 PIN and
touch; sudo and polkit ask for touch only. **Never type the account PIN at a
sudo/polkit prompt**: eight wrong PINs block the token and wipe every resident
credential, including the disk keyslot. The login prompt does ask for the PIN.

The mapping is public credential data, committed at
`units/hosts/laptop/state/rootfs/etc/u2f_mappings` and shipped to
`/etc/u2f_mappings`. All three 5C Nanos are registered. To rotate or add a key,
plug one 5C Nano at a time and register on the laptop itself:

```sh
first=$(pamu2fcfg -u smores)      # key 1
second=$(pamu2fcfg -n -u smores)  # key 2
third=$(pamu2fcfg -n -u smores)   # key 3, spare
printf '%s%s%s\n' "$first" "$second" "$third" >units/hosts/laptop/state/rootfs/etc/u2f_mappings
```

Then commit and `bootc upgrade`; compare the deployment's copy before trusting
the running one:

```sh
diff /usr/etc/u2f_mappings /etc/u2f_mappings
sudo cp /usr/etc/u2f_mappings /etc/u2f_mappings && sudo chmod 644 /etc/u2f_mappings
sudo -k; sudo true      # one touch, no PIN
```

A stale mapping falls through to password at login or asks for a PIN at sudo.
`bootc rollback` restores the previous deployment's copy. Leave the origin
alone: `pamu2fcfg` and `pam_u2f.so` default to `pam://$HOSTNAME`, so registering
on another machine or renaming this one invalidates the mapping; no PAM line
may gain `origin=`. Register without `-N` (that writes `+pin`, which makes
`pam_u2f` prompt even where `pinverification=0`).

Lock (`Super+Alt+L`) and unlock: with a key inserted the login stack asks for
PIN then touch; a touch alone fails. That PIN prompt is the token's — a wrong
entry burns an attempt. Noctalia 5.7.0 supplies a single answer per attempt, so
with a matching key inserted the PIN prompt consumes it and the password prompt
cannot follow; remove the key (or use fingerprint) for the password path. A TTY
asks twice and always falls back:

```sh
# Ctrl+Alt+F2, then log in as smores
# the first prompt is pam_u2f asking for the FIDO2 PIN: press Enter with
# nothing typed, let it fail, and answer the password prompt that follows
```

If the token is removed or PIN-blocked, `pam_u2f` does not prompt and the lock
screen opens with the account password; unplug a blocked token first. A
replaced key is a rotation of the mapping.

## 3. Prove the sudo gate

```sh
sudo -k; sudo true      # touch
sudo true               # no prompt: same TTY, inside 30 minutes
```

```sh
sudo -k; sudo true      # key unplugged: password prompt, then in
sudo -k; sudo true      # key in, tap refused: password prompt, then in
```

A docked key holding no credential for this user waits out libfido2's device
timeout; plug the key in when you mean to tap.

- Ticket lasts 30 minutes and only on the TTY that earned it
  (`timestamp_timeout=30`, `timestamp_type=tty` in
  `/etc/sudoers.d/10-human-gate`).
- A tap and a password both clear the tally; only password failures reach
  `authfail`. Five wrong password prompts lock sudo for five minutes; clear from
  a root shell reached without sudo: `faillock --user smores --reset`.
- **Before relying on the gate, ensure a root path that is not sudo**: `su -`
  with root's password if set, or a rescue boot.

## 4. Grant the Tailnet widget operator access

Noctalia's Tailnet widget drives Tailscale as `smores`:

```sh
sudo tailscale up --ssh=false --operator=smores
```

On an already-joined host set only the operator grant without re-applying prefs:

```sh
sudo tailscale set --operator=smores
```

Tailscale comes from `ucore-minimal:stable`; the join is manual with no auth-key
unit. `tailscale-operator.service` preserves the operator grant, and
`tailscaled.service.d/10-nftables.conf` selects `TS_DEBUG_FIREWALL_MODE=nftables`
beside firewalld and the source-bound tailnet zone. Verify:

```sh
tailscale version
tailscale status --json | grep -F 'wg-v1-ts-pqh-v1'
tailscale debug prefs | grep OperatorUser   # "OperatorUser": "smores"
```

The PQ marker appears only when both peers negotiated the hybrid handshake;
older peers fall back to classical WireGuard. Operator is Tailscale's whole
LocalAPI write permission, which is why the grant belongs to `smores` alone.

## 5. Join the Syncthing cluster and run Stremio

Syncthing runs as a rootful system Podman container managed by Materia:
`syncthing` on smortress and `syncthing-laptop` on smorespro. Each component
renders `config.xml.gotmpl` into `/var/lib/materia/components/<component>/`;
its config service copies that to `/var/lib/state/syncthing/config/config.xml`
only when the live file is absent. The live file is never overwritten, so
device ID, certificates and paired peers survive applies.

The laptop folder is `files` at `~/Sync` (`/var/home/smores/Sync` inside the
container, mode 0700); the server folder is `files` at `/srv/files`. Both are
Send & Receive. Each GUI listens only on `127.0.0.1:8384` and is never
published on the tailnet. Open it through an SSH tunnel:

```sh
ssh -N -L 8384:127.0.0.1:8384 smores@smortress    # server GUI
# on the laptop itself: http://127.0.0.1:8384
# from another machine to the laptop GUI:
ssh -N -L 8384:127.0.0.1:8384 smores@smorespro
```

Pair by device ID or invitation:

1. Open the smortress GUI through the tunnel, use Actions → Show ID, note the
   server device ID. Identity lives at `/var/lib/state/syncthing/config`
   (`tank/state/syncthing-config` mounted there; check `findmnt -T`).
2. Open the laptop GUI, add smortress by device ID with address
   `tcp://smortress:22000`, or accept an invitation after adding the laptop ID.
3. Accept the laptop on smortress and share `files` (`/srv/files`, with
   `todos/`, `notes/` and `vault/`) as Send & Receive; accept on the laptop at
   `~/Sync`. The first sync is ~5.1G; later ones are incremental.

```sh
sudo systemctl status syncthing-laptop.service syncthing-laptop-config.service
sudo podman logs --tail 50 syncthing-laptop
ls -ld ~/Sync ~/Sync/todos   # drwx------, not group-traversable
findmnt -T /var/lib/state/syncthing/config   # smortress: tank/state/syncthing-config
```

The LAN path works because the public firewalld zone opens 22000/tcp and
22000/udp; `tailscale0` is interface-unbound and the source-bound tailnet zone
admits only `ssh` from Tailscale's IPv4 range (firewalld applies the public zone
to unzoned interfaces). The tailnet ACL does not admit smortress → laptop on
22000 today, so an off-LAN laptop syncs through a relay. After smortress
restores the vault's Syncthing identity, do not connect the laptop until
smortress has designated a primary.

**Stremio streaming server.** The `stremio` component runs the upstream
`docker.io/stremio/server:latest` image with `AutoUpdate=registry`, passes
`/dev/dri` for VAAPI, binds only `127.0.0.1:11470` and `127.0.0.1:12470`, and
keeps settings/cache in `/var/lib/state/stremio` at `/root/.stremio-server`.

```sh
sudo systemctl status stremio.service
sudo podman logs --tail 50 stremio
sudo systemctl restart stremio.service
```

## 6. Image updates in the night window

The laptop updates only inside the local 03:00 window. `image-update.timer`
fires `OnCalendar=*-*-* 03:00:00` with `Persistent=false`, and
`image-update.service` has `ExecCondition=/usr/libexec/image-update-window`,
succeeding only when the local hour is 03. This guard refuses a manual
`systemctl start image-update.service` outside the 03:00 local window and never
catches up a missed window after daytime resume.

The service runs `bootc upgrade --soft-reboot=auto`:

- When the staged deployment is soft-reboot capable, bootc prepares
  `/run/nextroot` and `ExecStartPost` calls `systemctl reboot`, performing a
  userspace-only soft reboot.
- A kernel or boot-contract change cannot soft-reboot, so bootc stages it
  without `/run/nextroot`; nothing reboots and a person chooses when. No session
  reminder is installed.
- Vendor `bootc-fetch-apply-updates.timer` and `rpm-ostreed-automatic.timer`
  are masked at build time.

```sh
systemctl list-timers image-update.timer       # next 03:00 local
systemctl cat image-update.service             # ExecCondition + --soft-reboot=auto + nextroot reboot
systemctl cat image-update.timer               # OnCalendar 03:00, Persistent=false
bootc status
rpm-ostree status                              # Staged: yes when a kernel/boot change waits
IMAGE_UPDATE_HOUR=12 /usr/libexec/image-update-window; echo $?   # 1
IMAGE_UPDATE_HOUR=03 /usr/libexec/image-update-window; echo $?   # 0
```

## 7. The compositor's extension

The runtime plane is four unsigned system-extension layers (`laptop-desktop-runtime`,
`laptop-session-apps`, `laptop-credential-apps`, `laptop-print-runtime`); the
image keeps the login contract (greetd, `start-session`),
boot/network/firmware boundary and updater units. No signing or verity policy is staged; checksum/digest verification,
extension-release metadata, payload boundary, SELinux labels and `ldd` closure
checks remain.

### Prove it is merged and current

```sh
systemd-sysext status
#   laptop-desktop-runtime  /var/lib/extensions/laptop-desktop-runtime.sysext.raw
#   laptop-session-apps     /var/lib/extensions/laptop-session-apps.sysext.raw
#   laptop-credential-apps  /var/lib/extensions/laptop-credential-apps.sysext.raw
#   laptop-print-runtime    /var/lib/extensions/laptop-print-runtime.sysext.raw
#   merged tree carries /usr/bin/start-umbriel (required layer capability)
rpm -qa | grep -E 'umbriel|portal-umbriel|ghostty|luciole|adw-gtk3-theme|noctalia'
#   none is an RPM install: they live in the DDIs
journalctl -u sysext-update.service -b
```

Luciole is the file manager: it handles `inode/directory` (`Mod+O`) and the
dotfiles `portals.conf` makes it the FileChooser backend with GTK fallback while
Umbriel stays default for other interfaces.

```sh
xdg-mime query default inode/directory   # dev.noctalia.luciole.desktop
grep -A2 '^\[preferred\]' ~/.config/xdg-desktop-portal/portals.conf
```

A nightly merge replaces `/usr` under the running session without touching it:
this session keeps the compositor it started with. Log out and in, or
`sudo systemctl restart greetd` from a TTY. A changed desktop-runtime merge
reloads udev and retriggers block devices automatically:

```sh
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=block
```

### Printing

`laptop-print-runtime` ships CUPS, the driverless IPP backends and
IPP-over-USB, plus wrappers for the unprefixed `lp`, `lpstat`, `cancel` and
queue commands that `cups-client`'s RPM postinstall would link via
alternatives. RPM scriptlets do not run and a sysext payload cannot carry
`/etc`, so the updater's tmpfiles pass creates the runtime directories (and
`/etc/ipp-usb/quirks`) and copies the stock Fedora `cupsd.conf`,
`cups-files.conf`, `client.conf`, `snmp.conf`, `/etc/pam.d/cups`,
`/etc/dbus-1/system.d/cups.conf` and `ipp-usb.conf` into place only when
absent. The printer queue is unmanaged machine-local admin state in
`/etc/cups/printers.conf` and `/etc/cups/ppd/`, not part of the layer; layer
updates never touch it. Add the queue once with the driverless profile (the
image has no mDNS resolver, so address the printer by its current IP from the
Network Configuration Report; give it a DHCP reservation so the address
stays fixed. The stock Fedora seeds listen on localhost:631 with the web
interface and DNS-SD browsing enabled, and ipp-usb accepts local loopback
clients; tighten `cupsd.conf` or `ipp-usb.conf` locally if that surface is not
wanted):

```sh
systemd-sysext status       # laptop-print-runtime merged
sudo lpadmin -p Brother_MFC-J870DW -E \
  -v ipp://10.0.0.102/ipp/print -m everywhere \
  -D "Brother MFC-J870DW"
sudo lpadmin -d Brother_MFC-J870DW
lpstat -p -d                # queue present, idle and default
```

A USB printer attached when the layer first merges does not get the ipp-usb
rule's `add` event until it is replugged or the laptop reboots. To preserve
the queue before removing `/etc/cups`, back up `printers.conf` and `ppd/`
(for example `sudo sh -c 'umask 077; tar -C /etc/cups -cf
/var/tmp/cups-backup.tar printers.conf ppd'`) and restore them before
restarting `cups.service`.

### The boot fetched it, or the boot gave a shell

`sysext-first-boot.service` is conditioned on missing `/usr/bin/pipewire`
(the desktop-runtime closure, which a legacy single-layer extension never
supplies); it runs `/usr/libexec/sysext-update --first-boot` before greetd,
bounded to five minutes, fetching and probing all four required layer
capabilities. If the fetch cannot finish, `start-session` falls back to a login
shell as `smores` and the 04:00 timer retries.

`sysext-boot` and the timer retire a stale host-prefixed
`/var/lib/extensions/laptop.sysext.raw` and its `.prev` when that asset is no
longer a configured layer. To recover a host that already booted into the new
image before that migration ran:

```sh
sudo systemctl start sysext-update.service
ls /var/lib/extensions   # four named layers, no laptop.sysext.raw
sudo systemctl restart greetd   # or log out and in from a TTY
```

```sh
systemctl status sysext-first-boot.service
journalctl -u sysext-first-boot.service -b
systemctl status sysext-update.timer
```

### Roll back a bad extension

Each layer has its own `.prev`; a fetch that replaces an installed layer keeps
`<host>-<layer>.sysext.raw.prev`. The updater probes changed layers after one
`systemd-sysext refresh` and automatically restores only a failing layer's
`.prev`. A `.prev` copy can be restored by hand and refreshed:

```sh
ls -l /var/lib/extensions/laptop-desktop-runtime.sysext.raw*
sudo cp /var/lib/extensions/laptop-desktop-runtime.sysext.raw.prev \
  /var/lib/extensions/laptop-desktop-runtime.sysext.raw
sudo systemd-sysext refresh
sudo systemctl restart greetd     # or log out and in
```

The same works for `laptop-session-apps`, `laptop-credential-apps` and
`laptop-print-runtime`. A layer with only one image installed has no `.prev`;
delete it so the next first-boot/timer fetches a current one:

```sh
sudo rm /var/lib/extensions/laptop-desktop-runtime.sysext.raw
sudo systemctl restart sysext-first-boot.service
```

A DDI that fails to merge at boot is installed and not merged; the journal
names the reason. `bootc rollback` is for the image, never for a layer.

### After a Fedora release upgrade

Each DDI's `extension-release.<host>-<layer>` names `ID=ucore`,
`VERSION_ID=45` and architecture as exact strings, so old-release layers do not
merge on a new release. The first boot of a new base reaches the shell until
`state/pins.env` names the new release, publish builds new metadata, and the
timer installs it.

```sh
systemd-sysext status                    # present but not merged
journalctl -u sysext-update.service -b
```

## First-boot and desktop checks

```sh
bootc status                      # booted image names laptop:latest
```

In the session verify: one power-on prompt (LUKS), session/compositor starts
with all four layers merged, Ghostty terminal, keyring provisioned empty,
WiFi/Bluetooth/audio/video decode/brightness, fingerprint enrolment, sudo gate,
suspend/resume, external display EDID, Flatpak apps, screen share, polkit prompt,
lock/idle, Tailscale join and firmware updates. Provision the empty login keyring
once:

```sh
printf '' | gnome-keyring-daemon --unlock --components=secrets
```

The image does not create or repair `smores`. Verify the NSS home is
`/var/home/smores`:

```sh
getent passwd smores | cut -d: -f6    # /var/home/smores
```

If it prints `/home/smores`, repair once as root; never pass `-m`:

```sh
sudo usermod --home /var/home/smores smores
```

Log out and back in (or reboot), then prove the new value and audit stale
symlinks:

```sh
getent passwd smores | cut -d: -f6
echo "$HOME"
systemctl --user show-environment | grep '^HOME='
mise bootstrap --prune-dotfiles --yes
find "$HOME" -type l -lname '/home/smores/*' -print
```

Expect `/var/home/smores` and `HOME=/var/home/smores`; `find` prints nothing on
a clean conversion. Reinstall tools that still link to `/home/smores`.

## If the session does not come up

- `Ctrl+Alt+F2` reaches a TTY even when VT1 is black.
- A 640x480 session means the dock EDID did not read at boot:
  `systemctl status dp-edid-reprobe` and `journalctl -u dp-edid-reprobe -b`
  name whether the re-probe gave up. Restart the session
  (`sudo systemctl restart greetd`) or re-plug the hub.
- `systemctl status greetd` / `journalctl -u greetd -b` name the cause: missing
  `smores`, PAM failure, or `start-session` falling back because a layer is not
  merged (`systemd-sysext status`, `journalctl -u sysext-first-boot.service -b`).
- `start-umbriel` run by hand from the TTY starts the session for debugging.
- `bootc rollback` returns to the previous deployment; the boot menu is hidden
  with zero timeout, so a non-booting deployment needs a live medium. The image
  tracks the `ucore-minimal:stable` tag and records the resolved digest in
  `org.opencontainers.image.base.digest`.

## If image pulls start failing

The image ships the minimal static `/etc/containers/policy.json` with no
per-host signature table. Pull failures are ordinary network, DNS, CA or
registry issues:

```sh
cat /etc/containers/policy.json
curl -I https://ghcr.io/v2/
systemctl is-active firewalld systemd-resolved
```

Fix the network path; do not weaken the policy to bypass a broken trust store.

## 8. The night-window update drill

### Observation — after the 03:00 window

```sh
systemctl list-timers image-update.timer    # NEXT 03:00 local
systemctl cat image-update.service          # ExecCondition + window guard
systemctl cat image-update.timer            # OnCalendar 03:00, Persistent=false
bootc status                                # booted / staged
rpm-ostree status                           # Staged: yes when kernel/boot change waits
IMAGE_UPDATE_HOUR=12 /usr/libexec/image-update-window; echo $?   # 1
```

A kernel or boot-contract change stays staged for a human reboot; no session
marker or automatic hard reboot exists.

### Rollback rehearsal

**This reboots twice**, once into the previous deployment and once back. There
is no greenboot or boot counter on this host; a deployment that boots badly is
rolled back by a person from a working boot, or from a live medium.

`bootc rollback` reorders bootloader entries, so the previous deployment is
queued for the next boot; it does not reboot by itself, and a staged upgrade
that was not applied is discarded.

```sh
sudo bootc status                    # record booted version and digest
sudo bootc rollback                  # previous deployment becomes default
sudo systemctl reboot
rpm-ostree status                    # recorded version is booted again
sudo bootc rollback                  # swap back
sudo systemctl reboot
```

`/etc` reverts to the previous deployment's copy; `/var` is not part of a
deployment. The compositor and apps ride the runtime layers, not the image, so
`bootc rollback` is never the answer to a bad DDI. The boot menu is hidden with
zero timeout, so a non-booting deployment needs a live medium.

## 9. 1Password, the YubiKey and Zen

1Password and Zen ride `laptop-credential-apps` under `/opt` (pinned vendor RPM
and release tarball in `1password.env` and `zen.env`); the image keeps the
PAM/polkit/sysusers contract, polkit action, browser allowlist and dependency
closure. The vendor auto-update repository is not shipped; the sysext pin is
the update path.

### Sign in and turn on system authentication

Unlock with the account password (or Emergency Kit secret), let vaults sync. In
1Password **Settings > Security** enable **Unlock using system authentication**.
The system-unlock secret is memory-only and discarded when the app quits, so
enable **Keep 1Password in the system tray**; otherwise the next unlock falls
back and the log says `Sys auth status NotReady`. Keep **Start at login** on
(one autostart entry; Umbriel starts only Noctalia besides it).
`Mod+Shift+Space` runs `/usr/bin/1password --quick-access`. The polkit prompt
uses the same `/etc/pam.d/polkit-1` stack as sudo: a key tap in
`/etc/u2f_mappings` succeeds, with account password as fallback. The FIDO2 PIN
is deliberately not requested on this path.

The fingerprint reader stays enabled independently: enroll with `fprintd-enroll`
and unlock with it; the fingerprint prompt does not spend the YubiKey PIN budget.

### Zen

Launch native `zen` (or desktop entry); it uses `~/.zen`. It ships
`/opt/zen/distribution/policies.json` for extension
`{d634138d-c276-4fc8-924b-40a0ea21d284}`; enable **Integrate this extension with
the 1Password desktop app** in the extension settings. In 1Password enable
**Settings > Browser > Connect with 1Password in the browser**. The image ships
`zen` and `zen-bin` in `/etc/1password/custom_allowed_browsers` and
native-messaging manifests under `/usr/lib64/mozilla/native-messaging-hosts/`
and `/usr/lib/mozilla/native-messaging-hosts/`. Group check:

```sh
getent group onepassword onepassword-mcp   # 1500 and 1501
grep 'invalid group attempted to connect' ~/.config/1Password/logs/1Password_rCURRENT.log
```

### Moving a pin

```sh
curl -fsSL https://downloads.1password.com/linux/rpm/stable/x86_64/repodata/repomd.xml
sha256sum zen.linux-x86_64.tar.xz
```

Set `ONEPASSWORD_VERSION`, `ONEPASSWORD_RPM_URL`, `ONEPASSWORD_SHA256_AMD64` in
`units/hosts/laptop/state/sysext/layers/laptop-credential-apps/1password.env`;
set `ZEN_VERSION`, `ZEN_URL`, `ZEN_SHA256_AMD64` in `zen.env`. Let the publish
job republish the credential layer; no image rebuild is needed. Tailscale moves
with the host base.

## 10. Fresh-install Flatpak and OpenCode desktop cutover and verification

Desktop GUI apps are user Flatpaks installed by the `desktop-linux` mise
profile. OpenCode desktop is not a Flatpak: the profile's post-packages hook
seeds the official self-updating Linux install into
`~/.local/opt/opencode-desktop` once, and OpenCode's own updater then owns
releases, its app-menu entry and icons. The host CLI is `github:sst/opencode`.
After image/layers are current and `d` applied dotfiles:

### Verify the Flatpak lane

```sh
flatpak remotes --user
flatpak list --app --user
flatpak list --user --columns=application
systemctl --user list-timers dev.mise.flatpak-update-timer.timer
systemctl --user status dev.mise.flatpak-update.service
```

The updater runs `flatpak update --user --noninteractive --assumeyes` daily.
Launch Bazaar and confirm Flathub apps open.

### Retire the old OpenCode Flatpak once

On a laptop that previously installed `ai.opencode.opencode`, close it and
remove the Flatpak. Its old `~/.var/app/ai.opencode.opencode` tree is optional
to delete, and contains the abandoned
`cache/@opencodedesktop-updater/pending/opencode-desktop-linux-amd64.deb`:

```sh
flatpak uninstall --user --noninteractive ai.opencode.opencode || true
rm -rf ~/.var/app/ai.opencode.opencode
```

The new installer is native and records its own state under
`~/.local/opt/opencode-desktop` and `~/.local/share`.

### Verify the desktop defaults

```sh
xdg-mime query default inode/directory          # dev.noctalia.luciole.desktop
xdg-mime query default x-scheme-handler/mailto  # com.fastmail.Fastmail.desktop
xdg-mime query default x-scheme-handler/opencode  # ai.opencode.desktop.desktop
xdg-mime query default text/calendar            # com.fastmail.Fastmail.desktop
xdg-mime query default x-scheme-handler/webcal  # com.fastmail.Fastmail.desktop
grep -A2 '^\[preferred\]' ~/.config/xdg-desktop-portal/portals.conf
#   default=umbriel;gtk
#   org.freedesktop.impl.portal.FileChooser=luciole;gtk
grep -q '"xdg_registered": true' ~/.local/opt/opencode-desktop/install.json
grep -q '^X-OpenCode-Managed=true' \
  ~/.local/share/applications/ai.opencode.desktop.desktop
```

- `Mod+O` opens Luciole; a Flatpak file dialog uses Luciole with GTK fallback.
- `Mod+E` and `Mod+C` raise or launch the one Fastmail window; exercise mailto,
  `.ics` file and webcal handlers.
- After the owner migration, check Noctalia's CalDAV file metadata only:
  `stat -c '%a %n' ~/.config/noctalia/fastmail-caldav-password` (600).
- OpenCode desktop: the hook seeded it before dotfiles with
  `xdg_registered: true`; `Mod+A` opens it (or `gtk-launch
  ai.opencode.desktop.desktop`). Future releases come from OpenCode's own
  updater, `~/.local/bin/opencode` stays the owner's CLI wrapper, and
  `~/.local/share/mise/shims/opencode` is the host CLI.
- The laptop coding agent is the rootful numeric `agent-coding` container
  (`1000:1000`, state `/var/lib/state/agent/coding`, Documents read-write via
  the tmpfiles ACL, config read-only at `/opt/agent-config`, Wolfi base, pinned
  mise profile
  installed through the egress proxy, password from
  `materia-agent-laptop-coding-password`).

## 11. Rebuild, publish and stage the laptop image

```sh
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
uv run --locked --all-packages homelab-tooling build-image laptop
mise run check
gh workflow run publish.yml --ref main
```

A host tracking `ghcr.io/smores56/homelab/laptop:latest` receives the new image
only in its local 03:00 window; check without changing anything:

```sh
sudo bootc upgrade --check                    # read-only: has the tag moved?
systemctl list-timers image-update.timer      # next local 03:00 window
systemctl cat image-update.service            # guard + --soft-reboot=auto + nextroot reboot
rpm-ostree status                             # Staged: yes when kernel/boot change waits
```

Runtime layers publish and fetch independently (§7).

## 12. Warpgate root target

The laptop is Warpgate's third root target. The image installs `openssh-server`
always and enables `sshd.service` at multi-user; the listener is up whenever the
laptop is awake. Its drop-in
`units/hosts/laptop/state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf`
keeps root login key-only: `PermitRootLogin prohibit-password`,
`PasswordAuthentication no`, `KbdInteractiveAuthentication no`,
`PermitEmptyPasswords no`, `PubkeyAuthentication yes`, `AllowUsers root`,
`X11Forwarding no`, `AllowAgentForwarding no`, `AllowTcpForwarding no`,
`AllowStreamLocalForwarding no`, `PermitUserRC no`, `MaxAuthTries 10`,
`LoginGraceTime 60` and
`AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate`, with the loopback
`Match Address 127.0.0.1,::1` block last re-denying password and
keyboard-interactive login. The image copies only the shared Warpgate public key
`units/platform/state/ssh/authorized-keys.d/warpgate` to
`/etc/ssh/authorized_keys.d/warpgate` as root-owned 0644; no operator key and no
private key is added. The drop-in sets no `ListenAddress`: sshd keeps its
default wildcard listeners and firewalld plus the tailnet ACL own the network
path. The build proves the file's single Ed25519 line, absence of private
material, `sshd -t` and the effective `sshd -T -C` policy.

The public firewalld zone
(`state/rootfs/usr/share/homelab/firewalld/zones/public.xml`) removes the
base's `ssh` service while keeping `mdns`, `dhcpv6-client` and Syncthing's
`22000/tcp` and `22000/udp`. `tailscale0` stays interface-unbound, but firewalld
classifies source zones first and applies the default public zone to unzoned
interfaces; the shipped source-bound tailnet zone (`tailnet.xml`) admits only
`ssh` from Tailscale's IPv4 range `100.64.0.0/10` without binding `tailscale0`,
while the tailnet ACL limits port 22 to `tag:smortress` and sshd accepts only
Warpgate's root key. Rebuild, publish, stage and reboot the laptop bootc image
with this change before any live proof:

```sh
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
# publish from main, then on the laptop wait for the 03:00 window:
gh workflow run publish.yml --ref main   # from an operator checkout on main
sudo bootc upgrade --check
systemctl list-timers image-update.timer
rpm-ostree status                        # Staged: yes when a kernel/boot change waits
sudo systemctl reboot                    # only when a staged kernel/boot change waits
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
sudo firewall-cmd --get-active-zones
sudo nft list chain inet firewalld filter_INPUT_dispatch
```

Expect `permitrootlogin prohibit-password`, `passwordauthentication no`,
`kbdinteractiveauthentication no`, `permitemptypasswords no`,
`pubkeyauthentication yes`, `allowusers root`,
`authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate`, the forwarding/X11/
user-rc/MaxAuthTries/LoginGraceTime values, `listenaddress [::]:22` and
`listenaddress 0.0.0.0:22`, and the key file root-owned 0644 with one matching
Warpgate public line and no private key. The committed key must be the live
bootstrap's `client-ed25519` line from server runbook §5.34; if a fresh
bootstrap regenerated it, replace the placeholder and redeploy this image before
grants. Never add an operator key to that path.

With firewalld healthy, a direct LAN or public connection to port 22 is refused:
from another LAN host `nc -vz <laptop-lan-ip> 22` fails, and a public probe
fails. If firewalld is stopped, failed or its public zone changed, the key-only
sshd is reachable on LAN/public interfaces (still no password); stop `sshd` or
restore the zone immediately, then check `firewall-cmd --state` and the public
zone after every update and on suspicion. This is an accepted residual, not a
tested network boundary.

The tailnet policy in `units/tofu/state/tailscale.tf` names the laptop through a
`hosts` alias `smorespro = "100.66.148.78"` and grants exactly
`src = ["tag:smortress"]`, `dst = ["smorespro:22"]`; the laptop stays in
`group:owner` and is not tagged, owner grants are unchanged, and `tag:vps`,
`tag:probe` and `tag:untrusted` cannot reach the alias port 22. Apply the
reviewed tailnet policy before grants. On a reinstall or address change, read
`tailscale ip -4`, update the `hosts.smorespro` value in
`units/tofu/state/tailscale.tf`, the matching assertion in
`units/tofu/tests/test_tailnet_policy.py` and the server runbook §5.36, and
re-apply the policy immediately; audit stale aliases so a reused old address
cannot inherit the grant. Old-IP reuse is an accepted residual: a stale alias
grants only TCP 22 to whatever later uses that address, and authentication still
requires Warpgate's key.

GitOps adds the non-default `smorespro-root` role and `smorespro` target
(`host: smorespro.stonecat-jazz.ts.net`, `port: 22`, `username: root`,
`auth: {kind: publickey}`, no host-key ignore/prompt setting). Apply the
component update, restart `warpgate-gitops.service`, confirm `client-ed25519` is
still the only default client key, and pre-seed the laptop host key through
`known-host` or the admin UI after verifying
`/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a verified
`ssh-keyscan -p 22 smorespro.stonecat-jazz.ts.net`:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host \
  smorespro.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY
```

`AutoReject` refuses an unknown laptop host key and never prompts the agent. If
the laptop is reinstalled or its host key changes, delete the old known-host
entry in the admin UI (or admin API), add the verified new public line with
`known-host`, and retry; never switch verification to prompt or ignore.

Run the live proof from the agent sandbox (`agent-coding`), recording UTC
timestamps, audit references and the known-host entry but never recording
contents or secrets. With `warpgate-access.sh status agent` showing no standing
assignment, the agent session is denied / reports no authorized target. Grant
`smorespro-root` for a short window (for example `--ttl 2m`) through the admin
UI or the sudo wrapper; a root shell opens while the laptop is awake. Open a
second session and reconnect before expiry to prove the window allows multiple
sessions. While active, update the expiry with a PUT via re-grant and observe
the new `expires_at`; wait for expiry and confirm live sessions close within
Warpgate's sweep window and new logins fail; grant freshly, open a session and
`revoke` to confirm immediate live-session close. The laptop sleeps and may be
unreachable; a grant works only while it is awake, and expiry still closes
proxied sessions within the sweep once Warpgate runs. Inspect Warpgate's audit
log and recordings for grant/update/expiry/revoke/session events. Expiry and
revoke close only the proxied session; target-side root persistence is not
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

Operator control and recovery references: grants, revokes, status and known-host
changes run on smortress through the owner-only password+TOTP Warpgate admin UI
or the root-only `warpgate-access.sh` wrapper behind `ssh -A smortress` + `sudo`
(YubiKey touch preferred via `pam_rssh`; password and 30-minute cached sudo
ticket fallback). The role is `smorespro-root`; one grant is a window permitting
multiple sessions and reconnects, and TTL has no hard maximum. The exact wrapper
commands, admin password/TOTP recovery, pinned-digest upgrade dry-run,
backup/restore, digest provenance and accepted residuals are in
`units/hosts/server/runbook.md` §5.30–§5.39. On a laptop reinstall, bootc rebuild
or host-key rotation, after `tailscale ip -4` and any alias update, delete the
stale Warpgate known-host entry and pre-seed the verified new
`/etc/ssh/ssh_host_ed25519_key.pub` line with `known-host`; never switch
host-key verification to prompt or ignore. A fresh Warpgate bootstrap changes
`client-ed25519`, so recommit
`units/platform/state/ssh/authorized-keys.d/warpgate` and redeploy this laptop
image before grants. The live laptop rows of the three-target matrix in server
runbook §5.39 are operator-run and must be timestamped on the estate; static
checks and unrun matrix status are recorded honestly.

## 13. Materia host provisioning, first sync, health and drift

The laptop is a Materia host, not an exception. It runs the rootful Podman
socket, the `materia-update.service`/`materia-update.timer` controller and the
same central runtime vault as the server and edge; `unit.toml` selects
`materia-runtime` and `container-policy` with no boot-vault or boot-secrets
module. The machine age identity is operator-staged outside the image, and the
tailnet join is manual (`sudo tailscale up --ssh=false --operator=smores`) with
no auth key file or join unit. `smorespro` runs `agent-config`, `agent-laptop`
and `owner-secrets`.

`owner-secrets` is prepared to render the five mode-0600 owner files under
`/var/home/smores` owned by that home's numeric uid/gid once the owner
migration adds the five `components.owner-secrets.*` leaves documented in
`docs/secrets.md`; until then the manifest declares no secrets, the oneshot
service is inert/disabled, and the renderer fails closed. `agent-laptop` runs
the rootful numeric `agent-coding` Quadlet as `1000:1000` with state at
`/var/lib/state/agent/coding`, Documents read-write with a tmpfiles ACL for
both uid `1000` and the owner, and the shared `agent-config`
entrypoint/config read-only; its
entrypoint installs the pinned mise profile (`mise-agent.toml`: OpenCode
`2.6.6`, agent-browser `0.45.0`) and one-coordinator plugin into state. The
component also carries the
credential-injecting `agent-laptop-agentgateway` broker and secret-free
`agent-laptop-agentgateway-egress` proxy on
`agent-laptop-gateway.network`/`agent-laptop-egress.network`; the two broker
credentials are owner-migration gates until `components.agent-laptop.*` exist,
so the broker service is inert/disabled while the egress proxy stays active for
the coding entrypoint.
There is no server-only assistant, local model, collector, OS agent account,
account installer, subuid range or user manager.

### Stage the machine age identity

Stage the unwrapped `AGE-SECRET-KEY-PQ-…` machine identity from the recovery kit
root-only before the first sync. The controller mounts `/var/lib/homelab/age`
read-only at `/run/materia-age` and sets
`SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt`; the central vault is encrypted
to this shared machine recipient:

```sh
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo stat -c '%a %U:%G %n' /var/lib/homelab/age /var/lib/homelab/age/keys.txt
```

If the first boot controller failed before the key was staged, start it by hand
once the key is in place:

```sh
sudo systemctl restart materia-update.service
sudo journalctl -b -u materia-update.service --no-pager -n 80
```

### Join the tailnet manually

The node persists identity in `/var/lib/tailscale/tailscaled.state`; no
Tailscale auth key enters the image or a vault leaf. On a fresh install join
from the console (the laptop keeps the operator grant for Noctalia's Tailnet
widget):

```sh
sudo systemctl enable --now tailscaled.service
sudo tailscale up --ssh=false --operator=smores
tailscale status
```

If already joined and only the operator grant drifted, use
`sudo tailscale set --operator=smores` (no preference reset). There is no join
unit; `materia-update.service` orders only after
`network-online.target tailscaled.service podman.socket`.

### First sync versus login

`materia-update.service` is enabled at multi-user and ordered after
`network-online.target`, `tailscaled.service` and `podman.socket`; it is not
ordered before or after `greetd.service`, so a slow or offline network and a
failed SOPS decrypt or git pull **does not block the local shell**. The unit
has no `OnFailure=deploy-page` target and writes no marker on failure because
`ExecStartPost` runs only after a successful controller exit. The persistent
timer runs daily at 05:00 `America/New_York` with a 300-second delay, so a
missed window catches up and a failed sync retries;
`sudo systemctl restart materia-update.service` is the manual retry. A successful
first sync writes `/var/lib/materia/first-sync.complete`; never create that
marker by hand.

### Health and drift checks

```sh
systemctl is-active podman.socket materia-update.timer tailscaled.service
systemctl is-enabled podman.socket materia-update.service materia-update.timer tailscaled.service
systemctl status materia-update.service --no-pager -l
sudo journalctl -b -u materia-update.service --no-pager -n 80
sudo systemctl show -p Result -p ExecMainStatus materia-update.service
ls -l /var/lib/materia/first-sync.complete
sudo git -C /var/lib/materia/source rev-parse HEAD
sudo test -f /var/lib/materia/components/agent-config/MANIFEST.toml && echo synced
sudo test -f /var/lib/materia/components/agent-laptop/MANIFEST.toml && echo synced
sudo stat -c '%a %U:%G %n' /var/lib/homelab/age/keys.txt
systemctl is-active agent-coding.service \
  agent-laptop-agentgateway-egress.service 2>/dev/null || true
systemctl is-active agent-laptop-agentgateway.service owner-secrets-render.service 2>/dev/null || true  # disabled until owner migration
sudo stat -c '%a %U:%G %n' /var/home/smores /var/home/smores/Documents \
  /var/lib/state/agent/coding
sudo getfacl -p /var/home/smores/Documents
# After owner migration only:
sudo stat -c '%a %U:%G %n' /var/home/smores/.config/gh/token \
  /var/home/smores/.ssh/id_smortress /var/home/smores/.config/opencode/server-password \
  /var/home/smores/.config/noctalia/fastmail-caldav-password \
  /var/home/smores/.config/sops/keys.age
tailscale status
```

Expected: enabled units active/enabled, `podman.socket` active, controller
`success`/0, both key files root-only 0600, `owner-secrets-render.service` and
`agent-laptop-agentgateway.service` disabled/inactive and owner files absent
until migration (then active and five `600` files owned by the owner home's
uid/gid), Documents ACL entries for `1000` and the owner in access and default
ACLs, the first-sync marker exists, and the source HEAD contains
`components/agent-laptop/MANIFEST.toml`.

Drift is a read-only comparison of the local applied revision with remote state
and the central vault metadata:

```sh
remote=$(git ls-remote https://github.com/smores56/homelab refs/heads/main | cut -f1)
applied=$(sudo git -C /var/lib/materia/source rev-parse HEAD)
test "$applied" = "$remote" && echo source-current || echo "source-drift local=$applied remote=$remote"
sudo diff -ru /var/lib/materia/components/agent-laptop /var/lib/materia/source/components/agent-laptop \
  >/dev/null && echo component-current || echo "component-drift (or not synced yet)"
```

On an operator checkout:

```sh
uv run --locked --all-packages homelab-tooling materia-vault check
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
```

A failed first sync is a runtime fault, not a reason to reboot: fix the staged
key permissions, network/tailnet or repository reachability and run
`sudo systemctl restart materia-update.service`. The next boot or manual start is
the retry. A failed unit while the local shell is healthy is the expected
degraded state; investigate its journal rather than bypassing the marker.
