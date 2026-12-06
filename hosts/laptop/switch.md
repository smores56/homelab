# Switching smorespro to the laptop image

This is the operator runbook for moving an installed Fedora Atomic host to the
laptop image published as `ghcr.io/smores56/homelab-platform/laptop`, and for getting
back. It is the only document that recommends touching `bootc` on the laptop.

It is for the laptop only: every host installs the one fleet key as
`/etc/pki/containers/homelab.pub` and trusts its own repository under it, so
running step 2 on another host edits that host's trust. Check the host first:

```sh
[ "$(hostname)" = smorespro ] || { echo "wrong host: $(hostname)"; exit 1; }
```

## Before you start

- The user `smores` exists, with a password. greetd autologins as that user;
  if it is missing, greetd exits and VT1 stays black.
- `dotfiles` is not required for the session to start. The image ships
  Noctalia, and zellij arrives from the runtime extension; Waterfox and Dolphin
  arrive from the dotfiles' desktop lane as Flatpaks, and no machine unit reads
  a dotfiles checkout.
- Network works: WiFi or a USB tether. The switch pulls the image.
- `/etc/fstab` has no `/` entry and does not mount `/boot` read-only. The root
  becomes a composefs overlay, so a `/` remount entry makes
  `systemd-remount-fs` fail, and bootc needs a writable `/boot` to stage
  kernels. An anaconda-installed host has both faults:

  ```sh
  grep -vE '^[[:space:]]*#|^$' /etc/fstab
  # a line whose second field is "/" or "/boot ... ro" has to go
  sudo cp /etc/fstab /etc/fstab.pre-bootc.bak
  sudo awk '$2 != "/" { if ($2 == "/boot") sub(/ ro /, " rw "); print }' \
      /etc/fstab.pre-bootc.bak | sudo tee /tmp/fstab.new >/dev/null
  sudo install -m 644 /tmp/fstab.new /etc/fstab
  sudo systemctl daemon-reload
  sudo mount -o remount,rw /boot
  ```
- The GHCR package is readable. The first push creates it **private**; either
  make it public in the package settings, or authenticate first with a token
  that has `read:packages`:

  ```sh
  # bootc pulls as root, so root's auth is the one that matters.
  sudo podman login ghcr.io -u smores56
  ```

## 1. Keep a way back

Pin the current deployment. This survives the switch and is kept out of the
garbage collector's reach, but it is not selectable at boot: the menu is hidden
with a zero timeout, so a deployment that does not boot is recovered from a live
medium, not from a keypress.

```sh
sudo ostree admin pin booted   # not `0`: a staged update can hold index 0
rpm-ostree status              # the booted deployment is now pinned
```

## 2. Verify the artifact, then switch to the published tag

`bootc switch` always pulls under the running host's
`/etc/containers/policy.json`. A plain Fedora Atomic host has none, so
containers/image's built-in default accepts the pull; a host already on the old
image does have one, and it names only the old repository — the switch would be
rejected. Open the running policy first:

```sh
# Only when this host already runs the old image and has a policy file.
sudo cp /etc/containers/policy.json /etc/containers/policy.json.pre-rename
sudo jq --arg k /etc/pki/containers/homelab.pub \
  '.transports.docker["ghcr.io/smores56/homelab-platform/laptop"] = [{"type":"sigstoreSigned","keyPath":$k,"signedIdentity":{"type":"matchRepository"}}]' \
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
  https://raw.githubusercontent.com/smores56/homelab-platform/main/lib/containers/registries.d/ghcr.io-homelab.yaml
```

Then verify the pull before switching: the policy below is the one the image
ships, and the switch names the published tag under that policy, so the image it
pulls is the one that was just verified. The deployment tracks the tag from the
first boot onward, and the image's own policy enforces every upgrade after it.

