# smorespi: the Tang server

The machine name and Tailscale node stay `smorespi`; the host unit is named by
role, `units/hosts/tang`, and its Ethernet address is the LAN reservation
`10.0.0.193`. Tang answers on the standard HTTP port `80`, LAN-only, for the
server and laptop reserved LAN addresses; SSH is management-only over
`tailscale0`. The Pi is a fresh 64-bit Raspberry Pi OS Lite install, not a
custom bootc image: everything below is the declarative bootstrap/config in
this unit plus the manual Tailscale join.

## 1. Prepare the fresh Pi OS Lite card

Flash Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager. In the Imager
settings choose hostname `smorespi` and user `smores`, enable SSH with the
owner's public key, and do not add Wi-Fi (Ethernet is the LAN path). On the
router reserve `10.0.0.193` for the Pi's Ethernet MAC. If the home LAN uses a
different gateway/DNS than `10.0.0.1`, edit
`state/config/homelab-eth0.nmconnection` before running the bootstrap; the
file configures Ethernet statically as `10.0.0.193/24`.

The first bootstrap and any key restore need no custom image or card
re-imaging: install is a `curl` of `bootstrap.sh` on the Pi console. If the
router reservation is already set, the static Ethernet profile matches it.

## 2. Bootstrap the Pi

On the Pi console, as the `smores` user with sudo, fetch and run the script
from raw GitHub. It reads the checked-in config files from the same raw
location unless `--config-dir` names a checkout directory.

```sh
curl -fsSL \
  https://raw.githubusercontent.com/smores56/homelab/main/units/hosts/tang/state/scripts/bootstrap.sh \
  -o /tmp/tang-bootstrap.sh
sudo bash /tmp/tang-bootstrap.sh
```

The script installs `tang`, `nftables`, `unattended-upgrades`, `tailscale` and
`openssh-server`, then writes and enables:

- hostname `smorespi` and `/etc/hosts`;
- `/etc/NetworkManager/system-connections/homelab-eth0.nmconnection` with
  `10.0.0.193/24` on `eth0`;
- `/etc/nftables.conf` (default drop; loopback and established/related; TCP
  80 from `10.0.0.125` and `10.0.0.135` only; TCP 22 on `tailscale0` only)
  with `nft -c -f` before enabling `nftables.service`;
- `/etc/ssh/sshd_config.d/10-homelab-tang.conf` (key-only, user `smores`);
- `unattended-upgrades` with automatic reboot explicitly off; and
- `/etc/systemd/system/tangd.socket.d/10-homelab.conf` on port 80.

It never schedules a reboot. Kernel and package reboots are manual in a
maintenance window.

## 3. Capture the Tang key backup

On a fresh key store the bootstrap runs `tangd-keygen` once and prints:

```text
TANG_THUMBPRINT=<43-character signing-key thumbprint>
TANG_KEYS_BASE64_BEGIN
<single base64 tar.gz of every /var/db/tang/*.jwk>
TANG_KEYS_BASE64_END
```

Store both in the central vault/recovery kit (`docs/recovery-kit.md` Tang key
row) and on the printed copy before closing the console. The archive is the
only copy of the generated signing and exchange keys; losing it means rotating
and re-binding every Clevis token. Do not commit it, paste it into chat, or
leave it in shell history. The script prints the archive only on that fresh
generation; re-running it with existing keys keeps the set and prints only the
thumbprint.

## 4. Join the tailnet manually

Tailscale is the management path only; Tang stays LAN-only. Join on the Pi
console after bootstrap:

```sh
sudo tailscale up --ssh=false --hostname=smorespi
```