```sh
# Stage the shipped policy against the committed key and pull in a scratch dir.
tmp=$(mktemp -d)
mkdir -p "$tmp/registries.d"
# The policy is two halves, exactly as lib/containers/render-policy.sh renders
# them: policy.json is the base every host shares, policy.d/laptop.json is
# this host's registry map.
curl -fsSLo "$tmp/cosign.pub" \
  https://raw.githubusercontent.com/smores56/homelab-platform/main/lib/containers/cosign.pub
curl -fsSLo "$tmp/policy.json" \
  https://raw.githubusercontent.com/smores56/homelab-platform/main/lib/containers/policy.json
curl -fsSLo "$tmp/policy.d.laptop.json" \
  https://raw.githubusercontent.com/smores56/homelab-platform/main/lib/containers/policy.d/laptop.json
jq --slurpfile table "$tmp/policy.d.laptop.json" \
  '.transports = ({docker: $table[0]} + .transports)' \
  "$tmp/policy.json" >"$tmp/policy.rendered.json"
jq --arg k "$tmp/cosign.pub" \
  '.transports.docker["ghcr.io/smores56/homelab-platform/laptop"][0].keyPath=$k' \
  "$tmp/policy.rendered.json" >"$tmp/policy.local.json"
curl -fsSLo "$tmp/registries.d/laptop.yaml" \
  https://raw.githubusercontent.com/smores56/homelab-platform/main/lib/containers/registries.d/ghcr.io-homelab.yaml
# As root: bootc pulls with root's auth, and a private package needs it.
sudo skopeo copy --policy "$tmp/policy.local.json" --registries.d "$tmp/registries.d" \
  docker://ghcr.io/smores56/homelab-platform/laptop:latest "dir:$tmp/out"
sudo skopeo inspect --format '{{.Digest}}' docker://ghcr.io/smores56/homelab-platform/laptop:latest
# note the digest: it is what the tag named when you verified it
```

A failure here means the signature or the key does not match; stop.

Then drop the layered packages. `bootc` refuses to touch a deployment with
local rpm-ostree modifications, and the pinned deployment keeps its layers as
the rollback target.

```sh
sudo rpm-ostree reset
sudo bootc switch --enforce-container-sigpolicy \
  ghcr.io/smores56/homelab-platform/laptop:latest
sudo systemctl reboot
```

If `bootc switch` reports that this host is not bootc-managed, the equivalent
ostree-native command is:

```sh
sudo rpm-ostree rebase "ostree-unverified-image:registry:ghcr.io/smores56/homelab-platform/laptop:latest"
```

The reset drops the layered packages from the booted deployment; the pinned
deployment keeps them, which is what makes it a real rollback target. `/etc`
three-way merges, `/var` and the LUKS/btrfs layout are untouched.

## 3. First boot checklist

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
| Flatpak | launch a flatpak app (Waterfox and Dolphin are); check its file chooser |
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

## 4. If the session does not come up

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
  `journalctl -u sysext-first-boot.service -b` say which; the recovery
  is `runbook.md` section 7.
- `start-umbriel` run by hand from the TTY starts the session for debugging.
- `bootc rollback` returns to the previous deployment; the pinned Fedora
  deployment is kept for it, but the menu is hidden with a zero timeout, so a
  deployment that does not boot needs a live medium. Every upgrade can move the
  base: the laptop image tracks the `fedora-bootc:45` tag rather than a digest,
  because quay collects the manifests behind that tag within hours and a pinned
  digest fails the build outright. The price is that a new image may carry a
  different kernel, glibc and systemd than the one you booted; check
  `org.opencontainers.image.base.digest` with `podman inspect` if you need to
  know which base a build used, and the rollback above is the answer to a base
  that misbehaves.
- If the network wedges right after a NymVPN change, `sudo systemctl stop
  nym-vpnd` restores routing and DNS; its config and state live in
  `/var/lib/nym-vpnd`, never in `/etc`, and a crash loop shows up in
  `/var/log/nym-vpnd/nym-vpnd.log` rather than `journalctl`.

## 5. If image pulls start failing

The shipped policy rejects anything without a valid signature for
`ghcr.io/smores56/homelab-platform/laptop`, and `/etc/containers/policy.json` is a
machine-local file. From a TTY:

```sh
sudo cp /etc/containers/policy.json /etc/containers/policy.json.bak
sudo jq '.transports.docker["ghcr.io/smores56/homelab-platform/laptop"] =
  [{"type":"insecureAcceptAnything"}]' \
  /etc/containers/policy.json >/tmp/p.json
sudo mv /tmp/p.json /etc/containers/policy.json
```

That accepts this repository without a signature until you restore the backup;
it is the escape hatch of last resort, not a normal operation. Do not clear
`transports.docker` wholesale: the shipped policy's `default` is `reject`, so
an empty transport map rejects every pull, including the image you are trying
to recover.