Open the printed login URL as the owner and approve the node. `--ssh=false`
keeps Tailscale's SSH server off: the host's own `sshd` is reached through
`tailscale0` and is allowed by the nftables rule. The node is `smorespi` and
its identity persists in `/var/lib/tailscale/tailscaled.state` across
reboots; `tailscaled.service` is enabled by the bootstrap. The repository
tailnet ACL admits only owner `tag:pi:22` (and nothing on Tang's port 80).

## 5. Verify the host

From the repository on the operator machine, run the static checks:

```sh
bash units/hosts/tang/state/scripts/check.sh
uv run --locked --all-packages pytest units/hosts/tang/tests -q
```

On the Pi console (or over `ssh smores@smorespi` once joined):

```sh
hostname                                  # smorespi
ip -4 addr show dev eth0                  # 10.0.0.193/24
sudo nft list ruleset                     # input policy drop + the three allows
sudo systemctl status tangd.socket nftables tailscaled ssh unattended-upgrades
sudo tang-show-keys 80                    # matches TANG_THUMBPRINT
curl -fsS http://127.0.0.1/adv >/dev/null && echo tang-answers
```

From smortress and the laptop (their reserved LAN addresses):

```sh
curl -fsS -m5 http://10.0.0.193/adv >/dev/null && echo tang-reachable
```

Another LAN address must time out or be refused (drop); SSH on `10.0.0.193`
must not connect. Tailnet SSH is `ssh smores@smorespi`; `sudo` requires the
owner password or key as configured in the Pi OS image.

## 6. Restore the key set from the kit

Restoring is only for an empty key store (new or wiped card). The bootstrap
refuses `refusing to overwrite existing Tang keys` when an explicit restore
runs against any `.jwk` already in `/var/db/tang`; a fresh run that generated
an unwanted set must have its unused keys cleared deliberately first, and a
live set is never replaced by rerunning the bootstrap.

The vault attachment is the base64 text block itself, so keep it encoded. On a
replacement card, mount the FAT boot partition on the operator machine and
copy the attachment to its root before the first boot; the first bootstrap then
restores it instead of generating a new set:

```sh
# operator, with the Pi boot partition mounted at /media/$USER/bootfs
cp tang-keys.tar.gz.b64 /media/$USER/bootfs/tang-keys.tar.gz.b64
```

At the Pi console, before running the bootstrap, the file is already at
`/boot/firmware/tang-keys.tar.gz.b64`; run section 2 and remove the staged file
afterward (or pass `--restore-keys /path/to/tang-keys.tar.gz.b64` if the file
came from a USB stick):

```sh
sudo bash /tmp/tang-bootstrap.sh
sudo rm -f /boot/firmware/tang-keys.tar.gz.b64
```

The script decodes the base64, extracts only top-level `.jwk` files and rejects
other paths, then prints the derived thumbprint. After restore,
`tang-show-keys 80` must print the same thumbprint recorded in the vault.
Keep `/var/db/tang` on persistent storage: the key set lives in `/var`, not in
the OS image, so a reinstall restores it from the kit.

## 7. Rotate keys

Rotation adds a new signing key, re-binds the server and laptop to the new
thumbprint, then retires the old key. Never rerun the bootstrap to rotate:
it preserves the existing set by design.

```sh
# on the Pi: add the new swap set beside the old keys
sudo tangd-keygen /var/db/tang
sudo chown tang:tang /var/db/tang/*.jwk
sudo chmod 0640 /var/db/tang/*.jwk
sudo systemctl restart tangd.socket
sudo tang-show-keys 80                   # lists old and new thumbprints

# on smortress and the laptop: update each Clevis Tang binding to the new
# thumbprint (URL unchanged: http://10.0.0.193:80), prove `clevis luks pass`,
# then retire the old signing key on the Pi:
cd /var/db/tang
sudo mv <old-thumbprint>.jwk .<old-thumbprint>.jwk
sudo systemctl restart tangd.socket
sudo tang-show-keys 80                   # new thumbprint only
```

Update the committed Tang thumbprint and client binding on the server/laptop
side, replace the vault/recovery-kit Tang attachment, and rerun
`docs/recovery-kit.md`'s drill. Keep any retired key the kit or a still-bound
token names as a leading-dot file until re-binding is proven; remove only
after every client uses the new thumbprint. Rotate the whole set if the kit
or a private key was lost: restore is impossible without the old key, so
generate a new set from an empty `/var/db/tang`, record its thumbprint/backup,
and re-bind both clients before deleting the old attachment.

## 8. Updates and firewall changes

`unattended-upgrades` installs security updates automatically and is
configured with `Unattended-Upgrade::Automatic-Reboot "false"`; reboot the Pi
yourself only when smortress is not depending on Tang during its own boot:

```sh
sudo apt-get update && sudo apt-get upgrade
sudo reboot                                # manual maintenance-window action
```

If the server or laptop LAN reservation changes, update the two `ip saddr`
addresses in `state/config/nftables.conf` together with the router
reservation and the clients' Tang URL, then rerun the bootstrap (it rewrites
the config files and leaves the key set untouched) or copy the checked-in
`state/config` files and reload `nftables.service`. Keep `tangd` on port `80`
and keep the tailnet out of the nftables allowlist.
